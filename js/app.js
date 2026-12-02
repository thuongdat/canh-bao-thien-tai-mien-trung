// ============================================================================
// WebGIS Cảnh báo lũ lụt & sạt lở miền Trung - logic phía trình duyệt
// ============================================================================

// Màn hình nhỏ (điện thoại): dùng để chọn bố cục, số lớp bật sẵn và kích thước popup
const IS_MOBILE = window.matchMedia('(max-width: 767px)').matches;

// ---- Khởi tạo bản đồ nền ----
// Vẽ mọi lớp vector trên một canvas chung để hiển thị mượt vài nghìn đối tượng.
// tolerance: nới vùng nhận chạm quanh điểm/đường để bấm bằng ngón tay dễ trúng.
const map = L.map('map', {
  zoomControl: false,
  renderer: L.canvas({ tolerance: IS_MOBILE ? 10 : 3 })
});
// Khung nhìn ban đầu bao trọn 4 tỉnh Quảng Ngãi, Gia Lai, Đắk Lắk, Khánh Hòa (phần đất liền)
map.fitBounds([[11.3, 107.3], [15.45, 109.5]]);
// Điện thoại phóng to bằng hai ngón tay nên không cần nút +/-
if (!IS_MOBILE) L.control.zoom({ position: 'topright' }).addTo(map);

// Tùy chọn popup chung: hẹp hơn trên điện thoại, tự cuộn tránh thanh tiêu đề và ngăn kéo
const POPUP_OPTIONS = {
  maxWidth: IS_MOBILE ? 260 : 320,
  autoPanPaddingTopLeft: [10, 70],
  autoPanPaddingBottomRight: [70, IS_MOBILE ? 80 : 20]
};

// ---- Ngăn kéo bảng điều khiển (điện thoại) ----
const panel = document.getElementById('panel');
const panelHandle = document.getElementById('panel-handle');
function setPanelOpen(open) {
  panel.classList.toggle('open', open);
  panelHandle.setAttribute('aria-expanded', open);
}
panelHandle.addEventListener('click', () => {
  if (IS_MOBILE) setPanelOpen(!panel.classList.contains('open'));
});
// Chạm vào bản đồ thì thu gọn ngăn kéo để nhìn rõ bản đồ
map.on('click', () => { if (IS_MOBILE) setPanelOpen(false); });

// ---- Bản đồ nền: chọn bằng nút lớp ở góc phải trên ----
// Đặt trong pane riêng nằm DƯỚI tilePane để khi đổi nền không che raster ngập / LSI
map.createPane('nen').style.zIndex = 150;
const NGUON_DU_LIEU = ' | TNN 1:50.000 & GEE';
const nhanEsri = () => L.tileLayer(
  'https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}',
  { pane: 'nen', maxZoom: 19, maxNativeZoom: 18 });
const BAN_DO_NEN = {
  'Đường phố': L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    pane: 'nen', maxZoom: 19, attribution: '© OpenStreetMap' + NGUON_DU_LIEU }),
  'Vệ tinh': L.layerGroup([
    L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
      pane: 'nen', maxZoom: 19, maxNativeZoom: 18, attribution: 'Ảnh vệ tinh © Esri, Maxar, Earthstar Geographics' + NGUON_DU_LIEU }),
    nhanEsri()
  ]),
  'Địa hình': L.tileLayer('https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', {
    pane: 'nen', maxZoom: 19, maxNativeZoom: 17, attribution: '© OpenStreetMap, SRTM | © OpenTopoMap (CC-BY-SA)' + NGUON_DU_LIEU }),
  'Địa hình bóng đổ': L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}', {
    pane: 'nen', maxZoom: 19, maxNativeZoom: 18, attribution: '© Esri, HERE, Garmin, USGS' + NGUON_DU_LIEU }),
  'Nền sáng': L.tileLayer('https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png', {
    pane: 'nen', maxZoom: 19, subdomains: 'abcd', attribution: '© OpenStreetMap © CARTO' + NGUON_DU_LIEU })
};
// Nhớ lựa chọn của người dùng cho lần mở sau
const nenDaChon = localStorage.getItem('ban_do_nen');
(BAN_DO_NEN[nenDaChon] || BAN_DO_NEN['Đường phố']).addTo(map);
const chonNen = L.control.layers(BAN_DO_NEN, null, { position: 'topright', collapsed: true }).addTo(map);

// Độ mờ bản đồ nền: 0% = rõ nét, càng tăng nền càng nhạt để các lớp cảnh báo nổi rõ hơn
let doMoNen = Number(localStorage.getItem('do_mo_nen') || 0);
function apDoMoNen() {
  const datDoMo = (lop) => lop.setOpacity(1 - doMoNen / 100);
  Object.values(BAN_DO_NEN).forEach(nen => {
    // Lớp "Vệ tinh" là nhóm (ảnh + nhãn) nên đặt cho từng lớp con
    if (nen instanceof L.LayerGroup) nen.eachLayer(datDoMo); else datDoMo(nen);
  });
}
const hopDoMo = L.DomUtil.create('div', 'do-mo-nen');
hopDoMo.innerHTML = `<label>Độ mờ bản đồ nền: <b id="do-mo-nen-gt">${doMoNen}%</b></label>` +
  `<input type="range" id="do-mo-nen" min="0" max="90" step="10" value="${doMoNen}" />` +
  '<div class="ghi-chu-nho">Chỉ làm mờ bản đồ nền, các lớp chuyên môn giữ nguyên.</div>';
// Chỉ đổi độ mờ các lớp trong BAN_DO_NEN (pane "nen"); raster ngập, sạt lở, ranh giới xã... không bị ảnh hưởng
chonNen.getContainer().querySelector('.leaflet-control-layers-list').appendChild(hopDoMo);
L.DomEvent.disableClickPropagation(hopDoMo);
L.DomEvent.disableScrollPropagation(hopDoMo);
hopDoMo.querySelector('input').addEventListener('input', (e) => {
  doMoNen = Number(e.target.value);
  document.getElementById('do-mo-nen-gt').textContent = `${doMoNen}%`;
  localStorage.setItem('do_mo_nen', doMoNen);
  apDoMoNen();
});
apDoMoNen();
map.on('baselayerchange', (e) => localStorage.setItem('ban_do_nen', e.name));

// ---- Các lớp dữ liệu ----
const layers = {
  flood: null,
  ngapMua: null,
  ngapTinh: null,
  lsi: null,
  lsiTinh: null,
  communes: L.layerGroup().addTo(map),
  // Mặc định chỉ hiện 3 lớp: cảnh báo theo xã, lũ ngập theo mưa, sạt lở theo mưa.
  // Các lớp dưới đây chỉ hiện khi người dùng tích chọn (bindToggle)
  reservoirs: L.layerGroup(),
  shelters: L.layerGroup(),
  vungNgap: L.layerGroup(),
  // Ranh giới 4 tỉnh mới + nhãn tên tỉnh (bật sẵn)
  ranhTinh: L.layerGroup().addTo(map)
};

// Ký hiệu SVG (không cần tải ảnh): cờ theo màu cấp cảnh báo, nhà trú ẩn cho điểm sơ tán
function bieuTuongCo(mau) {
  return L.divIcon({
    className: 'ky-hieu', iconSize: [28, 34], iconAnchor: [4, 33], popupAnchor: [10, -30],
    html: `<svg width="28" height="34" viewBox="0 0 28 34"><rect x="2.5" y="1" width="3" height="32" rx="1.5" fill="#1f2937"/>` +
      `<path d="M5 2 H26 L21 9.5 L26 17 H5 Z" fill="${mau}" stroke="#1f2937" stroke-width="1.2"/></svg>`
  });
}
// Hồ chứa: thủy điện = tia sét vàng; hồ thủy lợi = sóng nước trên thân đập
const SVG_HO_CHUA = {
  thuy_dien: '<svg width="28" height="28" viewBox="0 0 28 28"><rect x="1" y="1" width="26" height="26" rx="6" fill="#0369a1" stroke="#fff" stroke-width="2"/>' +
    '<path d="M15.5 4 L8 15.5 H13 L11.5 24 L20 11.5 H15 Z" fill="#facc15" stroke="#713f12" stroke-width="0.8"/></svg>',
  thuy_loi: '<svg width="28" height="28" viewBox="0 0 28 28"><rect x="1" y="1" width="26" height="26" rx="6" fill="#0369a1" stroke="#fff" stroke-width="2"/>' +
    '<path d="M5 9.5 Q7.5 6.5 10 9.5 T15 9.5 T20 9.5 T23 9.5 M5 15 Q7.5 12 10 15 T15 15 T20 15 T23 15" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round"/>' +
    '<path d="M4.5 24 L7 19 H21 L23.5 24 Z" fill="#cbd5e1"/></svg>',
  // Nhà máy thủy điện: đảo màu (nền vàng, tia sét xanh đậm) để phân biệt với hồ
  nha_may: '<svg width="28" height="28" viewBox="0 0 28 28"><rect x="1" y="1" width="26" height="26" rx="6" fill="#facc15" stroke="#0369a1" stroke-width="2"/>' +
    '<path d="M15.5 4 L8 15.5 H13 L11.5 24 L20 11.5 H15 Z" fill="#0369a1"/></svg>',
  // Đập tràn xả lũ: thân đập xám có 3 cửa xả, nước chảy phía dưới
  dap_tran: '<svg width="28" height="28" viewBox="0 0 28 28"><rect x="1" y="1" width="26" height="26" rx="6" fill="#0369a1" stroke="#fff" stroke-width="2"/>' +
    '<path d="M4 7 H24 L21 21 H7 Z" fill="#e2e8f0"/><rect x="7.5" y="7" width="3" height="6" fill="#0369a1"/><rect x="12.5" y="7" width="3" height="6" fill="#0369a1"/><rect x="17.5" y="7" width="3" height="6" fill="#0369a1"/><path d="M9 23.5 Q11.5 21.5 14 23.5 T19 23.5" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round"/></svg>'
};
const TEN_LOAI_HO = { thuy_dien: 'Thủy điện', thuy_loi: 'Hồ thủy lợi', nha_may: 'Nhà máy thủy điện', dap_tran: 'Đập tràn xả lũ' };
// Hồ >= 100 triệu m³ vẽ to hơn (kích thước đã giảm 1/2 cho đỡ che bản đồ)
const bieuTuongHo = (loai, dungTich) => {
  const c = (loai === 'nha_may' || loai === 'dap_tran' || dungTich >= 100) ? 14 : 11;
  return L.divIcon({ className: 'ky-hieu', iconSize: [c, c], iconAnchor: [c / 2, c / 2], popupAnchor: [0, -c / 2],
                     html: SVG_HO_CHUA[loai] || SVG_HO_CHUA.thuy_loi });
};
const BIEU_TUONG_SO_TAN = L.divIcon({
  className: 'ky-hieu', iconSize: [28, 28], iconAnchor: [14, 14], popupAnchor: [0, -14],
  html: '<svg width="28" height="28" viewBox="0 0 28 28"><rect x="1" y="1" width="26" height="26" rx="6" fill="#16a34a" stroke="#fff" stroke-width="2"/>' +
    '<path d="M14 6 L22 13 H19.5 V21 H8.5 V13 H6 Z" fill="#fff"/><rect x="12" y="15.5" width="4" height="5.5" fill="#16a34a"/></svg>'
});

let sheltersData = null;
let communesData = null;
let communesLayer = null; // lớp GeoJSON các xã cảnh báo
let userMarker = null;
let routeLine = null;
let lastPosition = null; // Lưu tọa độ GPS gần nhất để gửi SMS

// Dữ liệu hồ chứa MINH HỌA (chưa kết nối nguồn vận hành thực tế)
// Kịch bản sóng lũ MINH HỌA theo từng nấc của thanh trượt
const floodScenarios = [
  { label: 'Hiện tại', text: 'Hồ Sông Ba Hạ: Đang mở <b>12 cửa xả</b> | Lưu lượng: <b>4.550 m³/s</b>' },
  { label: '+1h', text: 'Sau 1 giờ: sóng lũ tới hạ du Sông Ba, mực nước dự kiến <b>tăng 0,5 - 0,8 m</b>' },
  { label: '+3h', text: 'Sau 3 giờ: lũ lan tới vùng trũng Phú Hòa - Tuy Hòa, <b>nguy cơ ngập diện rộng</b>' },
  { label: '+6h', text: 'Sau 6 giờ: đỉnh lũ tại cửa Đà Rằng, <b>khuyến cáo sơ tán vùng ven sông</b>' }
];

// Màu và tên cấp cảnh báo theo xã
const ALERT_COLORS = { 1: '#22c55e', 2: '#eab308', 3: '#f97316', 4: '#dc2626' };
// Cấp 1 KHÔNG gọi là "an toàn": chỉ là vệ tinh chưa phát hiện (ảnh SAR vài ngày mới chụp lại, mưa vệ tinh trễ)
const ALERT_NAMES = { 1: 'Chưa phát hiện bất thường', 2: 'Chú ý', 3: 'Nguy hiểm', 4: 'Rất nguy hiểm' };
// Thông tin cập nhật (last_update.json), dùng để báo khi số liệu mưa bị trễ
let metaCapNhat = null;
// Trễ quá số giờ này thì báo (giống MUA_TRE_TOI_DA_GIO trong scripts/gee_commune_alerts.py)
const MUA_TRE_TOI_DA_GIO = 12;
// Số giờ trễ của mưa vệ tinh, tính ngay trên trình duyệt so với giờ hiện tại.
// Nhờ vậy dù GEE Bot ngừng chạy (dữ liệu không được làm mới) trang vẫn tự báo trễ.
let soGioMuaTre = 0;

// Đổi chuỗi "HH:MM dd/mm/yyyy" (giờ Việt Nam) thành đối tượng Date; sai định dạng trả null
function docGioVN(chuoi) {
  const m = /^(\d{1,2}):(\d{2}) (\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec((chuoi || '').trim());
  if (!m) return null;
  const [, gio, phut, ngay, thang, nam] = m;
  const pad = s => s.padStart(2, '0');
  return new Date(`${nam}-${pad(thang)}-${pad(ngay)}T${pad(gio)}:${phut}:00+07:00`);
}

function tinhSoGioMuaTre(meta) {
  const moc = docGioVN(meta.rain_until_vn);
  // Không đọc được mốc giờ thì dùng số giờ trễ do GEE Bot ghi lúc chạy
  if (!moc) return meta.rain_delay_hours || 0;
  return Math.max(0, Math.round((Date.now() - moc.getTime()) / 3600000));
}

const muaBiTre = () => soGioMuaTre > MUA_TRE_TOI_DA_GIO;
const canhBaoMuaTre = () => (metaCapNhat && muaBiTre())
  ? `Lưu ý: mưa vệ tinh mới có tới ${metaCapNhat.rain_until_vn} (trễ khoảng ${soGioMuaTre} giờ), ` +
    'mưa lớn gần đây có thể chưa được tính. Luôn theo dõi thông báo của chính quyền địa phương.'
  : '';

// Hiện nhãn "Mưa trễ ... giờ" trên thanh tiêu đề và dải cảnh báo trên bản đồ
function hienCanhBaoMuaTre() {
  const nhan = document.getElementById('rain-stale');
  const dai = document.getElementById('stale-banner');
  if (!muaBiTre()) { nhan.classList.add('hidden'); dai.classList.add('hidden'); return; }
  // Trễ quá 2 ngày: đổi sang màu đỏ cho nổi bật
  const rat_tre = soGioMuaTre > 48;
  nhan.textContent = `Mưa trễ ${soGioMuaTre} giờ`;
  nhan.className = 'badge stale' + (rat_tre ? ' very' : '');
  dai.className = 'stale-banner' + (rat_tre ? ' very' : '');
  document.getElementById('stale-banner-text').textContent = canhBaoMuaTre();
  // Người dùng đã đóng dải cảnh báo cho mốc dữ liệu này thì không hiện lại; có mốc mới thì hiện lại
  if (sessionStorage.getItem('dong-canh-bao-mua') === metaCapNhat.rain_until_vn) dai.classList.add('hidden');
}

// Popup tự lùi xuống, chừa khoảng trên cùng để không bị dải cảnh báo mưa trễ che mất phần đầu
L.Popup.mergeOptions({ autoPanPaddingTopLeft: L.point(10, 100) });

document.getElementById('stale-banner-close').addEventListener('click', () => {
  document.getElementById('stale-banner').classList.add('hidden');
  if (metaCapNhat) sessionStorage.setItem('dong-canh-bao-mua', metaCapNhat.rain_until_vn);
});
// Bấm nhãn trên thanh tiêu đề để mở lại dải cảnh báo
document.getElementById('rain-stale').addEventListener('click', () => {
  document.getElementById('stale-banner').classList.remove('hidden');
  sessionStorage.removeItem('dong-canh-bao-mua');
});

// Nội dung popup của một xã
function communePopup(p) {
  const so = (v, unit) => (v === null || v === undefined) ? '-' : `${Number(v).toLocaleString('vi-VN', { maximumFractionDigits: 1 })} ${unit}`;
  const level = p.alert_level;
  const head = level
    ? `<div class="alert-chip" style="background:${ALERT_COLORS[level]}">Cấp ${level}/4 - ${ALERT_NAMES[level]}</div><i>${p.ly_do || ''}</i>`
    : '<div class="alert-chip" style="background:#94a3b8">Chưa có dữ liệu cảnh báo</div>';
  const lichSu = [
    p.so_vet_lu ? `${p.so_vet_lu} vết lũ (cao nhất ${so(p.vet_lu_max_m, 'm')})` : null,
    p.so_diem_sat_lo ? `${p.so_diem_sat_lo} điểm sạt lở bờ sông` : null
  ].filter(Boolean).join(', ') || 'chưa ghi nhận';
  return `<b>${p.ten_xa}</b> (${(p.tinh || '').replace('Tỉnh ', '')})${head}<br/>` +
    `• Cấp mưa kích hoạt sạt lở: <b>${p.cap_mua_sat_lo ? p.cap_mua_sat_lo + '/4' : '-'}</b>` +
    ` | gây lũ, ngập: <b>${p.cap_mua_lu ? p.cap_mua_lu + '/4' : '-'}</b><br/>` +
    `• Mưa 1 / 3 / 6 giờ lớn nhất: <b>${so(p.rain_1h_max_mm, 'mm')}</b> / <b>${so(p.rain_3h_max_mm, 'mm')}</b>` +
    ` / <b>${so(p.rain_6h_max_mm, 'mm')}</b><br/>` +
    `• Mưa 24 giờ: <b>${so(p.rain_24h_mm, 'mm')}</b> | 72 giờ: <b>${so(p.rain_72h_mm, 'mm')}</b> | 7 ngày: <b>${so(p.rain_7d_mm, 'mm')}</b><br/>` +
    `• Mưa lưu vực thượng nguồn 24 giờ / 72 giờ: <b>${so(p.basin_rain_24h_mm, 'mm')}</b> / <b>${so(p.basin_rain_72h_mm, 'mm')}</b><br/>` +
    `• Độ ẩm đất: <b>${p.soil_wetness == null ? '-' : Math.round(p.soil_wetness * 100) + '% bão hòa'}</b><br/>` +
    `• Mặt nước mới (SAR): <b>${so(p.flood_ha, 'ha')}</b> | đất trũng ven sông: <b>${so(p.low_ha, 'ha')}</b><br/>` +
    `• Đất dốc ≥ 25°: <b>${so(p.steep_ha, 'ha')}</b><br/>` +
    `• Lịch sử: ${lichSu}<br/>` +
    `• Hồ chứa trong xã: ${p.so_ho_chua || 0} hồ, ${so(p.dung_tich_ho_trieu_m3, 'triệu m³')}<br/>` +
    `• Dân số: ${so(p.dan_so, 'người')}` +
    (muaBiTre() ? `<div class="popup-stale">${canhBaoMuaTre()}</div>` : '');
}

// Hàm hiển thị thông báo trong hộp kết quả (thay cho alert để không chặn giao diện)
function showSafetyMessage(html, isDanger) {
  const box = document.getElementById('safety-result');
  box.innerHTML = html;
  box.className = 'safety-box ' + (isDanger ? 'danger' : 'safe');
  // Trên điện thoại mở ngăn kéo và cuộn lên đầu để người dùng thấy kết quả ngay
  if (IS_MOBILE) {
    setPanelOpen(true);
    document.getElementById('panel-body').scrollTop = 0;
  }
}

// Dòng tóm tắt trên tay kéo: số xã theo cấp cảnh báo cao nhất đang có
function updateAlertSummary() {
  const el = document.getElementById('alert-summary');
  if (!communesData) { el.textContent = 'Chưa có dữ liệu cảnh báo'; return; }
  const levels = communesData.features.map(f => f.properties.alert_level).filter(Boolean);
  if (!levels.length) { el.textContent = 'Chưa có dữ liệu cảnh báo'; return; }
  const maxLevel = Math.max(...levels);
  const count = levels.filter(l => l === maxLevel).length;
  el.innerHTML = maxLevel === 1
    ? `<i style="background:${ALERT_COLORS[1]}"></i>Vệ tinh chưa phát hiện ngập, mưa lớn - vẫn theo dõi thông báo địa phương`
    : `<i style="background:${ALERT_COLORS[maxLevel]}"></i>${count} xã cấp ${maxLevel} - ${ALERT_NAMES[maxLevel]}`;
}

// Bay tới xã có cấp cảnh báo cao nhất khi bấm vào dòng tóm tắt (máy tính) hoặc nút trong ngăn kéo
function zoomToWorstCommune() {
  if (!communesLayer) return;
  let worst = null;
  communesLayer.eachLayer(l => {
    if (!worst || (l.feature.properties.alert_level || 0) > (worst.feature.properties.alert_level || 0)) worst = l;
  });
  if (worst && worst.feature.properties.alert_level >= 2) {
    map.fitBounds(worst.getBounds(), { maxZoom: 12 });
    worst.openPopup();
  }
}

// Tải một lớp raster COG; trả về null nếu tệp chưa tồn tại
async function loadCOGLayer(url, colorMapFn, opacity = 0.75) {
  try {
    // georaster đọc COG trong Web Worker: phải dùng đường dẫn tuyệt đối, đường dẫn tương đối sẽ treo.
    // Chỉ tải phần đầu tệp, sau đó mỗi lần xem chỉ đọc vài ô ảnh cần thiết (HTTP Range).
    const georaster = await parseGeoraster(new URL(url, location.href).href);
    return new GeoRasterLayer({ georaster, opacity, resolution: 128, pixelValuesToColorFn: colorMapFn });
  } catch (err) {
    console.warn(`Chưa có dữ liệu COG tại ${url}`);
    return null;
  }
}

async function initDataLayers() {
  // Thời điểm cập nhật dữ liệu do GEE Bot ghi ra
  try {
    const meta = await (await fetch('data/last_update.json')).json();
    metaCapNhat = meta;
    soGioMuaTre = tinhSoGioMuaTre(meta);
    hienCanhBaoMuaTre();
    // Trang để mở lâu thì số giờ trễ tăng dần: tính lại mỗi 10 phút
    setInterval(() => { soGioMuaTre = tinhSoGioMuaTre(meta); hienCanhBaoMuaTre(); }, 10 * 60 * 1000);
    const tag = document.getElementById('last-update');
    tag.textContent = `Cập nhật: ${meta.updated_at_vn}`;
    tag.title = `Mưa (${meta.rain_source}) tới ${meta.rain_until_vn}\nẢnh SAR: ${(meta.sar_dates || []).join(', ')}\n${meta.note || ''}`;
    // Ghi chú nguồn dữ liệu ở cuối ngăn kéo (điện thoại không có tooltip khi rê chuột)
    document.getElementById('data-note').innerHTML =
      `Mưa: ${meta.rain_source}, tính tới ${meta.rain_until_vn}.<br/>Ảnh SAR: ${(meta.sar_dates || []).join(', ')}.<br/>` +
      (meta.soil_source ? `Độ ẩm đất: ${meta.soil_source}, tới ${meta.soil_until_vn}.<br/>` : '') + `${meta.note || ''}` +
      (muaBiTre() ? `<br/><b style="color:#b91c1c">${canhBaoMuaTre()}</b>` : '');
  } catch (e) {
    document.getElementById('last-update').textContent = 'Chờ chạy GEE Bot';
  }

  // Khung cảnh báo theo xã: ưu tiên tệp đã có cấp cảnh báo (do GEE tính);
  // nếu chưa có thì dùng khung xã gốc, các xã hiển thị màu xám "chưa có dữ liệu"
  try {
    let res = await fetch('data/commune_alerts.geojson');
    if (!res.ok) res = await fetch('data/communes_frame.geojson');
    communesData = await res.json();
    communesLayer = L.geoJSON(communesData, {
      style: (f) => {
        const level = f.properties.alert_level;
        const color = ALERT_COLORS[level] || '#94a3b8';
        // Ranh giới xã: đen, nét gạch chấm. Màu tô theo cấp cảnh báo, cấp cao tô đậm dần
        return { color: '#000', weight: level >= 2 ? 1.5 : 1, dashArray: '8 3 2 3', opacity: 0.8,
                 fillColor: color, fillOpacity: level >= 2 ? 0.15 + 0.1 * level : 0.03 };
      },
      onEachFeature: (f, l) => l.bindPopup(communePopup(f.properties), POPUP_OPTIONS)
    }).addTo(layers.communes);
    communesLayer.bringToBack(); // xã nằm dưới cùng để không che các lớp khác
  } catch (e) {
    console.warn('Chưa có khung xã cảnh báo');
  }
  updateAlertSummary();

  // Ranh giới 4 tỉnh MỚI sau sáp nhập 2025 (gộp từ ranh xã, scripts/tao_ranh_tinh_tu_xa.py) + nhãn tên tỉnh
  try {
    const tinh = await (await fetch('data/ranh_gioi_tinh_moi.geojson')).json();
    const so = (v, dv) => `${Number(v).toLocaleString('vi-VN')} ${dv}`;
    L.geoJSON(tinh, {
      style: () => ({ color: '#111827', weight: 2.5, fill: false }),
      onEachFeature: (f, l) => l.bindPopup(`<b>${f.properties.ten}</b><br/>` +
        `Diện tích: ${so(f.properties.dien_tich_km2, 'km²')}<br/>Dân số: ${so(f.properties.dan_so, 'người')}`, POPUP_OPTIONS)
    }).addTo(layers.ranhTinh);
    tinh.features.forEach(f => {
      const ten = f.properties.ten.replace('Tỉnh ', '').toUpperCase();
      L.marker([f.properties.nhan_lat, f.properties.nhan_lon], {
        interactive: false, keyboard: false,
        icon: L.divIcon({ className: 'nhan-tinh', html: ten, iconSize: [140, 18], iconAnchor: [70, 9] })
      }).addTo(layers.ranhTinh);
    });
  } catch (e) {
    console.warn('Chưa có tệp ranh giới tỉnh mới');
  }

  // Vùng cảnh báo lũ, ngập: khoanh viền xám nét đứt mảnh, cắm cờ theo màu cấp ở tâm vùng (tệp nhỏ, tải trước raster)
  try {
    const res = await fetch('data/flood_zones.geojson');
    if (res.ok) {
      const vung = await res.json();
      L.geoJSON(vung, {
        style: () => ({ color: '#6b7280', weight: 1.2, dashArray: '5 4', fill: false })
      }).addTo(layers.vungNgap);
      vung.features.forEach(f => {
        const p = f.properties;
        L.marker([p.co_lat, p.co_lon], { icon: bieuTuongCo(ALERT_COLORS[p.cap]), zIndexOffset: 500 })
          .bindPopup(`<b>Vùng cảnh báo lũ, ngập</b><div class="alert-chip" style="background:${ALERT_COLORS[p.cap]}">` +
            `Cấp ${p.cap}/4 - ${ALERT_NAMES[p.cap]}</div>` +
            `• Diện tích có nguy cơ: <b>${Number(p.dien_tich_nguy_co_ha).toLocaleString('vi-VN')} ha</b><br/>` +
            `• Đã thấy ngập trên ảnh SAR: <b>${Number(p.da_thay_ngap_ha).toLocaleString('vi-VN')} ha</b><br/>` +
            `• Các xã: ${p.cac_xa || '-'}`, POPUP_OPTIONS)
          .addTo(layers.vungNgap);
      });
      document.getElementById('so-vung-ngap').textContent = vung.features.length
        ? `(${vung.features.length} vùng)` : '(hiện không có vùng nào)';
    }
  } catch (e) {
    console.warn('Chưa có tệp vùng cảnh báo lũ');
  }

  // Raster COG nặng: tải SAU khung xã để người dùng điện thoại thấy cảnh báo trước
  // Nguy cơ lũ, ngập theo mưa (xanh lam đậm dần): 2 = trung bình, 3 = cao, 4 = rất cao (1 = thấp, không vẽ).
  // Tải trước lớp SAR để ngập đã quan sát được nằm trên.
  const mauNgapMua = (v) => {
    if (v[0] === 2) return 'rgba(96, 165, 250, 0.55)';
    if (v[0] === 3) return 'rgba(30, 64, 175, 0.75)';
    if (v[0] === 4) return 'rgba(23, 37, 84, 0.85)';
    return null;
  };
  layers.ngapMua = await loadCOGLayer('data/flood_rain.cog.tif', mauNgapMua, 0.75);
  if (layers.ngapMua && document.getElementById('chk-ngap-mua').checked) layers.ngapMua.addTo(map);
  // Độ nhạy ngập (tĩnh) màu xanh da trời: nhạt = trung bình, đậm = rất cao
  const mauNgapTinh = (v) => {
    if (v[0] === 2) return 'rgba(186, 230, 253, 0.6)';
    if (v[0] === 3) return 'rgba(56, 189, 248, 0.7)';
    if (v[0] === 4) return 'rgba(2, 132, 199, 0.8)';
    return null;
  };
  layers.ngapTinh = await loadCOGLayer('data/flood_susceptibility.cog.tif', mauNgapTinh, 0.75);
  if (layers.ngapTinh && document.getElementById('chk-ngap-tinh').checked) layers.ngapTinh.addTo(map);

  // Lớp ngập lụt Sentinel-1: 1 = ngập (nước mới xuất hiện ngoài sông suối, ao hồ); 2 = mã cũ, giữ để tương thích
  layers.flood = await loadCOGLayer('data/sar_flood.cog.tif', (v) => {
    if (v[0] === 1) return 'rgba(6, 182, 212, 0.9)';   // xanh lục lam, tách bạch với lớp lũ theo mưa xanh lam đậm
    if (v[0] === 2) return 'rgba(56, 189, 248, 0.45)';
    return null;
  }, 0.85);
  if (layers.flood && document.getElementById('chk-flood').checked) layers.flood.addTo(map);

  // Nguy cơ sạt lở: 2 = trung bình, 3 = cao, 4 = rất cao (1 = thấp, không vẽ)
  const mauSatLo = (v) => {
    if (v[0] === 2) return 'rgba(34, 197, 94, 0.55)';
    if (v[0] === 3) return 'rgba(230, 126, 34, 0.75)';
    if (v[0] === 4) return 'rgba(231, 76, 60, 0.85)';
    return null;
  };
  // Lớp chính: nguy cơ sạt lở THEO MƯA 72 giờ (cập nhật mỗi 3 giờ)
  layers.lsi = await loadCOGLayer('data/landslide_rain.cog.tif', mauSatLo, 0.75);
  if (layers.lsi && document.getElementById('chk-lsi').checked) layers.lsi.addTo(map);
  capNhatChuGiaiBanDo();
  // Lớp phụ: độ nhạy sạt lở chỉ theo địa hình và lớp phủ (không xét mưa)
  const mauLsiTinh = (v) => {
    if (v[0] === 2) return 'rgba(34, 197, 94, 0.55)';
    if (v[0] === 3) return 'rgba(230, 126, 34, 0.75)';
    if (v[0] === 4) return 'rgba(231, 76, 60, 0.85)';
    return null;
  };
  layers.lsiTinh = await loadCOGLayer('data/landslide_lsi.cog.tif', mauLsiTinh, 0.75);
  if (layers.lsiTinh && document.getElementById('chk-lsi-tinh').checked) layers.lsiTinh.addTo(map);

  // Hồ chứa và cửa xả
  // Hồ chứa lớn >= 10 triệu m³ (kiểm kê TNN Gia Lai, Khánh Hòa; tạo bởi scripts/tao_ho_chua_cong_khai.py)
  try {
    const ho = await (await fetch('data/ho_chua_lon.geojson')).json();
    const so = (v) => (v == null) ? '-' : `${Number(v).toLocaleString('vi-VN', { maximumFractionDigits: 1 })} triệu m³`;
    L.geoJSON(ho, {
      pointToLayer: (f, latlng) => L.marker(latlng, { icon: bieuTuongHo(f.properties.loai, f.properties.w_toan_bo_trieu_m3) }),
      onEachFeature: (f, l) => {
        const p = f.properties;
        const chiTiet = p.thuoc_ho
          ? `Thuộc: ${p.thuoc_ho}` + (p.so_cua_xa ? `<br/>Số cửa xả: <b>${p.so_cua_xa}</b>` : '')
          : `Dung tích toàn bộ: <b>${so(p.w_toan_bo_trieu_m3)}</b><br/>Dung tích hữu ích: <b>${so(p.w_huu_ich_trieu_m3)}</b>`;
        l.bindPopup(`<b>${p.ten}</b> (${p.tinh})<br/>Loại: ${TEN_LOAI_HO[p.loai]}<br/>${chiTiet}`, POPUP_OPTIONS);
      }
    }).addTo(layers.reservoirs);
  } catch (e) {
    console.warn('Chưa có tệp hồ chứa lớn');
  }

  // Điểm sơ tán an toàn (minh họa)
  sheltersData = turf.featureCollection([
    turf.point([109.2841, 13.0912], { name: 'Trường THPT Nguyễn Huệ (Điểm cao)', elev: '14.5m' }),
    turf.point([108.9215, 13.9120], { name: 'UBND Xã Bình Tường (Điểm sơ tán)', elev: '28.0m' })
  ]);
  L.geoJSON(sheltersData, {
    pointToLayer: (f, latlng) => L.marker(latlng, { icon: BIEU_TUONG_SO_TAN }),
    onEachFeature: (f, l) => l.bindPopup(`<b>${f.properties.name}</b> (minh họa)<br/>Cao trình: ${f.properties.elev}`, POPUP_OPTIONS)
  }).addTo(layers.shelters);
}

// ---- Kiểm tra an toàn tại vị trí người dùng ----
document.getElementById('btn-check-safety').addEventListener('click', () => {
  if (!navigator.geolocation) {
    showSafetyMessage('Trình duyệt không hỗ trợ GPS.', true);
    return;
  }
  showSafetyMessage('Đang xác định vị trí...', false);

  navigator.geolocation.getCurrentPosition((pos) => {
    const { latitude: lat, longitude: lon } = pos.coords;
    lastPosition = { lat, lon };
    const userPt = turf.point([lon, lat]);

    // Đánh dấu vị trí bằng chấm xanh (không dùng ảnh marker để khỏi tải thêm tệp)
    if (userMarker) map.removeLayer(userMarker);
    userMarker = L.circleMarker([lat, lon], { radius: 9, color: '#fff', weight: 3, fillColor: '#2563eb', fillOpacity: 1 })
      .addTo(map).bindPopup('Vị trí của bạn', POPUP_OPTIONS);

    // Tìm địa bàn chứa vị trí người dùng
    const currentZone = communesData
      ? communesData.features.find(f => turf.booleanPointInPolygon(userPt, f))?.properties
      : null;

    // Tìm điểm sơ tán gần nhất (khoảng cách đường chim bay)
    const nearest = turf.nearestPoint(userPt, sheltersData);
    const distKm = turf.distance(userPt, nearest, { units: 'kilometers' });
    const [sLon, sLat] = nearest.geometry.coordinates;

    // Vẽ đường nối tới điểm sơ tán
    if (routeLine) map.removeLayer(routeLine);
    routeLine = L.polyline([[lat, lon], [sLat, sLon]], { color: '#16a34a', weight: 3, dashArray: '6 6' }).addTo(map);
    // Chừa chỗ cho ngăn kéo phía dưới trên điện thoại
    map.fitBounds(routeLine.getBounds(), { paddingTopLeft: [40, 40], paddingBottomRight: [80, IS_MOBILE ? 260 : 40], maxZoom: 14 });

    const level = currentZone?.alert_level || 0;
    const isDanger = level >= 3;
    const zoneText = currentZone && level
      ? `Bạn đang ở <b>${currentZone.ten_xa}</b> - cảnh báo <b>cấp ${level}/4 (${ALERT_NAMES[level]})</b>.` +
        (currentZone.ly_do ? `<br/>Lý do: ${currentZone.ly_do}.` : '')
      : 'Chưa có dữ liệu cảnh báo cho vị trí này.';
    const adviceText = isDanger
      ? '<b>Nguy hiểm:</b> nên di chuyển tới điểm sơ tán ngay.'
      : 'Mức nguy cơ hiện tại chưa cao, tiếp tục theo dõi thông báo.' + (canhBaoMuaTre() ? `<br/><i>${canhBaoMuaTre()}</i>` : '');

    showSafetyMessage(
      `${zoneText}<br/>${adviceText}<br/>Điểm sơ tán gần nhất: <b>${nearest.properties.name}</b> ` +
      `(cao trình ${nearest.properties.elev}), cách khoảng <b>${distKm.toFixed(1)} km</b> đường chim bay.`,
      isDanger
    );
  }, (err) => {
    showSafetyMessage(`Không lấy được vị trí: ${err.message}`, true);
  }, { enableHighAccuracy: true, timeout: 15000 });
});

// ---- Gửi SMS cầu cứu kèm tọa độ (dùng ứng dụng SMS của điện thoại, không cần mạng dữ liệu) ----
document.getElementById('btn-sos-sms').addEventListener('click', () => {
  const send = (lat, lon) => {
    const body = `CAU CUU! Toa do: ${lat.toFixed(5)}, ${lon.toFixed(5)} - https://maps.google.com/?q=${lat.toFixed(5)},${lon.toFixed(5)}`;
    // 112 là số khẩn cấp tìm kiếm cứu nạn; người dùng có thể sửa số trong ứng dụng SMS
    window.location.href = `sms:112?body=${encodeURIComponent(body)}`;
  };

  if (lastPosition) return send(lastPosition.lat, lastPosition.lon);
  if (!navigator.geolocation) {
    showSafetyMessage('Không có GPS để lấy tọa độ cầu cứu.', true);
    return;
  }
  navigator.geolocation.getCurrentPosition(
    (pos) => send(pos.coords.latitude, pos.coords.longitude),
    (err) => showSafetyMessage(`Không lấy được vị trí: ${err.message}`, true),
    { enableHighAccuracy: true, timeout: 15000 }
  );
});

// ---- Bật / tắt lớp dữ liệu ----
function bindToggle(checkboxId, getLayer) {
  document.getElementById(checkboxId).addEventListener('change', (e) => {
    const layer = getLayer();
    if (!layer) return;
    if (e.target.checked) layer.addTo(map);
    else map.removeLayer(layer);
  });
}
bindToggle('chk-flood', () => layers.flood);
bindToggle('chk-ngap-mua', () => layers.ngapMua);
bindToggle('chk-ngap-tinh', () => layers.ngapTinh);
bindToggle('chk-lsi', () => layers.lsi);
bindToggle('chk-lsi-tinh', () => layers.lsiTinh);
bindToggle('chk-communes', () => layers.communes);
bindToggle('chk-reservoirs', () => layers.reservoirs);
bindToggle('chk-shelters', () => layers.shelters);
bindToggle('chk-vung-ngap', () => layers.vungNgap);
bindToggle('chk-ranh-tinh', () => layers.ranhTinh);

// ---- Chú giải nổi trên bản đồ cho 2 lớp theo mưa ----
// Chỉ hiện mục của lớp đã tải được VÀ đang bật; không còn mục nào thì ẩn cả hộp
function capNhatChuGiaiBanDo() {
  const muc = [
    ['lg-ngap-mua', 'chk-ngap-mua', layers.ngapMua],
    ['lg-sat-lo-mua', 'chk-lsi', layers.lsi]
  ];
  let coMuc = false;
  muc.forEach(([idChuGiai, idO, lop]) => {
    const hien = !!lop && document.getElementById(idO).checked;
    document.getElementById(idChuGiai).style.display = hien ? '' : 'none';
    coMuc = coMuc || hien;
  });
  document.getElementById('map-legend').classList.toggle('hidden', !coMuc);
}
['chk-ngap-mua', 'chk-lsi'].forEach(id =>
  document.getElementById(id).addEventListener('change', capNhatChuGiaiBanDo));
// Bấm tiêu đề để thu gọn / mở chú giải (đỡ che bản đồ trên điện thoại)
document.getElementById('map-legend-toggle').addEventListener('click', () => {
  const hop = document.getElementById('map-legend');
  hop.classList.toggle('thu-gon');
  document.getElementById('map-legend-toggle').setAttribute('aria-expanded', !hop.classList.contains('thu-gon'));
});

// Trên máy tính, bấm dòng tóm tắt để bay tới xã cảnh báo cao nhất
document.getElementById('alert-summary').addEventListener('click', (e) => {
  if (!IS_MOBILE) { e.stopPropagation(); zoomToWorstCommune(); }
});

// ---- Thanh trượt mô phỏng sóng lũ ----
document.getElementById('flood-eta-slider').addEventListener('input', (e) => {
  const scenario = floodScenarios[Number(e.target.value)];
  document.getElementById('reservoir-info').innerHTML = scenario.text;
});

// ---- Trạng thái mạng ----
function updateNetworkStatus() {
  const badge = document.getElementById('network-status');
  if (navigator.onLine) {
    badge.textContent = 'Trực tuyến';
    badge.className = 'badge online';
  } else {
    badge.textContent = 'Mất kết nối';
    badge.className = 'badge offline';
  }
}
window.addEventListener('online', updateNetworkStatus);
window.addEventListener('offline', updateNetworkStatus);
updateNetworkStatus();

initDataLayers();
