# Quyết định kỹ thuật khi triển khai

Tài liệu gốc vẫn là nguồn yêu cầu. Các lựa chọn dưới đây cụ thể hóa chỗ TBD để có mã chạy được; không thay đổi kiến trúc đã chốt. Những phần chưa được kiểm chứng vẫn là công việc còn lại.

| Chủ đề | Lựa chọn hiện tại |
|---|---|
| Runtime Backend | Java 21, Spring Boot 3.5.16, Maven 3.9.11. Tải/cached trong thư mục dự án. |
| Xác thực | Opaque bearer token ngẫu nhiên 256 bit, lưu hash SHA-256, mặc định 24 giờ. Logout thu hồi token trên server. Chưa làm refresh token. |
| Mật khẩu | BCrypt cost 12; tối thiểu 12 ký tự, tối đa 72 byte UTF-8 để tránh cắt ngầm của BCrypt. Test dùng cost 10. |
| Account update | Hiện cho sửa displayName. Thay email/mật khẩu cần luồng xác minh riêng, chưa triển khai. |
| Lời mời | Bảng kỹ thuật riêng; token ngẫu nhiên chỉ lưu hash; hết hạn sau 72 giờ. Đúng tài khoản/email mới chấp nhận; mặc định vào vai trò MEMBER. Chia sẻ token thủ công, không tự gửi email. |
| Role gia đình | Owner quản lý mọi vai trò. Manager thay đổi MEMBER/MANAGER, không thay đổi hoặc tự tạo OWNER. Rời hoặc hạ vai trò Owner cuối cùng bị từ chối. |
| Rời gia đình | Không tự thu hồi grant hồ sơ độc lập. Muốn ngừng chia sẻ phải thu hồi grant rõ ràng. |
| Hồ sơ | Tạo được hồ sơ không có account. Liên kết account chỉ được gắn account của chính người gọi, tối đa một hồ sơ/account theo bội số nguồn. Liên kết với account người khác cần quy trình đồng ý, chưa triển khai. |
| Quản lý hồ sơ | Người tạo là manager. Manager có toàn quyền trên hồ sơ; access grant không thay thế manager grant. Chưa có API chuyển manager. |
| Nhóm quyền | VIEW_HEALTH, RECEIVE_ALERT, MANAGE_ALERT, MANAGE_PROFILE, MANAGE_DEVICE. MANAGE_PROFILE chỉ sửa hồ sơ, không được cấp/thu hồi quyền. Các flag access được cập nhật bằng PUT toàn bộ. |
| Liên kết gia đình | Người quản lý hồ sơ phải là thành viên active của gia đình đích. Liên kết không tự cấp quyền cho các thành viên. Danh sách hồ sơ trong gia đình lọc theo quyền người gọi. |
| Monitoring pending | Bảng monitoring_commands lưu pending/ACK/timeout riêng; START chỉ tạo ACTIVE sau ACK. Command ID ổn định, thử phát lại 2 giây, timeout 15 giây. |
| IoT v1 | MQTT/TLS, Paho Java; broker ACL gắn username UUID với topic. Bộ Maven dùng Moquette TLS tạm. Runtime local dùng Mosquitto 2.1.4 tại 127.0.0.1:18883; 10 kiểm tra simulator qua TLS/ACL/START/STOP/raw/Dart WSS đã đạt và cleanup được audit. Firmware đã cross-build, chưa thử board/cảm biến thật. |
| Raw v1 | Tệp RED_IR_U32_BE dùng SHA-256. Mỗi khối có 1–4096 mẫu. Bản tin cuối xác nhận số mẫu và thứ tự khối. Khi thiếu bản tin này, hệ thống giữ trạng thái chưa đủ dữ liệu. [Công cụ đối soát](device-protocol.md#đối-soát-tệp-và-phiên-đo) kiểm tra tệp và siêu dữ liệu ở chế độ chỉ đọc. |
| Freshness | Heartbeat simulator 10 giây; offline sau 30 giây; realtime freshness 15 giây. Timestamp sai lệch tối đa 5 giây, nhận lại số đo trong một ngày. Là mặc định kỹ thuật thử nghiệm, không phải ngưỡng y khoa. |
| Provision | Operator CLI xuất secret vào .runtime; enrollment token 7 ngày và một lần dùng. Người dùng app không được tự provision hoặc nhận mật khẩu MQTT qua API. |
| Firmware | ESP32 Dev Module / esp32dev, ESP-IDF 5.5.3, PlatformIO espressif32 6.13.0. MAX30102 100 Hz/average 4 → FIFO 25 Hz, window 100 mẫu; kỹ thuật tham chiếu, chưa hiệu chuẩn/kiểm chứng phần cứng. Task sensor riêng, QoS 1, giữ packet cuối để STOP gửi manifest trước ACK; không tiếp tục phiên sau mất mạng. NVS riêng, không compile secret. [Chi tiết](firmware.md). |
| Thống kê | SAMPLE_MEAN trên VALID + contact; from inclusive/to exclusive, tối đa 31 ngày; bucket UTC tối đa 2000. Thiếu dữ liệu trả null, không nội suy 0. |
| Cảnh báo | Không mặc định ngưỡng y khoa. Rule có version/effective_from, candidate lưu DB, cần cùng phía LOW/HIGH và gap tối đa 5 giây. Clear lý do dữ liệu không khả dụng khác với trở về khoảng cấu hình. |
| Thông báo | Recipient theo RECEIVE_ALERT hiện tại; read/ack riêng từng người, ACK không clear event. Endpoint gắn phiên đăng nhập; logout/transfer/revoke chặn delivery kế tiếp. |
| Push | FCM HTTP v1 cho Android dùng `message.fid`, `notification.tag` ổn định theo notification ID; WNS/Entra cho Windows. Payload chỉ ID và lời nhắc chung. Outbox theo endpoint, tối đa 5 lần thử; SENT là provider accepted. Android có adapter FID và 18 kiểm thử coordinator bằng fixture, chưa xác nhận native/provider thật; WNS client còn phải tích hợp. Mặc định tắt. [Cấu hình Android Push](android-push.md). |
| AI Health Query | FastAPI 0.167.0, CPython 3.13. Qwen3 1.7B/Ollama phân loại đọc dữ liệu cá nhân, giải thích kiến thức hoặc kết hợp rồi đề xuất HealthCalls; tối đa 5 tool đọc/lượt. Scope do người dùng chọn, kiểm phiên/grant từng tool. Sau tool, kiểm quyền rồi gửi kết quả whitelist cho LLM diễn đạt chất lượng/phạm vi quan sát; giữ nguyên số liệu chương trình dựng từ kết quả Backend. Không chuyển số đo STALE thành hiện hành. Khoảng tương đối 1/7/14/30 ngày có mốc máy tính sẵn. Chưa đánh giá chất lượng y khoa. |
| Vector/RAG | V4 metadata, V9 extension/vector bắt buộc production, V10 workflow; local đã chạy đủ với pgvector thật. PDFBox 3.0.8; chunk 1000 code points/overlap 150, giữ trang; batch 16. Cosine exact search, top-k <=5, min similarity mặc định 0.55 cần hiệu chỉnh. Local dùng EmbeddingGemma 300M/768 chiều ghim digest; đã kiểm chứng TXT kỹ thuật và PDF hai trang, gồm trích dẫn trang 2 và thu hồi nguồn. Chưa đánh giá corpus y khoa hoặc OCR. |
| Lịch sử chat sau thu hồi | references gắn cả USER/ASSISTANT; mất VIEW_HEALTH ở một hồ sơ thì ẩn toàn message khi đọc, không gửi vào model. Context phải thuộc lựa chọn hồ sơ hiện tại. Kiểm lại quyền lúc hoàn tất; pending tối đa 3 phút, một lượt/hội thoại. Redaction động, không xóa vật lý; cấp quyền lại có thể đọc lại. |
| Nguồn RAG | Phiên bản/chunks bất biến sau INDEXED; công bố riêng sau duyệt/index. Citation chỉ từ chunk đã truy xuất, metadata lấy DB; kiểm lại nguồn khi lưu. Ngừng công bố/thu hồi làm ẩn câu trả lời cũ và loại khỏi context. Model thực đã chạy với TXT kỹ thuật tổng hợp; chưa đánh giá độ chính xác trên corpus y khoa. |
| Flutter | 3.50.2/Dart 3.14.2, material_ui 1.13.0 chính thức, tiếng Việt. Token chỉ ở bộ nhớ, HTTPS/WSS có CA; widget tests không thay thế native build. |
| Realtime | Snapshot mỗi giây, bearer header và kiểm phiên/grant mỗi frame; 4401/4403 khi hết phiên/mất quyền. Client watchdog 5 giây và reset navigation sau mất quyền đọc để đóng dữ liệu đã mở. |
| Môi trường | PostgreSQL 16/pgvector, Backend HTTPS, FastAPI, Ollama CPU và CA riêng trên máy này. EXE Flutter Windows dùng MinGW-w64 có sẵn. Chưa cài SDK Android, kết nối phần cứng hoặc triển khai VPS. [Chạy Windows](windows.md) |

Tham khảo kỹ thuật: [Spring Boot 3.5 system requirements](https://docs.spring.io/spring-boot/3.5/system-requirements.html), [Spring Security filter registration](https://docs.spring.io/spring-security/reference/servlet/architecture.html), [embedded PostgreSQL test runtime](https://github.com/zonkyio/embedded-postgres). Phiên bản chính xác của mã nguồn được khóa trong `backend/pom.xml` và script bootstrap.
