"""
Sửa tọa độ sai của một số hồ trong dữ liệu kiểm kê hồ chứa Gia Lai (chỉnh trực tiếp tệp nguồn).

Tệp được sửa (cả bản gốc và bản thu gọn cho web, không công khai):
  ../GIALAI/ho_chua.geojson
  data/gialai/ho_chua.geojson
Trước khi sửa, mỗi tệp được sao lưu thành <tên>.bak_<ngày> cạnh tệp gốc (chỉ sao lưu lần đầu).
Chỉ đổi tọa độ và ghi chú vào trường kiem_chung; các trường khác, định dạng JSON giữ nguyên.

Các bản ghi sửa (28/11/2026, người dùng xác nhận):
  HC243 Hồ thuỷ điện sông Ba Hạ: tọa độ cũ (13,185501 B, 108,679631 Đ) là vị trí hồ Phú Cần.
        Đặt vào giữa lòng hồ thật (vùng mặt nước thường xuyên JRC nối với đập tràn 12 cửa)
        -> 13,08437 B, 108,78109 Đ (xã Ea Ly, tỉnh Đắk Lắk)
  HC246 Hồ Phú Cần (xã Phú Túc): tọa độ cũ lệch ~24 km. Tọa độ người dùng đo:
        VN-2000 / UTM 48 X = 1460608,928; Y = 898525,020 -> 13,184836 B, 108,677304 Đ

Chạy: conda run --no-capture-output -n gis_work python scripts/sua_toa_do_ho_kiem_ke.py
Chạy lại nhiều lần vẫn an toàn (bản ghi đã đúng thì giữ nguyên).
"""
import json
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CAC_TEP = [REPO.parent / "GIALAI/ho_chua.geojson", REPO / "data/gialai/ho_chua.geojson"]
NGAY = "20261128"

SUA = {
    "HC243": {"toa_do": [108.78109, 13.08437],
              "ghi_chu": "Tọa độ đã sửa 28/11/2026: tọa độ cũ là vị trí hồ Phú Cần; đặt vào giữa lòng hồ "
                         "(mặt nước JRC nối với đập tràn 12 cửa), xã Ea Ly, tỉnh Đắk Lắk"},
    "HC246": {"toa_do": [108.677304, 13.184836],
              "ghi_chu": "Tọa độ đã sửa 28/11/2026 theo đo đạc: VN-2000/UTM48 X 1460608,928 Y 898525,020"},
}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    for tep in CAC_TEP:
        chu = tep.read_text(encoding="utf-8")
        # Giữ kiểu phân cách của tệp: bản gốc có dấu cách sau ", " và ": ", bản thu gọn thì không
        phan_cach = (", ", ": ") if chu.startswith('{"type": ') else (",", ":")
        du_lieu = json.loads(chu)
        da_sua = []
        for f in du_lieu["features"]:
            ma = f["properties"].get("ma")
            if ma in SUA and f["geometry"]["coordinates"] != SUA[ma]["toa_do"]:
                f["geometry"]["coordinates"] = SUA[ma]["toa_do"]
                f["properties"]["kiem_chung"] = SUA[ma]["ghi_chu"]
                da_sua.append(f"{ma} {f['properties']['ten']}")
        if not da_sua:
            print(f"{tep}: không có gì cần sửa")
            continue
        sao_luu = tep.with_name(f"{tep.name}.bak_{NGAY}")
        if not sao_luu.exists():
            shutil.copy2(tep, sao_luu)
        tep.write_text(json.dumps(du_lieu, ensure_ascii=False, separators=phan_cach), encoding="utf-8")
        print(f"{tep}: đã sửa {da_sua}; bản sao lưu {sao_luu.name}")


if __name__ == "__main__":
    main()
