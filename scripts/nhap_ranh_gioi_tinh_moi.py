"""
Nhập ranh giới tỉnh và xã/phường của Đắk Lắk, Quảng Ngãi (shapefile) vào data/ của trang web.

Nguồn (thư mục cha của repo):
  DAKLAK/DakLak/DakLak.shp, DAKLAK/xa_DakLak/Xa_DakLak.shp      (xã: VN-2000 / UTM 48N)
  QUANGNGAI/QuangNgai/QuangNgai.shp, QUANGNGAI/xa_QNgai/Xa_QuangNgai.shp  (WGS84 / UTM 48N)
Đích:
  data/daklak/ranh_gioi_tinh.geojson, data/daklak/ranh_gioi_xa.geojson
  data/quangngai/ranh_gioi_tinh.geojson, data/quangngai/ranh_gioi_xa.geojson

Đổi tên trường cho giống dữ liệu Gia Lai / Khánh Hòa đã có:
  xã  : ma, ten, tinh, phan_loai, dien_tich_km2, dan_so (+ hop_thanh_tu nếu có)
  tỉnh: ma, ten, dien_tich_km2, dan_so, hop_thanh_tu, trung_tam_hc, dia_danh, phan_loai

Chạy: conda run -n gis_work python scripts/nhap_ranh_gioi_tinh_moi.py
Sau đó chạy lại build_commune_frame.py để đưa các xã mới vào khung cảnh báo.
"""
import os
import sys
from pathlib import Path

# Máy có PostGIS thường đặt PROJ_LIB trỏ tới proj.db cũ -> dùng proj.db của env conda
_PROJ_CONDA = Path(sys.prefix) / "Library" / "share" / "proj"
if (_PROJ_CONDA / "proj.db").exists():
    os.environ["PROJ_DATA"] = os.environ["PROJ_LIB"] = str(_PROJ_CONDA)

import geopandas as gpd
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
NGUON = REPO.parent
DATA = REPO / "data"

# Cấu hình từng tỉnh: tệp nguồn và cách đổi tên trường
TINH = {
    "daklak": {
        "tinh": NGUON / "DAKLAK/DakLak/DakLak.shp",
        "xa": NGUON / "DAKLAK/xa_DakLak/Xa_DakLak.shp",
        "cot_xa": {"maDonViHan": "ma", "ten": "ten", "Province": "tinh", "Partition": "phan_loai",
                   "Area": "dien_tich_km2", "Population": "dan_so"},
    },
    "quangngai": {
        "tinh": NGUON / "QUANGNGAI/QuangNgai/QuangNgai.shp",
        "xa": NGUON / "QUANGNGAI/xa_QNgai/Xa_QuangNgai.shp",
        "cot_xa": {"maXa": "ma", "tenXa": "ten", "tenTinh": "tinh", "phanLoai": "phan_loai",
                   "dienTich": "dien_tich_km2", "danSo": "dan_so", "ghiChu": "hop_thanh_tu"},
    },
}
COT_TINH = {"maTinh": "ma", "tenTinh": "ten", "dienTich": "dien_tich_km2", "danSo": "dan_so",
            "tptinhtruo": "hop_thanh_tu", "trungtamhc": "trung_tam_hc", "diaDanh": "dia_danh",
            "phanLoai": "phan_loai"}
SIMPLIFY_TOL = 0.0001  # ~10 m, đủ cho web, tệp nhẹ hơn nhiều


def chuan_hoa(gdf, doi_ten):
    gdf = gdf[list(doi_ten) + ["geometry"]].rename(columns=doi_ten)
    # Shapefile Đắk Lắk dùng VN-2000 (có tham số chuyển sang WGS84), Quảng Ngãi dùng WGS84 UTM 48N
    gdf = gdf.to_crs(4326)
    gdf["geometry"] = gdf.geometry.make_valid().simplify(SIMPLIFY_TOL, preserve_topology=True)
    gdf["ma"] = gdf["ma"].astype(str).str.replace(r"\.0$", "", regex=True)
    for cot in ("dien_tich_km2", "dan_so"):
        gdf[cot] = pd.to_numeric(gdf[cot], errors="coerce")
    return gdf


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    for thu_muc, cfg in TINH.items():
        dich = DATA / thu_muc
        dich.mkdir(parents=True, exist_ok=True)

        tinh = chuan_hoa(gpd.read_file(cfg["tinh"]), COT_TINH)
        tinh.to_file(dich / "ranh_gioi_tinh.geojson", driver="GeoJSON", COORDINATE_PRECISION=5)

        xa = chuan_hoa(gpd.read_file(cfg["xa"]), cfg["cot_xa"])
        trung = xa["ma"].duplicated().sum()
        if trung:
            print(f"  CẢNH BÁO: {thu_muc} có {trung} mã xã trùng")
        xa.to_file(dich / "ranh_gioi_xa.geojson", driver="GeoJSON", COORDINATE_PRECISION=5)
        print(f"{thu_muc}: {tinh['ten'].iloc[0]}, {len(xa)} xã/phường, "
              f"vùng {[round(v, 3) for v in xa.total_bounds]}")


if __name__ == "__main__":
    main()
