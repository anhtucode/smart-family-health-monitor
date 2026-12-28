# Chuẩn bị thông báo Windows

Thư mục này chứa helper Windows App SDK và giao tiếp với bộ điều phối thông báo Flutter. Chế độ --probe kiểm tra API mà không đăng ký trình nhận hoặc yêu cầu kênh. Chế độ --serve dùng một pipe riêng để nhận các thao tác bật nhận, lấy kênh và dừng nhận. Thông tin đăng nhập Backend không đi qua helper.

Chạy từ thư mục gốc của dự án.

```powershell
.tools/firmware-venv/Scripts/python.exe tools/bootstrap_dotnet.py
.tools/firmware-venv/Scripts/python.exe tools/build_windows_notifications.py
```

Bootstrap tải SDK .NET 10.0.405 từ Microsoft và đối chiếu SHA-512 với metadata chính thức. Bản dựng dùng Windows App SDK 1.8.260921001 và khóa NuGet trong packages.lock.json. Helper kèm .NET Runtime riêng và giấy phép tương ứng. Windows App Runtime 1.8 vẫn cần có trên máy đích. Script không tự cài runtime này hoặc đăng ký trình nhận trong lúc kiểm tra.

Báo cáo sau khi chạy thành công nằm ở output/windows-notifications-preparation.json. Giá trị push_api_supported chỉ mô tả API trên máy này. Nó không chứng minh đã có kênh nhận hoặc thông báo đã tới người dùng.

Flutter dùng WindowsPushDevice khi chạy trên Windows. Bản mặc định chưa bật WNS. Khi đã có Object ID thật, tạo .tools/windows-push.json chỉ chứa trường chuỗi remote_object_id rồi dựng lại bằng tools/windows_release.py. Không đặt client secret vào tệp này. Object ID được đưa vào bản dựng dưới tên WNS_REMOTE_ID cùng ENABLE_WINDOWS_PUSH=true. Lệnh đóng gói đối chiếu source và các tệp helper với báo cáo trước khi sao chép vào thư mục notifications cạnh EXE.

Khi người dùng bật nhận trong ứng dụng, helper đăng ký hai handler trước khi gọi Register và lấy trạng thái cho phép từ Windows. Nó yêu cầu kênh khi Flutter lấy token, giới hạn thời gian chờ và gia hạn trước khi kênh hết hạn. Bộ điều phối gắn kênh với phiên Backend hiện tại. Khi tắt hoặc đăng xuất, helper đóng kênh, xóa toast cũ và hủy đăng ký. Callback chỉ chuyển UUID hợp lệ, Flutter đọc lại thông báo qua Backend để kiểm tra quyền.

Helper có đường xử lý kích hoạt khi nhấn toast sau khi ứng dụng đóng. Nó mở EXE cùng gói với một notification_id, ứng dụng yêu cầu đăng nhập rồi kiểm tra lại quyền. Đường kích hoạt này và việc nhận WNS thực tế chưa được kiểm chứng bằng tài khoản Microsoft Entra. Không coi việc biên dịch, kiểm tra API hoặc thử pipe là chứng minh đã nhận được thông báo.

Kiểm thử parser native dùng tools/test_windows_notifications.py. Kiểm thử Flutter dùng test/windows_push_test.dart và test/push_test.dart. Có thể đặt biến môi trường FH_WINDOWS_PUSH_HELPER trỏ tới helper đã dựng để chạy thêm test/windows_push_process_test.dart với pipe thật. Ca này chỉ gọi probe, lấy token khi chưa cho phép, dừng và thử thao tác không hợp lệ.

Theo [hướng dẫn WNS của Microsoft](https://learn.microsoft.com/en-us/windows/apps/develop/notifications/push-notifications/push-quickstart), cần đăng ký ứng dụng Microsoft Entra và phân biệt các định danh sau.

| Thông tin | Sử dụng |
| --- | --- |
| Application (client) ID | Backend xin access token và đăng ký kích hoạt ứng dụng |
| Directory (tenant) ID | Backend xác định địa chỉ cấp access token |
| Object ID của service principal trong Managed application | Client xin kênh bằng CreateChannelAsync |
| Client secret | Chỉ giữ tại Backend để xin access token |

Object ID dùng cho kênh không phải Object ID trên trang App registrations. Không đưa client secret vào bản Flutter hoặc helper. Khi ứng dụng có package identity, còn cần khai báo COM activator và ánh xạ Package Family Name theo hướng dẫn Microsoft. Việc đăng ký dịch vụ và thay đổi package identity chưa được thực hiện trong bước chuẩn bị này.
