# Lịch sử, thống kê, cảnh báo và thông báo

Module này tiếp tục MD hệ thống, không thay thế phần Flutter hoặc AI. Mã chính ở `backend/src/main/java/vn/familyhealth/{health,alert,notification}`. Chưa kiểm chứng Push tới điện thoại/Windows thật; kiểm thử dùng dữ liệu tổng hợp và HTTP loopback.

## API thống kê

| API | Quyền / ý nghĩa |
|---|---|
| `GET /api/profiles/{id}/statistics?from=...&to=...` | `VIEW_HEALTH`; tổng hợp khoảng `[from,to)` |
| `GET /api/profiles/{id}/statistics/buckets?from=...&to=...&bucket=HOUR` | `VIEW_HEALTH`; số liệu theo khoảng UTC |

Thời gian tối đa 31 ngày. Bucket gồm MINUTE, FIVE_MINUTES, FIFTEEN_MINUTES, HOUR, DAY; tối đa 2000 khoảng. Bucket được căn theo UTC; khoảng đầu/cuối chỉ lấy dữ liệu trong phạm vi yêu cầu. Không tạo bucket giả khi thiếu dữ liệu.

Backend trả observed_count, valid_count, excluded_count, invalid_count, uncertain_count, no_contact_count và min/max/trung bình HR/SpO₂. Trung bình là SAMPLE_MEAN trên các số đo `VALID`, contact=true, đủ hai chỉ số. Các nhóm loại trừ có thể chồng nhau, ví dụ INVALID đồng thời NO_CONTACT. Số liệu lịch sử hợp lệ vẫn được tính dù hiện đã cũ; freshness chỉ dùng cho realtime/cảnh báo mới.

Không có dữ liệu trả NO_DATA; không có mẫu hợp lệ trả NO_VALID_DATA. Giá trị tổng hợp thiếu là null, không thay bằng 0. OBSERVED_ONLY cho biết đây là mẫu đã nhận, không chứng minh cảm biến thu liên tục/đầy đủ. Truy vấn đi qua session/assignment lịch sử; tái gán thiết bị không chuyển số liệu sang người mới.

## Quy tắc cảnh báo

Trong **Hồ sơ → Cảnh báo**, mặc định ứng dụng hiển thị các cảnh báo đang mở. Tắt bộ lọc để xem cả cảnh báo đã kết thúc. Mở một mục để xem thời gian, lý do kết thúc và thông tin quy tắc khi sự kiện xảy ra. Với sự kiện theo ngưỡng, ứng dụng đọc giá trị kích hoạt và phiên bản quy tắc đã lưu. Mất dữ liệu hợp lệ và chỉ số trở về khoảng đã cấu hình có hai lý do kết thúc riêng.

Trong **Thông báo**, chạm vào mục chưa đọc để đánh dấu đã đọc. Dùng menu **Xác nhận đã xem** để ghi nhận xác nhận cá nhân. Thao tác này cũng đánh dấu đã đọc. Trạng thái cảnh báo do hệ thống giám sát cập nhật độc lập. Bật **Chỉ chưa đọc** để lọc danh sách.

Hai danh sách đều có nút **Cũ hơn** và **Mới hơn** khi có trang tương ứng. Mỗi trang chứa tối đa 50 mục. Đổi bộ lọc hoặc hồ sơ sẽ trở về trang đầu. Đọc hoặc xác nhận thông báo giữ mốc của trang hiện tại.

`GET/POST /api/profiles/{id}/alert-rules` và `PUT /api/profiles/{id}/alert-rules/{ruleId}` cần MANAGE_ALERT. PUT gửi version đã đọc; xung đột trả 409. Sửa/disable giữ lịch sử và snapshot cũ. Tối đa 20 rule/hồ sơ trong v1; duration 0–3600 giây. Không tự tạo ngưỡng y khoa mặc định.

Ví dụ cấu trúc request, ngưỡng do người có quyền lựa chọn:

```json
{
  "metric": "HEART_RATE",
  "minValue": null,
  "maxValue": 100,
  "durationSeconds": 10,
  "enabled": true
}
```

Các con số trong ví dụ/kiểm thử chỉ minh họa phần mềm, không phải ngưỡng khuyến cáo. Metric có HEART_RATE/SPO2; so sánh nghiêm ngặt `< min` hoặc `> max`. Kiểm tra miền kỹ thuật: số hữu hạn, HR>0, SpO₂ trong [0,100], min<max.

Engine chỉ xem số đo đủ mới, thuộc session ACTIVE và assignment hiện tại, thiết bị có heartbeat còn hạn. Dữ liệu trễ/lệch thứ tự vẫn lưu lịch sử nhưng không thay đổi đánh giá mới hơn. Bản tin phát lại không tạo thêm event/notification.

- Cần duy trì cùng phía LOW hoặc HIGH qua các quan sát hợp lệ. Khoảng cách tối đa giữa quan sát là 5 giây trong v1; không suy diễn liên tục qua khoảng mất mẫu.
- Đổi phía, đổi phiên hoặc mất chất lượng/tiếp xúc làm khởi động lại thời gian duy trì. Trạng thái ứng viên được lưu trong PostgreSQL để không mất khi tiến trình khởi động lại.
- Event PHYSIOLOGICAL đang active được cập nhật thay vì tạo lặp. Mẫu trở về khoảng cấu hình clear với RETURNED_TO_RANGE.
- Dữ liệu không đủ chất lượng clear episode với DATA_UNAVAILABLE; stale clear với STALE_DATA. Các lý do này không có nghĩa chỉ số đã trở về bình thường. Dừng giám sát, sửa rule và mất kết nối có clear_reason riêng.
- NO_CONTACT/OFFLINE là sự kiện vận hành riêng, không có snapshot ngưỡng sinh lý. OFFLINE được tạo khi mất kết nối trong phiên đang giám sát, không tạo chỉ vì một thiết bị chưa bật đo.

`GET /api/profiles/{id}/alerts` (lọc state=ACTIVE/CLEARED, cursor) và `GET /api/profiles/{id}/alerts/{alertId}` cần VIEW_HEALTH. Snapshot chứa version/ngưỡng/điều kiện và không thay đổi khi rule được sửa.

## In-app và xác nhận

`GET /api/notifications` trả thông báo của chính tài khoản, lọc theo RECEIVE_ALERT hiện tại. Có unreadOnly, limit 1–200 và cursor beforeTime/beforeId. `GET /api/notifications/{id}`, `POST .../{id}/read`, `POST .../{id}/acknowledge` cũng kiểm tra người nhận và quyền hiện tại. ACK đồng thời đánh dấu đã đọc, giữ timestamp khi gọi lại và không clear AlertEvent.

Người quản lý hồ sơ và access grant có RECEIVE_ALERT tại thời điểm phát sinh event là người nhận. Thành viên gia đình hoặc chỉ có VIEW_HEALTH không tự nhận thông báo. Cấp quyền sau đó không tạo thông báo hồi tố. Thu hồi quyền làm ẩn thông báo cũ ở lần gọi tiếp theo; cấp lại quyền có thể xem lại theo quyền hiện tại.

RECEIVE_ALERT độc lập VIEW_HEALTH: người chỉ nhận cảnh báo thấy ID/loại/trạng thái/timestamp, không thấy giá trị đo/snapshot. Muốn mở chi tiết sức khỏe cần VIEW_HEALTH.

## Kiểm tra trên Windows

Sau khi bản Windows hiện tại đã qua bài thử đăng nhập, có thể kiểm tra lịch sử, cảnh báo và thông báo trong ứng dụng bằng lệnh sau từ thư mục dự án.

```powershell
.tools/firmware-venv/Scripts/python.exe tools/live_history_check.py --native
```

Lệnh tạo tài khoản, hồ sơ, thiết bị và quy tắc riêng, gửi 52 mẫu giả qua MQTT, rồi chạy cùng EXE và tài nguyên Flutter của bản Windows với điểm vào kiểm thử Dart riêng. Bài thử gọi callback giao diện để đọc thống kê, chuyển trang, lọc bảy ngày, mở cảnh báo, đánh dấu đã đọc và xác nhận đã xem. PostgreSQL được đối chiếu sau khi chạy. Cuối cùng lệnh tắt quy tắc, hủy gán thiết bị, bỏ tài khoản broker thử và đăng xuất.

Kết quả thành công được lưu ở [windows-history-verification.json](../output/windows-history-verification.json), kèm ảnh trong output/local-windows. Đây là thao tác callback tự động với dữ liệu mô phỏng. Bài thử không kiểm chứng chuột, bàn phím vật lý, thông báo đẩy hay cảm biến thật. Chạy không có --native để dùng bài thử Flutter Widget cũ.

Để kiểm tra riêng biểu mẫu quy tắc trên Windows, chạy lệnh sau. Bài thử mở hồ sơ qua giao diện chính, chọn Quản lý, tạo quy tắc với giá trị thử, sửa ngưỡng và thời gian, rồi tắt quy tắc.

```powershell
.tools/firmware-venv/Scripts/python.exe tools/live_windows_rules.py
```

[Báo cáo quy tắc](../output/windows-rules-verification.json) đối chiếu cấu hình với PostgreSQL và xác nhận yêu cầu dùng phiên bản cũ bị từ chối với mã 409, không thay đổi bản ghi. Quy tắc thử được giữ ở trạng thái tắt và phiên đăng nhập bị thu hồi khi kết thúc. Bài thử dùng callback giao diện trên cùng EXE và tài nguyên của bản Windows với điểm vào Dart riêng. Nó không kiểm chứng thiết bị thật hoặc thao tác chuột và bàn phím vật lý.

## Endpoint và Push outbox

`POST /api/push-endpoints` nhận platform ANDROID/WINDOWS cùng trường `token`: Firebase Installation ID (FID) của app Android hoặc channel URI WNS của Windows. `GET /api/push-endpoints` chỉ trả metadata, `DELETE /api/push-endpoints/{id}` vô hiệu hóa endpoint của chính tài khoản. Endpoint gắn với phiên đăng nhập. Logout/phiên hết hạn ngăn delivery tiếp theo. Đăng ký cùng định danh ở tài khoản khác chuyển quyền sở hữu endpoint; hàng đợi của tài khoản cũ bị hủy khi kiểm tra lại.

Thông báo In-app được lưu trong cùng giao dịch với event. Push có bảng kỹ thuật `push_deliveries` theo từng endpoint và trạng thái độc lập read/ack. Trước mỗi lần gửi, worker kiểm tra RECEIVE_ALERT, chủ endpoint, active và phiên đăng nhập. Thay đổi grant khóa cùng profile với delivery; không gửi một delivery mới sau khi việc thu hồi đã commit.

Push chỉ chứa notification_id/alert_id và lời nhắc chung mở ứng dụng; không có tên, HR/SpO₂ hoặc chẩn đoán. Khi mở, ứng dụng phải truy vấn Backend bằng quyền hiện tại. Provider xác nhận nhận bản tin được lưu SENT; trạng thái này không chứng minh người dùng đã nhận/đọc.

Retry lỗi tạm tối đa 5 lần, backoff 2/4/8/16 giây trước lần kế tiếp. Token/channel hết hạn bị vô hiệu hóa. Provider tắt trả UNCONFIGURED; thiếu endpoint trả NO_ENDPOINT; quyền/phiên/endpoint không còn hợp lệ trả CANCELLED. Không giả SENT khi chưa cấu hình provider.

Delivery có thể được phát lại nếu server crash sau khi provider nhận nhưng trước khi database commit; app cần khử trùng theo notification_id. Android notification tag dùng notification_id, WNS dùng tag ổn định; In-app vẫn duy nhất theo event/người nhận. Client Android khử trùng foreground delivery, mỗi lần chạm kiểm lại quyền. Chưa có kiểm thử crash tại ranh giới provider/database hoặc xác nhận tag trên khay thông báo thật.

## Provider đã viết và cấu hình còn thiếu

Mặc định không gửi ra ngoài. FCM dùng HTTP v1 với `message.fid` và thư viện xác thực Google chính thức; WNS dùng Microsoft Entra ID cho Windows App SDK. OAuth refresh diễn ra trước khi khóa hồ sơ, request gửi có timeout 8 giây và không theo redirect. Client Android dùng API FID FlutterFire, có mã bật/tắt/đổi đăng ký và xử lý foreground/tap; [cấu hình và giới hạn](android-push.md).

Scheduler có 6 worker; kết nối MQTT, phát command, kiểm tra timeout và gửi Push là các tác vụ riêng. Request Push chậm không chiếm cùng worker với kiểm tra trạng thái giám sát. Provider response bị giới hạn 64 KiB và deadline bao gồm phần đọc body.

| Biến | Mục đích |
|---|---|
| `FCM_ENABLED` | true để bật adapter Android; mặc định false |
| `FCM_SERVICE_ACCOUNT_FILE` | File service account riêng của Firebase project, đặt ngoài source/ở .runtime |
| `WNS_ENABLED` | true để bật adapter Windows; mặc định false |
| `WNS_TENANT_ID`, `WNS_APP_ID`, `WNS_CLIENT_SECRET` | Entra tenant/application UUID và secret của ứng dụng Windows |

FCM cần project có API/quyền IAM và app Android được đăng ký. WNS cần app Windows có Windows App SDK, identity/packaging và channel tương ứng; Flutter Windows chưa tích hợp các bước này. Không nhập secret vào chat hoặc commit. Provider/API nhận cấu hình này chưa được kiểm chứng với tài khoản thật. Các delivery UNCONFIGURED không tự phát lại khi bật provider; thông báo In-app vẫn còn.

WNS chỉ chấp nhận channel HTTPS thuộc subdomain `.notify.windows.com`, không userinfo, fragment hoặc port khác 443; Backend không gửi tới URL tùy ý do app cung cấp.

Nguồn giao thức: [PostgreSQL date_bin](https://www.postgresql.org/docs/14/functions-datetime.html#FUNCTIONS-DATETIME-BIN), [FCM HTTP v1](https://firebase.google.com/docs/cloud-messaging/send/v1-api), [Google service account authentication](https://developers.google.com/identity/protocols/oauth2/service-account), [Windows App SDK Push](https://learn.microsoft.com/en-us/windows/apps/develop/notifications/push-notifications/push-quickstart).
