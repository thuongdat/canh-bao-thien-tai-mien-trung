"""
Thu nhỏ các tệp GeoJSON trong thư mục data/ để tải nhanh trên điện thoại:
  - làm tròn tọa độ còn 5 chữ số thập phân (~1 m, đủ cho bản đồ 1:50.000)
  - bỏ khoảng trắng thừa, bỏ khai báo crs (GeoJSON mặc định WGS84)
Thuộc tính của đối tượng giữ nguyên. Chỉ sửa bản sao trong data/, không đụng dữ liệu gốc.

Chạy: python scripts/toi_uu_geojson_web.py
"""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
SO_CHU_SO = 5


def lam_tron(toa_do):
    """Làm tròn đệ quy mảng tọa độ lồng nhau."""
    if isinstance(toa_do, (int, float)):
        return round(toa_do, SO_CHU_SO)
    return [lam_tron(c) for c in toa_do]


def main():
    tong_truoc = tong_sau = 0
    for tep in sorted(DATA.rglob("*.geojson")):
        truoc = tep.stat().st_size
        du_lieu = json.loads(tep.read_text(encoding="utf-8"))
        du_lieu.pop("crs", None)
        for f in du_lieu.get("features", []):
            g = f.get("geometry")
            if g and g.get("coordinates") is not None:
                g["coordinates"] = lam_tron(g["coordinates"])
        tep.write_text(json.dumps(du_lieu, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        sau = tep.stat().st_size
        tong_truoc += truoc
        tong_sau += sau
        print(f"{tep.relative_to(DATA)}: {truoc / 1e6:.2f} -> {sau / 1e6:.2f} MB")
    print(f"Tổng: {tong_truoc / 1e6:.1f} -> {tong_sau / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
