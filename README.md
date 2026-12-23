# WebGIS cảnh báo lũ lụt & sạt lở miền Trung

Bản đồ cảnh báo theo xã/phường cho 4 tỉnh **Quảng Ngãi**, **Gia Lai**, **Đắk Lắk** và **Khánh Hòa** (398 xã/phường), ưu tiên xem trên điện thoại.
Có nút chọn bản đồ nền: đường phố, vệ tinh, địa hình, địa hình bóng đổ, nền sáng.

> Ngưỡng mưa kích hoạt sạt lở (S_rain, mưa 1h/6h/24h/72h) lấy theo tài liệu tổng hợp ngưỡng mưa
> tham chiếu QĐ 18/2021/QĐ-TTg và ngưỡng nghiệp vụ KTTV/IMHEN; sửa tại `NGUONG_CAP_MUA_SAT_LO`
> trong `scripts/gee_commune_alerts.py`. Lớp LSI và cách ghép với mưa vẫn là **tạm tính**.
> Đất bão hòa (SMAP >= 85%) + mưa 24h >= 150 mm + mưa 3h >= 20 mm cũng lên mức 4.
>
> Cấp mưa gây lũ, ngập (S_lu, sửa tại `NGUONG_CAP_MUA_LU`) gồm mưa tại chỗ 1h/3h/24h (lũ quét,
> ngập úng; ngưỡng 1h >= 50, 3h >= 80-100 mm theo báo cáo cảnh báo lũ lụt theo mưa 28/11/2026)
> và mưa trung bình trên lưu vực thượng nguồn 24h/72h (HydroBASINS cấp 7, ngưỡng **tạm tính**).
> Xã chỉ được cảnh báo ngập theo mưa khi có >= 50 ha đất trũng ven sông (HAND <= 5 m) hoặc từng
> có vết lũ, và tối đa cấp 3 khi ảnh Sentinel-1 chưa thấy ngập.
>
> Ngập trên ảnh Sentinel-1 (từ 29/11/2026): **mọi chỗ có nước mới xuất hiện mà không phải sông suối,
> ao hồ đều tính là ngập lụt**, không còn đòi mưa vệ tinh xác nhận (mưa IMERG trên GEE trễ 1-2 ngày).
> Sông suối, ao hồ = JRC occurrence >= 25%, ESA WorldCover lớp 80, hoặc có nước trên ảnh SAR
> tháng 1-2/2026 (hồ đã tích đầy, kể cả hồ mới). Cấp theo `NGUONG_NGAP`: >= 20 ha hoặc 0,5% diện tích
> xã -> cấp 2; >= 100 ha hoặc 3% -> cấp 3; >= 300 ha hoặc 10% -> cấp 4. Cấp 1 hiển thị là
> "chưa phát hiện bất thường", không phải "an toàn"; trang ghi rõ khi số liệu mưa bị trễ.
>
> **Từ 23/12/2026, cảnh báo theo xã/phường chỉ xét sạt lở do mưa.** Cảnh báo lũ, ngập theo xã đã tắt vì ảnh
> Sentinel-1 báo nhầm mặt hồ chứa (như hồ Ia Mơr ở xã Ia Mơ) là ngập lụt. Ngập SAR và mưa gây lũ vẫn được tính,
> lưu trong thuộc tính của xã và hiện ở các lớp raster, vùng cắm cờ. Bật lại bằng `CANH_BAO_LU_THEO_XA = True`
> trong `scripts/gee_commune_alerts.py`; khi đó các quy tắc ngập bên trên được dùng lại.
>
> Cấp cảnh báo trên trang dùng **ngưỡng tạm tính** để thử nghiệm, chưa phải cấp độ rủi ro thiên tai
> chính thức theo Quyết định 18/2021/QĐ-TTg. Khi có thiên tai, hãy theo chỉ đạo của chính quyền địa phương.

## Cấu trúc

| Thư mục / tệp | Nội dung |
|---|---|
| `index.html`, `css/`, `js/` | Trang web (Leaflet, không cần máy chủ riêng) |
| `data/commune_alerts.geojson` | Cảnh báo theo xã, được GitHub Actions cập nhật tự động |
| `data/communes_frame.geojson` | Khung 398 xã/phường kèm số liệu lịch sử |
| `data/landslide_lsi.cog.tif` | Nguy cơ sạt lở đất LSI (tạm tính, lớp tĩnh) |
| `data/sar_flood.cog.tif` | Vùng ngập Sentinel-1, tạo mỗi 3 giờ, lưu ở nhánh `du-lieu-raster` |
| `data/flood_susceptibility.cog.tif` | Độ nhạy ngập theo độ cao so với mặt sông (HAND, MERIT Hydro), lớp tĩnh |
| `data/landslide_rain.cog.tif`, `data/flood_rain.cog.tif` | Nguy cơ sạt lở / lũ, ngập theo mưa, tạo mỗi 3 giờ, lưu ở nhánh `du-lieu-raster` |
| `data/khanhhoa/vet_lu.geojson`, `sat_lo.geojson` | Vết lũ và sạt lở bờ sông Khánh Hòa |
| `data/ho_chua_lon.geojson` | 31 hồ chứa lớn >= 10 triệu m³ (tên, loại thủy điện / thủy lợi, dung tích, tỉnh), trích từ kiểm kê TNN Gia Lai, Khánh Hòa |
| `data/gialai/`, `data/daklak/`, `data/quangngai/`, các lớp khác của `data/khanhhoa/`, `data/tnn/` | Dữ liệu tài nguyên nước **không công khai**: bị loại khỏi repo bằng `.gitignore`, chỉ hiện khi chạy trên máy cá nhân |
| `scripts/gee_commune_alerts.py` | Tính mưa (IMERG), ngập (Sentinel-1), đất dốc theo xã bằng Google Earth Engine |
| `scripts/gee_raster_layers.py` | Tạo raster COG: ngập SAR (`ngap`), lớp tĩnh LSI (`lsi`) và độ nhạy ngập (`do_nhay_ngap`), lớp theo mưa (`sat_lo_mua`, `ngap_mua`) |
| `scripts/nhap_ranh_gioi_tinh_moi.py` | Nhập shapefile ranh giới Đắk Lắk, Quảng Ngãi vào `data/` |
| `scripts/tao_ho_chua_cong_khai.py` | Tạo `data/ho_chua_lon.geojson` công khai (ít trường) từ dữ liệu kiểm kê không công khai |
| `scripts/build_commune_frame.py` | Tạo khung xã (chạy lại khi ranh giới thay đổi) |
| `scripts/toi_uu_geojson_web.py` | Thu nhỏ GeoJSON cho điện thoại |
| `.github/workflows/cap-nhat-canh-bao.yml` | Chạy GEE mỗi 3 giờ và đăng GitHub Pages |

## Thiết lập cập nhật tự động (làm một lần)

1. **Tạo service account** trong Google Cloud Console của project `ee-luongthuongdat`:
   IAM & Admin > Service Accounts > Create. Cấp vai trò *Earth Engine Resource Viewer*
   và *Service Usage Consumer*.
2. **Đăng ký service account với Earth Engine**: project phải được bật Earth Engine API
   và đăng ký dùng Earth Engine (https://code.earthengine.google.com/register).
3. **Tạo khóa JSON** cho service account (Keys > Add key > JSON). Giữ tệp này bí mật.
4. **Thêm secret vào repo**: Settings > Secrets and variables > Actions > New repository secret,
   tên `GEE_SERVICE_ACCOUNT_KEY`, giá trị là toàn bộ nội dung tệp JSON.
   Hoặc dùng lệnh: `gh secret set GEE_SERVICE_ACCOUNT_KEY < duong-dan/khoa.json`
5. Xóa tệp khóa JSON trên máy nếu không cần nữa. Không bao giờ commit tệp này.

Chưa có secret thì workflow vẫn đăng trang, chỉ bỏ qua bước tính cảnh báo.

## Chạy trên máy cá nhân

```bash
conda activate gis_work
python scripts/gee_commune_alerts.py      # dùng tài khoản GEE cá nhân
python -m http.server 8765                # mở http://127.0.0.1:8765
```

Khi sửa `css/` hoặc `js/`, tăng số `?v=...` trong `index.html` để điện thoại tải bản mới.

## Nguồn dữ liệu

- Mưa: NASA GPM IMERG V07; ảnh radar: Copernicus Sentinel-1; địa hình: NASADEM; nước mặt thường xuyên: JRC GSW.
- Kiểm kê tài nguyên nước tỉnh Gia Lai, Khánh Hòa; bản đồ tài nguyên nước 1:50.000 vùng ven biển tỉnh Gia Lai.
- Một số lớp Khánh Hòa (hồ chứa lớn, đầm hồ tự nhiên, khả năng tiếp nhận nước thải) là **dữ liệu mẫu mô phỏng**.
- Hồ thủy điện, kịch bản sóng lũ và điểm sơ tán trên trang hiện là **số liệu minh họa**.
