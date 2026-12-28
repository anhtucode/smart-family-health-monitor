# Nhận Push trên Android

Client có adapter FlutterFire `firebase_core 5.2.0`/`firebase_messaging 17.1.0`, dùng Firebase Installation ID (FID): `onRegistered`, `register()` và `unregister()`. Manifest bật chế độ FID, khai báo POST_NOTIFICATIONS và tắt auto-init mặc định. Không dùng đồng thời API registration token đã deprecated. [Hướng dẫn Firebase](https://firebase.google.com/docs/cloud-messaging/flutter/get-started).

Đã build [APK debug](../output/FamilyHealth-debug.apk) thành công với các plugin FlutterFire và [kiểm tra chữ ký/manifest](../output/android-apk-verification.json). Bản hiện tại chưa có Firebase public config nên Push vẫn chưa bật; compile APK chưa chứng minh đăng ký hoặc nhận thông báo từ Firebase.

APK đã chạy trên AOSP Android 11 emulator và qua [các bước tài khoản/hồ sơ](../output/android-native-final-logout.json). Những bước đó giữ Push chưa cấu hình, chưa kiểm chứng FID/channel/notification hoặc delivery từ Firebase.

## Hành vi trong app

- Sau khi đăng nhập, mở **Thông báo → Nhận thông báo trên thiết bị này** để cấp quyền và đăng ký với Backend. Bản chưa có cấu hình Firebase hiển thị trạng thái chưa cấu hình, không gọi Firebase. Windows đã có helper WNS native, nhưng chưa có cấu hình Entra hoặc kiểm chứng nhận Push thật.
- Adapter chỉ chuyển ID thông báo hợp lệ; không hiển thị nội dung/title/URL bất kỳ từ payload. Backend kiểm lại người nhận, phiên và RECEIVE_ALERT trước khi app phản hồi một Push.
- Khi app đang mở, hiện dấu thông báo mới và cập nhật danh sách đang xem. Không chuyển trang đang sử dụng. Khi người dùng chạm thông báo, app mở danh sách sau khi Backend xác nhận quyền; không tự đánh dấu đã đọc/xác nhận hoặc mở dữ liệu sức khỏe.
- Chạm thông báo khi app khởi động nguội sẽ chờ đăng nhập rồi kiểm tra quyền. Mỗi lần chạm đều kiểm lại; foreground delivery được khử trùng theo notification_id.
- Các thao tác SDK/đăng ký được tuần tự hóa. Thay FID vô hiệu endpoint cũ trước khi đăng ký mới. Logout/đổi tài khoản hủy trạng thái hiển thị và đăng ký native; phản hồi cũ không thay đổi tài khoản mới. Backend vẫn chặn delivery theo phiên hiện tại.

## Cấu hình public cho bản Android

Đăng ký đúng package **`vn.familyhealth.family_health`** trong Firebase. Tạo `.runtime/firebase-client-options.json` với bốn giá trị public của app Android đã đăng ký:

```json
{
  "FIREBASE_APP_ID": "<mobilesdk_app_id>",
  "FIREBASE_API_KEY": "<api_key.current_key>",
  "FIREBASE_PROJECT_ID": "<project_info.project_id>",
  "FIREBASE_MESSAGING_SENDER_ID": "<project_info.project_number>"
}
```

Không dùng file service account tại đây. Tool từ chối khóa/thuộc tính ngoài bốn giá trị public, kiểm project number đồng nhất và không sao chép file tùy ý vào assets.

Sau khi có chấp thuận license và Android SDK đã cài, build bằng:

```powershell
powershell -NoProfile -File scripts/android.ps1 -Action build-debug -FirebaseConfig .runtime/firebase-client-options.json
```

Snapshot tạo các Android string resources cho Firebase khởi tạo khi process chạy nền, cùng Dart defines từ chính các giá trị đó. Có resource keep cho bản bật shrink. Không chỉ truyền Dart defines riêng lẻ: native Firebase cần cùng cấu hình trước khi Dart chạy. Bỏ `-FirebaseConfig` tạo snapshot sạch, Push chưa cấu hình; không dùng lại cấu hình của lần build trước.

Nếu thay dependencies, dùng `dart pub get` qua script của dự án, rồi `tools/refresh_android_plugins.py` để resolve trên snapshot Android và đồng bộ registry plugin. Không cần đổi Developer Mode để chuẩn bị target Android; Windows gốc vẫn được giữ.

## Backend và kiểm chứng còn thiếu

Backend nhận FID trong trường `token` của `/api/push-endpoints` (tên trường API nội bộ chung cho Android/Windows), gắn với phiên đăng nhập. Adapter HTTP v1 gửi trường `message.fid`; Android notification tag dùng notification_id để các lần gửi lại thay thế cùng thông báo trong khay. Có kiểm thử HTTP loopback cho wire payload; chưa kiểm chứng với Firebase hoặc khay thông báo thật. [Giao thức gửi hiện hành](https://firebase.google.com/docs/reference/fcm/rest/v1/projects.messages).

Chỉ cấu hình client chưa bật gửi từ server. Bộ điều khiển local hiện giữ FCM/WNS tắt. Khi có Firebase project/service account, cần cấu hình môi trường Backend tương ứng theo [module C](alerts-and-statistics.md), thiết bị có Google Play services và quyền thông báo. Không đưa service-account private key vào APK hoặc source.

Có 18 kiểm thử coordinator bằng adapter giả lập, gồm permission, thay FID, bật lại sau unregister, logout/đổi tài khoản, phản hồi muộn, UUID không hợp lệ, dedupe, cold-start và foreground/tap UI. Có bốn kiểm thử cấu hình public và đối chiếu snapshot cấu hình/bản sạch. Đây không phải kiểm chứng SDK native, APK, channel hệ điều hành hoặc Push Firebase thực. [Báo cáo client](../output/client-verification.json), [chuẩn bị cấu hình](../output/android-push-preparation-verification.json).
