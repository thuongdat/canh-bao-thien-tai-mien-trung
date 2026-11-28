"""
Tạo khung cảnh báo theo xã/phường cho các tỉnh Gia Lai, Khánh Hòa, Đắk Lắk, Quảng Ngãi.

Đầu vào : data/<tinh>/ranh_gioi_xa.geojson của từng tỉnh trong CAC_TINH
          và các lớp lịch sử thiên tai (vết lũ, sạt lở) + hồ chứa
Đầu ra  : data/communes_frame.geojson (mỗi xã một đối tượng, kèm số liệu nền)

Chỉ cần chạy lại khi ranh giới xã hoặc dữ liệu lịch sử thay đổi.
Chạy: conda run -n gis_work python scripts/build_commune_frame.py
"""
from pathlib import Path

import geopandas as gpd
import pandas as pd

# Dùng chung bảng sửa vị trí hồ bị sai trong dữ liệu kiểm kê (vd. Sông Ba Hạ ghi nhầm vị trí hồ Phú Cần)
from tao_ho_chua_cong_khai import VI_TRI_GHI_DE, chuan_hoa_ten

DATA = Path(__file__).resolve().parents[1] / "data"
OUT = DATA / "communes_frame.geojson"

# Sai số đơn giản hóa ranh giới (độ). 0.0003 độ ~ 30 m: đủ cho hiển thị web
SIMPLIFY_TOL = 0.0003
# Thư mục các tỉnh trong data/ (Đắk Lắk, Quảng Ngãi nhập bằng nhap_ranh_gioi_tinh_moi.py)
CAC_TINH = ["gialai", "khanhhoa", "daklak", "quangngai"]


def doc_lop(tinh, ten_tep):
    """Đọc một lớp GeoJSON; trả về None nếu tỉnh đó không có lớp này."""
    duong_dan = DATA / tinh / ten_tep
    if not duong_dan.exists():
        return None
    gdf = gpd.read_file(duong_dan)
    return gdf[gdf.geometry.notna()].to_crs(4326)


def dem_diem_theo_xa(xa, diem, ten_cot, cot_gia_tri=None, ten_cot_max=None):
    """Đếm số điểm nằm trong mỗi xã; nếu có cot_gia_tri thì lấy thêm giá trị lớn nhất."""
    if diem is None or diem.empty:
        return xa
    noi = gpd.sjoin(diem, xa[["ma_xa", "geometry"]], predicate="within", how="inner")
    xa[ten_cot] = xa["ma_xa"].map(noi.groupby("ma_xa").size()).fillna(0).astype(int)
    if cot_gia_tri:
        gia_tri = pd.to_numeric(noi[cot_gia_tri], errors="coerce")
        xa[ten_cot_max] = xa["ma_xa"].map(gia_tri.groupby(noi["ma_xa"]).max())
    return xa


def main():
    # 1. Gộp ranh giới xã các tỉnh
    ds_xa = []
    for tinh in CAC_TINH:
        gdf = doc_lop(tinh, "ranh_gioi_xa.geojson")
        if gdf is None:
            print(f"  Bỏ qua {tinh}: chưa có ranh_gioi_xa.geojson")
            continue
        ds_xa.append(gdf.rename(columns={"ma": "ma_xa", "ten": "ten_xa"}))
    xa = pd.concat(ds_xa, ignore_index=True)
    xa = xa[["ma_xa", "ten_xa", "tinh", "phan_loai", "dien_tich_km2", "dan_so", "geometry"]]
    xa["ma_xa"] = xa["ma_xa"].astype(str)
    # Mã xã dùng làm khóa khi tính GEE: phải duy nhất giữa các tỉnh
    assert not xa["ma_xa"].duplicated().any(), xa.loc[xa["ma_xa"].duplicated(), "ma_xa"].tolist()

    # Sửa hình học lỗi (nếu có) trước khi giao cắt
    xa["geometry"] = xa.geometry.make_valid()

    # 2. Vết lũ lịch sử: số điểm và chiều cao lớn nhất trong xã
    vet_lu = doc_lop("khanhhoa", "vet_lu.geojson")
    xa["so_vet_lu"] = 0
    xa["vet_lu_max_m"] = None
    xa = dem_diem_theo_xa(xa, vet_lu, "so_vet_lu", "chieu_cao_vet_lu_m", "vet_lu_max_m")

    # 3. Sạt lở bờ sông: dùng điểm giữa của mỗi đoạn để gán vào xã
    sat_lo = doc_lop("khanhhoa", "sat_lo.geojson")
    xa["so_diem_sat_lo"] = 0
    if sat_lo is not None:
        sat_lo["geometry"] = sat_lo.geometry.interpolate(0.5, normalized=True)
        xa = dem_diem_theo_xa(xa, sat_lo, "so_diem_sat_lo")

    # 4. Hồ chứa: số hồ và tổng dung tích trong xã (nguồn nguy cơ khi xả lũ)
    ho_gl = doc_lop("gialai", "ho_chua.geojson")
    ho_kh = doc_lop("khanhhoa", "ao_ho.geojson")
    ho_gl["dung_tich"] = pd.to_numeric(ho_gl["w_toan_bo_trieu_m3"], errors="coerce")
    for ten, (lon, lat, _) in VI_TRI_GHI_DE.items():
        chon = ho_gl["ten"].map(chuan_hoa_ten) == ten
        ho_gl.loc[chon, "geometry"] = gpd.points_from_xy([lon] * chon.sum(), [lat] * chon.sum(), crs=4326)
    ho_kh["dung_tich"] = pd.to_numeric(ho_kh["dung_tich_ho_trieu_m3"], errors="coerce")
    ho = pd.concat([ho_gl[["dung_tich", "geometry"]], ho_kh[["dung_tich", "geometry"]]], ignore_index=True)
    noi_ho = gpd.sjoin(gpd.GeoDataFrame(ho, crs=4326), xa[["ma_xa", "geometry"]], predicate="within")
    xa["so_ho_chua"] = xa["ma_xa"].map(noi_ho.groupby("ma_xa").size()).fillna(0).astype(int)
    xa["dung_tich_ho_trieu_m3"] = xa["ma_xa"].map(noi_ho.groupby("ma_xa")["dung_tich"].sum()).fillna(0).round(2)

    # 5. Đơn giản hóa ranh giới để tệp nhẹ, giữ quan hệ kề nhau giữa các xã
    xa["geometry"] = xa.geometry.simplify(SIMPLIFY_TOL, preserve_topology=True)

    xa.to_file(OUT, driver="GeoJSON", COORDINATE_PRECISION=5)  # ~1 m, nhẹ cho điện thoại
    print(f"Đã ghi {len(xa)} xã/phường -> {OUT} ({OUT.stat().st_size / 1e6:.2f} MB)")
    print(f"  Xã có vết lũ: {(xa.so_vet_lu > 0).sum()} | có sạt lở: {(xa.so_diem_sat_lo > 0).sum()} | có hồ chứa: {(xa.so_ho_chua > 0).sum()}")


if __name__ == "__main__":
    main()
