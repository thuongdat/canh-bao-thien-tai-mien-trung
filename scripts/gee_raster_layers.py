"""
Tạo các lớp raster COG (Cloud Optimized GeoTIFF) cho bản đồ web bằng Google Earth Engine.

  data/sar_flood.cog.tif     : vùng ngập từ Sentinel-1 SAR, cập nhật mỗi lần chạy
      1 = ngập (mặt nước mới VÀ mưa 7 ngày >= 50 mm)
      2 = mặt nước mới nhưng mưa ít (thường là ruộng lúa, ao nuôi, ruộng muối)
      0 = không ngập / ngoài khung xã (trong suốt)

  data/landslide_lsi.cog.tif : chỉ số nguy cơ sạt lở đất (LSI), lớp tĩnh, chỉ cần tạo lại khi đổi cách tính
      1 = thấp, 2 = trung bình, 3 = cao, 4 = rất cao; 0 = đất bằng (< 8 độ), mặt nước, ngoài khung xã

Cách tính LSI (TẠM TÍNH, chồng lớp có trọng số, chưa hiệu chỉnh bằng bản đồ trượt lở thực tế):
  điểm = 0,5 x độ dốc + 0,2 x chênh cao cục bộ + 0,3 x lớp phủ mặt đất   (mỗi yếu tố chấm 0-4)
  - Độ dốc NASADEM: <8 / 8-15 / 15-25 / 25-35 / >=35 độ -> 0..4
  - Chênh cao trong bán kính 300 m: <50 / 50-100 / 100-200 / 200-300 / >=300 m -> 0..4
  - Lớp phủ ESA WorldCover 2021: rừng 1, cây bụi 2, cỏ / nương rẫy 3, đất trống 4 ...

  data/landslide_rain.cog.tif : nguy cơ sạt lở THEO MƯA, cập nhật mỗi lần chạy
      = ghép LSI (địa hình, lớp phủ) với cấp mưa kích hoạt S_rain 1-4 (mưa 1h/6h lớn nhất,
      24h, 72h từ NASA IMERG, ô ~10 km; ngưỡng ở gee_commune_alerts.NGUONG_CAP_MUA_SAT_LO)
      theo bảng MA_TRAN_SAT_LO_MUA bên dưới; 1 = thấp, 2 = trung bình, 3 = cao, 4 = rất cao
      Tính ngay trên máy từ tệp LSI đã có + lưới mưa nhỏ tải từ GEE, nên rất nhanh.
      Đất bão hòa nước (SMAP >= 85%) + mưa 24h >= 150 mm + mưa 3h >= 20 mm cũng lên S_rain 4.

  data/flood_susceptibility.cog.tif : độ nhạy ngập (lớp tĩnh) theo độ cao so với mặt sông gần nhất
      (HAND, MERIT Hydro): 4 = <= 2 m, 3 = 2-5 m, 2 = 5-10 m, 1 = 10-20 m; 0 = > 20 m, lòng sông, hồ

  data/flood_rain.cog.tif : nguy cơ lũ, ngập THEO MƯA, cập nhật mỗi lần chạy
      = ghép độ nhạy ngập với cấp mưa gây lũ S_lu 1-4 (gee_commune_alerts.NGUONG_CAP_MUA_LU):
      mưa tại chỗ 1h/3h/24h (lũ quét, ngập úng) và mưa 24h/72h trên lưu vực thượng nguồn (lũ sông)

Chạy (có thể ghi nhiều lớp một lúc):
  python scripts/gee_raster_layers.py --lop ngap sat_lo_mua ngap_mua   # GitHub Actions mỗi 3 giờ
  python scripts/gee_raster_layers.py --lop lsi do_nhay_ngap           # chạy tay khi đổi cách tính
"""
import argparse
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# Máy có cài PostGIS thường đặt PROJ_LIB trỏ tới proj.db cũ của PostgreSQL -> rasterio báo
# "EPSG code is unknown". Ưu tiên proj.db của chính môi trường conda đang chạy (nếu có).
_PROJ_CONDA = Path(sys.prefix) / "Library" / "share" / "proj"
if (_PROJ_CONDA / "proj.db").exists():
    os.environ["PROJ_DATA"] = os.environ["PROJ_LIB"] = str(_PROJ_CONDA)

import ee
import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import geometry_mask, rasterize
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject
from shapely.geometry import box

# Dùng lại hàm đăng nhập, mưa và ngập SAR của script cảnh báo theo xã
from gee_commune_alerts import (BANG_MUA_LUOI, DATA, FRAME, NGUONG_MUA_7NGAY_XAC_NHAN_NGAP,
                                NUOC_THUONG_XUYEN, anh_hand, anh_mua, anh_ngap_sar, cap_mua_lu,
                                cap_mua_sat_lo, khoi_tao_gee, mua_luu_vuc)

OUT_NGAP = DATA / "sar_flood.cog.tif"
OUT_LSI = DATA / "landslide_lsi.cog.tif"
OUT_SAT_LO_MUA = DATA / "landslide_rain.cog.tif"
OUT_DO_NHAY_NGAP = DATA / "flood_susceptibility.cog.tif"
OUT_NGAP_MUA = DATA / "flood_rain.cog.tif"

# ---- Nguy cơ sạt lở theo mưa = LSI x cấp mưa S_rain ----
# Hàng = cấp LSI (0 không xét, 1 thấp, 2 TB, 3 cao, 4 rất cao); cột = S_rain 1..4
# Giá trị = cấp nguy cơ (1 thấp, 2 trung bình, 3 cao, 4 rất cao). Theo ý nghĩa nghiệp vụ trong
# tài liệu ngưỡng mưa: S_rain 2 cảnh báo sớm vùng dốc (LSI cao, rất cao); S_rain 3 nguy cơ cao
# xảy ra sạt lở ở vùng LSI cao; S_rain 4 sơ tán khẩn cấp vùng LSI cao - rất cao.
MA_TRAN_SAT_LO_MUA = [
    # S1  S2  S3  S4
    [0,   0,  0,  0],   # LSI 0: đất bằng, mặt nước, ngoài khung xã
    [1,   1,  1,  2],   # LSI 1: thấp
    [1,   1,  2,  3],   # LSI 2: trung bình
    [1,   2,  3,  4],   # LSI 3: cao
    [1,   2,  3,  4],   # LSI 4: rất cao
]

# ---- Nguy cơ lũ, ngập theo mưa = độ nhạy ngập (HAND) x cấp mưa gây lũ S_lu ----
# Hàng = độ nhạy ngập 0..4; cột = S_lu 1..4. Mưa nhỏ: chỉ vẽ thấp; mưa rất lớn: vùng trũng
# sát sông (HAND <= 5 m) lên rất cao. TẠM TÍNH, cần đối chiếu bản đồ vết lũ.
MA_TRAN_NGAP_MUA = [
    # S1  S2  S3  S4
    [0,   0,  0,  0],   # 0: cao hơn mặt sông > 20 m, lòng sông, hồ, ngoài khung xã
    [1,   1,  1,  2],   # 1: HAND 10-20 m
    [1,   1,  2,  3],   # 2: HAND 5-10 m
    [1,   2,  3,  4],   # 3: HAND 2-5 m
    [1,   2,  3,  4],   # 4: HAND <= 2 m
]

# Kích thước điểm ảnh (độ, hệ WGS84). 0,0004 độ ~ 44 m: đủ chi tiết, tệp nhẹ cho điện thoại
DO_PHAN_GIAI = {"ngap": 0.0004, "lsi": 0.0004}
KICH_THUOC_O = 1024        # mỗi lần tải một ô 1024 x 1024 điểm ảnh từ GEE
SO_LUONG_SONG_SONG = 6     # số ô tải cùng lúc


def anh_lop_ngap(vung):
    """Ảnh 0/1/2 vùng ngập SAR, có kiểm tra mưa 7 ngày theo từng điểm ảnh."""
    ngap, _, ngay_anh = anh_ngap_sar(vung)
    mua, _ = anh_mua()
    mua_du = mua.select("rain_7d_mm").gte(NGUONG_MUA_7NGAY_XAC_NHAN_NGAP)
    ngap = ngap.unmask(0)  # chỗ không có ảnh SAR coi như không ngập
    lop = (ee.Image(0)
           .where(ngap.And(mua_du.Not()), 2)
           .where(ngap.And(mua_du), 1))
    return lop.toByte().rename("v"), ngay_anh


def anh_lop_lsi():
    """Ảnh 0-4 chỉ số nguy cơ sạt lở (tĩnh)."""
    dem = ee.Image("NASA/NASADEM_HGT/001").select("elevation")
    do_doc = ee.Terrain.slope(dem)
    diem_doc = (ee.Image(0).where(do_doc.gte(8), 1).where(do_doc.gte(15), 2)
                .where(do_doc.gte(25), 3).where(do_doc.gte(35), 4))

    vong = ee.Kernel.circle(300, "meters")
    chenh_cao = dem.reduceNeighborhood(ee.Reducer.minMax(), vong)
    chenh_cao = chenh_cao.select("elevation_max").subtract(chenh_cao.select("elevation_min"))
    diem_chenh = (ee.Image(0).where(chenh_cao.gte(50), 1).where(chenh_cao.gte(100), 2)
                  .where(chenh_cao.gte(200), 3).where(chenh_cao.gte(300), 4))

    # Mã lớp ESA WorldCover -> điểm nguy cơ
    lop_phu = ee.ImageCollection("ESA/WorldCover/v200").first().select("Map")
    ma = [10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100]
    diem = [1, 2, 3, 3, 2, 4, 0, 0, 0, 0, 2]
    diem_phu = lop_phu.remap(ma, diem, 2)

    diem_tong = diem_doc.multiply(0.5).add(diem_chenh.multiply(0.2)).add(diem_phu.multiply(0.3))
    cap = (ee.Image(1).where(diem_tong.gte(1.5), 2).where(diem_tong.gte(2.25), 3)
           .where(diem_tong.gte(3), 4))
    # Bỏ đất bằng và mặt nước: không sạt lở đất
    cap = cap.where(do_doc.lt(8).Or(lop_phu.eq(80)), 0)
    return cap.toByte().rename("v")


def anh_lop_do_nhay_ngap():
    """Ảnh 0-4 độ nhạy ngập (tĩnh) theo HAND."""
    hand = anh_hand()
    cap = (ee.Image(0).where(hand.lte(20), 1).where(hand.lte(10), 2)
           .where(hand.lte(5), 3).where(hand.lte(2), 4))
    nuoc = ee.Image("JRC/GSW1_4/GlobalSurfaceWater").select("occurrence").gte(NUOC_THUONG_XUYEN).unmask(0)
    return cap.where(nuoc, 0).toByte().rename("v")


def tai_mot_o(anh, x0, y0, rong, cao, buoc):
    """Tải một ô ảnh từ GEE về mảng numpy (thử lại tối đa 4 lần khi GEE bận)."""
    yeu_cau = {
        "expression": anh,
        "fileFormat": "NUMPY_NDARRAY",
        "grid": {
            "dimensions": {"width": rong, "height": cao},
            "affineTransform": {"scaleX": buoc, "shearX": 0, "translateX": x0,
                                "shearY": 0, "scaleY": -buoc, "translateY": y0},
            "crsCode": "EPSG:4326",
        },
    }
    for lan in range(4):
        try:
            return ee.data.computePixels(yeu_cau)["v"]
        except Exception as loi:  # GEE quá tải hoặc lỗi mạng tạm thời
            if lan == 3:
                raise
            print(f"  ô ({x0:.3f}, {y0:.3f}) lỗi, thử lại: {loi}")
            time.sleep(5 * (lan + 1))


def tai_anh_theo_o(anh, xa, buoc):
    """Chia vùng thành các ô, bỏ ô không chạm xã nào, tải song song rồi ghép lại."""
    vung_xa = xa.union_all()
    minx, miny, maxx, maxy = xa.total_bounds
    # Bám lưới theo bước điểm ảnh để các lần chạy cho cùng một lưới
    minx, maxy = np.floor(minx / buoc) * buoc, np.ceil(maxy / buoc) * buoc
    rong = int(np.ceil((maxx - minx) / buoc))
    cao = int(np.ceil((maxy - miny) / buoc))
    mang = np.zeros((cao, rong), dtype=np.uint8)

    cac_o = []
    for hang in range(0, cao, KICH_THUOC_O):
        for cot in range(0, rong, KICH_THUOC_O):
            w, h = min(KICH_THUOC_O, rong - cot), min(KICH_THUOC_O, cao - hang)
            x0, y0 = minx + cot * buoc, maxy - hang * buoc
            if box(x0, y0 - h * buoc, x0 + w * buoc, y0).intersects(vung_xa):
                cac_o.append((hang, cot, x0, y0, w, h))
    print(f"  lưới {rong} x {cao} điểm ảnh, tải {len(cac_o)} ô")

    def tai(o):
        hang, cot, x0, y0, w, h = o
        mang[hang:hang + h, cot:cot + w] = tai_mot_o(anh, x0, y0, w, h, buoc)

    with ThreadPoolExecutor(SO_LUONG_SONG_SONG) as pool:
        for i, _ in enumerate(pool.map(tai, cac_o), 1):
            if i % 10 == 0 or i == len(cac_o):
                print(f"  đã tải {i}/{len(cac_o)} ô")
    transform = from_origin(minx, maxy, buoc, buoc)
    # Cắt theo khung xã ngay trên máy (nhanh hơn gửi ranh giới xã lên GEE ở mỗi ô)
    ngoai_xa = geometry_mask(xa.geometry, out_shape=mang.shape, transform=transform)
    mang[ngoai_xa] = 0
    return mang, transform


def doc_lop_tinh(duong_dan, lenh):
    """Đọc lớp tĩnh (LSI / độ nhạy ngập) đã có trong data/."""
    if not duong_dan.exists():
        raise SystemExit(f"Chưa có {duong_dan.name}: chạy --lop {lenh} trước")
    with rasterio.open(duong_dan) as src:
        return src.read(1), src.transform, src.bounds


def chi_so_mua_tren_luoi(tf, shape, bien):
    """Lưới mưa, độ ẩm đất (nội suy song tuyến) và mưa lưu vực thượng nguồn trên lưới raster.
    Lưu float16 cho nhẹ bộ nhớ (lưới ~55 triệu điểm), đủ chính xác để so ngưỡng."""
    trai, duoi, phai, tren = bien
    # Tải lưới IMERG đúng ô gốc 0,1 độ (một yêu cầu nhỏ), nới thêm 1 ô mỗi phía
    buoc = 0.1
    x0, y0 = np.floor(trai / buoc) * buoc - buoc, np.ceil(tren / buoc) * buoc + buoc
    w = int(np.ceil((phai - x0) / buoc)) + 1
    h = int(np.ceil((y0 - duoi) / buoc)) + 1
    mua_img, _ = anh_mua()
    yeu_cau = {
        "expression": mua_img.select(BANG_MUA_LUOI), "fileFormat": "NUMPY_NDARRAY",
        "grid": {"dimensions": {"width": w, "height": h},
                 "affineTransform": {"scaleX": buoc, "shearX": 0, "translateX": x0,
                                     "shearY": 0, "scaleY": -buoc, "translateY": y0},
                 "crsCode": "EPSG:4326"},
    }
    mua_tho = ee.data.computePixels(yeu_cau)
    chi_so = {}
    tam = np.zeros(shape, dtype="float32")
    for ten in BANG_MUA_LUOI:
        goc = np.nan_to_num(mua_tho[ten].astype("float32"))
        print(f"  {ten}: lớn nhất {goc.max():.2f}")
        # Nội suy song tuyến lên lưới raster cho mượt (không còn các ô vuông 10 km)
        reproject(goc, tam, src_transform=from_origin(x0, y0, buoc, buoc), src_crs="EPSG:4326",
                  dst_transform=tf, dst_crs="EPSG:4326", resampling=Resampling.bilinear)
        chi_so[ten] = tam.astype("float16")

    # Mưa lưu vực: tô giá trị của từng lưu vực con lên lưới
    luu_vuc = mua_luu_vuc(mua_img)
    for ten in ["basin_rain_24h_mm", "basin_rain_72h_mm"]:
        print(f"  {ten}: lớn nhất {luu_vuc[ten].max():.0f} mm")
        chi_so[ten] = rasterize(zip(luu_vuc.geometry, luu_vuc[ten]), out_shape=shape, transform=tf,
                                fill=0, dtype="float32").astype("float16")
    return chi_so


def ghep_ma_tran(lop_tinh, cap_mua, ma_tran):
    """Tra bảng ma trận: hàng = cấp lớp tĩnh 0-4, cột = cấp mưa 1-4."""
    return np.array(ma_tran, dtype=np.uint8)[lop_tinh, cap_mua - 1]


def ghi_cog(mang, transform, duong_dan):
    """Ghi COG nén DEFLATE, có ảnh tổng quan (overview) để điện thoại chỉ tải phần cần xem."""
    with rasterio.open(
        duong_dan, "w", driver="COG", width=mang.shape[1], height=mang.shape[0], count=1,
        dtype="uint8", crs="EPSG:4326", transform=transform, nodata=0,
        compress="DEFLATE", level=9, blocksize=512, overview_resampling="NEAREST",
    ) as dst:
        dst.write(mang, 1)
    gia_tri, so_diem = np.unique(mang, return_counts=True)
    dien_tich_ha = so_diem * (44 * 44) / 1e4  # gần đúng
    print(f"  đã ghi {duong_dan.name}: {duong_dan.stat().st_size / 1e6:.2f} MB")
    print("  số ha theo giá trị:", {int(g): round(float(d)) for g, d in zip(gia_tri, dien_tich_ha) if g})


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Tạo raster COG ngập SAR / nguy cơ sạt lở LSI")
    ap.add_argument("--lop", nargs="+", default=["ngap"],
                    choices=["ngap", "lsi", "sat_lo_mua", "do_nhay_ngap", "ngap_mua", "tat_ca"])
    lop = set(ap.parse_args().lop)
    if "tat_ca" in lop:
        lop = {"ngap", "lsi", "sat_lo_mua", "do_nhay_ngap", "ngap_mua"}

    khoi_tao_gee()
    xa = gpd.read_file(FRAME)
    # Bỏ đặc khu Trường Sa (đảo xa, kinh độ > 110): nếu giữ, vùng raster phình gấp ~25 lần
    # mà chỉ có vài đảo nhỏ, không cần lớp ngập / sạt lở
    xa = xa[xa.geometry.bounds.minx < 110]
    # Chỉ gửi lên GEE hình chữ nhật bao vùng; phần ngoài xã được cắt bỏ sau khi tải về
    vung = ee.Geometry.Rectangle(list(xa.total_bounds))

    if "ngap" in lop:
        print("Đang tạo raster ngập Sentinel-1...")
        anh, _ = anh_lop_ngap(vung)
        mang, tf = tai_anh_theo_o(anh, xa, DO_PHAN_GIAI["ngap"])
        ghi_cog(mang, tf, OUT_NGAP)
    if "lsi" in lop:
        print("Đang tạo raster nguy cơ sạt lở LSI...")
        mang, tf = tai_anh_theo_o(anh_lop_lsi(), xa, DO_PHAN_GIAI["lsi"])
        ghi_cog(mang, tf, OUT_LSI)
    if "do_nhay_ngap" in lop:
        print("Đang tạo raster độ nhạy ngập (HAND)...")
        mang, tf = tai_anh_theo_o(anh_lop_do_nhay_ngap(), xa, DO_PHAN_GIAI["lsi"])
        ghi_cog(mang, tf, OUT_DO_NHAY_NGAP)

    # Hai lớp theo mưa dùng chung một lưới mưa (LSI và độ nhạy ngập cùng lưới)
    chi_so = None
    for ten_lop, tep_tinh, lenh, ham_cap, ma_tran, tep_ra in [
        ("sat_lo_mua", OUT_LSI, "lsi", cap_mua_sat_lo, MA_TRAN_SAT_LO_MUA, OUT_SAT_LO_MUA),
        ("ngap_mua", OUT_DO_NHAY_NGAP, "do_nhay_ngap", cap_mua_lu, MA_TRAN_NGAP_MUA, OUT_NGAP_MUA),
    ]:
        if ten_lop not in lop:
            continue
        print(f"Đang tạo raster {tep_ra.name} (lớp tĩnh x cấp mưa)...")
        lop_tinh, tf, bien = doc_lop_tinh(tep_tinh, lenh)
        if chi_so is None or next(iter(chi_so.values())).shape != lop_tinh.shape:
            chi_so = chi_so_mua_tren_luoi(tf, lop_tinh.shape, bien)
        cap = ham_cap(chi_so)
        gia_tri, so_diem = np.unique(cap, return_counts=True)
        print("  số điểm ảnh theo cấp mưa:", dict(zip(gia_tri.tolist(), so_diem.tolist())))
        ghi_cog(ghep_ma_tran(lop_tinh, cap, ma_tran), tf, tep_ra)

if __name__ == "__main__":
    main()
