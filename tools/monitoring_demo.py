"""Produce a self-contained offline walkthrough of the verified simulator session."""
import base64
import hashlib
import json
from datetime import datetime
from html import escape
from live_monitoring_check import ROOT, sources

VIEWS = [
    ('live', 'Theo dõi', 'Nhịp tim và SpO₂ cập nhật liên tục',
     'Người quản lý bật giám sát cho hồ sơ đã gán thiết bị. Sau khi thiết bị xác nhận, ứng dụng nhận số đo mới qua WebSocket.'),
    ('stopped', 'Dừng đo', 'Các chỉ số trực tiếp biến mất khi dừng',
     'Thiết bị xác nhận lệnh dừng. Ứng dụng thay hai chỉ số bằng dấu gạch ngang để người xem không nhầm số đo trước đó với dữ liệu hiện tại.'),
    ('history', 'Lịch sử', 'Xem lại kết quả của phiên vừa đo',
     'Người được cấp quyền có thể xem số mẫu hợp lệ, giá trị trung bình và từng lần đo. Ở chế độ 24 giờ, mỗi điểm biểu diễn trung bình của một khoảng 15 phút.'),
    ('ppg', 'Tín hiệu PPG', 'Xem tín hiệu ánh sáng đỏ và hồng ngoại',
     'Người xem mở một khối dữ liệu đã lưu. Hai đường biểu diễn tín hiệu mô phỏng theo thứ tự lấy mẫu. Hệ thống giữ lịch sử khi gỡ thiết bị khỏi hồ sơ.'),
]


def main():
    report = json.loads((ROOT / 'output/local-monitoring-verification.json').read_text(encoding='utf-8'))
    if report['source_files'] != sources() or not all(report.get(key) is True for key in (
            'synthetic_data_only', 'fixture_cleanup_verified', 'flutter_start_stop_acknowledged',
            'flutter_unassignment_verified', 'flutter_history_and_red_ir_verified',
            'flutter_live_values_cleared_on_stop')):
        raise RuntimeError('Run live_monitoring_check.py with the current sources first')
    render(report, VIEWS, 'local-monitoring', 'Demo_Giam_sat.html',
           'Một phiên giám sát sức khỏe tại nhà',
           [('Số đo hợp lệ', report['valid_measurements']),
            ('Cặp tín hiệu đỏ và hồng ngoại', report['stored_ppg_pairs'])],
           'Ứng dụng Flutter dùng máy chủ Spring Boot trên máy tính. Thiết bị mô phỏng gửi dữ liệu qua MQTT bảo mật. PostgreSQL lưu số đo và thông tin phiên.')


def render(report, views, image_folder, filename, heading, metrics, footer):
    at = datetime.fromisoformat(report['generated_at']).astimezone().strftime('%H:%M ngày %d/%m/%Y')
    summary = ''.join(f'<dt>{escape(key)}</dt><dd>{escape(str(value))}</dd>' for key, value in metrics)
    controls, slides, rules = [], [], []
    for i, (name, label, title, detail) in enumerate(views, start=1):
        image = 'output/' + image_folder + '/' + name + '.png'
        data = (ROOT / image).read_bytes()
        if hashlib.sha256(data).hexdigest() != report['captures'][image]:
            raise RuntimeError('Screen capture differs from the verified session')
        encoded = base64.b64encode(data).decode('ascii')
        checked = ' checked' if i == 1 else ''
        controls.append(f'<input type="radio" id="step{i}" name="step"{checked}>'
                        f'<label for="step{i}"><b>0{i}</b> {escape(label)}</label>')
        slides.append(f'<section class="view v{i}"><div><small>ẢNH CHỤP FLUTTER &nbsp; / &nbsp; 0{i}</small>'
                      f'<h2>{escape(title)}</h2><p>{escape(detail)}</p>'
                      f'<dl>{summary}</dl>'
                      f'<p class="note">Phiên thử kết thúc lúc {at}. Các nút trong ảnh chỉ minh họa thao tác.</p></div>'
                      f'<img alt="{escape(title)}" src="data:image/png;base64,{encoded}"></section>')
        rules.append(f'#step{i}:checked ~ .v{i} {{display:grid}}')
    page = """<!doctype html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';img-src data:;style-src 'unsafe-inline'">
<title>Smart Family Health · """ + escape(heading) + """</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#f0f6f5;color:#102f36;font:17px/1.55 'Segoe UI',Arial,sans-serif}
main{max-width:1440px;padding:clamp(18px,3vw,52px);margin:auto}
header{display:flex;justify-content:space-between;gap:12px;align-items:center;flex-wrap:wrap}
small,header strong{font-size:.78rem;color:#006b6b;letter-spacing:.09em;font-weight:700}
header span{font-size:.92rem;border-left:3px solid #108078;padding-left:12px}
h1{font-size:clamp(1.7rem,3.2vw,3.4rem);line-height:1.18;margin:20px 0}
input{position:absolute;opacity:0;inline-size:1px}
label{display:inline-block;padding:10px 16px;margin:0 6px 8px 0;border-radius:7px;cursor:pointer;color:#194c51;background:#dfebea;font-weight:600}
label b{opacity:.8;margin-right:7px;font-size:.8em}
input:checked+label{background:#006960;color:white}input:focus-visible+label{outline:3px solid #cd6b13;outline-offset:3px}
.view{display:none;grid-template-columns:minmax(250px,30%) minmax(0,1fr);gap:4%;align-items:start;margin:20px auto}
.view div{padding-top:1em}
img{display:block;width:100%;border:1px solid #c6d9da;border-radius:10px;box-shadow:0 12px 30px #173d4512}
h2{font-size:clamp(1.35rem,2.1vw,2.15rem);line-height:1.25;letter-spacing:-.018em;margin:14px 0}
p{color:#37565a;margin:1em 0}
dl{display:grid;grid-template-columns:1fr auto;align-items:center;gap:8px;padding:16px 0;border-block:1px solid #bfd3d2}
dd{margin:0;font-weight:700;color:#006960;font-size:1.32em}
.note,footer{font-size:.9rem;color:#476769}footer{padding-top:10px}
@media(max-width:780px){.view{grid-template-columns:1fr;gap:12px;margin-top:0}label{font-size:.86rem;padding:8px}dl{margin-block:10px;padding:8px 0}}
""" + ''.join(rules) + """
@media print{main{padding:0}header,label,h1,footer{display:none}.view{display:block!important;break-after:page}.view:last-of-type{break-after:auto}img{max-height:62vh;object-fit:contain;box-shadow:none}}
</style></head>
<body><main><header><strong>SMART FAMILY HEALTH</strong><span>Dữ liệu mô phỏng · Xem ngoại tuyến</span></header>
<h1>""" + escape(heading) + """</h1>
""" + ''.join(controls + slides) + """
<footer>""" + escape(footer) + """</footer>
</main></body></html>
"""
    output = ROOT / 'output' / filename
    output.write_text(page, encoding='utf-8')
    print('Offline walkthrough ready in output/' + filename)


if __name__ == '__main__':
    main()
