# Smart Family Health — Android/Windows

Flutter client dùng REST/WSS của Backend, token chỉ trong bộ nhớ. Mặc định kết nối HTTPS; không nối SQL/MQTT và không bỏ kiểm tra chứng chỉ.

Từ thư mục này:

```powershell
powershell -NoProfile -File ../scripts/flutter.ps1 pub get
powershell -NoProfile -File ../scripts/flutter.ps1 analyze
powershell -NoProfile -File ../scripts/flutter.ps1 test --reporter expanded
```

Client hiện có AI/chat, phân trang/lưu trữ/xóa hội thoại, chọn hồ sơ có VIEW_HEALTH, citations và trình xem PDF/TXT trong app. Knowledge Admin có tải tệp, duyệt/từ chối, index, công bố/ngừng công bố/thu hồi. [Chi tiết UI AI và quản trị](../docs/ai-client-and-operators.md).

Trong môi trường hiện tại, `pub get` đã tải/giải dependencies nhưng chưa hoàn tất liên kết plugin Windows do Developer Mode chưa bật. Không đổi thiết lập máy tự động. Kiểm thử mã chạy được bằng dependencies đã tải:

```powershell
powershell -NoProfile -File ../scripts/dart.ps1 analyze lib test
powershell -NoProfile -File ../scripts/flutter.ps1 test --no-pub --reporter expanded
```

Bản Windows dùng MinGW-w64 đã biên dịch plugin chọn tệp. Còn cần thử hộp thoại của hệ điều hành.

Mở bản Windows từ thư mục `client` bằng lệnh sau.

```powershell
powershell -NoProfile -File ../scripts/windows.ps1 -Simulator
```

Bản chạy dùng `https://localhost:8443` cùng chứng chỉ CA công khai. [Hướng dẫn nhận thiết bị, chạy và dựng lại Windows](../docs/windows.md). Chưa có APK.

[Chi tiết API, kiểm thử, phạm vi đã có và phần chưa hoàn thiện](../docs/realtime-and-client.md).
