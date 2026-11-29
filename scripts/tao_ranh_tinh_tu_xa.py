"""
Dựng ranh giới 4 tỉnh MỚI (sau sáp nhập 2025) bằng cách gộp các xã/phường mới theo tỉnh,
ghi ra MỘT tệp công khai cho trang web.

Đầu vào : data/communes_frame.geojson (398 xã mới, đã công khai)
          data/<tinh>/ranh_gioi_tinh.geojson (KHÔNG công khai, chỉ ĐỌC thông tin công khai của tỉnh:
          tên, diện tích, dân số theo nghị quyết sáp nhập; không ghi đè tệp này)
Đầu ra  : data/ranh_gioi_tinh_moi.geojson (4 tỉnh, kèm nhan_lon, nhan_lat = điểm đặt nhãn tên tỉnh)

Vì gộp từ chính khung xã đang hiển thị nên ranh tỉnh trùng khít ranh xã trên bản đồ.
Chạy: conda run --no-capture-output -n gis_work python scripts/tao_ranh_tinh_tu_xa.py
"""
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import MultiPolygon, Polygon

DATA = Path(__file__).resolve().parents[1] / "data"
OUT = DATA / "ranh_gioi_tinh_moi.geojson"
# Thư mục dữ liệu -> tên tỉnh trong trường "tinh" của khung xã
CAC_TINH = {"quangngai": "Tỉnh Quảng Ngãi", "gialai": "Tỉnh Gia Lai",
            "daklak": "Tỉnh Đắk Lắk", "khanhhoa": "Tỉnh Khánh Hòa"}
# Không đưa "hop_thanh_tu" (tên tỉnh cũ): trang chỉ dùng tên tỉnh mới
TRUONG_CONG_KHAI = ["ten", "dien_tich_km2", "dan_so"]
LO_HONG_TOI_DA_M2 = 1e6   # lỗ hổng < 1 km² bên trong tỉnh là khe hở giữa các xã do đơn giản hóa -> lấp
UTM = 32649               # tính diện tích theo mét (UTM 49N)
SAI_SO_DON_GIAN_M = 50    # đơn giản hóa đường ranh 50 m: tệp nhẹ cho điện thoại, vẫn đủ chi tiết cấp tỉnh


def lap_lo_hong(hinh):
    """Bỏ các lỗ hổng nhỏ (khe giữa các xã) bên trong đa giác, giữ lỗ lớn nếu có thật."""
    def mot_da_giac(p):
        giu = [r for r in p.interiors if Polygon(r).area >= LO_HONG_TOI_DA_M2]
        return Polygon(p.exterior, giu)
    if isinstance(hinh, Polygon):
        return mot_da_giac(hinh)
    return MultiPolygon([mot_da_giac(p) for p in hinh.geoms])


def main():
    xa = gpd.read_file(DATA / "communes_frame.geojson").to_crs(UTM)
    cac_tinh = []
    for thu_muc, ten_tinh in CAC_TINH.items():
        thong_tin = gpd.read_file(DATA / thu_muc / "ranh_gioi_tinh.geojson")[TRUONG_CONG_KHAI].iloc[[0]]
        # Gộp xã; nở 5 m rồi co 5 m để khép các khe hở rất mảnh giữa hai xã liền kề
        hinh = lap_lo_hong(xa[xa["tinh"] == ten_tinh].geometry.union_all().buffer(5).buffer(-5))
        hinh = hinh.simplify(SAI_SO_DON_GIAN_M, preserve_topology=True)
        tinh = gpd.GeoDataFrame(thong_tin.reset_index(drop=True), geometry=[hinh], crs=UTM)
        # Nhãn tên tỉnh đặt trong phần đất liền lớn nhất (Khánh Hòa có quần đảo Trường Sa)
        lon_nhat = max(getattr(hinh, "geoms", [hinh]), key=lambda p: p.area)
        diem = gpd.GeoSeries([lon_nhat.representative_point()], crs=UTM).to_crs(4326).iloc[0]
        tinh["nhan_lon"], tinh["nhan_lat"] = round(diem.x, 5), round(diem.y, 5)
        cac_tinh.append(tinh)
        # Diện tích hình lớn hơn số chính thức ở tỉnh ven biển, có đảo (khung xã gồm cả mặt nước)
        print(f"{ten_tinh}: hình {hinh.area / 1e6:,.0f} km² (chính thức {tinh['dien_tich_km2'].iloc[0]:,.0f})")

    ket_qua = gpd.GeoDataFrame(pd.concat(cac_tinh, ignore_index=True), crs=UTM).to_crs(4326)
    ket_qua.to_file(OUT, driver="GeoJSON", COORDINATE_PRECISION=5)
    print(f"Đã ghi {len(ket_qua)} tỉnh -> {OUT.relative_to(DATA.parent)} ({OUT.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
