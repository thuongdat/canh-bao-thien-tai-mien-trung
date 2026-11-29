// ============================================================================
// Các lớp dữ liệu tài nguyên nước theo tỉnh
//   - data/tnn/      : Bản đồ TNN 1:50.000 vùng Bình Định cũ (07_GeoJSON_WGS84)
//   - data/gialai/   : Kiểm kê tài nguyên nước tỉnh Gia Lai (mới, gồm Bình Định cũ)
//   - data/khanhhoa/ : Kiểm kê tài nguyên nước tỉnh Khánh Hòa (mới, gồm Ninh Thuận cũ)
//   - data/daklak/, data/quangngai/ : ranh giới tỉnh và xã/phường Đắk Lắk, Quảng Ngãi
// Mỗi lớp chỉ được tải khi người dùng bật lần đầu (tải lười) để trang mở nhanh.
// ============================================================================

// ---------------------------------------------------------------------------
// 1. Hàm tiện ích
// ---------------------------------------------------------------------------

// Định dạng số theo kiểu Việt Nam; chuỗi số (ví dụ "0.75") cũng được đổi sang số
function fmt(v, digits = 2) {
  if (v === null || v === undefined || v === '') return '-';
  const n = typeof v === 'string' && v.trim() !== '' && !isNaN(v) ? Number(v) : v;
  if (typeof n === 'number') return n.toLocaleString('vi-VN', { maximumFractionDigits: digits });
  return v;
}

// Đổi giá trị bất kỳ sang số, trả 0 nếu không hợp lệ
function num(v) {
  const n = Number(v);
  return isFinite(n) ? n : 0;
}

// Tạo nội dung popup từ danh sách [tên trường, nhãn, đơn vị]; bỏ qua trường rỗng
function buildPopup(title, props, fields, isSample) {
  const rows = fields
    .filter(([key]) => props[key] !== null && props[key] !== undefined && props[key] !== '')
    .map(([key, label, unit]) => `• ${label}: <b>${fmt(props[key])}</b>${unit ? ' ' + unit : ''}`)
    .join('<br/>');
  const warn = isSample ? '<div class="popup-warn">Dữ liệu mẫu mô phỏng - không dùng cho mục đích chính thức</div>' : '';
  return `<b>${title || 'Đối tượng'}</b>${warn}<br/>${rows}`;
}

// Kiểu vẽ vùng
function polyStyle(fill, stroke = fill, fillOpacity = 0.45, weight = 1) {
  return { color: stroke, weight, fillColor: fill, fillOpacity };
}

// Tạo hàm vẽ điểm tròn
function dot(color, radius = 5, stroke = '#fff') {
  return (f, latlng) => L.circleMarker(latlng, { radius, color: stroke, weight: 1, fillColor: color, fillOpacity: 0.95 });
}

// Bán kính điểm hồ chứa theo dung tích (triệu m³), giới hạn 3 - 14 px
function radiusByVolume(v) {
  return Math.max(3, Math.min(14, 3 + Math.sqrt(num(v)) * 2));
}

// ---------------------------------------------------------------------------
// 2. Bảng màu phân loại
// ---------------------------------------------------------------------------

const COLORS_TCN = {
  'qh': '#7dd3fc', 'qp': '#38bdf8', 'β(n2-qp)': '#86efac', 'n1-2': '#4ade80',
  'k': '#a7f3d0', 'ε-o': '#bef264', 'pr': '#d9f99d', 'kcn': '#fecaca'
};
const COLORS_TRU_LUONG = {
  'Rất giàu': '#1e3a8a', 'Giàu': '#2563eb', 'Trung bình': '#60a5fa', 'Nghèo': '#bfdbfe', 'Rất nghèo': '#eff6ff'
};
const COLORS_O_NHIEM = {
  'Coliform vượt ngưỡng': '#a855f7', 'NO3 vượt ngưỡng': '#f97316', 'Mangan vượt ngưỡng': '#78350f', 'Khu vực ô nhiễm': '#dc2626'
};
const COLORS_HAN_CHE = {
  'Vùng hạn chế 1': '#e60000', 'Vùng hạn chế 3': '#ff8c00', 'Vùng hạn chế hỗn hợp': '#9600c8'
};
const COLORS_KHOANG_HOA = {
  'M < 1,0 g/l (nhạt)': '#bbf7d0', 'M 1,0 - 1,5 g/l': '#fde68a', 'M 1,5 - 3,0 g/l (lợ)': '#fb923c', 'M 3,0 - 10,0 g/l (mặn)': '#dc2626'
};
// Màu chỉ số chất lượng nước WQI theo quy định của Việt Nam
const COLORS_WQI = {
  'Rất tốt': '#3333ff', 'Tốt': '#22c55e', 'Trung bình': '#facc15', 'Xấu': '#f97316', 'Kém': '#ef4444', 'Ô nhiễm nặng': '#7e0023'
};
const COLORS_KHA_NANG_TIEP_NHAN = {
  'Còn khả năng tiếp nhận': '#16a34a', 'Gần ngưỡng': '#f59e0b', 'Không còn khả năng tiếp nhận': '#dc2626'
};
const COLORS_TRAM = {
  'Thủy văn': '#7c3aed', 'Khí tượng': '#0891b2', 'Chất lượng nước': '#db2777', 'Tài nguyên nước mặt': '#2563eb'
};
// Độ dày nét sông theo cấp
const WIDTH_CAP_SONG = { 'Sông chính': 2.6, 'Cấp I': 2, 'Cấp II': 1.4, 'Cấp III': 1, 'Cấp IV': 0.8 };

// Phân cấp tổng khoáng hóa M; dùng mTu/mDen vì chuỗi phanCapM ghi không thống nhất
function capKhoangHoa(p) {
  if (p.mTu === null && p.mDen === null) return null;
  if (p.mDen !== null && p.mDen <= 1.0) return 'M < 1,0 g/l (nhạt)';
  if (p.mTu !== null && p.mTu >= 3.0) return 'M 3,0 - 10,0 g/l (mặn)';
  if (p.mTu !== null && p.mTu >= 1.5) return 'M 1,5 - 3,0 g/l (lợ)';
  return 'M 1,0 - 1,5 g/l';
}

// Màu vết lũ theo chiều cao (m)
function colorVetLu(h) {
  if (h >= 2) return '#7f1d1d';
  if (h >= 1) return '#dc2626';
  if (h >= 0.5) return '#f97316';
  return '#facc15';
}

const MUC_DICH_HO = {
  TU: 'Tưới', TN: 'Thủy năng', TD: 'Thủy điện', NTTS: 'Nuôi trồng thủy sản', SH: 'Sinh hoạt', VH: 'Văn hóa', KDDV: 'Kinh doanh dịch vụ'
};

// ---------------------------------------------------------------------------
// 3. Mẫu lớp dùng chung cho Gia Lai và Khánh Hòa (cùng cấu trúc trường snake_case)
// ---------------------------------------------------------------------------

const tplRanhGioiTinh = {
  kind: 'line', outline: true, style: () => ({ color: '#111827', weight: 2.5, fill: false }),
  popup: (p) => buildPopup(p.ten, p, [['hop_thanh_tu', 'Hợp thành từ'], ['dien_tich_km2', 'Diện tích', 'km²'], ['dan_so', 'Dân số', 'người']]),
  legend: [['Ranh giới tỉnh', '#111827']]
};
const tplRanhGioiXa = {
  // Ranh giới xã: đen, nét gạch chấm (giống lớp cảnh báo theo xã)
  kind: 'line', outline: true, style: () => ({ color: '#000', weight: 1, dashArray: '8 3 2 3', opacity: 0.8 }),
  popup: (p) => buildPopup(p.ten, p, [['phan_loai', 'Phân loại'], ['dien_tich_km2', 'Diện tích', 'km²'], ['dan_so', 'Dân số', 'người']])
};
const tplLuuVuc = {
  kind: 'line', outline: true, style: () => ({ color: '#0f766e', weight: 2, fill: false, dashArray: '6 4' }),
  popup: (p) => buildPopup(p.ten, p, [
    ['dien_tich_km2', 'Diện tích', 'km²'], ['dien_tich_trong_tinh_km2', 'Diện tích trong tỉnh', 'km²'],
    ['luong_mua_tb_mm', 'Lượng mưa TB', 'mm'], ['tong_luong_nuoc_trieu_m3', 'Tổng lượng nước', 'triệu m³']
  ]),
  legend: [['Ranh giới lưu vực', '#0f766e']]
};
const tplSongSuoi = {
  kind: 'line', style: (f) => ({ color: '#2563eb', weight: WIDTH_CAP_SONG[f.properties.cap_song] || 1 }),
  popup: (p) => buildPopup(p.ten || 'Sông suối', p, [
    ['cap_song', 'Cấp sông'], ['chay_ra', 'Chảy ra'], ['chieu_dai_km', 'Chiều dài', 'km'], ['ten_luu_vuc', 'Lưu vực'],
    ['q_trung_binh_m3s', 'Q trung bình', 'm³/s'], ['q_mua_kho_m3s', 'Q mùa khô', 'm³/s']
  ])
};
const tplQuanTracNDD = {
  kind: 'point', point: dot('#0d9488', 5),
  popup: (p) => buildPopup(p.ten, p, [
    ['tang_chua_nuoc', 'Tầng chứa nước'], ['vi_tri_hc', 'Vị trí'], ['mang_quan_trac', 'Mạng quan trắc'],
    ['thoi_diem_muc_nuoc', 'Thời điểm đo'], ['h_ngam_m', 'Độ sâu mực nước', 'm'], ['cao_do_mn_m', 'Cao độ mực nước', 'm'],
    ['tds_mg_l', 'TDS', 'mg/l'], ['clorua_mg_l', 'Clorua', 'mg/l'], ['nitrat_mg_l', 'Nitrat', 'mg/l'], ['fe_mg_l', 'Sắt', 'mg/l']
  ]),
  legend: [['Lỗ khoan quan trắc nước dưới đất', '#0d9488']]
};
const tplQuanTrac = {
  kind: 'point',
  point: (f, latlng) => dot(COLORS_TRAM[f.properties.loai_tram] || '#64748b', 6)(f, latlng),
  popup: (p) => buildPopup(p.ten, p, [
    ['loai_tram', 'Loại trạm'], ['song_ho', 'Sông/hồ'], ['thong_so', 'Thông số'], ['mang_quan_trac', 'Mạng'],
    ['don_vi_quan_ly', 'Đơn vị quản lý'], ['tinh_trang', 'Tình trạng'], ['tan_suat_do', 'Tần suất đo'], ['ten_luu_vuc', 'Lưu vực']
  ]),
  legend: Object.entries(COLORS_TRAM)
};
const tplXaThai = {
  kind: 'point', point: dot('#78350f', 4),
  popup: (p) => buildPopup(p.ten_cong_trinh, p, [
    ['nguon_thai', 'Nguồn thải'], ['nguon_tiep_nhan', 'Nguồn tiếp nhận'], ['q_xa_m3_ngay', 'Lưu lượng xả', 'm³/ngày'],
    ['tinh_hinh_cap_phep', 'Cấp phép'], ['vuot_quy_chuan', 'Vượt quy chuẩn'], ['xa', 'Xã'], ['xa_phuong', 'Xã/Phường']
  ]),
  legend: [['Điểm xả thải', '#78350f']]
};
const tplKhaiThac = {
  kind: 'point', point: dot('#0369a1', 3.5),
  popup: (p) => buildPopup(p.ten_cong_trinh, p, [
    ['loai_hinh', 'Loại hình'], ['muc_dich_su_dung', 'Mục đích'], ['nguon_nuoc_khai_thac', 'Nguồn nước'],
    ['q_cap_phep_m3_ngay', 'Q cấp phép', 'm³/ngày'], ['q_khai_thac_m3_ngay', 'Q khai thác', 'm³/ngày'],
    ['tinh_hinh_cap_phep', 'Cấp phép'], ['xa', 'Xã'], ['xa_phuong', 'Xã/Phường']
  ]),
  legend: [['Công trình khai thác nước mặt', '#0369a1']]
};
const tplMatNuoc = {
  kind: 'poly', style: () => polyStyle('#60a5fa', '#1d4ed8', 0.6),
  popup: (p) => buildPopup(p.ten || 'Mặt nước', p, [['loai', 'Loại'], ['dien_tich_ha', 'Diện tích', 'ha'], ['ten_luu_vuc', 'Lưu vực']])
};

// ---------------------------------------------------------------------------
// 4. Danh sách lớp theo nhóm
//    dir: thư mục trong data/; on: bật sẵn; sample: dữ liệu mẫu mô phỏng
// ---------------------------------------------------------------------------

const LAYER_GROUPS = [
  {
    title: 'Khánh Hòa - kiểm kê TNN', dir: 'khanhhoa', open: true,
    layers: [
      { id: 'kh-satlo', essential: true, public: true, name: 'Sạt lở bờ sông', file: 'sat_lo.geojson', on: false, kind: 'line',
        style: () => ({ color: '#dc2626', weight: 5, opacity: 0.9 }),
        popup: (p) => buildPopup(`Sạt lở ${p.ten_song || ''}`, p, [
          ['bo_song', 'Bờ'], ['chieu_dai_m', 'Chiều dài', 'm'], ['thon', 'Thôn'], ['xa_phuong', 'Xã/Phường'], ['mo_ta', 'Mô tả']
        ]),
        legend: [['Đoạn bờ sông sạt lở', '#dc2626']] },
      { id: 'kh-vetlu', essential: true, public: true, name: 'Vết lũ', file: 'vet_lu.geojson', on: false, kind: 'point',
        point: (f, latlng) => dot(colorVetLu(num(f.properties.chieu_cao_vet_lu_m)), 6, '#000')(f, latlng),
        popup: (p) => buildPopup(`Vết lũ ${p.ma}`, p, [
          ['chieu_cao_vet_lu_m', 'Chiều cao vết lũ', 'm'], ['doi_tuong_quan_sat', 'Đối tượng quan sát'],
          ['thon', 'Thôn'], ['xa_phuong', 'Xã/Phường'], ['ten_luu_vuc', 'Lưu vực']
        ]),
        legend: [['Vết lũ < 0,5 m', '#facc15'], ['0,5 - 1 m', '#f97316'], ['1 - 2 m', '#dc2626'], ['>= 2 m', '#7f1d1d']] },
      { id: 'kh-tinh', essential: true, name: 'Ranh giới tỉnh', file: 'ranh_gioi_tinh.geojson', on: true, ...tplRanhGioiTinh },
      { id: 'kh-xa', name: 'Ranh giới xã/phường', file: 'ranh_gioi_xa.geojson', on: false, ...tplRanhGioiXa },
      { id: 'kh-luuvuc', name: 'Lưu vực sông', file: 'luu_vuc.geojson', on: true, ...tplLuuVuc },
      { id: 'kh-song', name: 'Sông suối', file: 'song_suoi.geojson', on: true, ...tplSongSuoi },
      { id: 'kh-aoho', name: 'Hồ chứa (kiểm kê)', file: 'ao_ho.geojson', on: true, kind: 'point',
        point: (f, latlng) => dot('#0284c7', radiusByVolume(f.properties.dung_tich_ho_trieu_m3))(f, latlng),
        popup: (p) => buildPopup(p.ten_cong_trinh, p, [
          ['loai_hinh', 'Loại hình'], ['muc_dich_su_dung', 'Mục đích'], ['nguon_nuoc_khai_thac', 'Nguồn nước'],
          ['dung_tich_ho_trieu_m3', 'Dung tích', 'triệu m³'], ['q_khai_thac_m3_ngay', 'Q khai thác', 'm³/ngày'], ['xa_phuong', 'Xã/Phường']
        ]),
        legend: [['Hồ chứa (cỡ theo dung tích)', '#0284c7']] },
      { id: 'kh-hksl', name: 'Hồ không được san lấp', file: 'ao_ho_khong_san_lap.geojson', on: false, kind: 'point',
        point: (f, latlng) => dot('#38bdf8', radiusByVolume(f.properties.dung_tich_trieu_m3))(f, latlng),
        popup: (p) => buildPopup(p.ten, p, [
          ['vi_tri_hc', 'Vị trí'], ['dung_tich_trieu_m3', 'Dung tích', 'triệu m³'], ['dung_tich_huu_ich_trieu_m3', 'Dung tích hữu ích', 'triệu m³'],
          ['dien_tich_ha', 'Diện tích mặt nước', 'ha'], ['chuc_nang', 'Chức năng']
        ]),
        legend: [['Hồ không được san lấp', '#38bdf8']] },
      { id: 'kh-quantrac', name: 'Trạm khí tượng thủy văn', file: 'quan_trac.geojson', on: true, ...tplQuanTrac },
      { id: 'kh-wqi', name: 'Quan trắc chất lượng nước (WQI)', file: 'quan_trac_dia_phuong.geojson', on: false, kind: 'point',
        point: (f, latlng) => dot(COLORS_WQI[f.properties.phan_loai_wqi] || '#94a3b8', 5, '#000')(f, latlng),
        popup: (p) => buildPopup(p.ten, p, [
          ['nguon_nuoc', 'Nguồn nước'], ['wqi', 'WQI'], ['phan_loai_wqi', 'Phân loại'], ['thoi_diem_wqi', 'Kỳ đo'],
          ['wqi_thap_nhat', 'WQI thấp nhất'], ['ky_wqi_thap_nhat', 'Kỳ thấp nhất'], ['xa_phuong', 'Xã/Phường']
        ]),
        legend: Object.entries(COLORS_WQI) },
      { id: 'kh-luuluong', name: 'Điểm tính lưu lượng', file: 'luu_luong.geojson', on: false, kind: 'point', point: dot('#4f46e5', 5),
        popup: (p) => buildPopup(`Lưu lượng ${p.luu_vuc_kiem_ke || p.ma}`, p, [
          ['q_ca_nam', 'Q cả năm', 'm³/s'], ['q_mua_mua', 'Q mùa mưa', 'm³/s'], ['q_mua_kho', 'Q mùa khô', 'm³/s'],
          ['q_thang_10', 'Q tháng 10', 'm³/s'], ['q_thang_11', 'Q tháng 11', 'm³/s'], ['xa_phuong', 'Xã/Phường']
        ]),
        legend: [['Điểm tính lưu lượng', '#4f46e5']] },
      { id: 'kh-ndd', name: 'Quan trắc nước dưới đất', file: 'quan_trac_ndd.geojson', on: false, ...tplQuanTracNDD },
      { id: 'kh-khaithac', name: 'Công trình khai thác', file: 'khai_thac.geojson', on: false, ...tplKhaiThac },
      { id: 'kh-xathai', name: 'Điểm xả thải', file: 'xa_thai.geojson', on: false, ...tplXaThai },
      { id: 'kh-hochua-mau', name: 'Hồ chứa lớn', file: 'ho_chua.geojson', on: false, sample: true, kind: 'point',
        point: (f, latlng) => dot('#94a3b8', radiusByVolume(f.properties.w_toan_bo_trieu_m3))(f, latlng),
        popup: (p) => buildPopup(p.ten, p, [
          ['w_toan_bo_trieu_m3', 'Dung tích toàn bộ', 'triệu m³'], ['w_huu_ich_trieu_m3', 'Dung tích hữu ích', 'triệu m³'],
          ['h_nguong_tran_m', 'Cao trình ngưỡng tràn', 'm'], ['muc_dich', 'Mục đích']
        ], true),
        legend: [['Hồ chứa lớn (dữ liệu mẫu)', '#94a3b8']] },
      { id: 'kh-matnuoc-mau', name: 'Đầm, hồ tự nhiên', file: 'mat_nuoc.geojson', on: false, sample: true, kind: 'poly',
        style: () => polyStyle('#94a3b8', '#475569', 0.5),
        popup: (p) => buildPopup(p.ten, p, [['loai', 'Loại'], ['dien_tich_ha', 'Diện tích', 'ha']], true) },
      { id: 'kh-doansong-mau', name: 'Khả năng tiếp nhận nước thải', file: 'doan_song.geojson', on: false, sample: true, kind: 'line',
        style: (f) => ({ color: COLORS_KHA_NANG_TIEP_NHAN[f.properties.trang_thai] || '#94a3b8', weight: 4 }),
        popup: (p) => buildPopup(p.ten_doan, p, [
          ['thong_so', 'Thông số'], ['trang_thai', 'Trạng thái'], ['l_tn_kg_ngay', 'Khả năng tiếp nhận', 'kg/ngày'], ['chieu_dai_km', 'Chiều dài', 'km']
        ], true),
        legend: Object.entries(COLORS_KHA_NANG_TIEP_NHAN) }
    ]
  },
  {
    title: 'Gia Lai - kiểm kê TNN', dir: 'gialai', open: false,
    layers: [
      { id: 'gl-tinh', essential: true, name: 'Ranh giới tỉnh', file: 'ranh_gioi_tinh.geojson', on: true, ...tplRanhGioiTinh },
      { id: 'gl-xa', name: 'Ranh giới xã/phường', file: 'ranh_gioi_xa.geojson', on: false, ...tplRanhGioiXa },
      { id: 'gl-luuvuc', name: 'Lưu vực sông', file: 'luu_vuc.geojson', on: true, ...tplLuuVuc },
      { id: 'gl-song', name: 'Sông suối', file: 'song_suoi.geojson', on: true, ...tplSongSuoi },
      { id: 'gl-hochua', name: 'Hồ chứa', file: 'ho_chua.geojson', on: true, kind: 'point',
        point: (f, latlng) => dot('#0284c7', radiusByVolume(f.properties.w_toan_bo_trieu_m3))(f, latlng),
        popup: (p) => buildPopup(p.ten, p, [
          ['vi_tri_hc', 'Vị trí'], ['nguon_nuoc', 'Nguồn nước'], ['he_thong_song', 'Hệ thống sông'],
          ['w_toan_bo_trieu_m3', 'Dung tích toàn bộ', 'triệu m³'], ['w_huu_ich_trieu_m3', 'Dung tích hữu ích', 'triệu m³'],
          ['dt_mat_nuoc_ha', 'Diện tích mặt nước', 'ha'], ['h_nguong_tran_m', 'Cao trình ngưỡng tràn', 'm'],
          ['muc_dich', 'Mục đích'], ['don_vi_quan_ly', 'Đơn vị quản lý']
        ]),
        legend: [['Hồ chứa (cỡ theo dung tích)', '#0284c7']] },
      { id: 'gl-hksl', name: 'Hồ không được san lấp', file: 'ao_ho_khong_san_lap.geojson', on: false, kind: 'point',
        point: (f, latlng) => dot('#38bdf8', radiusByVolume(f.properties.w_toan_bo_trieu_m3))(f, latlng),
        popup: (p) => buildPopup(p.ten, p, [
          ['vi_tri_hc', 'Vị trí'], ['nguon_nuoc', 'Nguồn nước'], ['w_toan_bo_trieu_m3', 'Dung tích toàn bộ', 'triệu m³'],
          ['dt_mat_nuoc_ha', 'Diện tích mặt nước', 'ha'], ['muc_dich', 'Mục đích']
        ]),
        legend: [['Hồ không được san lấp', '#38bdf8']] },
      { id: 'gl-matnuoc', name: 'Ao, hồ, đầm (Bình Định cũ)', file: 'mat_nuoc.geojson', on: false, ...tplMatNuoc },
      { id: 'gl-quantrac', name: 'Trạm quan trắc nước mặt', file: 'quan_trac.geojson', on: true, ...tplQuanTrac },
      { id: 'gl-ndd', name: 'Quan trắc nước dưới đất', file: 'quan_trac_ndd.geojson', on: false, ...tplQuanTracNDD },
      { id: 'gl-khaithac', name: 'Công trình khai thác', file: 'khai_thac.geojson', on: false, ...tplKhaiThac },
      { id: 'gl-xathai', name: 'Điểm xả thải', file: 'xa_thai.geojson', on: false, ...tplXaThai }
    ]
  },
  {
    title: 'Đắk Lắk - ranh giới hành chính', dir: 'daklak', open: false,
    layers: [
      { id: 'dl-tinh', essential: true, name: 'Ranh giới tỉnh', file: 'ranh_gioi_tinh.geojson', on: true, ...tplRanhGioiTinh },
      { id: 'dl-xa', name: 'Ranh giới xã/phường', file: 'ranh_gioi_xa.geojson', on: false, ...tplRanhGioiXa }
    ]
  },
  {
    title: 'Quảng Ngãi - ranh giới hành chính', dir: 'quangngai', open: false,
    layers: [
      { id: 'qn-tinh', essential: true, name: 'Ranh giới tỉnh', file: 'ranh_gioi_tinh.geojson', on: true, ...tplRanhGioiTinh },
      { id: 'qn-xa', name: 'Ranh giới xã/phường', file: 'ranh_gioi_xa.geojson', on: false, ...tplRanhGioiXa }
    ]
  },
  {
    title: 'Bình Định cũ - bản đồ TNN 1:50.000', dir: 'tnn', open: false,
    layers: [
      { id: 'bd-luuvuc', name: 'Lưu vực sông', file: 'LuuVucSong.geojson', on: false, kind: 'line', outline: true,
        style: () => ({ color: '#0f766e', weight: 2, fill: false, dashArray: '6 4' }),
        popup: (p) => buildPopup(p.tenLuuVucSong, p, [['loaiLuuVucSong', 'Loại'], ['maLVSLon', 'Thuộc lưu vực lớn'], ['dienTichLuuVuc', 'Diện tích', 'km²']]) },
      { id: 'bd-song', name: 'Sông suối (đường)', file: 'SongSuoi.geojson', on: false, kind: 'line',
        style: () => ({ color: '#2563eb', weight: 1.2 }),
        popup: (p) => buildPopup(p.tenSong || 'Sông suối', p, [['maLuuVucSong', 'Lưu vực'], ['chieuDai', 'Chiều dài', 'km'], ['tenXaDau', 'Xã đầu nguồn'], ['tenXaCuoi', 'Xã cuối nguồn']]) },
      { id: 'bd-songvung', name: 'Sông suối (vùng)', file: 'SongSuoi_Vung.geojson', on: false, kind: 'poly',
        style: () => polyStyle('#3b82f6', '#1d4ed8', 0.6),
        popup: (p) => buildPopup(p.tenSong || 'Sông suối 2 nét', p, [['maLuuVucSong', 'Lưu vực'], ['dienTich', 'Diện tích', 'km²']]) },
      { id: 'bd-hoao', name: 'Hồ, ao, đầm phá', file: 'HoAoDamPha.geojson', on: false, kind: 'point',
        point: (f, latlng) => dot('#0284c7', radiusByVolume(f.properties.dungTichToanBo))(f, latlng),
        popup: (p) => {
          const mucDich = (p.dsMucDich || '').split(';').filter(Boolean).map(m => MUC_DICH_HO[m] || m).join(', ');
          return buildPopup(p.tenHoAoDamPha, { ...p, mucDich }, [
            ['tenXa', 'Xã/Phường'], ['tenLVS', 'Lưu vực'], ['dungTichToanBo', 'Dung tích toàn bộ', 'triệu m³'],
            ['dungTichHuuIch', 'Dung tích hữu ích', 'triệu m³'], ['dienTichMatNuoc', 'Diện tích mặt nước', 'km²'],
            ['mucDich', 'Mục đích'], ['donviQuanly', 'Đơn vị quản lý']
          ]);
        },
        legend: [['Hồ chứa (cỡ theo dung tích)', '#0284c7']] },
      { id: 'bd-tram', name: 'Trạm quan trắc', file: 'ThongTinChung_TramQuanTrac.geojson', on: false, kind: 'point',
        point: (f, latlng) => dot(f.properties.loaiTram === 'TV_QuocGia' ? '#7c3aed' : '#db2777', 6)(f, latlng),
        popup: (p) => buildPopup(`Trạm ${p.tenTram}`, p, [
          ['loaiTram', 'Loại trạm'], ['yeuToQuanTrac', 'Yếu tố (H: mực nước, Q: lưu lượng)'], ['tenXa', 'Xã/Phường'],
          ['kyHieuTCN', 'Tầng chứa nước'], ['hMax', 'H max', 'm'], ['hMin', 'H min', 'm'], ['hTB', 'H trung bình', 'm'],
          ['qMax', 'Q max', 'm³/s'], ['qTB', 'Q trung bình', 'm³/s'], ['tds', 'TDS', 'g/l']
        ]),
        legend: [['Trạm thủy văn quốc gia', '#7c3aed'], ['Trạm quan trắc nước dưới đất', '#db2777']] },
      { id: 'bd-hanche', name: 'Vùng hạn chế khai thác NDD', file: 'VungHanCheNDD.geojson', on: false, kind: 'poly',
        style: (f) => polyStyle(COLORS_HAN_CHE[f.properties.loaiVung] || '#999', COLORS_HAN_CHE[f.properties.loaiVung] || '#999', 0.2),
        popup: (p) => buildPopup(p.tenVungHanChe, p, [['loaiVung', 'Loại vùng'], ['dienTichVungHC', 'Diện tích', 'km²'], ['dsTenXa', 'Các xã']]),
        legend: Object.entries(COLORS_HAN_CHE) },
      { id: 'bd-nhiemman', name: 'Vùng nhiễm mặn NDD', file: 'DieuTraDanhGiaNhiemManNDD.geojson', on: false, kind: 'poly',
        style: () => polyStyle('#f43f5e', '#be123c', 0.4),
        popup: (p) => buildPopup('Vùng nhiễm mặn', p, [['mucDoNhiemMan', 'Mức độ'], ['kyHieuTCN', 'Tầng chứa nước'], ['dienTich', 'Diện tích', 'km²']]),
        legend: [['Nhiễm mặn (M > 1,5 g/l)', '#f43f5e']] },
      { id: 'bd-onhiem', name: 'Vùng ô nhiễm NDD', file: 'DieuTraDanhGiaONhiemNDD.geojson', on: false, kind: 'poly',
        style: (f) => polyStyle(COLORS_O_NHIEM[f.properties.mucDoONhiem] || '#999'),
        popup: (p) => buildPopup('Vùng ô nhiễm nước dưới đất', p, [['mucDoONhiem', 'Chỉ tiêu'], ['kyHieuTCN', 'Tầng chứa nước'], ['dienTich', 'Diện tích', 'km²']]),
        legend: Object.entries(COLORS_O_NHIEM) },
      { id: 'bd-chatluong', name: 'Chất lượng NDD (tổng khoáng hóa)', file: 'DieuTraDanhGiaChatLuongNDD.geojson', on: false, kind: 'poly',
        style: (f) => polyStyle(COLORS_KHOANG_HOA[capKhoangHoa(f.properties)] || '#cbd5e1', '#64748b', 0.5),
        popup: (p) => buildPopup('Chất lượng nước dưới đất', p, [['phanCapM', 'Phân cấp M'], ['kyHieuTCN', 'Tầng chứa nước'], ['dienTich', 'Diện tích', 'km²']]),
        legend: Object.entries(COLORS_KHOANG_HOA) },
      { id: 'bd-truluong', name: 'Trữ lượng NDD', file: 'DieuTraDanhGiaTruLuongNDD.geojson', on: false, kind: 'poly',
        style: (f) => polyStyle(COLORS_TRU_LUONG[f.properties.phanCapTL] || '#cbd5e1', '#475569', 0.5),
        popup: (p) => buildPopup(`Trữ lượng tầng ${p.kyHieuTCN || ''}`, p, [['phanCapTL', 'Phân cấp'], ['truLuongKT', 'Trữ lượng khai thác', 'm³/ngày'], ['dienTich', 'Diện tích', 'km²']]),
        legend: Object.entries(COLORS_TRU_LUONG) },
      { id: 'bd-tcn', name: 'Tầng chứa nước', file: 'TangChuaNuoc.geojson', on: false, kind: 'poly',
        style: (f) => polyStyle(COLORS_TCN[f.properties.kyHieuTCN] || '#cbd5e1', '#475569', 0.5),
        popup: (p) => buildPopup(p.tenTangChuaNuoc, p, [
          ['kyHieuTCN', 'Ký hiệu'], ['chieuSauPhanBoTu', 'Chiều sâu phân bố từ', 'm'], ['chieuSauPhanBoDen', 'đến', 'm'],
          ['heSoTham', 'Hệ số thấm', 'm/ngày'], ['mnTinhTB', 'Mực nước tĩnh TB', 'm'], ['tdsTB', 'TDS trung bình', 'g/l']
        ]),
        legend: Object.entries(COLORS_TCN) },
      { id: 'bd-gieng', name: 'Công trình khai thác NDD', file: 'KTNDD_GK.geojson', extraFile: 'KTNDD_GD.geojson', on: false, kind: 'point',
        point: dot('#94a3b8', 3, '#334155'),
        popup: (p) => buildPopup(p.tenCongTrinh || p.maCongTrinh, p, [
          ['toChucCaNhan', 'Tổ chức/cá nhân'], ['tenXa', 'Xã/Phường'], ['tenTangChuaNuoc', 'Tầng chứa nước'],
          ['luuLuongKhaiThac', 'Lưu lượng khai thác', 'm³/ngày'], ['chieuSauGiengKhoan', 'Chiều sâu giếng', 'm'], ['mnTinh', 'Mực nước tĩnh', 'm']
        ]),
        legend: [['Giếng khoan / giếng đào', '#94a3b8']] },
      { id: 'bd-lokhoan', name: 'Lỗ khoan địa tầng', file: 'ThongTinDiaTangLoKhoan.geojson', on: false, kind: 'point', point: dot('#92400e', 4),
        popup: (p) => buildPopup(`Lỗ khoan ${p.tenDiem || p.maLoKhoan}`, p, [
          ['tenXa', 'Xã/Phường'], ['doSauKhoan', 'Độ sâu khoan', 'm'], ['kyHieuTCN', 'Tầng chứa nước'],
          ['mnTinh', 'Mực nước tĩnh', 'm'], ['luuLuong', 'Lưu lượng', 'l/s'], ['tds', 'TDS', 'g/l']
        ]),
        legend: [['Lỗ khoan', '#92400e']] }
    ]
  }
];

// ---------------------------------------------------------------------------
// 5. Tải và hiển thị
// ---------------------------------------------------------------------------

const loadedLayers = {}; // id -> L.geoJSON đã tải

// Tất cả lớp vector được vẽ chung trên một canvas (preferCanvas) để thao tác bấm
// luôn tới đúng đối tượng. Thứ tự vẽ được sắp lại mỗi khi bật lớp:
// xã cảnh báo dưới cùng -> vùng -> đường -> điểm trên cùng.
function reorderLayers() {
  const allCfg = LAYER_GROUPS.flatMap(g => g.layers);
  const onMap = (kind) => allCfg.filter(c => c.kind === kind && loadedLayers[c.id] && map.hasLayer(loadedLayers[c.id]));
  onMap('poly').forEach(c => loadedLayers[c.id].bringToBack());
  if (typeof communesLayer !== 'undefined' && communesLayer && map.hasLayer(layers.communes)) communesLayer.bringToBack();
  onMap('line').forEach(c => loadedLayers[c.id].bringToFront());
  onMap('point').forEach(c => loadedLayers[c.id].bringToFront());
}

async function fetchGeoJSON(dir, file) {
  const res = await fetch(`data/${dir}/${file}`);
  if (!res.ok) throw new Error(`Không tải được data/${dir}/${file}`);
  return res.json();
}

async function loadLayer(cfg, dir) {
  if (loadedLayers[cfg.id]) return loadedLayers[cfg.id];
  let data = await fetchGeoJSON(dir, cfg.file);
  // Lớp chỉ vẽ ranh giới: đổi vùng thành đường viền, để chạm vào bên trong vùng
  // không bị lớp này 'bắt' mất (canvas coi cả lòng vùng là vùng bấm)
  if (cfg.outline) {
    data = turf.featureCollection(data.features.filter(f => f.geometry).flatMap(f => {
      const line = turf.polygonToLine(f);
      return line.type === 'FeatureCollection' ? line.features : [line];
    }));
  }
  if (cfg.extraFile) data.features.push(...(await fetchGeoJSON(dir, cfg.extraFile)).features);

  const layer = L.geoJSON(data, {
    filter: (f) => f.geometry !== null, // bỏ đối tượng không có tọa độ
    style: cfg.style,
    pointToLayer: cfg.point,
    onEachFeature: (f, l) => l.bindPopup(cfg.popup(f.properties || {}), POPUP_OPTIONS)
  });
  loadedLayers[cfg.id] = layer;
  return layer;
}

// Vẽ chú giải cho các lớp đang bật
function renderLegend() {
  const html = LAYER_GROUPS.flatMap(g => g.layers.map(cfg => ({ g, cfg })))
    .filter(({ cfg }) => cfg.legend && loadedLayers[cfg.id] && map.hasLayer(loadedLayers[cfg.id]))
    .map(({ g, cfg }) => `<div class="legend-title">${cfg.name} <span class="legend-group">(${g.title.split(' - ')[0]})</span></div>` +
      cfg.legend.map(([label, color]) => `<div class="legend-row"><i style="background:${color}"></i>${label}</div>`).join(''))
    .join('');
  document.getElementById('data-legend').innerHTML = html;
}

// Tạo một ô chọn lớp
function createLayerCheckbox(cfg, dir) {
  const label = document.createElement('label');
  const sampleTag = cfg.sample ? ' <span class="demo-tag">dữ liệu mẫu</span>' : '';
  // Mọi thiết bị chỉ bật sẵn lớp thiết yếu (ranh giới tỉnh): bản đồ mặc định chỉ hiện 3 lớp cảnh báo,
  // các lớp tài nguyên nước còn lại người dùng tích chọn mới hiện (cũng đỡ tốn dữ liệu di động)
  const startOn = cfg.on && cfg.essential;
  label.innerHTML = `<input type="checkbox" ${startOn ? 'checked' : ''} /> <span>${cfg.name}${sampleTag} <span class="loading hidden">(đang tải...)</span></span>`;
  const chk = label.querySelector('input');
  const loadingTag = label.querySelector('.loading');

  chk.addEventListener('change', async () => {
    if (!chk.checked) {
      if (loadedLayers[cfg.id]) map.removeLayer(loadedLayers[cfg.id]);
      renderLegend();
      return;
    }
    loadingTag.classList.remove('hidden');
    try {
      const layer = await loadLayer(cfg, dir);
      if (chk.checked) layer.addTo(map); // người dùng có thể đã tắt trong lúc đang tải
      reorderLayers();
    } catch (err) {
      console.warn(err.message);
      chk.checked = false;
    }
    loadingTag.classList.add('hidden');
    renderLegend();
  });

  if (startOn) chk.dispatchEvent(new Event('change'));
  return label;
}

// Tạo các nhóm lớp (có thể thu gọn) trong bảng điều khiển
// Bản đăng trên GitHub Pages là bản công khai: chỉ có các lớp đánh dấu public: true
// (các tệp dữ liệu khác bị loại khỏi repo bằng .gitignore). Chạy trên máy cá nhân thì hiện đủ.
const CHE_DO_CONG_KHAI = location.hostname.endsWith('github.io');

function initDataPanel() {
  const box = document.getElementById('data-layer-list');

  if (CHE_DO_CONG_KHAI) {
    // Danh sách phẳng, không chia nhóm tỉnh
    box.closest('.panel-section').querySelector('h3').textContent = 'Lịch sử thiên tai (Khánh Hòa)';
    LAYER_GROUPS.forEach(group => group.layers
      .filter(cfg => cfg.public)
      .forEach(cfg => box.appendChild(createLayerCheckbox(cfg, group.dir))));
    return;
  }

  LAYER_GROUPS.forEach(group => {
    const details = document.createElement('details');
    details.className = 'layer-group';
    details.open = group.open && !IS_MOBILE; // điện thoại: thu gọn hết cho ngắn
    details.innerHTML = `<summary>${group.title}</summary>`;
    group.layers.forEach(cfg => details.appendChild(createLayerCheckbox(cfg, group.dir)));
    box.appendChild(details);
  });
}

initDataPanel();
