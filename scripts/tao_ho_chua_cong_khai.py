"""
Tạo lớp hồ chứa lớn CÔNG KHAI cho trang web từ dữ liệu kiểm kê tài nguyên nước (không công khai).

Nguồn (bị loại khỏi repo bằng .gitignore, chỉ có trên máy cá nhân):
  data/gialai/ho_chua.geojson   : kiểm kê hồ chứa Gia Lai (gồm cả Bình Định cũ)
  data/khanhhoa/ao_ho.geojson   : kiểm kê hồ chứa Khánh Hòa
  (KHÔNG dùng data/khanhhoa/ho_chua.geojson vì là dữ liệu mẫu)
Đích (công khai): data/ho_chua_lon.geojson

Chỉ giữ hồ có dung tích toàn bộ >= 10 triệu m³ (hồ lớn, ảnh hưởng tới lũ hạ du) và chỉ đăng
ít trường: tên, loại (thủy điện / thủy lợi), dung tích toàn bộ, dung tích hữu ích, tỉnh.
Không đăng mục đích chi tiết, đơn vị quản lý, nguồn dữ liệu.

Chạy: conda run --no-capture-output -n gis_work python scripts/tao_ho_chua_cong_khai.py
Chạy lại khi dữ liệu kiểm kê thay đổi.
"""
import json
import sys
import unicodedata
from pathlib import Path

import geopandas as gpd
import pandas as pd

DATA = Path(__file__).resolve().parents[1] / "data"
OUT = DATA / "ho_chua_lon.geojson"
DUNG_TICH_TOI_THIEU = 10   # triệu m³
KHOANG_CACH_TRUNG_M = 500  # hai bản ghi cùng tên, cách nhau < 500 m coi là một hồ
# Tên bị lỗi phông trong nguồn Bình Định cũ
SUA_TEN = {"Đ?ng Mít": "Đồng Mít"}
# Ghi đè loại hồ khi quy tắc tự động sai: Ayun Hạ là hồ thủy lợi đa mục tiêu
# (dữ liệu ghi "Phát điện" đứng đầu vì có nhà máy thủy điện nhỏ sau đập)
LOAI_GHI_DE = {"Hồ Ayun Hạ": "thuy_loi"}
# Sửa vị trí hồ bị sai trong dữ liệu kiểm kê: (kinh độ, vĩ độ, tỉnh)
#  - Sông Ba Hạ (HC243): tọa độ kiểm kê (13,1855 B, 108,67963 Đ) thực ra là hồ Phú Cần, xã Phú Túc
#    (người dùng xác nhận; tọa độ Phú Cần VN-2000 UTM48 X 1460608,928 Y 898525,020 cách đó 263 m).
#    Đặt lại vào giữa lòng hồ thật: vùng mặt nước thường xuyên (JRC occurrence >= 50%, ~28 km²)
#    nối với đập tràn đã xác nhận -> 13,08437 B, 108,78109 Đ, xã Ea Ly, tỉnh Đắk Lắk
VI_TRI_GHI_DE = {"Hồ thủy điện sông Ba Hạ": (108.78109, 13.08437, "Đắk Lắk")}

# Công trình đầu mối: điểm RIÊNG thêm cạnh hồ (điểm hồ giữ vị trí theo dữ liệu kiểm kê)
# loai: nha_may = nhà máy thủy điện, dap_tran = đập tràn xả lũ. Tọa độ do người dùng cung cấp:
#  - Nhà máy Sông Ba Hạ: xã Suối Trai, tỉnh Đắk Lắk (Sông Hinh, Phú Yên cũ), 13,06532 B, 108,91293 Đ
#  - Đập tràn xả lũ Sông Ba Hạ: X = 1443058,683; Y = 923372,915 (VN-2000 / UTM múi 48, EPSG:3405)
#    đổi sang WGS84 được 13,023117 B, 108,903606 Đ; người dùng xác nhận đúng vị trí tràn 12 cửa
CONG_TRINH = [
    {"ten": "Nhà máy thủy điện Sông Ba Hạ", "loai": "nha_may", "thuoc_ho": "Hồ thủy điện sông Ba Hạ",
     "tinh": "Đắk Lắk", "lon": 108.91293, "lat": 13.06532},
    {"ten": "Đập tràn xả lũ Sông Ba Hạ", "loai": "dap_tran", "thuoc_ho": "Hồ thủy điện sông Ba Hạ",
     "tinh": "Đắk Lắk", "lon": 108.903606, "lat": 13.023117, "so_cua_xa": 12},
]


def chuan_hoa_ten(ten):
    """Chuẩn hóa để so trùng: thường hóa, gộp 'thuỷ' / 'thủy' (hai cách đặt dấu)."""
    ten = unicodedata.normalize("NFC", str(ten)).strip()
    ten = SUA_TEN.get(ten, ten).replace("thuỷ", "thủy").replace("Thuỷ", "Thủy")
    # Thống nhất có chữ "Hồ" ở đầu (nguồn Bình Định cũ chỉ ghi "Định Bình", "Núi Một"...)
    return ten if ten.lower().startswith("hồ") else f"Hồ {ten}"


def loai_ho(ten, muc_dich):
    """Thủy điện nếu tên có 'thủy điện' hoặc mục đích chính (đứng đầu) là phát điện; còn lại là thủy lợi.
    Hồ đa mục tiêu như Định Bình (tưới trước, phát điện sau) xếp vào thủy lợi."""
    ten = chuan_hoa_ten(ten).lower()
    md = str(muc_dich or "").strip().lower()
    if "thủy điện" in ten or md.startswith(("pđ", "phát điện", "tạo nguồn pđ")):
        return "thuy_dien"
    return "thuy_loi"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    gl = gpd.read_file(DATA / "gialai/ho_chua.geojson").to_crs(4326)
    gl = pd.DataFrame({
        "ten": gl["ten"], "muc_dich": gl["muc_dich"], "tinh": "Gia Lai",
        "w_toan_bo_trieu_m3": pd.to_numeric(gl["w_toan_bo_trieu_m3"], errors="coerce"),
        "w_huu_ich_trieu_m3": pd.to_numeric(gl["w_huu_ich_trieu_m3"], errors="coerce"),
        "geometry": gl.geometry,
    })
    kh = gpd.read_file(DATA / "khanhhoa/ao_ho.geojson").to_crs(4326)
    kh = pd.DataFrame({
        "ten": kh["ten_cong_trinh"],
        # Tệp Khánh Hòa ghi loại hình riêng: "Hồ thủy điện" thì coi như mục đích phát điện
        "muc_dich": kh["loai_hinh"].where(kh["loai_hinh"] != "Hồ thủy điện", "Phát điện"),
        "tinh": "Khánh Hòa",
        "w_toan_bo_trieu_m3": pd.to_numeric(kh["dung_tich_ho_trieu_m3"], errors="coerce"),
        "w_huu_ich_trieu_m3": float("nan"),
        "geometry": kh.geometry,
    })
    ho = gpd.GeoDataFrame(pd.concat([gl, kh], ignore_index=True), geometry="geometry", crs=4326)
    ho = ho[ho["w_toan_bo_trieu_m3"] >= DUNG_TICH_TOI_THIEU].copy()
    ho["ten"] = ho["ten"].map(chuan_hoa_ten)
    ho["loai"] = [LOAI_GHI_DE.get(t) or loai_ho(t, m) for t, m in zip(ho["ten"], ho["muc_dich"])]

    # Bỏ bản ghi trùng (cùng tên, gần nhau), giữ bản có dung tích lớn hơn
    ho = ho.sort_values("w_toan_bo_trieu_m3", ascending=False)
    ho_m = ho.to_crs(32649)
    giu = []
    for i, r in ho_m.iterrows():
        trung = any(r["ten"].lower() == ho_m.at[j, "ten"].lower()
                    and r.geometry.distance(ho_m.at[j, "geometry"]) < KHOANG_CACH_TRUNG_M for j in giu)
        if not trung:
            giu.append(i)
    ho = ho.loc[giu]
    for ten, (lon, lat, tinh) in VI_TRI_GHI_DE.items():
        chon = ho["ten"] == ten
        assert chon.sum() == 1, f"Không tìm thấy hồ {ten}"
        ho.loc[chon, "geometry"] = gpd.points_from_xy([lon], [lat], crs=4326)[0]
        ho.loc[chon, "tinh"] = tinh
    for ct in CONG_TRINH:
        assert (ho["ten"] == ct["thuoc_ho"]).sum() == 1, f"Không tìm thấy hồ {ct['thuoc_ho']}"
    cong_trinh = gpd.GeoDataFrame(
        [{k: ct[k] for k in ("ten", "loai", "thuoc_ho", "tinh", "so_cua_xa") if k in ct} for ct in CONG_TRINH],
        geometry=gpd.points_from_xy([ct["lon"] for ct in CONG_TRINH], [ct["lat"] for ct in CONG_TRINH]), crs=4326)

    loi_font = ho["ten"].str.contains(r"\?", regex=True)
    if loi_font.any():
        print("  CẢNH BÁO: tên lỗi phông:", ho.loc[loi_font, "ten"].tolist())

    ra = ho[["ten", "loai", "w_toan_bo_trieu_m3", "w_huu_ich_trieu_m3", "tinh", "geometry"]].copy()
    ra = gpd.GeoDataFrame(pd.concat([ra, cong_trinh], ignore_index=True), geometry="geometry", crs=4326)
    ra["geometry"] = ra.geometry.set_precision(1e-5)
    OUT.write_text(ra.to_json(drop_id=True, na="drop", ensure_ascii=False), encoding="utf-8")
    print(f"Đã ghi {len(ra) - len(cong_trinh)} hồ >= {DUNG_TICH_TOI_THIEU} triệu m³ + {len(cong_trinh)} công trình -> {OUT.name} ({OUT.stat().st_size / 1e3:.0f} KB)")
    print("  theo loại:", ra["loai"].value_counts().to_dict(), "| theo tỉnh:", ra["tinh"].value_counts().to_dict())
    print(ra.drop(columns="geometry").to_string())


if __name__ == "__main__":
    main()
