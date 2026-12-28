# Bản Windows kết nối máy chủ riêng

Công cụ tools/windows_server_release.py biên dịch ứng dụng cho một địa chỉ API HTTPS cụ thể. Nó dùng runner và helper từ bản Windows đã được xác minh, tạo thư mục phát hành và báo cáo riêng. Lối mở bản local vẫn dùng output/windows-release.json.

Trong thư mục gốc dự án, thay địa chỉ mẫu bằng API thật đã triển khai.

```powershell
.tools/firmware-venv/Scripts/python.exe tools/windows_server_release.py --origin https://api.example.org --plan
.tools/firmware-venv/Scripts/python.exe tools/windows_server_release.py --origin https://api.example.org
```

--plan chỉ in cấu hình. Lệnh không có --plan biên dịch, kiểm tra giao diện đầu tiên và tạo output/windows-server-release.json. Trường folder trong báo cáo chỉ tới thư mục chứa family_health.exe. Giữ cả thư mục khi chuyển ứng dụng sang máy khác.

Địa chỉ phải là gốc HTTPS, không kèm tài khoản, mật khẩu, đường dẫn API, query hoặc fragment. Máy chủ vẫn cần chứng chỉ phù hợp với tên miền và cấu hình Caddy/WSS của gói VPS. Việc dựng ứng dụng không tự tạo máy chủ, DNS, chứng chỉ hoặc xác nhận API đang hoạt động.

Ứng dụng đọc API_BASE_URL và API_CA_ASSET bằng const String.fromEnvironment. [Các giá trị môi trường biên dịch Dart](https://dart.dev/libraries/core/environment-declarations) được xác định khi dựng, vì vậy thay máy chủ cần biên dịch lại.

## Chứng chỉ

Mặc định công cụ không đặt API_CA_ASSET. NativeHealthApi dùng CA hệ thống. Asset CA public của môi trường local vẫn thuộc bộ assets chung, nhưng không được nạp ở chế độ này.

Trong môi trường thử dùng CA hiện tại của dự án, có thể chỉ rõ --trust-project-ca. Tùy chọn này nạp assets/local-ca.pem và vẫn kiểm tra chứng chỉ, tên máy chủ và HTTPS. Nó không tắt kiểm tra TLS.

```powershell
.tools/firmware-venv/Scripts/python.exe tools/windows_server_release.py --origin https://localhost:8443 --trust-project-ca
```

## Kiểm chứng

tools/test_windows_server_release.py kiểm tra chuẩn hóa địa chỉ và lựa chọn CA. tools/live_windows_server_check.py dựng bản kiểm tra riêng cho backend loopback hiện có, chạy đăng ký, đăng nhập lại, tạo hồ sơ và WSS bằng tài khoản giả. Sau đó nó dùng một điểm vào AOT khác để kiểm tra chế độ CA hệ thống từ chối chứng chỉ local của dự án.

Lượt kiểm tra tạo output/windows-server-build-check.json và output/windows-server-client-verification.json. Các tệp này không thay thế báo cáo bản local hoặc báo cáo phát hành cho máy chủ thật. Chúng chỉ chứng minh cấu hình được biên dịch và hoạt động với backend cục bộ. Chưa có địa chỉ VPS thật để kiểm chứng kết nối qua Internet.

[Kết quả hiện tại](../output/windows-server-client-verification.json) đã đạt. Bản có cấu hình máy chủ riêng chạy được biểu mẫu qua HTTPS và nhận trạng thái WSS. Cả hai phiên thử đã được thu hồi. Điểm vào dùng CA hệ thống nhận TLS_ERROR với chứng chỉ local của dự án. Bản local và năm báo cáo luồng Windows hiện có vẫn hợp lệ sau lượt kiểm tra này.
