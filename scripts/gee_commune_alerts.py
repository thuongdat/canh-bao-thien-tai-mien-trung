"""
Tính cấp cảnh báo lũ lụt / sạt lở cho từng xã bằng Google Earth Engine.

Đầu vào : data/communes_frame.geojson (tạo bởi build_commune_frame.py)
Đầu ra  : data/commune_alerts.geojson  (khung xã + chỉ số + cấp cảnh báo)
          data/last_update.json         (thời điểm cập nhật, nguồn dữ liệu)

Chỉ số tính cho mỗi xã (mưa: NASA GPM IMERG V07, trung bình trong xã):
  - rain_1h_max_mm, rain_3h_max_mm, rain_6h_max_mm : mưa 1 / 3 / 6 giờ lớn nhất trong 24 giờ gần nhất
  - rain_24h_mm, rain_72h_mm : tổng mưa 24 giờ, 72 giờ gần nhất
  - soil_wetness : độ ẩm đất tầng rễ (0-1, tỷ lệ so với bão hòa) NASA SMAP L4, trễ khoảng 2-3 ngày
  - basin_rain_24h_mm, basin_rain_72h_mm : mưa trung bình trên TOÀN BỘ lưu vực phía thượng nguồn
      (HydroBASINS cấp 7) - lũ ở hạ du do mưa thượng nguồn gây ra, không chỉ mưa tại chỗ
  - cap_mua_sat_lo : cấp mưa kích hoạt sạt lở S_rain 1-4 (xem NGUONG_CAP_MUA_SAT_LO)
  - cap_mua_lu     : cấp mưa gây lũ, ngập S_lu 1-4 (xem NGUONG_CAP_MUA_LU)
  - rain_7d_mm  : tổng mưa 7 ngày (chỉ để ghi chú, không dùng để loại ngập SAR)
  - flood_ha    : diện tích ngập phát hiện từ Sentinel-1 SAR (so với nền mùa khô): mọi chỗ có nước
                  mới xuất hiện mà không phải sông suối, ao hồ đều tính là ngập lụt
  - low_ha      : diện tích đất trũng thấp ven sông (HAND <= 5 m, MERIT Hydro) - nơi có thể ngập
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
# Đầu mùa khô: lũ đã rút nhưng hồ chứa còn tích đầy nước. Chỗ nào có nước trên ảnh trung vị thời kỳ
# này là ao hồ (kể cả hồ mới xây sau 2021 chưa có trong JRC, như hồ Ia Mơ) -> không tính là ngập
S1_NEN_HO_DAY = ("2026-01-01", "2026-02-28")
NGUONG_VV_NUOC_DB = -18             # VV nhỏ hơn ngưỡng này coi là mặt nước
NGUONG_GIAM_DB = -3                 # VV giảm ít nhất 3 dB so với nền -> nước mới xuất hiện
DO_DOC_TOI_DA_NGAP = 5              # bỏ vùng dốc > 5 độ (bóng radar, không thể ngập)
# Sông suối, ao hồ (nước thường xuyên) KHÔNG tính là ngập. Mọi chỗ khác có nước mới xuất hiện trên SAR
# đều coi là NGẬP LỤT (yêu cầu 29/11/2026), không còn đòi mưa vệ tinh xác nhận.
#   - JRC Global Surface Water: có nước >= 25% số tháng quan sát 1984-2021 (lòng sông, hồ, cả vùng
#     bán ngập ven hồ chứa khi tích nước đầy)
#   - ESA WorldCover 2021 lớp 80 "mặt nước thường xuyên" (10 m, bắt được ao hồ, sông nhỏ)
NUOC_THUONG_XUYEN = 25
MANG_NGAP_TOI_THIEU_DIEM = 5        # bỏ đốm nước lẻ < 5 điểm ảnh 30 m (~0,5 ha): nhiễu hạt radar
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
# Đất đã bão hòa nước: theo tài liệu "Báo cáo tổng hợp cảnh báo lũ lụt theo mưa" (28/11/2026, mục 3),
# mưa 24h vượt 150-200 mm trên nền đất bão hòa (> 85%) thì chỉ cần mưa thêm 20-30 mm/3h là có thể
# trượt lở -> đạt đủ 3 điều kiện dưới đây thì S_rain lên mức 4
DO_AM_BAO_HOA = 0.85
SAT_LO_DAT_BAO_HOA = {"rain_24h_mm": 150, "rain_3h_max_mm": 20}

# ---- Cấp mưa gây lũ, ngập S_lu (1-4) ----
# Mưa tại chỗ (lũ quét, ngập úng trên sông suối nhỏ, độ dốc lớn) theo cùng tài liệu trên, mục 3:
#   R1h >= 50 mm hoặc R3h >= 80-100 mm -> mức 3 (80) / mức 4 (100)
# Các ngưỡng còn lại là TẠM TÍNH (tài liệu chưa có): mức 2 tại chỗ, mưa 24h tại chỗ,
# và mưa lưu vực thượng nguồn (gây lũ sông ở hạ du). Chỉ cần thỏa MỘT ngưỡng.
NGUONG_CAP_MUA_LU = {
    2: {"rain_1h_max_mm": 30, "rain_3h_max_mm": 50, "rain_24h_mm": 100,
        "basin_rain_24h_mm": 50, "basin_rain_72h_mm": 100},
    3: {"rain_1h_max_mm": 50, "rain_3h_max_mm": 80, "rain_24h_mm": 150,
        "basin_rain_24h_mm": 100, "basin_rain_72h_mm": 200},
    4: {"rain_3h_max_mm": 100, "rain_24h_mm": 200,
        "basin_rain_24h_mm": 150, "basin_rain_72h_mm": 300},
}
HAND_TRUNG_THAP = 5                 # đất cao hơn mặt sông gần nhất <= 5 m coi là trũng thấp, có thể ngập
DIEN_TICH_TRUNG_THAP_DANG_KE_HA = 50  # xã có >= 50 ha đất trũng thấp mới xét cảnh báo ngập theo mưa
CAP_LU_TOI_DA_KHI_CHUA_THAY_NGAP = 3  # dự báo theo mưa tối đa cấp 3; cấp 4 cần ảnh SAR thấy ngập

TEN_CHI_SO_MUA = {"rain_1h_max_mm": "mưa 1 giờ lớn nhất", "rain_3h_max_mm": "mưa 3 giờ lớn nhất",
                  "rain_6h_max_mm": "mưa 6 giờ lớn nhất", "rain_24h_mm": "mưa 24 giờ",
                  "rain_72h_mm": "mưa 72 giờ", "basin_rain_24h_mm": "mưa 24 giờ trên lưu vực thượng nguồn",
                  "basin_rain_72h_mm": "mưa 72 giờ trên lưu vực thượng nguồn"}
# Các băng lưới mưa / độ ẩm cần cho raster (mưa lưu vực tính riêng theo lưu vực)
BANG_MUA_LUOI = ["rain_1h_max_mm", "rain_3h_max_mm", "rain_6h_max_mm", "rain_24h_mm",
                 "rain_72h_mm", "soil_wetness"]
# Cấp do ngập ĐÃ THẤY trên SAR: đạt MỘT trong hai điều kiện (diện tích ngập ha HOẶC % diện tích xã).
# Trước đây chỉ xét % (xã rộng 100 km² phải ngập 100 ha mới lên cấp 2) nên xã lớn ngập vài trăm ha
# vẫn "bình thường" -> thêm ngưỡng diện tích tuyệt đối.
#   (cấp, ha, %)
NGUONG_NGAP = [(4, 300, 10), (3, 100, 3), (2, 20, 0.5)]
DIEN_TICH_DOC_DANG_KE_HA = 50       # xã có >= 50 ha đất dốc coi là có nguy cơ sạt lở
# Cảnh báo LŨ, NGẬP theo xã (ngập SAR + mưa gây lũ) đã TẮT theo yêu cầu 23/12/2026: ảnh SAR báo nhầm
# mặt hồ chứa (như hồ Ia Mơr ở xã Ia Mơ) là ngập lụt. Cấp theo xã giờ chỉ là cảnh báo sạt lở do mưa.
# Lũ, ngập vẫn xem ở các lớp raster và vùng cắm cờ. Đặt True để bật lại.
CANH_BAO_LU_THEO_XA = False
# Mưa 7 ngày dưới ngưỡng này chỉ dùng để GHI CHÚ (có thể lẫn ruộng lúa đang tưới, ao nuôi),
# KHÔNG hạ cấp ngập: mưa vệ tinh trên GEE thường trễ 1-2 ngày nên không đủ tin để loại ngập thật
NGUONG_MUA_7NGAY_XAC_NHAN_NGAP = 50
# Số liệu mưa trễ hơn số giờ này thì ghi cảnh báo "mưa chưa cập nhật" lên trang
MUA_TRE_TOI_DA_GIO = 12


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
        # IMERG đôi khi thiếu ảnh -> khoảng thời gian rỗng, .sum() trả ảnh 0 băng làm multiply lỗi.
        # Thêm một ảnh toàn 0 để tổng luôn có băng "precipitation" (không làm thay đổi tổng mưa).
        anh_0 = ee.Image.constant(0).rename("precipitation").toFloat()
        tap = imerg.filterDate(het.advance(-so_gio, "hour"), het).merge(ee.ImageCollection([anh_0]))
        return tap.sum().multiply(0.5)

    # Mưa 1 giờ / 6 giờ lớn nhất trong 24 giờ gần nhất (cửa sổ trượt bước 1 giờ):
    # một trận mưa cường độ lớn cách đây vài giờ vẫn có thể gây sạt lở
    mua_1h_max = ee.ImageCollection([tong(1, k) for k in range(24)]).max()
    mua_3h_max = ee.ImageCollection([tong(3, k) for k in range(22)]).max()
    mua_6h_max = ee.ImageCollection([tong(6, k) for k in range(19)]).max()
    do_am, _ = anh_do_am_dat()
    anh = ee.Image.cat([
        mua_1h_max.rename("rain_1h_max_mm"), mua_3h_max.rename("rain_3h_max_mm"),
        mua_6h_max.rename("rain_6h_max_mm"),
        tong(24).rename("rain_24h_mm"), tong(72).rename("rain_72h_mm"), tong(7 * 24).rename("rain_7d_mm"),
        do_am,
    ])
    return anh, moi_nhat


def anh_do_am_dat():
    """Độ ẩm đất tầng rễ (0-1 so với bão hòa), trung bình ngày gần nhất có số liệu của NASA SMAP L4."""
    smap = ee.ImageCollection("NASA/SMAP/SPL4SMGP/008").select("sm_rootzone_wetness")
    bay_gio = ee.Date(datetime.now(timezone.utc).isoformat())
    moi_nhat = ee.Date(smap.filterDate(bay_gio.advance(-15, "day"), bay_gio).aggregate_max("system:time_start"))
    anh = smap.filterDate(moi_nhat.advance(-1, "day"), moi_nhat.advance(1, "minute")).mean()
    return anh.unmask(0).rename("soil_wetness"), moi_nhat


def _gia_tri(chi_so, ten):
    """Lấy chỉ số dạng mảng số thực (thiếu / None / NaN -> 0)."""
    return np.nan_to_num(np.asarray(chi_so.get(ten, 0), dtype=float))


def _cap_theo_bang(chi_so, bang):
    """Cấp 1-4 theo bảng ngưỡng {cấp: {tên chỉ số: ngưỡng}}: chỉ cần đạt MỘT ngưỡng là lên cấp đó."""
    cap = np.ones(np.shape(_gia_tri(chi_so, "rain_24h_mm")), dtype=np.uint8)
    for muc in sorted(bang):
        dat = np.zeros(cap.shape, dtype=bool)
        for ten, nguong in bang[muc].items():
            dat |= _gia_tri(chi_so, ten) >= nguong
        cap = np.where(dat, np.uint8(muc), cap)
    return cap


def dat_bao_hoa_mua_lon(chi_so):
    """Đất bão hòa VÀ mưa 24h >= 150 mm VÀ có mưa 3h >= 20 mm -> nguy cơ sạt lở rất cao."""
    dat = _gia_tri(chi_so, "soil_wetness") >= DO_AM_BAO_HOA
    for ten, nguong in SAT_LO_DAT_BAO_HOA.items():
        dat &= _gia_tri(chi_so, ten) >= nguong
    return dat


def cap_mua_sat_lo(chi_so):
    """Cấp S_rain 1-4 từ dict {tên chỉ số: số hoặc mảng numpy}. Dùng chung cho xã và raster."""
    cap = _cap_theo_bang(chi_so, NGUONG_CAP_MUA_SAT_LO)
    return np.where(dat_bao_hoa_mua_lon(chi_so), np.uint8(4), cap)


def cap_mua_lu(chi_so):
    """Cấp mưa gây lũ, ngập S_lu 1-4 (mưa tại chỗ và mưa lưu vực thượng nguồn)."""
    return _cap_theo_bang(chi_so, NGUONG_CAP_MUA_LU)


def ly_do_mua(p, cap, bang=None):
    """Các chỉ số mưa đã vượt ngưỡng của cấp đạt được, để ghi lý do."""
    bang = NGUONG_CAP_MUA_SAT_LO if bang is None else bang
    return [f"{TEN_CHI_SO_MUA[ten]} {p.get(ten) or 0:.0f} mm"
            for ten, nguong in bang.get(cap, {}).items() if (p.get(ten) or 0) >= nguong]


def mua_luu_vuc(mua):
    """Mưa trung bình 24h, 72h trên toàn bộ phần lưu vực phía thượng nguồn của mỗi lưu vực con
    (HydroBASINS cấp 7, mỗi lưu vực con khoảng 500-1.500 km²).

    Ví dụ lưu vực con ở cửa sông Ba (Tuy Hòa) nhận mưa trung bình của cả lưu vực sông Ba
    phía trên nó, vì lũ ở hạ du chủ yếu do mưa thượng nguồn dồn về.
    Trả về GeoDataFrame (EPSG:4326): HYBAS_ID, geometry, basin_rain_24h_mm, basin_rain_72h_mm."""
    # Vùng rộng hơn 4 tỉnh để lấy đủ các lưu vực thượng nguồn
    vung = ee.Geometry.Rectangle([105.5, 10.0, 110.5, 17.0])
    lv = (ee.FeatureCollection("WWF/HydroSHEDS/v1/Basins/hybas_7").filterBounds(vung)
          .select(["HYBAS_ID", "NEXT_DOWN", "SUB_AREA"]))
    kq = (mua.select(["rain_24h_mm", "rain_72h_mm"])
          .reduceRegions(collection=lv, reducer=ee.Reducer.mean(), scale=5000)
          .map(lambda f: f.setGeometry(f.geometry().simplify(300))))
    df = gpd.GeoDataFrame.from_features(kq.getInfo()["features"], crs=4326)
    df["HYBAS_ID"] = df["HYBAS_ID"].astype("int64")
    df["NEXT_DOWN"] = df["NEXT_DOWN"].astype("int64")

    # Cộng dồn từ mỗi lưu vực con xuống tất cả các lưu vực hạ du của nó
    xuong = dict(zip(df["HYBAS_ID"], df["NEXT_DOWN"]))
    tong_dt = {i: 0.0 for i in xuong}
    tong_mua = {i: np.zeros(2) for i in xuong}
    for _, r in df.iterrows():
        mua_r = np.nan_to_num(np.array([r["rain_24h_mm"], r["rain_72h_mm"]], dtype=float))
        j = r["HYBAS_ID"]
        while j in tong_dt:  # NEXT_DOWN = 0 ở cửa sông, hoặc ra ngoài vùng
            tong_dt[j] += r["SUB_AREA"]
            tong_mua[j] += r["SUB_AREA"] * mua_r
            j = xuong[j]
    tb = np.array([tong_mua[i] / tong_dt[i] for i in df["HYBAS_ID"]])
    df["basin_rain_24h_mm"], df["basin_rain_72h_mm"] = tb[:, 0].round(1), tb[:, 1].round(1)
    return df[["HYBAS_ID", "basin_rain_24h_mm", "basin_rain_72h_mm", "geometry"]]


def mua_luu_vuc_theo_xa(xa, luu_vuc):
    """Gán mưa lưu vực cho xã: lấy giá trị lớn nhất trong các lưu vực con chiếm >= 10% diện tích xã
    (xã nằm vắt qua nhiều lưu vực thì lấy lưu vực đang mưa lớn nhất)."""
    cat = gpd.overlay(xa[["ma_xa", "geometry"]].to_crs(32649), luu_vuc.to_crs(32649),
                      how="intersection", keep_geom_type=True)
    cat["ty_le"] = cat.area / cat["ma_xa"].map(xa.set_index("ma_xa").to_crs(32649).area)
    # Giữ các phần >= 10%; xã nào không có phần nào đủ lớn thì giữ phần lớn nhất
    lon_nhat = cat.groupby("ma_xa")["ty_le"].transform("max")
    cat = cat[(cat["ty_le"] >= 0.1) | (cat["ty_le"] == lon_nhat)]
    return cat.groupby("ma_xa")[["basin_rain_24h_mm", "basin_rain_72h_mm"]].max()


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

    # Nước mới xuất hiện (tối hơn nền mùa khô) ở nơi không phải sông suối, ao hồ, đất bằng
    vv_ho_day = s1.filterDate(*S1_NEN_HO_DAY).median().focalMedian(30, "circle", "meters")
    ao_ho = anh_nuoc_thuong_xuyen().Or(vv_ho_day.lt(NGUONG_VV_NUOC_DB).unmask(0))
    nuoc_moi = (vv_moi.lt(NGUONG_VV_NUOC_DB)
                .And(vv_moi.subtract(vv_nen).lt(NGUONG_GIAM_DB))
                .And(do_doc.lte(DO_DOC_TOI_DA_NGAP))
                .And(ao_ho.Not()))
    # Bỏ đốm lẻ vài điểm ảnh (nhiễu hạt radar); mảng nước liền nhau đủ lớn mới tính là ngập
    so_diem = nuoc_moi.selfMask().connectedPixelCount(MANG_NGAP_TOI_THIEU_DIEM * 2, True)
    ngap = nuoc_moi.And(so_diem.gte(MANG_NGAP_TOI_THIEU_DIEM).unmask(0))
    ngay_anh = gan_day.aggregate_array("system:time_start")
    return ngap.rename("flood"), do_doc, ngay_anh


def anh_nuoc_thuong_xuyen():
    """Mặt nạ 1/0 sông suối, ao hồ (nước thường xuyên): JRC occurrence >= 25% HOẶC WorldCover lớp 80."""
    jrc = ee.Image("JRC/GSW1_4/GlobalSurfaceWater").select("occurrence").gte(NUOC_THUONG_XUYEN).unmask(0)
    worldcover = ee.ImageCollection("ESA/WorldCover/v200").first().select("Map").eq(80).unmask(0)
    return jrc.Or(worldcover)


def anh_hand():
    """Độ cao so với mặt nước sông suối gần nhất theo hướng dòng chảy (HAND, m), MERIT Hydro ~90 m.
    HAND nhỏ = đất trũng thấp ven sông, nước lũ dễ tràn tới."""
    return ee.Image("MERIT/Hydro/v1_0_1").select("hnd")


def anh_dat_trung_thap():
    """Mặt nạ đất trũng thấp ven sông (HAND <= 5 m), bỏ lòng sông, hồ (nước thường xuyên)."""
    return anh_hand().lte(HAND_TRUNG_THAP).And(anh_nuoc_thuong_xuyen().Not())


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


def cap_ngap_sar(ngap_ha, ty_le_pct):
    """Cấp 1-4 theo ngập SAR: đạt ngưỡng diện tích (ha) HOẶC tỷ lệ (%) của cấp nào thì lên cấp đó."""
    for cap, nguong_ha, nguong_pct in NGUONG_NGAP:
        if ngap_ha >= nguong_ha or ty_le_pct >= nguong_pct:
            return cap
    return 1


def phan_cap(p):
    """Xếp cấp cảnh báo 1-4 cho một xã và ghi lý do để người dùng hiểu.
    Khi CANH_BAO_LU_THEO_XA = False: cấp theo xã CHỈ xét sạt lở do mưa; ngập SAR và mưa gây lũ
    vẫn được tính và lưu vào thuộc tính để tham khảo, nhưng không làm tăng cấp của xã."""
    ly_do = []
    ngap_ha = p.get("flood_ha") or 0
    doc_ha = p.get("steep_ha") or 0
    dien_tich_ha = (p.get("dien_tich_km2") or 0) * 100
    if CANH_BAO_LU_THEO_XA:
        co_lich_su = (p.get("so_vet_lu") or 0) > 0 or (p.get("so_diem_sat_lo") or 0) > 0
    else:
        co_lich_su = (p.get("so_diem_sat_lo") or 0) > 0

    # Cấp do mưa (S_rain): cấp 3-4 chỉ áp cho xã có đất dốc đáng kể hoặc từng có lũ/sạt lở
    cap_mua = int(cap_mua_sat_lo(p))
    if cap_mua >= 2:
        ly_do.extend(ly_do_mua(p, cap_mua))
    if cap_mua >= 3 and doc_ha < DIEN_TICH_DOC_DANG_KE_HA and not co_lich_su:
        cap_mua = 2
        ly_do.append("ít đất dốc, chưa ghi nhận sạt lở nên giữ cấp 2")

    if dat_bao_hoa_mua_lon(p) and cap_mua == 4:
        ly_do.append(f"đất đã bão hòa nước ({100 * (p.get('soil_wetness') or 0):.0f}%)")

    # Cấp do ngập ĐÃ THẤY trên SAR: nước xuất hiện ngoài sông suối, ao hồ là ngập lụt
    ty_le_ngap = 100 * ngap_ha / dien_tich_ha if dien_tich_ha else 0
    if not CANH_BAO_LU_THEO_XA:
        cap = cap_mua
        if co_lich_su and cap >= 2:
            cap = min(4, cap + 1)
            ly_do.append("từng ghi nhận sạt lở")
        return cap, round(ty_le_ngap, 2), "; ".join(ly_do) or "không có dấu hiệu bất thường"

    cap_ngap = cap_ngap_sar(ngap_ha, ty_le_ngap)
    if cap_ngap >= 2:
        ly_do.append(f"ảnh SAR thấy ngập {ngap_ha:.0f} ha ({ty_le_ngap:.1f}% diện tích xã)")
        mua_7ngay = p.get("rain_7d_mm") or 0
        if mua_7ngay < NGUONG_MUA_7NGAY_XAC_NHAN_NGAP:
            ly_do.append(f"mưa vệ tinh 7 ngày mới ghi nhận {mua_7ngay:.0f} mm (số liệu mưa có thể trễ; "
                         "nên kiểm tra thực địa vì có thể lẫn ruộng lúa, ao nuôi)")

    # Cấp do mưa gây lũ, ngập (S_lu): báo trước khi vệ tinh kịp chụp. Chỉ xét xã có đất trũng thấp
    # ven sông hoặc từng có vết lũ; tối đa cấp 3 vì chưa thấy ngập thật
    cap_lu = int(cap_mua_lu(p))
    co_vet_lu = (p.get("so_vet_lu") or 0) > 0
    if cap_lu >= 2 and ((p.get("low_ha") or 0) >= DIEN_TICH_TRUNG_THAP_DANG_KE_HA or co_vet_lu):
        cap_lu = min(cap_lu, CAP_LU_TOI_DA_KHI_CHUA_THAY_NGAP)
        if cap_lu > cap_ngap:
            ly_do.append("nguy cơ lũ, ngập do " + ", ".join(ly_do_mua(p, int(cap_mua_lu(p)), NGUONG_CAP_MUA_LU)))
            cap_ngap = cap_lu

    cap = max(cap_mua, cap_ngap)
    # Tăng một cấp nếu xã từng có vết lũ / sạt lở và đang có nguy cơ
    if co_lich_su and cap >= 2:
        cap = min(4, cap + 1)
        ly_do.append("từng ghi nhận lũ/sạt lở")

    return cap, round(ty_le_ngap, 2), "; ".join(ly_do) or "không có dấu hiệu bất thường"


SO_XA_MOI_LO = 50      # tính diện tích theo từng lô 50 xã để mỗi yêu cầu GEE xong dưới giới hạn ~5 phút
SO_LAN_THU = 3         # GEE báo "Computation timed out" thì thử lại lô đó (tối đa 3 lần)


def tinh_dien_tich_theo_lo(anh_dien_tich, xa):
    """Diện tích ngập / đất dốc / đất trũng (ha) theo xã, chia nhỏ thành từng lô xã.
    Gửi cả 398 xã ở độ phân giải 30 m trong MỘT yêu cầu dễ vượt giới hạn thời gian của GEE."""
    import time
    dac_trung = []
    for dau in range(0, len(xa), SO_XA_MOI_LO):
        lo = xa.iloc[dau:dau + SO_XA_MOI_LO]
        fc_lo = ee.FeatureCollection(json.loads(lo[["ma_xa", "geometry"]].to_json()))
        for lan in range(1, SO_LAN_THU + 1):
            try:
                kq = anh_dien_tich.reduceRegions(collection=fc_lo, reducer=ee.Reducer.sum(),
                                                 scale=30, tileScale=8).getInfo()
                break
            except ee.EEException as loi:
                if lan == SO_LAN_THU or "timed out" not in str(loi).lower():
                    raise
                print(f"  Lô xã {dau + 1}-{dau + len(lo)} quá thời gian, thử lại lần {lan + 1}...", flush=True)
                time.sleep(30)
        dac_trung += kq["features"]
        print(f"  Xong lô xã {dau + 1}-{dau + len(lo)}/{len(xa)}", flush=True)
    return {"features": dac_trung}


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
        dien_tich.updateMask(anh_dat_trung_thap()).rename("low_ha"),
    ])

    print("Đang tính mưa 1h, 3h, 6h, 24h, 72h, 7 ngày và độ ẩm đất theo xã...")
    kq_mua = mua.reduceRegions(collection=fc, reducer=ee.Reducer.mean(), scale=5000).getInfo()
    print("Đang tính mưa trên lưu vực thượng nguồn...")
    luu_vuc = mua_luu_vuc(mua)
    mua_lv_xa = mua_luu_vuc_theo_xa(xa, luu_vuc)
    print("Đang tính diện tích ngập và đất dốc theo xã (có thể mất vài phút)...")
    kq_dt = tinh_dien_tich_theo_lo(anh_dien_tich, xa)

    # Ảnh nhiều băng nên reducer mean trả về thuộc tính theo tên băng
    mua_theo_xa = {f["properties"]["ma_xa"]: f["properties"] for f in kq_mua["features"]}
    dt_theo_xa = {f["properties"]["ma_xa"]: f["properties"] for f in kq_dt["features"]}

    for cot in ["rain_1h_max_mm", "rain_3h_max_mm", "rain_6h_max_mm", "rain_24h_mm", "rain_72h_mm",
                "rain_7d_mm"]:
        xa[cot] = xa["ma_xa"].map(lambda m: mua_theo_xa[m].get(cot)).astype(float).round(1)
    xa["soil_wetness"] = xa["ma_xa"].map(lambda m: mua_theo_xa[m].get("soil_wetness")).astype(float).round(3)
    for cot in ["basin_rain_24h_mm", "basin_rain_72h_mm"]:
        xa[cot] = xa["ma_xa"].map(mua_lv_xa[cot]).astype(float)
    chi_so = {c: xa[c].to_numpy() for c in [*TEN_CHI_SO_MUA, "soil_wetness"]}
    xa["cap_mua_sat_lo"] = cap_mua_sat_lo(chi_so)
    xa["cap_mua_lu"] = cap_mua_lu(chi_so)
    for cot in ["flood_ha", "steep_ha", "low_ha"]:
        xa[cot] = xa["ma_xa"].map(lambda m: dt_theo_xa[m].get(cot) or 0).round(1)

    ket_qua = xa.apply(lambda r: phan_cap(r.to_dict()), axis=1, result_type="expand")
    xa["alert_level"], xa["flood_pct"], xa["ly_do"] = ket_qua[0], ket_qua[1], ket_qua[2]

    xa.to_file(OUT, driver="GeoJSON", COORDINATE_PRECISION=5)  # ~1 m, nhẹ cho điện thoại

    # Thông tin cập nhật cho giao diện web
    thoi_diem_mua_vn = datetime.fromtimestamp(thoi_diem_mua.millis().getInfo() / 1000, VN_TZ)
    ngay_s1 = sorted({datetime.fromtimestamp(t / 1000, VN_TZ).strftime("%d/%m/%Y") for t in ngay_anh_s1.getInfo()})
    # Mưa IMERG trên GEE thường trễ 1-2 ngày: báo rõ để người xem không tưởng "không mưa là an toàn"
    tre_gio = (datetime.now(VN_TZ) - thoi_diem_mua_vn).total_seconds() / 3600
    meta = {
        "updated_at_vn": datetime.now(VN_TZ).strftime("%H:%M %d/%m/%Y"),
        "rain_source": "NASA GPM IMERG V07",
        "rain_until_vn": thoi_diem_mua_vn.strftime("%H:%M %d/%m/%Y"),
        "rain_delay_hours": round(tre_gio),
        "rain_stale": tre_gio > MUA_TRE_TOI_DA_GIO,
        "sar_source": "Sentinel-1 GRD (VV)",
        "sar_dates": ngay_s1,
        "soil_source": "NASA SMAP L4 (độ ẩm tầng rễ)",
        "soil_until_vn": datetime.fromtimestamp(anh_do_am_dat()[1].millis().getInfo() / 1000, VN_TZ)
                         .strftime("%H:%M %d/%m/%Y"),
        "note": "Ngưỡng phân cấp tạm tính, chưa phải cấp độ rủi ro thiên tai chính thức",
    }
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Đã ghi {len(xa)} xã -> {OUT}")
    print("Số xã theo cấp:", xa["alert_level"].value_counts().sort_index().to_dict())
    print("Cấp mưa sạt lở S_rain:", xa["cap_mua_sat_lo"].value_counts().sort_index().to_dict(),
          "| cấp mưa lũ S_lu:", xa["cap_mua_lu"].value_counts().sort_index().to_dict())
    print("Mưa 72h tới:", meta["rain_until_vn"], "| Ảnh SAR:", ", ".join(ngay_s1))
    # Dòng "::warning::" hiện thành cảnh báo vàng trên trang tóm tắt lần chạy GitHub Actions
    if meta["rain_stale"]:
        print(f"::warning::Mưa IMERG trễ {meta['rain_delay_hours']} giờ (mới có tới {meta['rain_until_vn']}), "
              "cảnh báo theo mưa có thể thiếu trận mưa gần đây")


if __name__ == "__main__":
    main()
