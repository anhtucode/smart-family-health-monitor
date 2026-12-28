# Triển khai Smart Family Health trên máy chủ Linux x64

Gói này dành cho máy chủ mới, chạy Docker Engine ở chế độ rootful, có Docker Compose v2 trở lên, Python 3.11+, OpenSSL, chứng chỉ HTTPS và MQTT hợp lệ. Chạy lệnh bằng root trong thư mục giải nén riêng có quyền 0700. Không chạy trực tiếp trên thư mục mã nguồn. Đây là cấu hình để thử nghiệm triển khai, chưa chạy thử toàn bộ container Linux hoặc kiểm thử Internet. Dùng dữ liệu giả trong giai đoạn này.

## 1. Chuẩn bị máy chủ

Tạo hai tên DNS riêng cho API và MQTT. Chuẩn bị hai thư mục chứa `fullchain.pem` và `privkey.pem` không đặt mật khẩu. Máy chủ, ứng dụng, Java và thiết bị cần tin cậy chuỗi CA tương ứng. Hai tên có thể dùng cùng thư mục nếu chứng chỉ bao gồm cả hai. Thay các địa chỉ mẫu bên dưới bằng tên đã cấp chứng chỉ. Giữ tường lửa của nhà cung cấp ở chế độ đóng cổng 443 và 8883 cho đến khi kiểm tra xong. Gói không tự mua VPS, sửa DNS, cấp chứng chỉ hoặc mở tường lửa.

Chuyển tệp nén và tệp .sha256 cùng tên qua kênh riêng. Đối chiếu mã băm với bản gốc. Giải nén trong thư mục mới. Không ghi đè một hệ thống đang chạy.

```sh
umask 077
sha256sum -c family-health-linux-x64.tar.gz.sha256
tar -xzf family-health-linux-x64.tar.gz
cd family-health
sha256sum -c SHA256SUMS
docker compose version
python3 deploy.py init api.example.org mqtt.example.org /etc/letsencrypt/live/api.example.org /etc/letsencrypt/live/mqtt.example.org
python3 deploy.py up
python3 deploy.py ps
python3 deploy.py check
```

Lệnh init kiểm tra cặp chứng chỉ, tạo bốn khóa ngẫu nhiên và giới hạn địa chỉ nghe ở 127.0.0.1. Giữ kín .env và .private, kể cả khi sao lưu. Người quản trị Docker có thể xem biến môi trường của container. Tránh chia sẻ kết quả lệnh docker compose config hoặc inspect.

Lần chạy up đầu cần Internet để tải ảnh và hai mô hình Ollama. 18 gói Python và JAR đã có trong tệp nén. Nếu mã băm mô hình khác phiên bản đã kiểm tra, AI dừng và Backend chờ. Xem `docker compose logs --tail 50 ai` trong phiên quản trị riêng. Giữ nguyên mã băm cho đến khi kiểm thử lại mô hình và chỉ mục RAG. Khi đã có đủ mô hình, các lần chạy sau dùng bản trên ổ đĩa.

Lệnh check kiểm tra trạng thái Backend và AI, hai mã băm Ollama, Flyway V1–V10 và MQTT/TLS từ chối truy cập ẩn danh. Sau đó lệnh tạo một tài khoản và hồ sơ giả, nhận trạng thái qua WSS, đăng xuất và kiểm tra phiên bị vô hiệu hóa. Tài khoản và hồ sơ thử còn trong cơ sở dữ liệu. Lệnh luôn gọi loopback với tên miền để kiểm tra chứng chỉ, kể cả khi đã mở cổng ra ngoài.

## 2. Các thành phần

| Thành phần | Vai trò | Kết nối |
| --- | --- | --- |
| Caddy | Chuyển HTTPS và WSS đến Spring Boot, hạn chế đường dẫn công khai | 443/TCP |
| Mosquitto | Kiểm tra tài khoản và ACL riêng theo UUID thiết bị | 8883/TCP, TLS |
| Spring Boot và Java 21 | Quyền hồ sơ, đo, cảnh báo, lịch sử, điều phối AI | 127.0.0.1:8080 trong không gian mạng của Caddy |
| PostgreSQL 16 và pgvector | Dữ liệu nghiệp vụ, phiên và vector tài liệu | Mạng Docker riêng, 5432 |
| FastAPI | Gọi công cụ, tìm tài liệu và chuẩn bị trả lời | 127.0.0.1:8090 trong không gian mạng của Caddy |
| Ollama | Qwen3 1.7B và EmbeddingGemma 300M, 768 chiều | 127.0.0.1:11434 trong không gian mạng của Caddy |

Cấu hình dùng [điều kiện khởi động của Compose](https://docs.docker.com/compose/how-tos/startup-order/) để chờ cơ sở dữ liệu và AI. [Caddy chuyển tiếp WebSocket](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy) qua cùng cổng HTTPS. Tài khoản ứng dụng trong PostgreSQL không có quyền superuser. Script khởi tạo chỉ áp dụng cho volume dữ liệu mới. Dữ liệu PostgreSQL, tệp PPG và tài liệu, trạng thái broker, mô hình được lưu ở bốn volume riêng. Không dùng lệnh xóa volume khi nâng cấp.

## 3. Kiểm thử có giới hạn

Khi có quyền triển khai và đã kiểm tra nội bộ, giới hạn IP truy cập bằng tường lửa của nhà cung cấp. Đổi duy nhất dòng `BIND_IP=127.0.0.1` trong .env thành `BIND_IP=0.0.0.0` nếu cần kết nối từ bên ngoài. Chạy `python3 deploy.py stop`, `docker compose down` rồi chạy lại up và check. Việc tạo lại đồng thời giúp các dịch vụ cùng sử dụng không gian mạng của gateway mới. Không thêm tùy chọn -v. Xác minh DNS, HTTPS, WSS và MQTT/TLS từ một mạng khác. Để quay lại chế độ nội bộ, đóng tường lửa, đổi BIND_IP về 127.0.0.1 rồi tạo lại các container như trên.

Bản Windows local hiện có trỏ tới localhost. Trên máy Windows chứa mã nguồn và bản nền đã được xác minh, chạy `python tools/windows_server_release.py --origin https://api.example.org` với tên API thật để dựng bản kết nối VPS. Công cụ dùng CA hệ thống theo mặc định, xuất thư mục riêng và output/windows-server-release.json, không đổi bản local. Xem docs/windows-server.md trong mã nguồn dự án. Giao diện đầu tiên mở được chưa chứng minh API qua Internet hoạt động. Không chuyển khóa riêng trên máy thử lên VPS. FCM và WNS mặc định tắt. Thông báo trong ứng dụng vẫn dùng Backend.

## 4. Quản trị

- Dùng `python3 deploy.py device ESP32-001` sau khi hệ thống đã chạy. Lệnh cấp UUID, mật khẩu MQTT, mã nhận thiết bị và nạp lại tệp xác thực Mosquitto. Tệp .private/devices/ESP32-001.json chứa bí mật. Chạy lại cùng mã sẽ dùng lại tệp còn trên máy, không gia hạn mã nhận thiết bị. Chỉ chuyển mã nhận và UUID cần thiết cho bước ghép nối. Không đưa mật khẩu MQTT vào QR. Xem docs/firmware.md của dự án khi có thiết bị thật.
- Chỉ người vận hành mới cấp quyền duyệt tài liệu cho tài khoản đã đăng ký qua `python3 deploy.py knowledge grant admin@example.org`. Thay grant bằng revoke để thu hồi. Tài liệu chưa duyệt sẽ không tự được công bố.
- Sau khi gia hạn chứng chỉ, chạy `python3 deploy.py certificates /đường/dẫn/api /đường/dẫn/mqtt`, sau đó chạy lại up và check. Dự kiến kết nối tạm gián đoạn.
- Dừng dịch vụ bằng `python3 deploy.py stop`. Trước khi nâng cấp cần sao lưu nhất quán cơ sở dữ liệu, volume files, mqttdata, .private và .env vào nơi có kiểm soát truy cập. Thử khôi phục ở máy tách biệt trước khi tiếp nhận dữ liệu thật.
- Trước khi cho truy cập công cộng, cần kiểm tra giới hạn tần suất, tải, vận hành khi mất kết nối, quyền dữ liệu, lưu trữ nhật ký và quy trình phục hồi. Không dùng số liệu mô phỏng để đánh giá sức khỏe.

## 5. Thông báo đẩy tùy chọn

Sau bước init, quản trị viên có thể cấu hình Firebase Cloud Messaging (FCM) cho Android và Windows Notification Services (WNS) cho Windows. Chỉ bật khi đã có quyền gửi và ứng dụng đích đã đăng ký nhận. Bản Windows hiện chưa đăng ký kênh WNS. Lệnh check không thử gửi thông báo.

Lưu tệp đầu vào riêng trên VPS, thuộc root với quyền 0600. Dùng tệp JSON tài khoản dịch vụ Firebase cho FCM. Tệp JSON của WNS gồm đúng ba trường chuỗi `tenant_id`, `app_id` và `client_secret`. Hai trường đầu là UUID. Giữ kín tệp gốc và thư mục .private. Không nhập giá trị bí mật vào dòng lệnh.

Mỗi lần gọi push thay thế toàn bộ lựa chọn. Ví dụ sau bật cả hai dịch vụ. Bỏ đối số và đường dẫn của dịch vụ muốn tắt. Dùng `python3 deploy.py push --disable` để tắt cả hai. Sau mỗi thay đổi, chạy up rồi check. Backend khởi động lại và có thể xử lý thông báo đang chờ ngay khi chạy.

```sh
python3 deploy.py push --fcm /root/secure/firebase.json --wns /root/secure/wns.json
python3 deploy.py up
python3 deploy.py check
```

Script kiểm tra định dạng và tạo tệp trong .private/push. Chỉ Backend gắn thư mục này ở chế độ đọc và nạp [cấu hình ngoài của Spring Boot](https://docs.spring.io/spring-boot/3.5/reference/features/external-config.html). Kiểm tra việc nhận thông báo bằng tài khoản thử trên thiết bị đã đăng ký trước khi sử dụng thực tế.
