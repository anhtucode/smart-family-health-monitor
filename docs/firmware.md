# Firmware ESP32/MAX30102

Firmware nằm trong `firmware/`, cho board tham chiếu **ESP32 Dev Module / esp32dev**, flash 4 MiB. Đây là mã cho thiết bị thật; người dùng hiện chưa đủ phần cứng nên **chưa nạp, chưa đo, chưa kiểm chứng độ chính xác hoặc chạy dài hạn trên ESP32/MAX30102**. Kết quả kiểm thử máy tính và cross-build không thay cho các bước đó.

Đã cross-build thành công, tạo bootloader/partition/app binary; gói công khai ở [esp32-firmware.zip](../output/esp32-firmware.zip), không có NVS/secret. Kiểm chứng hiện có: 36 kiểm tra core C++, 9 kiểm thử cấu hình và tạo NVS offline/ACL, Backend 120 kiểm thử có fixture serializer C++ và reboot reconciliation. Kết quả/các hash nằm trong [báo cáo firmware](../output/firmware-verification.json) và [Backend](../output/implementation-verification.json).

## Thành phần và cấu hình

| Thành phần | Thực hiện |
|---|---|
| Nền tảng | PlatformIO Core 6.2.0; espressif32 6.13.0; ESP-IDF 5.5.3; GCC Xtensa 14.2.0+20251107 |
| Cảm biến | MAX30102, I²C `0x57`; SDA 21, SCL 22; 400 kHz; kiểm tra part ID và reset trước khi sẵn sàng |
| Lấy mẫu | RED+IR; sample rate 100 Hz, average 4 → FIFO 25 cặp/giây; pulse width 411 µs, ADC range 4096, LED amplitude 0x3c |
| Ước tính | Thuật toán tham chiếu Maxim từ SparkFun, cửa sổ 100 mẫu / 4 giây; khởi động/chưa đủ tín hiệu → UNCERTAIN, mất tiếp xúc/clipping → INVALID |
| Dữ liệu thô | Chunk tối đa 25 cặp; RED rồi IR, uint32 big-endian; SHA-256; manifest cuối xác định tổng mẫu; mỗi recording tối đa 90.000 mẫu / 1 giờ |
| Mạng | Wi-Fi WPA2 trở lên; đồng bộ NTP trước TLS; MQTT 3.1.1, QoS 1, clean session; CA và hostname bắt buộc kiểm tra |
| Danh tính | UUID và mật khẩu MQTT do operator Backend cấp; không biên dịch secret vào firmware công khai |

Các giá trị ADC/LED/contact là lựa chọn kỹ thuật ban đầu, **không phải ngưỡng cảnh báo y khoa hoặc cấu hình đã hiệu chuẩn**. `contact_ir_min=50000` cần xác nhận lại trên module, vị trí đặt ngón tay và nguồn cấp thực tế. Cảm biến này không chứng minh một hệ thống giám sát y tế được chứng nhận.

Chân GPIO là cấu hình board tham chiếu. Kiểm tra datasheet/sơ đồ **đúng breakout đang dùng** trước khi cấp nguồn và nối I²C; chưa xác định module cụ thể để chốt điện áp cấp và mạch chuyển mức. Không suy ra điện áp của chip trần từ nhãn module khác.

## START, STOP và sự cố

1. Kết nối broker bằng CA/hostname hợp lệ, subscribe commands QoS 1 rồi phát ONLINE. Chỉ xử lý lệnh khi subscription và ONLINE đã được broker xác nhận.
2. Kiểm tra đủ 8 trường command, đúng device UUID, không retained, không trường thừa/lặp, timestamp hợp lệ và còn hạn. `requested_at` giúp ACK không nằm trước thời điểm Backend tạo lệnh khi đồng hồ lệch nhẹ.
3. START khi cảm biến sẵn sàng: phát ACK dương; **chờ PUBACK của ACK** trước khi kích hoạt lấy mẫu. Backend vẫn chỉ tạo session khi đã kiểm tra ACK hợp lệ.
4. Task cảm biến đọc FIFO độc lập với mạng, giữ cửa sổ tín hiệu và đưa packet sở hữu dữ liệu vào queue hữu hạn. Task mạng phát measurement và raw. Measurement không đủ điều kiện VALID luôn có HR/SpO₂ null; không tái sử dụng giá trị hợp lệ cũ.
5. Giữ lại một raw packet để STOP có thể đánh dấu packet cuối `is_final=true` mà không sửa payload đã phát. Khi STOP: dừng LED, đọc nốt FIFO, phát phần còn lại và manifest, chờ các bản tin QoS 1 được xác nhận rồi mới ACK STOP.
6. Lệnh QoS 1 lặp trả lại ACK bất biến trong cache 16 lệnh, không bật lại phiên. Cùng ID nhưng đổi nội dung bị bỏ qua. Cache và context bị xóa khi mất kết nối.
7. FIFO overflow, lỗi I²C, khoảng ngắt polling, queue/outbox đầy, timeout lệnh, lỗi TLS hoặc mất mạng: dừng capture, phát OFFLINE nếu còn gửi được và bỏ context cũ. Không tự nối dữ liệu qua khoảng mất mẫu, không tự tiếp tục session sau reconnect.
8. Mỗi kết nối có `connection_id` mới, LWT OFFLINE cùng ID, heartbeat ONLINE mỗi 10 giây. Backend chuyển phiên cũ sang INTERRUPTED khi nhận connection ID mới; delayed Will của kết nối cũ không làm gián đoạn phiên mới.

PUBACK chỉ xác nhận broker nhận bản tin, không phải ACK nghiệp vụ từ Backend cho từng raw chunk. Chưa có spool dữ liệu bền vững/replay sau mất điện; mất dữ liệu có thể để recording UNVERIFIED/MISSING_CHUNKS. Firmware hiện chủ động dừng phiên khi mất transport thay vì tự khôi phục một bản đo liên tục.

## Biên dịch và kiểm thử không cần phần cứng

Chạy từ thư mục dự án:

```powershell
powershell -NoProfile -File tools/bootstrap_firmware.ps1
powershell -NoProfile -File scripts/firmware.ps1 run
.tools/firmware-venv/Scripts/python.exe tools/test_firmware.py
.tools/firmware-venv/Scripts/python.exe tools/test_firmware_config.py
```

`scripts/firmware.ps1` tạo ổ DOS tạm trỏ tới **chính thư mục dự án** để giảm chiều dài đường dẫn của SDK trên Windows, tự gỡ khi kết thúc. Không di chuyển dữ liệu hoặc thay Registry. Runner giới hạn thời gian chờ đọc mạng để mirror bị treo có thể chuyển sang mirror khác; tải lần đầu có thể lớn. Bộ công cụ được lưu trong `.tools`, build trong `firmware/.pio`; không cần cài MSVC để cross-build firmware.

Nếu mirror GitHub tải không tiến triển, có thể đặt `$env:FIRMWARE_MIRROR_SKIP_HOST='github.com'` cho lượt chạy. Runner chuyển sang mirror kế tiếp do chính registry PlatformIO trả về; vẫn kiểm tra TLS/SHA-256. Biến này không thay URL package hoặc tắt xác minh chữ ký/checksum.

`tools/test_firmware.py` dùng GCC/G++ sẵn có trên máy hiện tại (`C:\Strawberry\c\bin`) và cJSON của SDK, kiểm tra state machine, timestamp, command schema, chất lượng, cách mã hóa/checksum. Đây là host test, không kiểm tra driver I²C hoặc TLS stack chạy trên chip. Fixture `backend/src/test/resources/firmware-wire.json` được sinh từ serializer C++; Backend kiểm tra schema, checksum và khả năng đọc lại raw trong PostgreSQL/file storage. Chỉ UUID/thời gian được thay cho context của mỗi test; mẫu ADC/checksum giữ nguyên.

Báo cáo máy đọc được: `output/firmware-host-verification.json` và `output/firmware-config-verification.json`; báo cáo cross-build `output/firmware-verification.json` chỉ được xuất sau khi build thành công. Không coi log tải package hoặc host test là bằng chứng có binary ESP32.

## Chuẩn bị danh tính khi có broker và thiết bị

1. Provision thiết bị qua `scripts/provision-device.ps1` với database ứng dụng; cấu hình account/ACL tương ứng trên broker như [giao thức thiết bị](device-protocol.md). Người dùng claim bằng enrollment token rồi gán hồ sơ; token này không cần lưu vào NVS.
2. Sao chép `docs/firmware-config.example.json` vào file **riêng** trong `.runtime`; điền device UUID/mật khẩu MQTT được cấp, Wi-Fi, DNS broker và CA PEM đầy đủ. Mẫu có placeholder nên cố ý không chạy được.
3. Sau khi chạy bootstrap, chuẩn bị NVS **offline** bằng công cụ Espressif `esp-idf-nvs-partition-gen` 0.4.0 trong venv firmware:

```powershell
powershell -NoProfile -File scripts/prepare-firmware.ps1 -ConfigFile .runtime/firmware-private.json
```

Lệnh tạo thư mục riêng có ACL chỉ user hiện tại và SYSTEM, xuất `config.json`, `nvs.csv`, `nvs.bin` 24 KiB trong `.runtime/firmware-provisioning/<uuid>`. Không đưa secret vào tham số command line/log. Không dò cổng COM, không flash hoặc xóa thiết bị. Các file JSON/CSV/BIN đều chứa secret và không được chia sẻ/commit.

Partition layout: NVS `0x9000 / 0x6000`; PHY `0xf000 / 0x1000`; app factory `0x10000 / 0x300000`. Khi có board thực, xác nhận đúng chip/flash/COM và sao lưu danh tính trước khi thao tác nạp. **Chưa thực hiện bước nạp nào**. NVS hiện chưa mã hóa, chưa bật Secure Boot/Flash Encryption; đây là cấu hình phát triển, không cam kết chống đọc secret khi có truy cập vật lý.

## Nguồn thuật toán và việc kiểm chứng còn lại

Nguồn cố định ở [SparkFun MAX3010x / Maxim reference](https://github.com/sparkfun/SparkFun_MAX3010x_Sensor_Library/tree/72d5308df500ae1a64cc9d63e950c68c96dc78d5), giữ nguyên thông báo bản quyền/giấy phép. `tools/firmware-vendor.json` lưu hash upstream và hash bản thích nghi: mở rộng phép nhân AC/DC lên int64 để tránh tràn với ADC 18 bit, kiểm tra ratio trước khi ép int32; thêm Arduino shim chỉ cho kiểu số/API chuẩn C++. Công thức và bảng lookup không được coi là đã hiệu chuẩn cho phần cứng chưa có.

Tham chiếu cấu hình: [ví dụ SPO2 100 mẫu / average 4](https://github.com/sparkfun/SparkFun_MAX3010x_Sensor_Library/blob/72d5308df500ae1a64cc9d63e950c68c96dc78d5/examples/Example8_SPO2/Example8_SPO2.ino), [PlatformIO 6.13 toolchain manifest](https://github.com/platformio/platform-espressif32/blob/v6.13.0/platform.json).

Các bước cần thiết bị: kiểm tra I²C/nguồn/tiếp xúc, đo sample rate và sai lệch đồng hồ, đối chiếu HR/SpO₂ theo quy trình đánh giá phù hợp, thử START/STOP nhanh, mất Wi-Fi/broker/reboot, tràn FIFO và chạy dài hạn. Chưa đánh giá các mục này, chưa có firmware OTA hoặc cấu hình Wi-Fi qua app.
