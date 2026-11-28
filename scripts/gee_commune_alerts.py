"""
Tính cấp cảnh báo lũ lụt / sạt lở cho từng xã bằng Google Earth Engine.

Đầu vào : data/communes_frame.geojson (tạo bởi build_commune_frame.py)
Đầu ra  : data/commune_alerts.geojson  (khung xã + chỉ số + cấp cảnh báo)
          data/last_update.json         (thời điểm cập nhật, nguồn dữ liệu)

Chỉ số tính cho mỗi xã:
  - rain_72h_mm : tổng mưa 72 giờ gần nhất, NASA GPM IMERG V07 (trung bình trong xã)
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

# ---- Ngưỡng phân cấp (tạm tính) ----
# Mưa 72h (mm) -> cấp; chỉ áp cấp 3-4 do mưa cho xã có đất dốc hoặc từng có lũ/sạt lở
NGUONG_MUA = [(300, 4), (200, 3), (100, 2)]
# Tỷ lệ diện tích ngập so với diện tích xã (%) -> cấp
NGUONG_NGAP = [(15, 4), (5, 3), (1, 2)]
DIEN_TICH_DOC_DANG_KE_HA = 50       # xã có >= 50 ha đất dốc coi là có nguy cơ sạt lở
# Ngập SAR chỉ được tính vào cấp cảnh báo khi mưa 7 ngày đủ lớn; nếu không, mặt nước mới
# thường là ruộng lúa đang tưới, ao nuôi, ruộng muối chứ không phải lũ
NGUONG_MUA_7NGAY_XAC_NHAN_NGAP = 50


def anh_mua():
    """Tổng mưa 72 giờ và 7 ngày tính tới ảnh IMERG mới nhất. IMERG nửa giờ, đơn vị mm/giờ."""
    imerg = ee.ImageCollection("NASA/GPM_L3/IMERG_V07").select("precipitation")
    bay_gio = ee.Date(datetime.now(timezone.utc).isoformat())
    moi_nhat = ee.Date(imerg.filterDate(bay_gio.advance(-20, "day"), bay_gio).aggregate_max("system:time_start"))
    ket_thuc = moi_nhat.advance(30, "minute")
    # Mỗi ảnh là cường độ mm/giờ trong 30 phút -> nhân 0,5 để ra lượng mưa (mm)
    mua_72h = imerg.filterDate(moi_nhat.advance(-72, "hour"), ket_thuc).sum().multiply(0.5)
    mua_7ngay = imerg.filterDate(moi_nhat.advance(-7, "day"), ket_thuc).sum().multiply(0.5)
    return ee.Image.cat([mua_72h.rename("rain_72h_mm"), mua_7ngay.rename("rain_7d_mm")]), moi_nhat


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
    mua = p.get("rain_72h_mm") or 0
    ngap_ha = p.get("flood_ha") or 0
    doc_ha = p.get("steep_ha") or 0
    dien_tich_ha = (p.get("dien_tich_km2") or 0) * 100
    co_lich_su = (p.get("so_vet_lu") or 0) > 0 or (p.get("so_diem_sat_lo") or 0) > 0

    # Cấp do mưa: cấp 3-4 chỉ áp cho xã có đất dốc đáng kể hoặc từng có lũ/sạt lở
    cap_mua = cap_theo_nguong(mua, NGUONG_MUA)
    if cap_mua >= 3 and doc_ha < DIEN_TICH_DOC_DANG_KE_HA and not co_lich_su:
        cap_mua = 2
    if cap_mua >= 2:
        ly_do.append(f"mưa 72h {mua:.0f} mm")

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

    print("Đang tính mưa 72h và 7 ngày theo xã...")
    kq_mua = mua.reduceRegions(collection=fc, reducer=ee.Reducer.mean(), scale=5000).getInfo()
    print("Đang tính diện tích ngập và đất dốc theo xã (có thể mất vài phút)...")
    kq_dt = anh_dien_tich.reduceRegions(collection=fc, reducer=ee.Reducer.sum(), scale=30, tileScale=8).getInfo()

    # Ảnh nhiều băng nên reducer mean trả về thuộc tính theo tên băng
    mua_theo_xa = {f["properties"]["ma_xa"]: f["properties"] for f in kq_mua["features"]}
    dt_theo_xa = {f["properties"]["ma_xa"]: f["properties"] for f in kq_dt["features"]}

    xa["rain_72h_mm"] = xa["ma_xa"].map(lambda m: mua_theo_xa[m].get("rain_72h_mm")).astype(float).round(1)
    xa["rain_7d_mm"] = xa["ma_xa"].map(lambda m: mua_theo_xa[m].get("rain_7d_mm")).astype(float).round(1)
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
