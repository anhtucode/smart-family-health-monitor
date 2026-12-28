# Chạy Smart Family Health trên Windows

Có [công cụ dựng bản kết nối máy chủ HTTPS riêng](windows-server.md) khi đã có API/VPS. Bản phát hành và báo cáo của công cụ này tách riêng với bản local dùng để demo.

## Mở lần đầu

Từ thư mục `Final_Project`, nhấp đúp **[Mo_voi_cam_bien_mo_phong.cmd](../Mo_voi_cam_bien_mo_phong.cmd)**. Trình mở kiểm tra các tệp ứng dụng, khởi động dịch vụ trên máy, mở Flutter rồi chuẩn bị một cảm biến mô phỏng. Chờ dòng `Cam bien MO PHONG da ket noi MQTT/TLS`. Giữ cửa sổ lệnh mở trong lúc đo. Chỉ dùng hồ sơ thử vì thiết bị này phát số liệu tổng hợp.

Nếu chỉ cần đăng nhập, quản lý hồ sơ, xem lịch sử hoặc hỏi AI, mở **[Mo_ung_dung.cmd](../Mo_ung_dung.cmd)**. Trình mở dùng đúng bản đã kiểm tra, theo trường `folder` trong [windows-release.json](../output/windows-release.json). Giữ nguyên thư mục chứa EXE, DLL và thư mục `data`.

1. Chọn **Chưa có tài khoản? Đăng ký**, nhập tên, email và mật khẩu từ 12 ký tự, tối đa 72 byte UTF-8. Dùng một tài khoản thử riêng.
2. Trong **Hồ sơ sức khỏe**, chọn **Tạo hồ sơ** và đặt tên dễ nhận biết, chẳng hạn *Hồ sơ mô phỏng*.
3. Mở hồ sơ, chọn **Quản lý → Chọn ảnh QR**. Trong ô tên tệp của hộp thoại, dán đường dẫn PNG mà cửa sổ mô phỏng hiển thị. Ảnh nằm tại `.runtime\local-stack\windows-simulator\device.json.claim.png` của dự án. Chọn **Nhận thiết bị**.
4. Chọn **Gán vào hồ sơ → Xác nhận gán**. Sau khi gán, chọn **Bật giám sát** và mở **Giám sát**. Khi thiết bị xác nhận lệnh, bạn có thể xem nhịp tim, SpO2 và tín hiệu RED/IR. Mở **Lịch sử** để xem lại.
5. Trước khi đóng, chọn **Dừng giám sát** và chờ xác nhận. Sau đó nhấn Enter ở cửa sổ mô phỏng để dừng cảm biến. Đăng xuất khi dùng xong.

Mỗi lần mở tiếp theo, trình mô phỏng dùng lại thiết bị đã cấp. Đăng nhập đúng tài khoản đã nhận thiết bị. Chỉ nhận QR một lần. Mã chưa dùng hết hạn sau 7 ngày. Nếu ảnh không mở được, có thể chọn **Nhận bằng mã** và nhập riêng giá trị `enrollment_token` trong tệp `device.json` cùng thư mục. Tệp này còn chứa mật khẩu MQTT. Không tải tệp JSON lên ứng dụng, chia sẻ ảnh QR hoặc dùng chúng trong bài báo cáo.

Nếu mã đã hết hạn trước khi nhận, dừng trình mô phỏng, giữ riêng thư mục `windows-simulator` bằng cách đổi tên nó trong thư mục bảo vệ `.runtime\local-stack`, rồi mở lại trình mô phỏng để cấp thiết bị mới. Không làm bước này với thiết bị đã nhận.

Đóng cửa sổ ứng dụng vẫn giữ dịch vụ cục bộ. Để dừng dịch vụ sau khi dừng cảm biến, chạy `powershell -NoProfile -File scripts/local-stack.ps1 -Action stop` từ thư mục dự án.

## Xem tín hiệu của phiên đo dài

1. Để cảm biến mô phỏng chạy khoảng 35 giây rồi chọn **Dừng giám sát**. Chờ thiết bị xác nhận và giữ nguyên liên kết với hồ sơ.
2. Chọn **Tín hiệu PPG**. Ứng dụng mở phiên gần nhất. Nhấn dòng có tần số và số mẫu đã lưu để xem danh sách khối. Chọn một khối **Đã lưu** để xem hai đường RED và IR. Số khối bắt đầu từ 0.
3. Nếu có hơn 25 khối, nhấn mũi tên ở cuối màn hình để chuyển trang. Khối 25 nằm ở đầu trang thứ hai. Hai nút bên cạnh số bản ghi ở phía trên chỉ xuất hiện khi phiên có nhiều bản ghi.
4. Nếu còn đo, nhấn **Tải lại tín hiệu** để xem dữ liệu mới. Khi phiên chưa có bản tin kết thúc hoặc có khối bị thiếu, ứng dụng báo tình trạng đó. Khối thiếu không có biểu đồ và không được tính như mẫu đo thực.

[Ảnh khối 25 trên Windows](../output/local-windows/ppg-page-2.png) cho thấy hai tín hiệu mô phỏng và dải khối trên trang thứ hai. [Bài thử Windows](../output/windows-monitoring-verification.json) dùng chương trình kiểm thử biên dịch riêng với cùng mã giao diện. Chương trình tự gọi các thao tác trên màn hình, không dùng chuột hay bàn phím vật lý.

## Hỏi trợ lý bằng tiếng Việt

1. Sau khi có phiên đo thử, chọn **Trợ lý AI → Hội thoại mới**. Mở phần chọn hồ sơ và đánh dấu đúng hồ sơ đã đo.
2. Nhập “Trong 7 ngày qua, nhịp tim trung bình của hồ sơ đã chọn là bao nhiêu?”. Backend tính trung bình trên những mẫu hợp lệ trong khoảng thời gian đã hỏi.
3. Để thử cả phần giải thích có nguồn, người vận hành có thể [cấp quyền quản trị tài liệu trên máy này](ai-client-and-operators.md#quản-trị-tài-liệu-trên-máy-windows-của-dự-án). Chọn một tài liệu phù hợp, kiểm tra và công bố theo quy trình. Nguồn dùng trong bài thử tự động đã được rút khi kết thúc.
4. Khi kho đã có tài liệu phù hợp, hỏi “Tính nhịp tim và SpO₂ trung bình của hồ sơ đã chọn trong 7 ngày qua. Đồng thời giải thích theo tài liệu cách hiển thị số đo khi cảm biến mất tiếp xúc.” Chọn dòng trích dẫn để xem trang nguồn. Nếu không tìm được nguồn, xem lại trạng thái công bố và nội dung tài liệu.

Xem [câu trả lời thử trên Windows](../output/local-windows/windows-chat.png) và [trang PDF được trích dẫn](../output/local-windows/windows-source.png). Trong bài thử, câu hỏi dùng một khoảng thời gian cố định có 7 mẫu tổng hợp.

## Bản chạy trên máy này

Flutter biên dịch trước mã Dart ở `lib/main.dart` cho Windows x64. Trình biên dịch MinGW-w64 sẵn có liên kết mã cửa sổ, thư viện Flutter và plugin chọn tệp. Bộ dựng chỉ bỏ khai báo COM trùng trong bản sao tạm của plugin. Mã nguồn trong bộ nhớ đệm và cài đặt hệ thống được giữ nguyên.

Bản này dùng địa chỉ `https://localhost:8443` và chứng chỉ CA công khai của dự án. Khóa bí mật nằm ngoài ứng dụng. Nếu máy chủ cấp lại CA, đối chiếu và cập nhật `client/assets/local-ca.pem` từ `output/local-ca.pem`, sau đó dựng lại. Chạy các lệnh sau tại thư mục dự án đã chuẩn bị công cụ.

```powershell
.tools/firmware-venv/Scripts/python.exe tools/windows_release.py
powershell -NoProfile -File scripts/windows.ps1 -Check -Simulator
.tools/firmware-venv/Scripts/python.exe tools/live_windows_check.py
.tools/firmware-venv/Scripts/python.exe tools/live_windows_monitor.py
.tools/firmware-venv/Scripts/python.exe tools/live_windows_assistant.py
.tools/firmware-venv/Scripts/python.exe tools/live_windows_picker.py
.tools/firmware-venv/Scripts/python.exe tools/verify_client.py
.tools/firmware-venv/Scripts/python.exe tools/verify_local_runtime.py
```

Mỗi lần dựng tiếp theo tạo thư mục mới để giữ bản cũ. Hai tệp CMD dùng phiên bản ghi trong [bảng mã băm bản Windows](../output/windows-release.json). Tùy chọn `-Check -Simulator` kiểm tra một thiết bị dùng riêng cho bài thử, sau đó dừng nó và thu hồi tài khoản thử trên broker.

## Phạm vi kiểm chứng

- EXE đi kèm đã dựng được khung hình Flutter đầu tiên ở chế độ `--check-startup`.
- [Bài thử Windows](../output/local-windows-verification.json) dùng cùng EXE và DLL, với mã Dart kiểm thử được biên dịch riêng. Bài thử gọi các hàm xử lý trên biểu mẫu thật, đăng ký tài khoản tổng hợp, tạo hồ sơ qua HTTPS, nhận trạng thái đầu tiên qua WSS và đăng nhập lại. PostgreSQL xác nhận hai phiên đều đã bị thu hồi. Hồ sơ thử vẫn nằm trong cơ sở dữ liệu cục bộ.
- [Màn đăng nhập](../output/local-windows/login.png) và [màn hồ sơ](../output/local-windows/profile.png) được ghi lại từ Flutter Windows trong lần kiểm tra đó. [Kết quả mô phỏng](../output/windows-simulator-verification.json) kiểm tra tạo QR và kết nối MQTT riêng.
- [Bài thử giám sát Windows](../output/windows-monitoring-verification.json) dùng phiên đăng nhập tổng hợp đã chuẩn bị sẵn và một cảm biến mô phỏng riêng. Flutter đọc trực tiếp PNG, giải mã QR, điền biểu mẫu **Nhận bằng mã** rồi gán thiết bị. Bài thử bật giám sát, chờ ít nhất 5 giá trị nhịp tim khác nhau, dừng đo, mở lịch sử và hủy gán. Lượt chạy trên bản Windows hiện tại xác nhận cả hai lệnh, lưu 29 số đo hợp lệ và 2.932 cặp RED/IR trong 30 khối, rồi hoàn tất phiên và hủy gán. Xem [lúc đang đo](../output/local-windows/live.png) và [lịch sử sau khi dừng](../output/local-windows/history.png).
- [Bài thử AI Windows](../output/windows-assistant-verification.json) dùng hai tài khoản mô phỏng. Mã kiểm thử tạo phiên đăng nhập và tải PDF qua API. Flutter chọn hồ sơ, gửi câu hỏi, hiển thị kết quả, lưu trữ rồi mở lại hội thoại, mở đúng trang 2 và chuyển qua lại giữa hai trang. Khi nguồn ngừng công bố hoặc quyền xem hồ sơ bị thu hồi, ứng dụng ẩn nội dung tương ứng. Bài thử kết thúc bằng việc xóa hội thoại thử và thu hồi quyền tạm.
- [Bài thử hộp thoại Windows](../output/windows-picker-verification.json) đã xác nhận cả hai thao tác hủy, đọc TXT có tên và nội dung tiếng Việt, nhận thiết bị bằng ảnh QR và tải PDF qua biểu mẫu quản trị. [Ảnh xác nhận nhận thiết bị](../output/local-windows/qr-confirm.png) được chụp sau khi giải mã QR và trước khi người dùng xác nhận.
- [Bài thử lịch sử và thông báo Windows](../output/windows-history-verification.json) dùng 52 số đo giả, kiểm tra thống kê 50 mẫu hợp lệ, phân trang hai chiều, lọc bảy ngày, mở chi tiết cảnh báo và xác nhận đã xem. PostgreSQL lưu đủ hai mốc đã đọc và xác nhận.
- [Bài thử quy tắc Windows](../output/windows-rules-verification.json) tạo quy tắc qua biểu mẫu, sửa ngưỡng và thời gian duy trì, rồi tắt quy tắc. Máy chủ từ chối cập nhật dùng phiên bản cũ với mã 409. [Ảnh sau khi tắt](../output/local-windows/rule-disabled.png) cho thấy cấu hình thử được lưu.
- Chưa kiểm tra bằng chuột và bàn phím vật lý, camera hoặc Push Windows. Bản này chưa ký số và chưa kiểm chứng trên máy khác. Dữ liệu mô phỏng không chứng minh độ chính xác y khoa.

[Báo cáo tổng hợp Windows](../output/windows-workflows-verification.json) xác nhận cả năm luồng giám sát, lịch sử/cảnh báo, quy tắc, AI/RAG và chọn tệp khớp bản chạy hiện tại. Chạy tools/verify_windows_regression.py để đối chiếu lại. Các ca dùng dữ liệu giả và điểm vào Dart kiểm thử riêng với cùng EXE và tài nguyên của bản đóng gói.

### Kiểm tra riêng hộp thoại

Chạy `.tools/firmware-venv/Scripts/python.exe tools/windows_picker_driver.py` để kiểm tra hủy chọn ảnh, hủy chọn tài liệu và mở TXT. Bài thử này cần bản Windows đã qua kiểm tra biểu mẫu. Bộ điều khiển tạo [màn hình Windows riêng](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-createdesktopw) cho tiến trình thử và chỉ thao tác với các hộp thoại của tiến trình đó. Màn hình người dùng, con trỏ và bộ nhớ tạm không tham gia.

Lệnh `tools/live_windows_picker.py` chạy thêm hai biểu mẫu qua HTTPS với một tài khoản thử và thiết bị mô phỏng mới. Bài thử xác nhận danh sách thiết bị vẫn trống trước khi bấm **Nhận thiết bị**, sau đó kiểm tra chính xác mã thiết bị trong PostgreSQL và mã HTTP 409 khi dùng lại QR. Thiết bị thử không được gán vào hồ sơ hay đăng ký với broker. Tệp QR và tệp cấp thiết bị tạm được dọn sau lượt chạy.

Với biểu mẫu tài liệu, bài thử chỉ cấp quyền quản trị tạm cho tài khoản tổng hợp. Nó tải lên PDF mẫu, đối chiếu nội dung tải lại với tệp gốc, đánh dấu tài liệu thử là **Đã từ chối**, thu hồi quyền và đăng xuất. Tài khoản, hồ sơ, thiết bị và bản ghi tài liệu thử vẫn nằm trong cơ sở dữ liệu cục bộ. Tài liệu không được lập chỉ mục hay công bố. Báo cáo kiểm thử được đối chiếu với mã băm của bản Windows và Backend hiện tại.

### Chuẩn bị WNS

Đã tích hợp WindowsPushDevice với PushCoordinator và đóng gói helper trong thư mục notifications cạnh EXE. Helper kèm .NET Runtime riêng, sử dụng Windows App Runtime 1.8 đã có trên máy. [Báo cáo native](../output/windows-notifications-preparation.json) xác nhận nạp API thành công và thử giao tiếp mà không đăng ký kênh. [75 kiểm thử client](../output/windows-push-client-tests.log) đã đạt, gồm một ca giao tiếp với helper thật qua pipe. Có thêm 24 ca giải mã UUID native.

[Báo cáo tích hợp](../output/windows-push-integration.json) đối chiếu helper đã thử với bản đóng gói, ghi lại mã băm các nguồn và kiểm tra bản Windows mới đã qua biểu mẫu đăng ký, đăng nhập lại, tạo hồ sơ và WSS. Chạy tools/verify_windows_push.py để kiểm tra lại bằng chứng này. Các phép thử hiện tại không bật nhận hoặc yêu cầu kênh từ Microsoft.

Bản mặc định chưa bật WNS. Khi có Object ID service principal thật, dùng cấu hình public và dựng lại theo [hướng dẫn helper](../native/windows-notifications/README.md). Mã đã có xử lý đăng ký sau khi người dùng bật nhận, lấy và gia hạn kênh, dừng nhận khi tắt hoặc đăng xuất, chuyển UUID sang Flutter và kiểm tra lại quyền trên Backend. Đường kích hoạt từ toast sau khi ứng dụng đóng đã có mã, nhưng chưa kiểm chứng với thông báo WNS thật. Không coi phép thử pipe hoặc API là chứng minh đã nhận thông báo.
