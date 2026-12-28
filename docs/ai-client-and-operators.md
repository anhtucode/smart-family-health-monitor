# Giao diện AI và công cụ quản trị

Mã chính: `client/lib/chat.dart`, `client/lib/knowledge.dart`, các phương thức REST/multipart/ảnh trong `api.dart` và kiểm phiên trong `session.dart`. UI gọi Backend; không nhận service key AI, không gọi trực tiếp Ollama/FastAPI/SQL/MQTT.

## Sử dụng AI

1. Đăng nhập, mở **Trợ lý AI**, tạo hoặc chọn hội thoại.
2. Nếu hỏi số liệu cá nhân, mở phần chọn hồ sơ và chọn tối đa 4 hồ sơ có quyền `VIEW_HEALTH`. Cuộn danh sách để tìm người cần hỏi. Nếu chọn một người, tên hồ sơ xuất hiện ngay trên cuộc trò chuyện. Kiểm tra tên trước khi gửi. Có thể bỏ chọn tất cả để hỏi kiến thức chung.
3. Nhập câu hỏi tối đa 4000 ký tự, gửi một lượt tại một thời điểm. Lỗi AI hiển thị rõ, không thay bằng câu trả lời/số đo mẫu. Không tự gửi lại khi timeout; kiểm tra lịch sử trước khi thử lại.
4. Đọc citation `[1]`, `[2]`: tên tài liệu, nhà xuất bản, phiên bản và trang lấy từ Backend. Chạm để xem nguồn ngay trong app.
5. Xem tin cũ theo trang 50 tin; quay lại trang mới hơn. Danh sách hội thoại cũng phân trang, không bị giới hạn mất các hội thoại sau 100 bản ghi.
6. Lưu trữ để ngừng gửi, mở lại khi cần. Xóa cần xác nhận và chỉ tác động hội thoại thuộc tài khoản hiện tại.

POST câu hỏi có timeout client 120 giây để phù hợp deadline Backend 110 giây; các thao tác thông thường vẫn có timeout ngắn. Đây là giới hạn kỹ thuật, không bảo đảm model sẽ phản hồi trong thời gian đó.

## Quyền, phiên và dữ liệu cũ

- Mỗi 5 giây kiểm tra lại trang tin đang đọc và danh sách hồ sơ được phép hỏi; không chỉ làm mới trang tin gần nhất khi người dùng đang đọc trang cũ.
- Backend trả REDACTED/SOURCE_WITHDRAWN thì thay nội dung và bỏ citation. Lỗi đọc/lỗi mạng cũng xóa nội dung đang hiển thị; không tiếp tục dùng dữ liệu quyền chưa xác nhận.
- Sau 12 giây không kiểm tra được quyền và nguồn, ứng dụng ẩn tin nhắn hoặc tài liệu đang xem. Khi ứng dụng mất trạng thái hoạt động, Flutter ẩn phần nội dung trò chuyện, danh sách hồ sơ và ô nhập. Một câu hỏi gửi trước đó vẫn có thể hoàn thành trên máy chủ. Phản hồi muộn không được phép tải lại lịch sử khi ứng dụng đang ở nền.
- Khi quay lại, ứng dụng tải lại lịch sử và danh sách hồ sơ. Nếu đã chọn hồ sơ trước đó, nút **Gửi** chỉ mở lại sau khi ứng dụng kiểm tra xong danh sách. Hồ sơ đã mất quyền sẽ bị bỏ chọn. Hai kiểm thử tương ứng dùng phản hồi đến muộn và danh sách 15 hồ sơ.
- 401 làm mất phiên và toàn bộ route bảo vệ. 403 khi hỏi số liệu làm bỏ các trang sức khỏe đã mở. Mất Knowledge Admin bỏ toàn bộ route quản trị và cập nhật flag tài khoản.
- Request giữ bearer tại thời điểm bắt đầu. Kết quả của tài khoản A không được dùng sau khi chuyển sang B; 401 muộn của A không đăng xuất B.
- Đây là bảo vệ hiển thị và yêu cầu tiếp theo, không thu hồi nội dung đã được người dùng sao chép/tải trước đó.

## Xem tài liệu trên Android và Windows

TXT được xem như văn bản UTF-8 chọn/copy được. PDF dùng ảnh trang do Backend render, giữ số trang thật; có chuyển trang và zoom. Không chuyển bearer sang URL trình duyệt, không cần plugin PDF riêng.

| API mới | Hành vi |
|---|---|
| `GET /api/knowledge/documents/{id}/preview` | JSON loại tệp; TXT có text tối đa 220.000 ký tự, PDF có page_count tối đa 200 |
| `GET .../preview/pages/{page}` | PNG một trang, tối đa 1600 px mỗi chiều và 10 MiB; no-store/nosniff |

Mọi request kiểm lại phiên/quyền nguồn: Admin xem được bản chờ duyệt; người dùng thường chỉ xem APPROVED/INDEXED/effective. Kiểm lại lần nữa sau khi trích xuất/render để chặn nguồn mất hiệu lực trong lúc xử lý. Ảnh chỉ lưu trong bộ nhớ client, không tự xuất tệp ra thư mục người dùng.

## Quản trị tài liệu

Knowledge Admin mở **Trợ lý AI → Tài liệu kiến thức**. Nút làm mới hội thoại cũng cập nhật quyền từ `/api/auth/me`, nên quyền vừa được operator cấp có thể hiện mà không phải đăng nhập lại.

Chọn PDF/TXT qua hộp chọn tệp hệ thống (`file_selector` **1.1.0** chính thức Flutter), nhập tên/nhà xuất bản/phiên bản và URL HTTPS nếu có. Client giới hạn 10 MiB, gửi multipart có bearer tới Backend; tên/đường dẫn cục bộ không dùng làm storage key.

Duyệt/từ chối, index và công bố là các thao tác riêng, không tự duyệt hoặc tự công bố sau upload. Nút công bố chỉ xuất hiện sau INDEXED. Thu hồi là kết thúc phiên bản; nội dung sửa đổi cần tải bản mới. Danh sách poll để cập nhật job index. Quyền trên nút không thay thế kiểm tra Backend.

[Bản Windows](windows.md) đã liên kết plugin chọn tệp trực tiếp bằng MinGW-w64. [Bài thử riêng với hộp thoại Windows](../output/windows-picker-verification.json) đã hủy chọn, mở TXT tiếng Việt, chọn PDF, tải lên và đối chiếu từng byte qua HTTPS. Bài thử AI dùng tệp mẫu để kiểm tra bước duyệt và truy xuất. Hộp thoại Android còn cần kiểm chứng.

## Quản trị tài liệu trên máy Windows của dự án

Người vận hành đăng ký tài khoản trong ứng dụng và mở các dịch vụ bằng [Mo_ung_dung.cmd](../Mo_ung_dung.cmd). Từ PowerShell tại thư mục dự án, nhập địa chỉ của đúng tài khoản cần kiểm tra.

```powershell
$email = Read-Host 'Email tai khoan da dang ky'
powershell -NoProfile -File scripts/local-knowledge-admin.ps1 -Email $email
```

Khi bỏ qua `-Mode`, lệnh chỉ trả trạng thái. Để cấp quyền quản trị kho kiến thức cho tài khoản này, người vận hành chạy riêng lệnh sau.

```powershell
powershell -NoProfile -File scripts/local-knowledge-admin.ps1 -Email $email -Mode grant
```

Trong **Trợ lý AI**, nhấn **Làm mới hội thoại** để cập nhật quyền. Chọn **Tài liệu kiến thức → Tải tài liệu**, điền tên, nhà xuất bản, phiên bản và chọn tệp. Kiểm tra nội dung trước khi duyệt. Lập chỉ mục và công bố là hai bước riêng. Chỉ công bố tài liệu phù hợp cho tất cả người dùng được phép truy cập kho. Không đưa thông tin cá nhân vào tệp.

Để thu hồi quyền quản trị, chạy lệnh dưới đây. Nếu muốn gỡ một nguồn khỏi kết quả hỏi đáp, dùng **Ngừng công bố** cho nguồn đó. Thu hồi quyền quản trị của một tài khoản vẫn giữ nguyên trạng thái công bố của tài liệu.

```powershell
powershell -NoProfile -File scripts/local-knowledge-admin.ps1 -Email $email -Mode revoke
```

Công cụ chỉ làm việc với dịch vụ và PostgreSQL của dự án trên máy này. Nó kiểm tra mã băm Backend, gọi lệnh quản trị Spring Boot và đối chiếu trạng thái cùng nhật ký sau thay đổi. Lặp lại lệnh khi quyền đã đúng sẽ giữ nguyên trạng thái. Mật khẩu cơ sở dữ liệu được truyền qua môi trường của tiến trình con.

[Kiểm tra quản trị cục bộ](../output/local-knowledge-operator.json) xác nhận tài khoản chưa đăng ký bị từ chối, chế độ xem trạng thái giữ nguyên quyền và mỗi thao tác cấp hoặc thu hồi chỉ tạo một bản ghi nhật ký dù gọi lặp lại. Bài thử dùng tài khoản tổng hợp và không giữ lại quyền quản trị.

## Quản trị trên môi trường có cấu hình cơ sở dữ liệu riêng

Tạo tài khoản bằng luồng đăng ký trước, build Backend và cấu hình `DATABASE_URL`, `DATABASE_USER`, `DATABASE_PASSWORD` trong môi trường operator tin cậy trỏ tới database ứng dụng đã khởi tạo. Không để mật khẩu trên command line.

```powershell
powershell -NoProfile -File scripts/knowledge-admin.ps1 -Email 'user@example.test' -Mode grant
powershell -NoProfile -File scripts/knowledge-admin.ps1 -Email 'user@example.test' -Mode revoke
```

Lệnh chạy một lần, tắt MQTT/background jobs, cập nhật đúng email đã đăng ký và tự thoát. Audit có actor null (operator ngoài phiên web), target tài khoản và action GRANTED/REVOKED. Không có HTTP route tự cấp quyền này. Knowledge Admin vẫn không tự có VIEW_HEALTH của người khác. Không kết hợp lệnh này với provision thiết bị trong một lần chạy.

Lệnh đã được kiểm thử bằng process Java thật với PostgreSQL metadata. Cấu hình chạy ứng dụng vẫn yêu cầu pgvector V9; bộ test cố ý không chạy vector nên không chứng minh runtime pgvector đã sẵn sàng.

## Chạy kiểm thử Flutter với mô hình cục bộ

Trên máy đã [chuẩn bị dịch vụ](local-runtime.md), chạy lần lượt từ thư mục dự án. Mỗi lượt dùng hai tài khoản tổng hợp mới. Chỉ chạy trên môi trường phát triển của dự án vì tài liệu kỹ thuật thử được công bố tạm thời trong kho dùng chung trên máy.

```powershell
powershell -NoProfile -File scripts/local-stack.ps1 -Action start
.tools/firmware-venv/Scripts/python.exe tools/live_assistant_check.py
.tools/firmware-venv/Scripts/python.exe tools/assistant_demo.py
```

1. Chương trình gửi bảy mẫu tổng hợp qua MQTT rồi đóng phiên đo và hủy gán. Bốn mẫu hợp lệ có nhịp tim trung bình 85 bpm và SpO₂ trung bình 97,5%. Hai mẫu không hợp lệ và một mẫu chưa chắc chắn bị loại. Quyền xem chỉ cấp cho tài khoản đọc của lượt thử.
2. Tài khoản quản trị thử dùng màn hình Flutter để tải và xem tệp TXT kỹ thuật, duyệt, yêu cầu lập chỉ mục và công bố. Chương trình kiểm tra tài khoản đọc bị từ chối khi tài liệu đã có chỉ mục nhưng chưa được công bố.
3. Người đọc chọn hồ sơ, hỏi câu kết hợp số liệu và kiến thức. Chương trình so sánh kết quả trên màn hình với hai giá trị đã tính trước và kiểm tra trích dẫn trỏ đúng tài liệu. Sau khi lưu trữ và mở lại hội thoại, chương trình thu hồi quyền xem hồ sơ và kiểm tra nội dung đã ẩn.
4. Người đọc tạo hội thoại khác, hỏi về hiện tượng mất tiếp xúc cảm biến và mở trích dẫn. Khi quản trị viên ngừng công bố, ứng dụng phải ẩn tài liệu đang mở và phần trả lời liên quan.
5. Hai hội thoại thử được xóa qua giao diện. Chương trình kiểm tra dữ liệu vector trong PostgreSQL, quyền quản trị, quyền đọc, trạng thái ngừng công bố, tài khoản MQTT và các phiên đăng nhập. Chỉ khi kiểm tra đạt mới ghi báo cáo và xuất ba ảnh. Tài khoản tổng hợp, lịch sử số đo và tài liệu thử đã ngừng công bố vẫn ở trên máy.

Mã kiểm thử truyền tệp TXT qua hàm chọn tệp của giao diện và dùng phiên đăng nhập thử tạo sẵn. Quyền quản trị chỉ áp dụng cho tài khoản do chương trình vừa tạo. Việc duyệt và công bố trong kịch bản này chỉ áp dụng cho tài liệu kỹ thuật tổng hợp đó. Không dùng bản thảo kiến thức y khoa trong thư mục dự án.

## Bằng chứng và phần còn lại

Kiểm thử gồm HTTP loopback cho JSON/multipart/PNG và không theo redirect, race đổi tài khoản, widget chat/quyền/nguồn/phiên/app nền, upload/review/index/publication và ảnh layout desktop/mobile. Backend có test vượt 100 hội thoại, operator process thật và ảnh PDF hai trang được kiểm màu/kích thước/quyền.

Ảnh ở `output/client-preview/` dùng dữ liệu tổng hợp; không chứng minh model thật, native build hoặc UI → Backend toàn tuyến. Runtime pgvector/model đã có các workflow TXT/PDF và Health kiểm chứng riêng trong [hướng dẫn local](local-runtime.md). Client có thêm [luồng Push Android](android-push.md) và 18 test coordinator bằng adapter giả lập. Còn native picker/build/end-to-end, Firebase/Windows WNS trên thiết bị thật, firmware và vận hành.

Nguồn plugin: [file_selector chính thức và phạm vi hỗ trợ](https://pub.dev/packages/file_selector).
