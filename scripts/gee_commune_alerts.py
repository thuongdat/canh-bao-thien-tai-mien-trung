"""
Tính cấp cảnh báo lũ lụt / sạt lở cho từng xã bằng Google Earth Engine.

Đầu vào : data/communes_frame.geojson (tạo bởi build_commune_frame.py)
Đầu ra  : data/commune_alerts.geojson  (khung xã + chỉ số + cấp cảnh báo)
          data/last_update.json         (thời điểm cập nhật, nguồn dữ liệu)

Chỉ số tính cho mỗi xã (mưa: NASA GPM IMERG V07, trung bình trong xã):
  - rain_1h_max_mm, rain_6h_max_mm : mưa 1 giờ / 6 giờ lớn nhất trong 24 giờ gần nhất
  - rain_24h_mm, rain_72h_mm : tổng mưa 24 giờ, 72 giờ gần nhất
  - cap_mua_sat_lo : cấp mưa kích hoạt sạt lở S_rain 1-4 (xem NGUONG_CAP_MUA_SAT_LO)
  - rain_7d_mm  : tổng mưa 7 ngày, dùng để xác nhận mặt nước mới trên SAR là ngập do mưa lũ
  - flood_ha    : diện tích ngập phát hiện từ Sentinel-1 SAR (so với nền mùa khô)
  - steep_ha    : diện tích đất dốc >= 25 độ (NASADEM) - nơi dễ sạt lở khi mưa lớn

Chạy: conda run -n gis_work python scripts/gee_commune_alerts.py
Lưu ý: ngưỡng phân cấp bên dưới là ngưỡng TẠM TÍNH để thử nghiệm,
chưa phải quy định chính thức (Quyết định 18/2021/QĐ-TTg về cấp độ rủi ro thiên tai).
"""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import ee
import geopandas as gpd
import numpy as np

# Có thể đổi project qua biến môi trường GEE_PROJECT
GEE_PROJECT = os.environ.get("GEE_PROJECT", "ee-luongthuongdat")
DATA = Path(__file__).resolve().parents[1] / "data"
FRAME = DATA / "communes_frame.geojson"
OUT = DATA / "commune_alerts.geojson"
META = DATA / "last_update.json"
VN_TZ = timezone(timedelta(hours=7))

# ---- Tham số phát hiện ngập từ ảnh SAR ----
S1_SO_NGAY_GAN_NHAT = 12            # lấy ảnh Sentinel-1 trong 12 ngày gần nhất
S1_NEN_KHO = ("2026-03-01", "2026-05-31")  # mùa khô làm ảnh nền
NGUONG_VV_NUOC_DB = -18             # VV nhỏ hơn ngưỡng này coi là mặt nước
NGUONG_GIAM_DB = -3                 # VV giảm ít nhất 3 dB so với nền -> nước mới xuất hiện
DO_DOC_TOI_DA_NGAP = 5              # bỏ vùng dốc > 5 độ (bóng radar, không thể ngập)
NUOC_THUONG_XUYEN = 50              # % số lần có nước (JRC) để coi là nước thường xuyên
DO_DOC_SAT_LO = 25                  # đất dốc >= 25 độ

# ---- Cấp mưa kích hoạt sạt lở S_rain (1-4) ----
# Theo tài liệu "Tổng hợp ngưỡng mưa phân cấp độ nguy cơ sạt lở đất miền Trung" (mục 3),
# tham chiếu QĐ 18/2021/QĐ-TTg và ngưỡng nghiệp vụ KTTV/IMHEN.
# Chỉ cần thỏa MỘT ngưỡng là đạt cấp đó. Đơn vị mm.
#   Mức 2 Cảnh giác   : R1h 20-40  | R24h 50-100  | R72h 100-200
#   Mức 3 Nguy hiểm   : R1h 40-60  | R6h 90-120   | R24h 100-200 | R72h 200-300
#   Mức 4 Rất nguy hiểm: R1h >= 60 | R6h >= 120   | R24h > 200   | R72h > 300
NGUONG_CAP_MUA_SAT_LO = {
    2: {"rain_1h_max_mm": 20, "rain_24h_mm": 50, "rain_72h_mm": 100},
    3: {"rain_1h_max_mm": 40, "rain_6h_max_mm": 90, "rain_24h_mm": 100, "rain_72h_mm": 200},
    4: {"rain_1h_max_mm": 60, "rain_6h_max_mm": 120, "rain_24h_mm": 200, "rain_72h_mm": 300},
}
TEN_CHI_SO_MUA = {"rain_1h_max_mm": "mưa 1 giờ lớn nhất", "rain_6h_max_mm": "mưa 6 giờ lớn nhất",
                  "rain_24h_mm": "mưa 24 giờ", "rain_72h_mm": "mưa 72 giờ"}
# Tỷ lệ diện tích ngập so với diện tích xã (%) -> cấp
NGUONG_NGAP = [(15, 4), (5, 3), (1, 2)]
DIEN_TICH_DOC_DANG_KE_HA = 50       # xã có >= 50 ha đất dốc coi là có nguy cơ sạt lở
# Ngập SAR chỉ được tính vào cấp cảnh báo khi mưa 7 ngày đủ lớn; nếu không, mặt nước mới
# thường là ruộng lúa đang tưới, ao nuôi, ruộng muối chứ không phải lũ
NGUONG_MUA_7NGAY_XAC_NHAN_NGAP = 50


def anh_mua():
    """Các chỉ số mưa tính tới ảnh IMERG mới nhất. IMERG nửa giờ, đơn vị mm/giờ.
    Trả về ảnh nhiều băng: rain_1h_max_mm, rain_6h_max_mm, rain_24h_mm, rain_72h_mm, rain_7d_mm."""
    imerg = ee.ImageCollection("NASA/GPM_L3/IMERG_V07").select("precipitation")
    bay_gio = ee.Date(datetime.now(timezone.utc).isoformat())
    moi_nhat = ee.Date(imerg.filterDate(bay_gio.advance(-20, "day"), bay_gio).aggregate_max("system:time_start"))
    ket_thuc = moi_nhat.advance(30, "minute")

    def tong(so_gio, lui_gio=0):
        """Tổng mưa (mm) trong so_gio giờ, kết thúc lui_gio giờ trước ảnh mới nhất.
        Mỗi ảnh là cường độ mm/giờ trong 30 phút -> nhân 0,5 để ra lượng mưa."""
        het = ket_thuc.advance(-lui_gio, "hour")
        return imerg.filterDate(het.advance(-so_gio, "hour"), het).sum().multiply(0.5)

    # Mưa 1 giờ / 6 giờ lớn nhất trong 24 giờ gần nhất (cửa sổ trượt bước 1 giờ):
    # một trận mưa cường độ lớn cách đây vài giờ vẫn có thể gây sạt lở
    mua_1h_max = ee.ImageCollection([tong(1, k) for k in range(24)]).max()
    mua_6h_max = ee.ImageCollection([tong(6, k) for k in range(19)]).max()
    anh = ee.Image.cat([
        mua_1h_max.rename("rain_1h_max_mm"), mua_6h_max.rename("rain_6h_max_mm"),
        tong(24).rename("rain_24h_mm"), tong(72).rename("rain_72h_mm"), tong(7 * 24).rename("rain_7d_mm"),
    ])
    return anh, moi_nhat


def cap_mua_sat_lo(chi_so):
    """Cấp S_rain 1-4 từ dict {tên chỉ số: số hoặc mảng numpy}. Dùng chung cho xã và raster."""
    cap = np.ones(np.shape(chi_so["rain_72h_mm"]), dtype=np.uint8)
    for muc in sorted(NGUONG_CAP_MUA_SAT_LO):
        dat = np.zeros(cap.shape, dtype=bool)
        for ten, nguong in NGUONG_CAP_MUA_SAT_LO[muc].items():
            dat |= np.nan_to_num(np.asarray(chi_so[ten], dtype=float)) >= nguong
        cap = np.where(dat, np.uint8(muc), cap)
    return cap


def ly_do_mua(p, cap):
    """Các chỉ số mưa đã vượt ngưỡng của cấp đạt được, để ghi lý do."""
    return [f"{TEN_CHI_SO_MUA[ten]} {p.get(ten) or 0:.0f} mm"
            for ten, nguong in NGUONG_CAP_MUA_SAT_LO.get(cap, {}).items() if (p.get(ten) or 0) >= nguong]


def anh_ngap_sar(vung):
    """Mặt nạ ngập (1/0) từ Sentinel-1 VV, phương pháp phát hiện thay đổi so với nền mùa khô."""
    s1 = (ee.ImageCollection("COPERNICUS/S1_GRD")
          .filterBounds(vung)
          .filter(ee.Filter.eq("instrumentMode", "IW"))
          .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV"))
          .select("VV"))
    bay_gio = ee.Date(datetime.now(timezone.utc).isoformat())
    gan_day = s1.filterDate(bay_gio.advance(-S1_SO_NGAY_GAN_NHAT, "day"), bay_gio)
    # Ảnh mới nhất nằm trên cùng khi ghép
    vv_moi = gan_day.sort("system:time_start").mosaic().focalMedian(30, "circle", "meters")
    vv_nen = s1.filterDate(*S1_NEN_KHO).median().focalMedian(30, "circle", "meters")

    do_doc = ee.Terrain.slope(ee.Image("NASA/NASADEM_HGT/001").select("elevation"))
    nuoc_thuong_xuyen = ee.Image("JRC/GSW1_4/GlobalSurfaceWater").select("occurrence").gte(NUOC_THUONG_XUYEN).unmask(0)

    ngap = (vv_moi.lt(NGUONG_VV_NUOC_DB)
            .And(vv_moi.subtract(vv_nen).lt(NGUONG_GIAM_DB))
            .And(do_doc.lte(DO_DOC_TOI_DA_NGAP))
            .And(nuoc_thuong_xuyen.Not()))
    ngay_anh = gan_day.aggregate_array("system:time_start")
    return ngap.rename("flood"), do_doc, ngay_anh


def khoi_tao_gee():
    """Đăng nhập Earth Engine.
    - Trên GitHub Actions: dùng khóa service account trong biến môi trường GEE_SERVICE_ACCOUNT_KEY
      (nội dung tệp JSON, lưu ở mục Secrets của repo, không bao giờ đưa vào mã nguồn)
    - Trên máy cá nhân: dùng tài khoản đã đăng nhập bằng `earthengine authenticate`
    """
    khoa_json = os.environ.get("GEE_SERVICE_ACCOUNT_KEY")
    if khoa_json:
        email = json.loads(khoa_json)["client_email"]
        credentials = ee.ServiceAccountCredentials(email, key_data=khoa_json)
        ee.Initialize(credentials, project=GEE_PROJECT)
        print(f"Đăng nhập GEE bằng service account: {email}")
    else:
        ee.Initialize(project=GEE_PROJECT)
        print("Đăng nhập GEE bằng tài khoản cá nhân")


def cap_theo_nguong(gia_tri, bang_nguong):
    for nguong, cap in bang_nguong:
        if gia_tri >= nguong:
            return cap
    return 1


def phan_cap(p):
    """Xếp cấp cảnh báo 1-4 cho một xã và ghi lý do để người dùng hiểu."""
    ly_do = []
    ngap_ha = p.get("flood_ha") or 0
    doc_ha = p.get("steep_ha") or 0
    dien_tich_ha = (p.get("dien_tich_km2") or 0) * 100
    co_lich_su = (p.get("so_vet_lu") or 0) > 0 or (p.get("so_diem_sat_lo") or 0) > 0

    # Cấp do mưa (S_rain): cấp 3-4 chỉ áp cho xã có đất dốc đáng kể hoặc từng có lũ/sạt lở
    cap_mua = int(cap_mua_sat_lo(p))
    if cap_mua >= 2:
        ly_do.extend(ly_do_mua(p, cap_mua))
    if cap_mua >= 3 and doc_ha < DIEN_TICH_DOC_DANG_KE_HA and not co_lich_su:
        cap_mua = 2
        ly_do.append("ít đất dốc, chưa ghi nhận sạt lở nên giữ cấp 2")

    # Cấp do ngập (tỷ lệ diện tích ngập), chỉ tính khi mưa 7 ngày xác nhận có đợt mưa lũ
    ty_le_ngap = 100 * ngap_ha / dien_tich_ha if dien_tich_ha else 0
    cap_ngap = cap_theo_nguong(ty_le_ngap, NGUONG_NGAP)
    mua_7ngay = p.get("rain_7d_mm") or 0
    if cap_ngap >= 2 and mua_7ngay < NGUONG_MUA_7NGAY_XAC_NHAN_NGAP:
        ly_do.append(f"có {ngap_ha:.0f} ha mặt nước mới nhưng mưa 7 ngày chỉ {mua_7ngay:.0f} mm "
                     "(có thể là ruộng/ao nuôi, chưa tính là ngập)")
        cap_ngap = 1
    elif cap_ngap >= 2:
        ly_do.append(f"ngập {ngap_ha:.0f} ha ({ty_le_ngap:.1f}% diện tích)")

    cap = max(cap_mua, cap_ngap)
    # Tăng một cấp nếu xã từng có vết lũ / sạt lở và đang có nguy cơ
    if co_lich_su and cap >= 2:
        cap = min(4, cap + 1)
        ly_do.append("từng ghi nhận lũ/sạt lở")

    return cap, round(ty_le_ngap, 2), "; ".join(ly_do) or "không có dấu hiệu bất thường"


def main():
    khoi_tao_gee()

    xa = gpd.read_file(FRAME)
    # Chỉ gửi mã xã và hình học lên GEE cho nhẹ
    fc = ee.FeatureCollection(json.loads(xa[["ma_xa", "geometry"]].to_json()))
    vung = fc.geometry().bounds()

    mua, thoi_diem_mua = anh_mua()
    ngap, do_doc, ngay_anh_s1 = anh_ngap_sar(vung)

    # Ảnh diện tích (ha) cho từng chỉ số
    dien_tich = ee.Image.pixelArea().divide(1e4)
    anh_dien_tich = ee.Image.cat([
        dien_tich.updateMask(ngap).rename("flood_ha"),
        dien_tich.updateMask(do_doc.gte(DO_DOC_SAT_LO)).rename("steep_ha"),
    ])

    print("Đang tính mưa 1h, 6h, 24h, 72h, 7 ngày theo xã...")
    kq_mua = mua.reduceRegions(collection=fc, reducer=ee.Reducer.mean(), scale=5000).getInfo()
    print("Đang tính diện tích ngập và đất dốc theo xã (có thể mất vài phút)...")
    kq_dt = anh_dien_tich.reduceRegions(collection=fc, reducer=ee.Reducer.sum(), scale=30, tileScale=8).getInfo()

    # Ảnh nhiều băng nên reducer mean trả về thuộc tính theo tên băng
    mua_theo_xa = {f["properties"]["ma_xa"]: f["properties"] for f in kq_mua["features"]}
    dt_theo_xa = {f["properties"]["ma_xa"]: f["properties"] for f in kq_dt["features"]}

    for cot in ["rain_1h_max_mm", "rain_6h_max_mm", "rain_24h_mm", "rain_72h_mm", "rain_7d_mm"]:
        xa[cot] = xa["ma_xa"].map(lambda m: mua_theo_xa[m].get(cot)).astype(float).round(1)
    xa["cap_mua_sat_lo"] = cap_mua_sat_lo({c: xa[c].to_numpy() for c in TEN_CHI_SO_MUA})
    xa["flood_ha"] = xa["ma_xa"].map(lambda m: dt_theo_xa[m].get("flood_ha") or 0).round(1)
    xa["steep_ha"] = xa["ma_xa"].map(lambda m: dt_theo_xa[m].get("steep_ha") or 0).round(1)

    ket_qua = xa.apply(lambda r: phan_cap(r.to_dict()), axis=1, result_type="expand")
    xa["alert_level"], xa["flood_pct"], xa["ly_do"] = ket_qua[0], ket_qua[1], ket_qua[2]

    xa.to_file(OUT, driver="GeoJSON", COORDINATE_PRECISION=5)  # ~1 m, nhẹ cho điện thoại

    # Thông tin cập nhật cho giao diện web
    thoi_diem_mua_vn = datetime.fromtimestamp(thoi_diem_mua.millis().getInfo() / 1000, VN_TZ)
    ngay_s1 = sorted({datetime.fromtimestamp(t / 1000, VN_TZ).strftime("%d/%m/%Y") for t in ngay_anh_s1.getInfo()})
    meta = {
        "updated_at_vn": datetime.now(VN_TZ).strftime("%H:%M %d/%m/%Y"),
        "rain_source": "NASA GPM IMERG V07",
        "rain_until_vn": thoi_diem_mua_vn.strftime("%H:%M %d/%m/%Y"),
        "sar_source": "Sentinel-1 GRD (VV)",
        "sar_dates": ngay_s1,
        "note": "Ngưỡng phân cấp tạm tính, chưa phải cấp độ rủi ro thiên tai chính thức",
    }
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Đã ghi {len(xa)} xã -> {OUT}")
    print("Số xã theo cấp:", xa["alert_level"].value_counts().sort_index().to_dict())
    print("Mưa 72h tới:", meta["rain_until_vn"], "| Ảnh SAR:", ", ".join(ngay_s1))


if __name__ == "__main__":
    main()
