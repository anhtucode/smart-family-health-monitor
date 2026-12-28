# Realtime và ứng dụng Flutter

[Ứng dụng Windows](windows.md) kết nối Backend HTTPS, PostgreSQL/pgvector và AI/RAG qua API cục bộ. Firmware đã biên dịch cho ESP32. [Chạy dịch vụ](local-runtime.md), [bằng chứng Dart qua HTTPS/WSS](../output/local-client-verification.json).

## WebSocket

Native Android/Windows kết nối `wss://<backend>/ws/profiles/{profileId}` với header `Authorization: Bearer <token>`. Không truyền token trong URL; query string bị từ chối. WebSocket cùng cơ chế TLS/cổng với REST. Browser origin khác bị chặn theo cấu hình mặc định.

Server gửi snapshot khi kết nối và mỗi giây:

```json
{
  "type": "monitoring",
  "profile_id": "<UUID>",
  "server_time": "<UTC timestamp>",
  "data": {
    "data_state": "UNASSIGNED",
    "live_measurement": null,
    "latest_measurement": null,
    "monitoring": {"assigned": false}
  }
}
```

`data` dùng chung service/contract với REST latest. CURRENT mới có live_measurement; OFFLINE, STALE, NO_CONTACT, INVALID, UNCERTAIN, STOPPED, NO_DATA, UNASSIGNED không trả giá trị như số đo trực tiếp.

Mỗi frame khóa profile và kiểm tra lại phiên/grant hiện tại; logout và thu hồi grant được tuần tự hóa với việc gửi. Không giữ hàng đợi chứa dữ liệu sức khỏe sau thu hồi. Mất quyền đóng 4403, logout/hết phiên đóng 4401; lỗi hạ tầng đóng 1011. Client chỉ được gửi `{"type":"ping"}`; không được đổi profile qua payload. Giới hạn 5 kết nối/tài khoản, tổng 500 kết nối; send timeout Tomcat 2 giây. Chưa kiểm thử tải tới các giới hạn này.

Kiểm thử `RealtimeIntegrationTest` mở HTTPS/WSS thực bằng CA test, PostgreSQL native và MQTT/TLS. Có luồng simulator → MQTT → DB → WSS, từ chối handshake không quyền/origin/query token và đóng stream sau revoke/logout/expiry. Không bỏ kiểm tra CA/hostname.

## Giao diện hiện có

Mã ứng dụng ở `client/`, dùng Flutter 3.50.2, Dart 3.14.2 và Material UI 1.13.0. Đã có EXE Windows x64 và [APK Android debug](../output/FamilyHealth-debug.apk). [Kiểm tra Android 11 emulator](../output/android-native-final-logout.json) đạt đăng ký, tạo hồ sơ, đổi tên tài khoản, logout/relogin qua HTTPS và đối chiếu PostgreSQL. Chưa kiểm chứng realtime/monitoring hoặc AI trên Android, chưa thử điện thoại thật. [Hướng dẫn Android](android-build.md).

- Đăng ký/đăng nhập, tên tài khoản, đăng xuất. Token chỉ ở bộ nhớ; đóng app phải đăng nhập lại.
- Danh sách/tạo hồ sơ; giám sát WSS, bật/tắt chờ ACK, trạng thái dữ liệu.
- Trong **Hồ sơ → Lịch sử**, chọn 1 giờ, 24 giờ, 7 ngày hoặc mở lịch để chọn tối đa 31 ngày. Ngày bắt đầu tính từ nửa đêm theo giờ máy. Mốc cuối là đầu ngày kế tiếp, hoặc thời điểm truy vấn nếu chọn hôm nay. Ứng dụng gửi cùng khoảng UTC cho thống kê, biểu đồ và danh sách.
- Biểu đồ tổng quan dùng trung bình theo phút cho khoảng đến 1 giờ, theo 15 phút đến 24 giờ và theo giờ cho khoảng dài hơn. Thời gian hiển thị theo giờ máy. Biểu đồ dừng nét tại khoảng thiếu mẫu hợp lệ. Giá trị trung bình, thấp nhất và cao nhất trên thẻ lấy từ số đo hợp lệ trên toàn khoảng, kể cả khi người dùng chuyển trang.
- **Cũ hơn** và **Mới hơn** cho phép đọc từng trang 50 mẫu. Mốc phân trang có cả thời gian và ID để phân biệt các mẫu trùng thời điểm. Mở **Biểu đồ từng mẫu trên trang** để xem chi tiết. Đường này ngắt khi mẫu không hợp lệ, mất tiếp xúc hoặc cách nhau hơn 5 giây.
- Tín hiệu RED/IR theo chunk và trạng thái COMPLETE/MISSING/UNVERIFIED; chưa có chọn session lịch sử ngoài phiên gần nhất.
- Gia đình: tạo/đổi tên, nhập mã mời, mời người khác bằng token, đổi role/rời, danh sách hồ sơ được cấp quyền.
- Cấp và thu hồi quyền, liên kết gia đình, [nhận thiết bị bằng mã hoặc ảnh QR](device-protocol.md#nhận-thiết-bị-bằng-ảnh-qr), xác nhận gán, hủy gán và chỉnh sửa quy tắc theo phiên bản.
- Cảnh báo theo hồ sơ và xác nhận trong ứng dụng cho từng người nhận. Đã chuẩn bị mã [Push Android](android-push.md). Chưa kiểm chứng nhận Push trên thiết bị và chưa tích hợp WNS trên Windows.
- AI/chat chọn hồ sơ, citation/xem nguồn PDF/TXT, phân trang/lưu trữ/xóa hội thoại; Knowledge Admin upload/review/index/publication. [Phạm vi UI và công cụ operator](ai-client-and-operators.md).

UI sử dụng REST/WSS, không nối MQTT hoặc SQL. Quyền trên nút/tab không thay thế kiểm tra Backend. `/api/profiles/{id}/device-management` cho MANAGE_DEVICE xem metadata vận hành mà không cấp VIEW_HEALTH.

Sau lỗi quyền đọc sức khỏe, app đóng stream và tái tạo navigation để bỏ các trang/biểu đồ đã mở; vẫn giữ đăng nhập nếu token còn hợp lệ. Sau 401/hết phiên, app xóa phiên và toàn bộ route được bảo vệ. Watchdog 5 giây không nhận frame sẽ xóa live values, kết nối lại với backoff tối đa 30 giây. Ngưỡng này là lựa chọn kỹ thuật v1.

Client tắt timer heartbeat trước khi đóng/hủy WSS. Phép thử lifecycle với Backend thật ghi nhận phần nhận frame/đăng xuất hoàn tất khoảng 1,5 giây nhưng tiến trình còn giữ timer; sau bản sửa, thời gian thoát quan sát giảm từ khoảng 44 xuống 8 giây. Luồng simulator qua Mosquitto → Backend → lớp Dart WSS thật đã đạt; kết quả này chưa xác nhận giao diện native.

## Kiểm tra source

```powershell
python tools/bootstrap_flutter.py
cd client
powershell -NoProfile -File ../scripts/flutter.ps1 pub get
powershell -NoProfile -File ../scripts/flutter.ps1 analyze
powershell -NoProfile -File ../scripts/flutter.ps1 test --reporter expanded --concurrency=1
```

SDK/cache ở `.tools`, không sửa PATH toàn máy. Windows từng chặn đường dẫn dài/đổi tên SDK; bootstrap dùng long-path extraction và có thể giữ SDK tại thư mục được ghi trong `.tools/flutter-toolchain.json`. Không di chuyển/xóa SDK đó khi đang dùng. Gói tải được khóa bằng checksum chính thức; phục hồi kiểm tra CRC payload, tách metadata Git cục bộ.

NativeHealthApi mặc định HTTPS và kiểm tra chứng chỉ. `API_BASE_URL` truyền bằng dart-define (mặc định `https://localhost:8443`). CA cục bộ có thể được đóng gói dưới `client/assets/` và chọn qua `API_CA_ASSET`; đây là chứng chỉ public, không được đưa private key vào app. Không có trust-all. ALLOW_LOCAL_HTTP chỉ dành kiểm thử loopback/emulator, mặc định false.

`tools/live_client_check.dart` đã chạy chính lớp `NativeHealthApi` từ `client/lib/api.dart` qua Dart CLI với Backend local thật: kiểm TLS, đăng nhập, grant, WSS, revoke và logout. Báo cáo ghi 10 kiểm tra mạng; không xác nhận Flutter UI, native picker hoặc bản cài đặt Android/Windows.

## Gia đình và quyền hồ sơ

1. Vào **Gia đình → Tạo gia đình**. Chủ gia đình có thể đổi tên nhóm và chọn **Mời thành viên**. Nhập email người nhận, sao chép mã dùng một lần và chuyển riêng cho người được mời. Ứng dụng hiển thị hạn dùng và chưa tự gửi email.
2. Người nhận đăng nhập bằng đúng email rồi chọn **Gia đình → Nhập mã lời mời**. Vai trò trong gia đình quyết định ai được mời thành viên và quản lý nhóm. Chủ gia đình duy nhất cần chỉ định thêm chủ gia đình trước khi rời nhóm.
3. Người quản lý hồ sơ vào **Hồ sơ → Quản lý → Liên kết gia đình**. Từng hồ sơ có danh sách quyền riêng. Thành viên chỉ thấy hồ sơ đã liên kết nếu họ có quyền trên hồ sơ đó.
4. Chọn **Cấp quyền** để chia sẻ với người mới. Dùng **Sửa quyền** trên thẻ của từng người để xem và thay đổi các quyền hiện có. Biểu mẫu giữ nguyên email và các mục đã chọn. Khi có nhiều người thao tác, làm mới danh sách trước khi sửa vì máy chủ lưu toàn bộ năm quyền trong mỗi lần cập nhật.
5. Để dừng chia sẻ, chọn **Thu hồi quyền** và xác nhận. Rời gia đình vẫn giữ các quyền đã cấp riêng. [Ảnh màn hình quản lý](../output/client-preview/grants-mobile.png).

## Kiểm tra màn hình Flutter với Backend cục bộ

Chạy `.tools/firmware-venv/Scripts/python.exe tools/live_family_check.py` từ thư mục dự án khi Backend đã sẵn sàng. Flutter Test mở ứng dụng, đăng ký hai tài khoản tổng hợp rồi dùng chính giao diện để đổi tên, mời và gia nhập gia đình, phân vai, liên kết hồ sơ, cấp, sửa và thu hồi quyền. Mã mời chỉ lưu trong bộ nhớ khi kiểm thử. Không gửi thư ra bên ngoài.

[Kết quả A01–A08](../output/local-family-verification.json) được tạo sau khi đối chiếu nhật ký cấp và thu hồi quyền trong PostgreSQL. Thành viên thử đã rời gia đình, quyền xem đã thu hồi và không còn phiên đăng nhập hoạt động của hai tài khoản này. Tài khoản tổng hợp, gia đình, hồ sơ và lịch sử thao tác được giữ trong database cục bộ.

Đã chạy riêng màn hình **Lịch sử** trong Flutter Test với REST HTTPS, PostgreSQL và MQTT trên máy. [Kết quả](../output/local-history-verification.json) ghi nhận 52 mẫu tổng hợp trùng thời điểm, 50 mẫu hợp lệ với trung bình 75 bpm và 97% SpO2. Flutter hiển thị 50 mẫu, chuyển sang 2 mẫu cũ hơn, quay lại 50 mẫu và chuyển sang bộ lọc 7 ngày. Kiểm tra này dùng phiên thử được tạo trước khi mở màn hình. Nó chưa bao gồm thao tác đăng nhập từ giao diện hoặc thử trên thiết bị thật.

Luồng này còn kiểm tra màn hình **Cảnh báo** và **Thông báo**. Hai mẫu cuối có chất lượng không chắc chắn, nên hệ thống kết thúc sự kiện với lý do thiếu số đo hợp lệ. Flutter mở chi tiết quy tắc lúc phát cảnh báo, đánh dấu thông báo đã đọc rồi xác nhận đã xem. Backend trả về cả hai mốc thời gian cho đúng sự kiện. Phạm vi kiểm tra chỉ gồm thông báo trong ứng dụng.

Để chạy lại khi các dịch vụ đã hoạt động, dùng `.tools/firmware-venv/Scripts/python.exe tools/live_history_check.py` tại thư mục dự án. Chương trình tạo tài khoản và thiết bị thử riêng, tạo QR rồi chạy `client/live/device_claim_test.dart` để nhận và gán thiết bị. Sau khi xác nhận mã dùng lại bị từ chối, chương trình gửi số đo tổng hợp qua MQTT rồi chạy `client/live/history_test.dart`. Khi kết thúc, chương trình kiểm tra quy tắc thử đã tắt, phiên đã đăng xuất, thiết bị đã gỡ khỏi hồ sơ và tài khoản MQTT thử đã bị loại khỏi cấu hình broker. Dữ liệu lịch sử thử vẫn thuộc hồ sơ tổng hợp trong PostgreSQL.

## Bản Windows và giới hạn kiểm thử

[Bản Windows](windows.md) dùng Flutter assemble và MinGW-w64 có sẵn. EXE đã qua kiểm tra khung hình đầu tiên. [Bài thử Windows riêng](../output/local-windows-verification.json) kiểm chứng đăng ký, hồ sơ, đăng nhập lại và trạng thái WSS ban đầu. Android còn thiếu SDK.

File selector 1.1.0 đã được liên kết với ứng dụng Windows qua MinGW-w64. [Bài thử hộp thoại Windows](../output/windows-picker-verification.json) đã mở PNG, TXT và PDF trong tiến trình kiểm thử dùng cùng EXE. Từ thư mục `client`, chạy `../scripts/dart.ps1 analyze lib test live tool` và `../scripts/flutter.ps1 test --no-pub --reporter expanded --concurrency=1` với các gói đã tải. Xem [cách chạy kiểm thử Windows](windows.md#kiểm-tra-riêng-hộp-thoại).

Đã chuẩn bị `tools/install_windows_buildtools.ps1`: nguồn Microsoft, kiểm chữ ký Microsoft, chỉ chọn VCTools + recommended components, install path trong .tools và không restart. Installer cũng thêm thành phần dùng chung/Windows SDK ngoài dự án. Auto-review đã từ chối chạy vì thay đổi máy-wide chưa được người dùng cho phép cụ thể; installer chưa được chạy. Cần người dùng cho phép trước khi thử cài lại, không dùng cách gián tiếp để vượt từ chối.

Ảnh ở `output/client-preview/` được render bởi Flutter widget tests với dữ liệu tổng hợp, không phải số đo thật hoặc ảnh ứng dụng native đã triển khai. Các form ngoài luồng login/live/security chưa được kiểm thử end-to-end với Backend từ ứng dụng native.

Nguồn API UI: [Material UI chính thức](https://pub.dev/packages/material_ui), [Flutter Windows setup](https://docs.flutter.dev/platform-integration/windows/setup), [Microsoft installer parameters](https://learn.microsoft.com/en-us/visualstudio/install/use-command-line-parameters-to-install-visual-studio), [Tomcat WebSocket timeouts](https://tomcat.apache.org/tomcat-10.1-doc/web-socket-howto.html).
