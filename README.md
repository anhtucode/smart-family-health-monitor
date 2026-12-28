# Smart Family Health Monitor

Hệ thống giám sát sức khỏe gia đình, quản lý thiết bị IoT và trợ lý AI kết hợp truy vấn dữ liệu sức khỏe với RAG.

## Công nghệ

| Thành phần | Công nghệ |
| --- | --- |
| Backend | Java 21, Spring Boot, Spring Security, REST API, WebSocket |
| Database | PostgreSQL, pgvector, Flyway |
| Ứng dụng | Flutter cho Android và Windows |
| AI và RAG | Python, FastAPI, Ollama, Qwen3, EmbeddingGemma |
| IoT | ESP32, MAX30102, MQTT/TLS, bộ mô phỏng thiết bị |
| Triển khai | Docker Compose, Caddy, Mosquitto |

## Cấu trúc mã nguồn

```text
backend/          Backend, migration cơ sở dữ liệu và kiểm thử Java
ai/               Dịch vụ AI/RAG và kiểm thử Python
client/           Ứng dụng Flutter Android/Windows và kiểm thử Dart
firmware/         Firmware ESP32/MAX30102 và kiểm thử
native/           Tích hợp thông báo Windows
infrastructure/   Cấu hình MQTT, Docker và triển khai
scripts/          Lệnh build, chạy và quản trị trên Windows
tools/            Công cụ chuẩn bị môi trường, build và kiểm chứng
docs/             Hướng dẫn kỹ thuật và vận hành
```

Đặc tả nghiệp vụ: [Mô tả hệ thống v1.0](He_thong_Giam_sat_Suc_khoe_Gia_dinh_AI_RAG_v1.0.md).

## Chuẩn bị trên Windows

Đây là repository mã nguồn. Sau khi clone cần tải công cụ, dependency, model và build các thành phần; các tệp `.cmd` không thay thế bước chuẩn bị trên máy mới.

Chuẩn bị JDK/Maven và chạy kiểm thử backend từ thư mục gốc:

```powershell
python tools/bootstrap.py
powershell -NoProfile -File scripts/maven.ps1 -f backend/pom.xml test -B -ntp
```

Chuẩn bị Flutter và chạy các lệnh từ thư mục `client`:

```powershell
python tools/bootstrap_flutter.py
cd client
powershell -NoProfile -File ../scripts/flutter.ps1 pub get
powershell -NoProfile -File ../scripts/flutter.ps1 analyze
powershell -NoProfile -File ../scripts/flutter.ps1 test
```

Các công cụ bootstrap tải runtime vào `.tools/`. Cần Internet khi tải dependency và model. Các hướng dẫn riêng mô tả cấu hình Python, database, MQTT, AI và build ứng dụng.

- [Chạy và dừng các dịch vụ local](docs/local-runtime.md).
- [Build và sử dụng ứng dụng Windows, thử cảm biến mô phỏng](docs/windows.md).
- [Chuẩn bị SDK và build Android](docs/android-build.md).
- [Trợ lý AI và hội thoại](docs/ai-and-conversations.md).
- [Sử dụng AI và quản trị tài liệu](docs/ai-client-and-operators.md).
- [Tài liệu, embedding và RAG](docs/knowledge-and-rag.md).
- [Thiết bị, MQTT và bộ mô phỏng](docs/device-protocol.md).
- [Firmware ESP32/MAX30102](docs/firmware.md).
- [Triển khai Linux bằng Docker Compose](infrastructure/vps/README.md).

Sau khi hoàn thành chuẩn bị và có bản build Windows, nhấp đúp `Mo_ung_dung.cmd` để mở ứng dụng hoặc `Mo_voi_cam_bien_mo_phong.cmd` để thử cùng cảm biến mô phỏng.

## Phạm vi repository

Repository chứa mã nguồn, kiểm thử, cấu hình mẫu và tài liệu kỹ thuật. Slide PowerPoint, phân công thuyết trình, báo cáo trình bày và bộ sơ đồ phục vụ báo cáo được để ngoài repository.

Runtime, model, APK/EXE, báo cáo kiểm thử sinh tự động, ảnh giao diện và dữ liệu thử không được tải lên. Vì vậy các liên kết `output/` trong tài liệu kỹ thuật chỉ có nội dung sau khi chạy công cụ tương ứng trên máy phát triển. [Trạng thái kiểm chứng](docs/implementation-status.md) ghi rõ phạm vi từng phần; không suy ra rằng clone repository là đã triển khai xong hệ thống.

Khóa riêng, mật khẩu, cấu hình thiết bị thực và dữ liệu sức khỏe nằm ngoài Git. Các tệp `*.example.json` chỉ chứa giá trị mẫu. Cấu hình local và chứng chỉ được chuẩn bị riêng trên từng máy theo hướng dẫn.
