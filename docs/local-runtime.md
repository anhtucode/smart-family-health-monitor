# Chạy hệ thống local trên Windows

Để dùng trực tiếp, mở [ứng dụng kèm cảm biến mô phỏng](../Mo_voi_cam_bien_mo_phong.cmd) hoặc [ứng dụng riêng](../Mo_ung_dung.cmd). Xem [hướng dẫn sử dụng Windows](windows.md) để nhận thiết bị thử.

Khi runtime/model đã chuẩn bị như các phần dưới, có thể điều khiển cả stack bằng:

```powershell
powershell -NoProfile -File scripts/local-stack.ps1 -Action start
powershell -NoProfile -File scripts/local-stack.ps1 -Action status
powershell -NoProfile -File scripts/local-stack.ps1 -Action stop
```

Khởi động theo thứ tự database → Ollama → MQTT → FastAPI → Backend; dừng theo chiều ngược lại. Script dừng xử lý khi một controller báo lỗi và giữ dịch vụ đã khởi động để kiểm tra. Nó không cài công cụ, chấp nhận license hoặc đăng ký service tự khởi động cùng Windows. `status` in từng trạng thái; xem cả cờ `running`, health và khớp mã nguồn thay vì chỉ nhìn exit code. Sau khi sửa mã AI, dùng `ai-local stop/start`; sau khi đóng gói mã Backend mới, dùng `backend restart`.

Đã có PostgreSQL/pgvector và Backend chạy thật trên máy này, không cần VPS cho bước local. PostgreSQL chỉ nghe `127.0.0.1:55432`; Backend dùng `https://localhost:8443`. Đây là runtime phát triển, chưa phải triển khai Internet hoặc ứng dụng Flutter native hoàn chỉnh.

## Demo khi chưa đủ thiết bị

**Xem ngay.** Mở [Demo_Giam_sat.html](../output/Demo_Giam_sat.html) trong trình duyệt. Bốn nút phía trên chuyển giữa ảnh lúc đang đo, sau khi dừng, lịch sử và tín hiệu PPG. Tệp chứa sẵn các ảnh nên vẫn mở được khi máy chủ đã dừng. Đây là bản xem lại phiên thử. Chỉ các nút chuyển bước ngoài ảnh có thể tương tác.

**Tạo phiên mới.** Trên máy Windows đã chuẩn bị môi trường của dự án, mở PowerShell ở thư mục `Final_Project` và chạy

```powershell
powershell -NoProfile -File scripts/demo-monitoring.ps1
```

Lệnh khởi động các dịch vụ còn thiếu, tạo tài khoản và hồ sơ thử riêng rồi kết nối thiết bị Java mô phỏng qua MQTT/TLS. Flutter Test thao tác trên màn hình hồ sơ, bật đo và nhận ít nhất sáu thời điểm khác nhau qua WebSocket. Sau khi dừng, chương trình kiểm tra hai chỉ số trực tiếp đã ẩn, xem lại lịch sử và hai kênh RED/IR, sau đó hủy gán thiết bị.

Chương trình đối chiếu hai lệnh đã được thiết bị xác nhận và dữ liệu đã lưu trong PostgreSQL. Nó dừng bộ mô phỏng, đóng phiên đăng nhập và gỡ tài khoản MQTT riêng. Hồ sơ, số đo và tín hiệu thử vẫn được lưu cục bộ. Không dùng người bệnh, cảm biến thật hay máy chủ thuê. Chạy lần lượt các kịch bản kiểm thử có dùng broker để tránh cập nhật cấu hình thiết bị cùng lúc.

Sau khi thành công, mở lại [bản xem ngoại tuyến](../output/Demo_Giam_sat.html) và [kết quả đối chiếu](../output/local-monitoring-verification.json). Mỗi lần chạy có thể thu được số mẫu khác nhau. Thêm `-ViewOnly` để tạo lại HTML từ kết quả đã xác minh mà không chạy phiên mới. Nếu cần dừng các dịch vụ sau khi xem, dùng `powershell -NoProfile -File scripts/local-stack.ps1 -Action stop`.

Các luồng khác có [hướng dẫn kiểm thử quyền gia đình, nhận thiết bị qua QR, cảnh báo và thông báo](realtime-and-client.md#kiểm-tra-màn-hình-flutter-với-backend-cục-bộ). Flutter Test chạy mã màn hình bằng công cụ kiểm thử. Bản cài Android và Windows vẫn đang chờ công cụ biên dịch.

## Chuẩn bị và chạy Backend/database

Chạy từ thư mục gốc dự án, dùng Python đã chuẩn bị trong dự án:

```powershell
.tools/firmware-venv/Scripts/python.exe tools/bootstrap_database.py
powershell -NoProfile -File scripts/database.ps1 -Action init
powershell -NoProfile -File scripts/backend.ps1 -Action start
```

Bootstrap khóa PostgreSQL **16.15**, pgvector **0.8.6** và 16 package conda-forge ở `tools/database-packages.win64.lock.json`, cùng SHA-256 từng archive. Micromamba 2.10.0-0 cũng được khóa checksum. Không chạy package link scripts, tạo shortcut, cài Windows service hoặc sửa PATH/Registry. Micromamba có thể ghi một entry môi trường trong `.conda/environments.txt` của user; không khởi tạo shell. Chạy bootstrap lại chỉ xác minh runtime hiện có, không thay prefix đang được PostgreSQL dùng.

`database init` tạo cluster riêng và mật khẩu ngẫu nhiên trong `.runtime/local-stack`, với ACL chỉ user hiện tại/SYSTEM. Xác thực dùng SCRAM-SHA-256. Role ứng dụng `family_health` không có superuser/CREATEDB/CREATEROLE. Tài khoản quản trị chỉ tạo database/extension; Backend dùng role ứng dụng. Script không xóa hoặc tạo lại cluster đã có.

Backend đã chạy đầy đủ Flyway **V1 đến V10, gồm V9 vector**, trên database này. PostgreSQL thực thi được toán tử cosine; không dùng array/SQLite thay pgvector. Các bộ test PostgreSQL 14 tạm trong Maven vẫn là môi trường độc lập, không dùng database ứng dụng.

## HTTPS và client

Backend tạo CA phát triển và PKCS12 trong thư mục riêng. CA công khai ở `output/local-ca.pem`; một bản được sinh vào `client/assets/local-ca.pem` và được Git ignore. Không thêm CA vào trust store Windows, không tắt kiểm tra hostname/chứng chỉ.

Kiểm tra bằng công cụ hỗ trợ CA riêng:

```powershell
curl.exe --cacert output/local-ca.pem https://localhost:8443/actuator/health
powershell -NoProfile -File scripts/backend.ps1 -Action status
powershell -NoProfile -File scripts/database.ps1 -Action status
```

Health endpoint trả JSON trạng thái; nó không phải giao diện ứng dụng. Khi có công cụ build Flutter native, client dùng:

```powershell
# Chạy tại client/ sau khi công cụ Android hoặc Windows đã sẵn sàng.
../scripts/flutter.ps1 run --dart-define=API_BASE_URL=https://localhost:8443 --dart-define=API_CA_ASSET=assets/local-ca.pem
```

Bản EXE kết nối dịch vụ trên chính máy Windows này. Trên điện thoại, localhost trỏ về điện thoại. Chưa cấu hình truy cập qua LAN, Android emulator hoặc APK.

[Chuẩn bị build Android và giấy phép SDK](android-build.md): Gradle đã chạy được và có snapshot đủ mã Flutter cho Android; SDK chưa được cài khi chưa có chấp thuận giấy phép Google.

Chính lớp `NativeHealthApi` đã được chạy bằng Dart CLI qua HTTPS/WSS thật để kiểm tra đăng nhập, grant/revoke, mất quyền trên stream và logout:

```powershell
powershell -NoProfile -File scripts/dart.ps1 run tools/live_client_check.dart
```

Đây là kiểm chứng lớp mạng client, không phải kiểm chứng giao diện Flutter native. Script tạo tài khoản/hồ sơ tổng hợp, không có số đo người thật, và đăng xuất khi kết thúc. Bằng chứng ở `output/local-client-verification.json`.

## Runtime AI

Ollama standalone **0.40.21** được tải từ release chính thức, khóa SHA-256 toàn archive và giải nén runtime CPU trong `.tools/ollama`; không chạy installer. Model được giữ trong `.tools/ollama-models`, log ở thư mục ACL riêng. Ollama chỉ nghe `127.0.0.1:11434`, cloud bị tắt, tối đa một model/request chạy đồng thời. Model được giữ tối đa 30 giây sau request để giảm việc nạp lại giữa phân loại, chọn tool và diễn giải; model khác vẫn có thể thay thế nó. Upstream Ollama có thể tạo cặp khóa ứng dụng trong thư mục `.ollama` của user khi chạy lần đầu; các khóa đó không được đưa vào báo cáo/Git.

Chuẩn bị model công khai và xác minh toàn bộ manifest/blob SHA-256:

```powershell
.tools/firmware-venv/Scripts/python.exe tools/bootstrap_ollama.py
powershell -NoProfile -File scripts/ollama.ps1 -Action start
powershell -NoProfile -File scripts/ollama.ps1 -Action pull-models
```

Model hiện chọn: Qwen3 1.7B cho chat/tool planning; EmbeddingGemma 300M, 768 chiều cho tài liệu. Alias local gắn digest; pull lại tag upstream không tự đổi alias đang dùng. Model ID embedding gồm digest và được dùng thống nhất ở Backend/FastAPI. Các giá trị này nằm trong cấu hình riêng, không phải vector giả.

```powershell
powershell -NoProfile -File scripts/ai-local.ps1 -Action start
powershell -NoProfile -File scripts/backend.ps1 -Action restart
```

FastAPI nghe `127.0.0.1:8090`, dùng service key ngẫu nhiên cùng Backend. Bearer chỉ đi giữa Backend/FastAPI và API Backend; không đến Ollama. Model phân loại ý định trước, sau đó mới đề xuất tool cho truy vấn cá nhân. Không chọn hồ sơ hoặc tham chiếu tường minh hồ sơ ngoài selection sẽ được yêu cầu làm rõ; FastAPI/Backend vẫn kiểm toàn bộ call và quyền hiện tại. Reasoning chỉ bật cho phân loại; giới hạn tổng thời gian lập kế hoạch 75 giây, toàn lượt FastAPI 100 giây.

Model 0.6B đã được thử và không đạt; các kết quả thất bại được giữ ở `output/model-evaluations/`, gồm các lần sửa prompt/cấu hình 1.7B không đạt. Bài đánh giá hiện có 10 ca tổng hợp: mới nhất, thống kê khoảng cụ thể, 7 ngày qua, so sánh, kết hợp dữ liệu/kiến thức, lịch sử số đo, lịch sử cảnh báo, kiến thức, thiếu selection và UUID ngoài selection. Các ca có khoảng tường minh kiểm cả ngày/giờ đã chọn, không chỉ tên tool. Nó kiểm tra cả model và điều kiện selection của ứng dụng, **không phải benchmark độc lập của model hoặc xác nhận chất lượng y khoa**. Xem số ca đạt của lần chạy trong report; không suy ra thành công từ việc model tải được hoặc `/health` trả OK.

Bộ phân loại chỉ nhận câu hỏi/context, phân biệt đọc dữ liệu cá nhân, giải thích kiến thức và kết hợp. Kiểm tra thiếu selection/UUID ngoài phạm vi do ứng dụng thực hiện trước khi yêu cầu model đề xuất tool. Bước chọn tool nhận các mốc thời gian máy tính sẵn cho khoảng 1/7/14/30 ngày qua để giữ chính xác giờ và múi giờ. Model vẫn phải chọn tool, hồ sơ và khoảng thích hợp; không có fallback tạo câu trả lời khi model chọn sai.

Sau khi đọc tool, FastAPI kiểm lại quyền rồi gửi các trường kết quả được cho phép cho model diễn giải. Số đo/khoảng thời gian/thống kê/chênh lệch hiển thị giữ nguyên từ Backend. Số đo mới nhất có trạng thái ngoài AVAILABLE không được chuyển sang model như một số đo hiện hành. Tiến trình AI được gắn với hash mã nguồn, cấu hình model và CA; phải stop/start sau khi sửa mã.

Các lệnh kiểm chứng có thể cần vài phút:

```powershell
.tools/ai-venv/Scripts/python.exe tools/evaluate_local_planner.py --intent-thinking
.tools/firmware-venv/Scripts/python.exe tools/probe_local_models.py
.tools/firmware-venv/Scripts/python.exe tools/live_ai_check.py
.tools/firmware-venv/Scripts/python.exe tools/live_ai_health_check.py
.tools/firmware-venv/Scripts/python.exe tools/live_pdf_rag_check.py
.tools/firmware-venv/Scripts/python.exe tools/verify_ai_fixture_cleanup.py
.tools/firmware-venv/Scripts/python.exe tools/verify_local_runtime.py
.tools/firmware-venv/Scripts/python.exe tools/verify_ai.py
```

`live_ai_check.py` chỉ dùng tài khoản/hồ sơ và tài liệu kỹ thuật tổng hợp. Nó cấp Knowledge Admin tạm bằng operator CLI chuẩn, không có HTTP tự nâng quyền. Mọi bước thu hồi nguồn/quyền quản trị/đăng xuất phải thành công trước khi ghi báo cáo. Script audit kế tiếp đối chiếu đúng UUID fixture và kiểm trực tiếp database; runtime verifier gắn bằng chứng với hash JAR đang chạy. `verify_ai.py` còn yêu cầu báo cáo Python/Maven mới và không có test lỗi/bỏ qua. Kiểm chứng tài liệu kỹ thuật không thay cho đánh giá bộ tài liệu y khoa, grounding, prompt injection hoặc ngưỡng truy xuất trên corpus thật.

## Broker IoT local và thiết bị mô phỏng

Mosquitto 2.1.4 được giải nén từ gói Windows chính thức vào `.tools/mosquitto`; helper không thực thi installer hoặc VC redist, không cài Windows service/Registry. Package được ghim SHA-256 trong `tools/mosquitto-runtime.json`. SHA này được đo từ bản tải HTTPS hoàn chỉnh; installer không có chữ ký publisher, không được mô tả là đã xác minh chữ ký. Công cụ 7zip có checksum từ metadata conda-forge; chỉ giải nén package, không chạy link scripts.

```powershell
.tools/firmware-venv/Scripts/python.exe tools/bootstrap_mosquitto.py
powershell -NoProfile -File scripts/mqtt.ps1 -Action start
powershell -NoProfile -File scripts/backend.ps1 -Action restart
powershell -NoProfile -File scripts/mqtt.ps1 -Action status
```

Broker chỉ nghe `127.0.0.1:18883`, URI `ssl://localhost:18883`. Cổng 8883 hiện do hệ thống quản lý nên bộ chạy local dùng cổng riêng; không chiếm hoặc dừng listener đó. TLS dùng CA phát triển của stack. PEM key dành cho Mosquitto nằm trong thư mục private có ACL; không sao chép key sang client. Không có listener anonymous/plaintext. Tài khoản `backend-service` được phát command/đọc telemetry; mỗi thiết bị chỉ nhận command/gửi status/events/telemetry trên topic UUID của mình. `health-probe` chỉ dùng kiểm kết nối, không dùng credential Backend để probe vì broker gắn client ID với username.

`mqtt start` chuẩn bị cấu hình MQTT của Backend; restart Backend để nạp cấu hình mới. Mật khẩu broker được sinh ngẫu nhiên, chỉ nằm trong cấu hình riêng. Helper chuyển file plaintext tạm thành hash bằng `mosquitto_passwd -U` rồi thay file password; không đưa mật khẩu vào dòng lệnh. Không thay file broker hệ thống.

Kiểm chứng bằng tài khoản/hồ sơ/thiết bị tổng hợp:

```powershell
.tools/firmware-venv/Scripts/python.exe tools/live_iot_check.py
```

Script dùng operator CLI thật để provision, nhận/gán thiết bị qua HTTPS, thêm credential vào broker riêng, chạy Java simulator và kiểm START/ACK/measurement/raw/STOP qua Backend cùng lớp Dart WSS của ứng dụng. Khi xong phải dừng đúng simulator của lượt kiểm tra, hủy gán, gỡ credential broker và đăng xuất. Báo cáo thành công được ghi riêng ở `output/local-iot-workflow-verification.json`; chỉ có giá trị sau khi toàn bộ lượt kiểm tra và cleanup thành công. Không suy ra kết quả này từ status/health và không gọi dữ liệu mô phỏng là số đo cảm biến thật.

Lượt kiểm chứng hiện tại đạt 10 kiểm tra. Checksum raw được Python tính lại từ các cặp RED/IR qua API, đối chiếu với metadata, không chỉ so hai nhãn checksum. Audit kiểm trực tiếp không còn phiên đăng nhập, assignment/session giám sát hoạt động của fixture hoặc tài khoản thiết bị thử trong broker. Broker cũng đã qua dừng sạch và khởi động lại; chưa thử crash/recovery/tải.

Provision thủ công vẫn cần tạo export trong `.runtime/local-stack` với database ứng dụng và URI/CA đúng như trên. Đưa đúng export riêng đó vào broker:

```powershell
powershell -NoProfile -File scripts/mqtt.ps1 -Action enroll -Enrollment .runtime/local-stack/<export>.json
```

Nguồn: [Mosquitto download](https://mosquitto.org/download/), [installer source 2.1.4](https://github.com/eclipse-mosquitto/mosquitto/blob/v2.1.4/installer/mosquitto64.nsi), [password tool](https://mosquitto.org/man/mosquitto_passwd-1.html), [Windows signal tool](https://mosquitto.org/man/mosquitto_signal-1.html).

## Dừng, khởi động lại và lưu dữ liệu

```powershell
powershell -NoProfile -File scripts/backend.ps1 -Action stop
powershell -NoProfile -File scripts/ai-local.ps1 -Action stop
powershell -NoProfile -File scripts/ollama.ps1 -Action stop
powershell -NoProfile -File scripts/mqtt.ps1 -Action stop
powershell -NoProfile -File scripts/database.ps1 -Action stop
```

Chỉ các tiến trình của dự án được dừng, sau khi đối chiếu executable/PID/thời điểm tạo; không kill theo tên tiến trình chung. PostgreSQL dùng pg_ctl để dừng. Backend chạy bản sao JAR theo hash trong runtime riêng nên có thể build artifact mới mà không ghi đè JAR đang chạy; dùng `restart` để nạp bản mới. Các tiến trình này không tự chạy lại sau khi khởi động Windows.

`.runtime/local-stack` chứa database, mật khẩu, khóa TLS, log, raw và tài liệu riêng. Không chia sẻ hoặc commit thư mục này. Dừng tiến trình không xóa dữ liệu. Chưa có quy trình backup/restore, recovery/retention được kiểm chứng cho môi trường triển khai thật.

CA có hạn một năm, chứng chỉ server 90 ngày. `backend.ps1 -Action renew-tls` yêu cầu dừng Backend và giữ bản sao chứng chỉ cũ trong runtime riêng. Khi đổi CA còn phải đồng bộ trust của FastAPI/client và chứng chỉ MQTT; FastAPI cần khởi động lại để nạp CA mới. Lệnh Backend không tự luân chuyển chứng chỉ toàn stack; quy trình đổi CA toàn tuyến chưa được kiểm chứng.

## Báo cáo và phần còn thiếu

- `output/database-runtime-verification.json`: PostgreSQL/pgvector thật và các migration đã chạy.
- `output/local-backend-verification.json`: HTTPS health, hash JAR đang chạy và trạng thái database.
- `output/local-client-verification.json` ghi kết quả lớp Dart. `output/local-windows-verification.json` kiểm tra riêng các biểu mẫu Windows qua HTTPS và trạng thái WSS đầu tiên.
- `output/local-models-verification.json`, `local-model-inference.json`, `local-planner-evaluation.json`: phân biệt trọng số được tải, inference embedding và đánh giá planner.
- `output/local-ai-workflow-verification.json`: chỉ có giá trị sau khi script toàn tuyến thành công; không coi việc chưa có report là đã đạt.
- `output/local-ai-health-verification.json`: chỉ ghi khi đạt đủ 10 kiểm tra, gồm 4 câu hỏi model thực trên 7 mẫu MQTT tổng hợp, số liệu/thống kê/so sánh, kết hợp nguồn kỹ thuật và thu hồi quyền/nguồn. Đây không phải số đo cảm biến thật hoặc đánh giá y khoa.
- `output/local-pdf-rag-verification.json`: 11 kiểm tra PDF hai trang với model/vector thật, source_page/trích dẫn trang 2, PNG, quyền/công bố/thu hồi và cleanup. Chưa có OCR hoặc đánh giá corpus y khoa.
- `output/android-push-preparation-verification.json`: cấu hình Firebase public và tách snapshot có/không cấu hình; không phải APK hoặc nhận Push thật. Bộ chạy local giữ provider FCM/WNS tắt; [client Push Android](android-push.md).

Các report là ảnh chụp tại thời điểm kiểm tra, không tự cập nhật theo dịch vụ. Runtime verifier đối chiếu hash JAR, nguồn AI, cấu hình model và mã script kiểm chứng; report cũ sau khi sửa mã không đủ để xác nhận bản đang chạy.

Broker local đã có TLS/auth; kết quả workflow mô phỏng được ghi riêng sau khi kiểm chứng thành công. Còn bản Android, kiểm thử toàn tuyến Windows, Push provider thật, thử cảm biến/board thật, đánh giá AI/RAG rộng hơn và kiểm chứng vận hành. Chưa triển khai lên Internet/VPS.

Nguồn runtime: [pgvector hỗ trợ conda-forge](https://github.com/pgvector/pgvector#installation), [recipe pgvector Windows](https://github.com/conda-forge/pgvector-feedstock/blob/main/recipe/meta.yaml), [Ollama standalone Windows](https://github.com/ollama/ollama/blob/v0.40.21/docs/windows.mdx).
