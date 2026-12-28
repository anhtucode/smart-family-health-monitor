# Demo online trên GitHub Codespaces

Gói này tái sử dụng backend Java, PostgreSQL/pgvector, MQTT, FastAPI và hai model Ollama của dự án. Đây là cấu hình bổ sung, không sửa bản đang chạy trên Windows. Chưa xác nhận chạy thành công trên Codespaces cho tới khi có tài nguyên thật và kiểm tra qua Internet.

## Hạn mức và điều kiện

GitHub Free cá nhân có 120 core-hour và 15 GB-month mỗi tháng. Máy hai core tiêu thụ khoảng hai core-hour mỗi giờ hoạt động. Storage vẫn tính khi Codespace đã dừng; image Docker, model và dữ liệu đều chiếm dung lượng. Nếu tài khoản không có phương thức thanh toán, GitHub chặn sử dụng tiếp khi hết hạn mức. Không thêm thẻ, không nâng gói, không bật trả phí vượt quota. Kiểm tra quota còn lại tại Settings → Billing and licensing trước khi tạo.

Codespaces là môi trường phát triển/demo, có tự dừng khi không hoạt động và giới hạn thời gian chạy. Không dùng nó làm hệ thống giám sát 24/7, không tạo lưu lượng giả để giữ máy hoạt động. Xóa Codespace làm mất dữ liệu trong máy đó. Chỉ dùng dữ liệu thử cho buổi báo cáo.

Nguồn chính thức gồm [billing và quota](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces), [vòng đời và tự dừng](https://docs.github.com/en/codespaces/about-codespaces/understanding-the-codespace-lifecycle) và [chuyển tiếp cổng](https://docs.github.com/en/codespaces/developing-in-a-codespace/forwarding-ports-in-your-codespace).

## Tạo môi trường demo

1. Giải nén gói `family-health-codespaces-demo.tar.gz`. Kiểm tra SHA256 của gói với tệp `.sha256`, rồi kiểm tra từng tệp bằng `sha256sum -c SHA256SUMS` trong thư mục `family-health`.
2. Chỉ đưa nội dung thư mục đã giải nén vào một repository GitHub riêng tư. Không đưa cả workspace dự án, `.env`, `.private` hoặc dữ liệu runtime lên GitHub. Gói chỉ chứa mã dịch vụ được cho phép, backend JAR đã kiểm tra và các wheel Linux đã khóa phiên bản.
3. Tạo Codespace từ repository đó, chọn máy hai core và cấu hình `.devcontainer/devcontainer.json`. Nếu không còn quota miễn phí hoặc GitHub yêu cầu thêm phương thức thanh toán thì dừng. Cấu hình sẽ cài Docker-in-Docker và Python, rồi khởi tạo bí mật riêng cho Codespace.
4. Chạy lệnh bên dưới trong terminal Codespaces. Lần đầu cần tải image Docker và hai model; thời gian phụ thuộc mạng. Không chạy lệnh này trên máy Windows.

```sh
sudo -E python3 demo.py up
sudo -E python3 demo.py check
sudo -E python3 demo.py ps
```

Mật khẩu được sinh trong `.env`, các chứng chỉ nội bộ trong `.private`; chúng không được đóng vào gói hoặc commit. PostgreSQL, model và tệp PDF/PPG nằm trong `.data`. Giữ `.data` nếu chỉ dừng và mở lại cùng Codespace. Sao lưu dữ liệu cần giữ trước khi xóa Codespace.

## Truy cập bằng ứng dụng

Cổng 8443 chuyển tiếp HTTP nội bộ; URL ngoài của GitHub dùng HTTPS. Giữ cổng Private trong lúc chuẩn bị. Khi thử bằng Windows hoặc Android, đổi visibility của riêng cổng 8443 thành Public trong tab Ports, để ứng dụng không bị trang đăng nhập GitHub chặn. Các API của dự án vẫn yêu cầu đăng nhập và kiểm tra quyền như bản local. Không mở thêm cổng database, Ollama, AI nội bộ hoặc MQTT.

Lấy URL HTTPS từ tab Ports, không tự đoán tên miền. Trong workspace Windows gốc, dùng `tools/windows_server_release.py --origin <URL-HTTPS>` cho Windows hoặc `scripts/android.ps1 -Action build-debug -Origin <URL-HTTPS>` cho Android để dựng client riêng. Các công cụ client này nằm trong workspace gốc, không nằm trong gói server. Với URL có chứng chỉ công khai của GitHub, dùng chế độ CA hệ thống mặc định. Thử đăng ký tài khoản demo, đăng nhập, tạo hồ sơ, WSS và AI/RAG qua URL đó trước khi báo đã triển khai xong. API không có trang web ở đường dẫn `/`, nên mở trang gốc có thể nhận 404.

MQTT chỉ dùng trong mạng Docker. ESP32 ngoài Internet chưa kết nối được vào broker qua URL HTTPS này. Gói có lệnh chạy thiết bị mô phỏng bên trong Docker để chuẩn bị demo khi chưa có ESP32/MAX30102; chưa xác minh lệnh đó trên Linux thật. Push FCM/WNS mặc định tắt, cần cấu hình và nhận thử riêng. Gói server không tạo APK.

## Cảm biến mô phỏng trong Codespace

Sau khi `demo.py up` và `demo.py check` thành công, chạy trong một terminal Codespaces:

```sh
sudo -E python3 demo.py simulator DEMO-SYNTHETIC-01
```

Lệnh tạo thiết bị dành riêng cho dữ liệu tổng hợp, cấp tài khoản broker, rồi chạy Java DeviceSimulator từ cùng backend JAR đã được kiểm tra. Chỉ chấp nhận serial bắt đầu bằng `DEMO-SYNTHETIC-`; broker và CA phải khớp cấu hình của Codespace. Mật khẩu MQTT được đọc từ tệp private qua bind mount read-only, không nằm trong tham số lệnh. Mỗi thiết bị có khóa và tên container riêng để tránh chạy hai simulator cùng danh tính. Khóa điều hành chung được nhả khi simulator chạy, nên vẫn xem được trạng thái dịch vụ ở terminal khác.

Mở terminal thứ hai trong cùng Codespace để lấy đúng mã nhận thiết bị, không in cả tệp chứa mật khẩu MQTT:

```sh
sudo python3 -c 'import json; print(json.load(open(".private/devices/DEMO-SYNTHETIC-01.json"))["enrollment_token"])'
```

Giữ mã nhận trong buổi demo, không gửi tệp private vào chat hoặc commit. Trong client đã trỏ tới API Codespaces, tạo hồ sơ thử, vào **Quản lý → Nhận bằng mã**, nhập mã, gán thiết bị rồi **Bật giám sát**. Simulator chỉ gửi số đo khi nhận START; nhịp tim và PPG đều là dữ liệu tổng hợp. Trước khi Ctrl+C trong terminal simulator, chọn **Tắt giám sát** trong app và chờ xác nhận STOP. Sau đó có thể dừng các dịch vụ và Codespace.

Nếu thiết bị đã được nhận thì dùng lại tài khoản đã nhận, không nhập lại mã một lần. Nếu mã chưa nhận đã hết hạn, dùng serial demo mới. Cần kiểm tra thực tế START/ACK, số đo, raw PPG, WSS, STOP/ACK và lịch sử trên Codespace trước khi coi luồng cloud hoàn tất. Kiểm thử cấu hình và các bài thử Java simulator local trước đây không thay thế kiểm chứng này.

## Dừng demo

```sh
sudo -E python3 demo.py stop
```

Sau đó chọn **Stop codespace** trên GitHub để dừng tính compute. Dừng container riêng lẻ không dừng máy Codespace. Storage còn được tính khi máy dừng. Xóa Codespace chỉ sau khi đã sao lưu dữ liệu cần giữ và kiểm tra quota còn lại.
