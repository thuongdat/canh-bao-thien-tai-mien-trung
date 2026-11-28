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
# Nhà máy thủy điện: điểm RIÊNG, thêm vào cạnh hồ (hồ và đập giữ vị trí theo dữ liệu kiểm kê)
# Sông Ba Hạ: nhà máy ở xã Suối Trai, tỉnh Đắk Lắk (Sông Hinh, Phú Yên cũ), tọa độ do người dùng cung cấp
NHA_MAY = [
    {"ten": "Nhà máy thủy điện Sông Ba Hạ", "thuoc_ho": "Hồ thủy điện sông Ba Hạ", "tinh": "Đắk Lắk",
     "lon": 108.91293, "lat": 13.06532},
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
    for nm in NHA_MAY:
        assert (ho["ten"] == nm["thuoc_ho"]).sum() == 1, f"Không tìm thấy hồ {nm['thuoc_ho']}"
    nha_may = gpd.GeoDataFrame(
        [{"ten": nm["ten"], "loai": "nha_may", "thuoc_ho": nm["thuoc_ho"], "tinh": nm["tinh"]} for nm in NHA_MAY],
        geometry=gpd.points_from_xy([nm["lon"] for nm in NHA_MAY], [nm["lat"] for nm in NHA_MAY]), crs=4326)

    loi_font = ho["ten"].str.contains(r"\?", regex=True)
    if loi_font.any():
        print("  CẢNH BÁO: tên lỗi phông:", ho.loc[loi_font, "ten"].tolist())

    ra = ho[["ten", "loai", "w_toan_bo_trieu_m3", "w_huu_ich_trieu_m3", "tinh", "geometry"]].copy()
    ra = gpd.GeoDataFrame(pd.concat([ra, nha_may], ignore_index=True), geometry="geometry", crs=4326)
    ra["geometry"] = ra.geometry.set_precision(1e-5)
    OUT.write_text(ra.to_json(drop_id=True, na="drop", ensure_ascii=False), encoding="utf-8")
    print(f"Đã ghi {len(ra) - len(nha_may)} hồ >= {DUNG_TICH_TOI_THIEU} triệu m³ + {len(nha_may)} nhà máy -> {OUT.name} ({OUT.stat().st_size / 1e3:.0f} KB)")
    print("  theo loại:", ra["loai"].value_counts().to_dict(), "| theo tỉnh:", ra["tinh"].value_counts().to_dict())
    print(ra.drop(columns="geometry").to_string())


if __name__ == "__main__":
    main()
