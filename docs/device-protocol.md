# Thiết bị và bộ mô phỏng

Mục tiêu hiện tại là kiểm chứng luồng phần mềm trên máy này. Không cần thuê VPS để chạy kiểm thử. Simulator tạo tín hiệu tổng hợp; chưa sử dụng ESP32/MAX30102 thật.

## Những gì đã có mã

- Operator cấp UUID, mật khẩu MQTT ngẫu nhiên 256 bit và enrollment token dùng một lần. Database chỉ lưu hash. Token nhận thiết bị có hạn 7 ngày.
- Người dùng nhận bằng token; gán cần vừa giữ thiết bị vừa có `MANAGE_DEVICE` của hồ sơ đích. Mỗi thiết bị/hồ sơ chỉ có một assignment active.
- `START/STOP` trả HTTP 202 kèm command ID. Backend lưu lệnh pending trong database, thử phát lại mỗi 2 giây và chờ ACK trong 15 giây. Cùng thao tác đang pending trả cùng command ID.
- Chỉ ACK START dương tính, đúng thiết bị/assignment/session và còn hạn mới tạo session `ACTIVE`. ACK lặp không tạo phiên mới. STOP thành công chuyển `COMPLETED`; mất heartbeat hoặc STOP quá hạn chuyển `INTERRUPTED`.
- Không hủy gán khi còn session active hoặc lệnh pending. Tái gán tạo assignment mới; dữ liệu cũ tiếp tục thuộc hồ sơ cũ qua session/assignment.
- Simulator gửi heartbeat mỗi 10 giây, số đo mỗi giây và các chunk PPG. Tốc độ PPG 100 Hz là lựa chọn của simulator, chưa chốt cấu hình cảm biến thật.

## Cấu hình broker và Backend

Backend dùng Eclipse Paho với URI `ssl://`, kiểm tra CA và hostname. Không có chế độ bỏ kiểm tra chứng chỉ. Các biến môi trường:

| Biến | Ý nghĩa |
|---|---|
| `MQTT_ENABLED` | `true` để kết nối broker; mặc định `false` |
| `MQTT_URI` | Ví dụ `ssl://localhost:8883` |
| `MQTT_USERNAME`, `MQTT_PASSWORD` | Tài khoản riêng của Backend; mẫu ACL dùng `backend-service` |
| `MQTT_CA_FILE` | PEM CA/chứng chỉ được tin cậy; để trống dùng trust store của Java |
| `MQTT_CLIENT_ID` | Mặc định `family-health-backend`; chỉ chạy một instance Backend hiện tại |
| `RAW_STORAGE_ROOT` | Kho file riêng, mặc định `.runtime/raw`; không được public qua web server |

Mẫu Mosquitto ở `infrastructure/mqtt/`. Runtime local riêng đã có Mosquitto/TLS tại `ssl://localhost:18883`; [cách chạy, provision/enroll và giới hạn](local-runtime.md). Mẫu cấu hình thủ công vẫn cần điền đường dẫn chứng chỉ/password file thực. Secret trong database Backend không tự tạo tài khoản Mosquitto: helper local chỉ thêm credential từ export operator hợp lệ trong runtime riêng.

ACL bắt buộc: tài khoản thiết bị có username bằng device UUID, chỉ được publish status/events/telemetry của chính nó, chỉ subscribe commands của nó. Chỉ Backend được phát commands và đọc toàn bộ telemetry. Không cấp tài khoản MQTT cho Flutter hay người dùng. Danh tính MQTT topic dựa vào ACL này; trường `device_id` trong payload không tự chứng minh danh tính.

Mẫu broker bật `use_username_as_clientid=true` để gắn client ID với tài khoản đã xác thực, tránh một thiết bị dùng client ID của Backend làm ngắt kết nối Backend. Mỗi username chỉ dùng một kết nối. Tham khảo [Mosquitto configuration](https://mosquitto.org/man/mosquitto-conf-5.html); broker test áp dụng ràng buộc client ID qua authenticator riêng.

## Cấp thiết bị và chạy simulator khi đã có hạ tầng

Các lệnh sau cần database ứng dụng PostgreSQL + pgvector đã cấu hình qua `DATABASE_*`, cùng broker TLS đã cấu hình. Hiện kiểm thử tự động tự tạo hạ tầng tạm, không cần các bước thủ công này.

```powershell
# Tạo artifact sau khi kiểm thử đạt.
powershell -NoProfile -File scripts/maven.ps1 -f backend/pom.xml verify -B -ntp

# Cấp một thiết bị; xuất file riêng trong .runtime/device-enrollments/.
powershell -NoProfile -File scripts/provision-device.ps1 -Serial SIM-001

# Chạy simulator bằng file vừa xuất, sau khi cấu hình tài khoản broker tương ứng.
powershell -NoProfile -File scripts/device-simulator.ps1 -ConfigFile .runtime/device-enrollments/FILE.json
```

File cấp thiết bị chứa mật khẩu MQTT và enrollment token: giữ riêng, không commit hoặc đưa vào slide. Dùng `enrollment_token` cho `POST /api/devices/claim`, sau đó gán và gọi API START. Simulator không tự bật giám sát trước lệnh hợp lệ. Ctrl+C dừng simulator.

`docs/device-simulator.example.json` là mẫu trống; các giá trị mẫu không phải thiết bị đã được cấp. Lệnh không truyền ConfigFile chỉ hiển thị hướng dẫn.

## Nhận thiết bị bằng ảnh QR

Người cấp thiết bị chạy lệnh sau từ thư mục `client`. Thay `FILE.json` bằng tên tệp cấp thiết bị còn hạn trong thư mục riêng.

```powershell
..\scripts\dart.ps1 tool/enrollment_qr.dart ..\.runtime\local-stack\FILE.json
```

Công cụ tạo `FILE.json.claim.png` bên cạnh tệp gốc và từ chối ghi đè. QR chỉ mã hóa tiền tố `family-health:claim:v1:` và mã nhận thiết bị 43 ký tự. Mã dùng một lần, hết hạn sau 7 ngày kể từ lúc cấp thiết bị. Việc tạo lại ảnh không gia hạn mã. Chỉ đưa ảnh cho người được nhận thiết bị. Giữ kín tệp JSON chứa mật khẩu MQTT và tránh đưa cả ảnh lẫn mã vào báo cáo.

1. Mở hồ sơ và chọn **Quản lý → Chọn ảnh QR**. Dùng ảnh PNG hoặc JPEG tối đa 8 MiB và 24 triệu điểm ảnh. Ứng dụng giải mã tại chỗ rồi hỏi xác nhận. Có thể dùng **Nhận bằng mã** với mã gốc.
2. Chọn **Nhận thiết bị**. Ứng dụng chỉ gửi mã tới API qua HTTPS. Đối chiếu số sê-ri trong danh sách thiết bị đang giữ.
3. Chọn **Gán vào hồ sơ**, kiểm tra số sê-ri và tên hồ sơ rồi chọn **Xác nhận gán**. Việc nhận thiết bị và việc gán cho một người là hai thao tác riêng.

Kiểm thử cục bộ đã dùng ảnh PNG do công cụ tạo, thử hủy, nhận, xác nhận gán và gửi lại mã đã dùng. Máy chủ trả HTTP 409 khi dùng lại mã. Kiểm thử đưa trực tiếp nội dung tệp vào bộ giải mã Flutter. Hộp thoại chọn ảnh trên Android và Windows còn cần kiểm chứng. Chưa hỗ trợ quét trực tiếp bằng camera.

## Giao thức v1

Tất cả bản tin dùng MQTT QoS 1, JSON UTF-8, không retained. Payload tối đa 256 KiB. Backend dùng DTO nghiêm ngặt: trường lạ, thiếu trường bắt buộc hoặc schema_version khác 1 đều bị từ chối.

| Topic | Dữ liệu |
|---|---|
| `devices/{uuid}/commands` | `schema_version, device_id, command_id, assignment_id, session_id, type, requested_at, expires_at` |
| `devices/{uuid}/events` | ACK: `schema_version, device_id, command_id, assignment_id, session_id, accepted, occurred_at` |
| `devices/{uuid}/status` | `schema_version, device_id, connection_id, connection_state, occurred_at, firmware_version` |
| `devices/{uuid}/telemetry/measurements` | Các trường measurement trong MD gốc; UUID vật lý thay mã minh họa |
| `devices/{uuid}/telemetry/ppg-chunks` | Các trường chunk trong MD gốc, thêm `checksum, is_final, total_sample_count` |

Heartbeat ONLINE cần timestamp trong ±5 giây; sequence thời gian tăng. Mỗi kết nối có connection_id mới; Last Will OFFLINE cùng ID không cần timestamp mới. Last Will của kết nối trước không làm offline kết nối sau. ONLINE với connection_id mới kết thúc phiên ACTIVE cũ thành INTERRUPTED và vô hiệu hóa command pending cũ trước khi công bố ONLINE; không tự tiếp tục phiên qua reboot/reconnect. Heartbeat cùng connection_id giữ nguyên phiên.

`requested_at` bất biến qua các lần retry, lấy từ command trong database. Firmware dùng mốc này để ACK không xảy ra trước yêu cầu khi đồng hồ lệch nhẹ; vẫn kiểm tra expires_at. Firmware ESP32 hiện dùng FIFO 25 Hz (100 Hz/average 4), khác cấu hình 100 Hz của simulator. Chi tiết driver, thuật toán, NVS và các giới hạn ở [firmware.md](firmware.md).

Phép đo phải thuộc đúng thiết bị, session, assignment và khoảng thời gian hiệu lực. Chấp nhận dữ liệu trễ tối đa một ngày và tương lai tối đa 5 giây theo cấu hình v1; giá trị trễ vẫn không được coi là realtime. `(device_id, session_id, sequence_no)` bất biến: gửi lại cùng nội dung không thêm hàng, đổi nội dung bị từ chối. Không bắt buộc sequence tăng theo thứ tự đến, để nhận phát lại/lệch thứ tự.

Khi đóng phiên, thời điểm kết thúc bao gồm cả mốc số đo/mẫu raw đã nhận dù đồng hồ thiết bị đi trước vài giây. Nếu mốc này còn ở tương lai, Backend yêu cầu chờ trước khi hủy gán; tránh cắt lịch sử hoặc tạo assignment kế tiếp chồng thời gian.

Backend chuẩn hóa timestamp về microsecond trước khi kiểm tra/lưu để phù hợp PostgreSQL, tránh sai lệch do làm tròn giữa ACK và mẫu đầu tiên.

`VALID` cần contact=true và đủ HR/SpO₂. Kiểm tra số hữu hạn, HR>0 và SpO₂ trong [0,100] là kiểm tra kỹ thuật, không phải ngưỡng cảnh báo hay xác nhận y khoa.

## RED/IR và tính đầy đủ

Một chunk có 1–4096 cặp `red,ir`, số mẫu thực phải bằng sample_count. Checksum SHA-256 viết thường, tính trên byte sequence RED rồi IR của từng mẫu, mỗi số là unsigned 32-bit big-endian. V1 hiện nhận giá trị nguyên không âm trong miền Java Integer; firmware phải gửi giá trị ADC đúng cấu hình cảm biến. Backend lưu các byte này thành file `.bin`, metadata nằm trong PostgreSQL. Offset và timestamp phải nhất quán với sample rate, không chồng lấn và đúng thứ tự chunk.

Chunk cuối gửi `is_final=true`, `total_sample_count=start_sample_offset+sample_count`. Các chunk khác gửi `is_final=false`, `total_sample_count=null`. Manifest này cho biết sequence cuối và tổng mẫu kỳ vọng; không suy diễn hoàn chỉnh khi chỉ thấy các chunk liền nhau.

- Chunk thiếu ở giữa được lưu `MISSING` với offset/thời gian/số mẫu chưa biết. V1 giới hạn khoảng nhảy mới 128 chunk để tránh tạo vô hạn metadata; cần phát lại khoảng trước khi gửi xa hơn.
- Gửi lại chunk thiếu cập nhật đúng hàng metadata; gửi lại chunk đã có cùng payload không thêm file logic.
- `completeness=COMPLETE` chỉ khi có manifest, đủ sequence và số mẫu khớp; `MISSING_CHUNKS`, `INCONSISTENT` hoặc `UNVERIFIED` cho các trường hợp còn lại. Mất chunk cuối có thể khiến `UNVERIFIED`, không tự gán COMPLETE.
- Raw REST kiểm quyền `VIEW_HEALTH` hiện tại ở mỗi lần gọi, kiểm checksum khi đọc và không trả đường dẫn file nội bộ. Thu hồi quyền chặn lần đọc tiếp theo.

## Xem từng trang tín hiệu PPG

Ứng dụng Flutter lấy mã phiên từ `GET /api/profiles/{profile}/measurements/latest` rồi gọi `GET /api/profiles/{profile}/ppg/page?sessionId={session}&limit=25`. Mỗi phản hồi chứa thông tin một bản ghi, một trang danh sách khối và tình trạng của toàn bộ bản ghi. Không trả đường dẫn tệp. Người xem cần quyền `VIEW_HEALTH` cho từng lần tải trang và đọc mẫu.

| Tham số | Cách dùng |
| --- | --- |
| `sessionId` | Mã phiên thuộc hồ sơ đang xem |
| `recordingId` | Chọn một bản ghi trong phiên. Khi bỏ trống, API chọn bản ghi đầu theo thời điểm bắt đầu rồi theo UUID |
| `afterSequence` | Trang tiếp theo, bỏ qua số thứ tự cuối trang hiện tại |
| `beforeSequence` | Trang trước, bỏ qua số thứ tự đầu trang hiện tại |
| `limit` | Từ 1 đến 100, mặc định 25 |

Chỉ dùng một trong hai tham số vị trí và luôn gửi kèm `recordingId`. Kết quả luôn tăng dần theo số khối. Dùng `has_previous`, `has_next` để bật nút chuyển trang và `previous_recording_id`, `next_recording_id` để đổi bản ghi. Khi đổi bản ghi, bỏ vị trí cũ. Mỗi lần tải sử dụng một ảnh chụp giao dịch riêng nên có thể thấy dữ liệu mới khi tải lại.

Trạng thái `MISSING_CHUNKS` tính cả khối chưa có dữ liệu ở trang khác. Chỉ đọc `GET /api/profiles/{profile}/ppg/chunks/{chunk}/samples` khi khối có trạng thái `STORED`. Backend đối chiếu kích thước và mã băm trước khi trả mẫu. Nếu tệp không thể đọc hoặc không khớp, API mẫu trả 503. Trạng thái trên danh sách phản ánh thông tin trong PostgreSQL. Lệnh đối soát bên dưới kiểm tra cả tệp thật.

API danh sách cũ `/ppg/recordings` chỉ phục vụ phiên có tối đa 100 bản ghi và 500 khối. Vượt một trong hai giới hạn, API trả 409 với mã `PPG_PAGE_REQUIRED` để tránh trả danh sách bị cắt. Dùng trình mở Windows mới khi gặp thông báo này.

## Đối soát tệp và phiên đo

Chạy trong PowerShell tại thư mục dự án khi PostgreSQL cục bộ đang hoạt động.

```powershell
powershell -NoProfile -File scripts/reconcile-storage.ps1
```

Công cụ đọc metadata từ cùng một ảnh chụp giao dịch PostgreSQL, kiểm tra thứ tự khối, vị trí mẫu, số mẫu và thông tin kết thúc bản ghi. Với từng tệp PPG, nó so sánh kích thước với số cặp RED/IR nhân 8 byte và kiểm tra SHA-256. Tệp tài liệu gốc cũng được so sánh kích thước và SHA-256. Các khối chưa lưu không được tính là tệp hợp lệ.

[Báo cáo tổng hợp](../output/storage-reconciliation.json) chỉ chứa số lượng theo nhóm và mã lượt chạy. Tệp chi tiết `.runtime/local-stack/reconciliation-<run_id>.json` chỉ dành cho người vận hành trên máy. Tệp này dùng mã phiên, bản ghi, khối hoặc tài liệu để tra cứu. Không gửi thư mục riêng cho người khác.

| Mức | Cách xử lý |
|---|---|
| `pending` | Chờ kết thúc phiên hoặc chạy lại sau khi việc ghi tệp hoàn tất. Một tệp chưa có hàng tương ứng trong vòng 5 phút có thể thuộc giao dịch đang ghi. |
| `review` | Kiểm tra các phiên chỉ có số đo, chỉ có tín hiệu, thiếu khối hoặc thiếu bản tin kết thúc. Xác định loại bộ mô phỏng và trạng thái phiên trước khi kết luận mất dữ liệu. Đối chiếu tệp không có tham chiếu với nhật ký giao dịch trước khi quyết định xử lý. |
| `error` | Kiểm tra tệp mất, sai kích thước, sai checksum hoặc metadata mâu thuẫn. Đối chiếu với bản sao lưu và nguồn gốc của cùng phiên. Không tự điền số đo hoặc đánh dấu hoàn tất. |

Mã thoát 0 cho biết lượt đối soát hoàn tất và không phát hiện lỗi toàn vẹn. Vẫn cần xem `requires_review` và `levels`. Mã 2 báo lỗi toàn vẹn, mã 1 báo không hoàn tất kiểm tra. Kiểm tra thời điểm tạo báo cáo vì lượt chạy không hoàn tất có thể để lại báo cáo cũ.

Một số kịch bản AI và lịch sử chỉ phát số đo tổng hợp. Phiên mô phỏng bị ngắt có thể thiếu bản tin kết thúc dù tất cả các khối đã nhận vẫn nguyên vẹn. Đối soát không kiểm chứng cảm biến, không tự phục hồi, xóa hay sửa tệp. Chạy `.tools/firmware-venv/Scripts/python.exe tools/test_reconcile_storage.py` để thử các tình huống lỗi bằng tệp tạm.

## Những phần chưa được kiểm chứng/hoàn thiện

Đã có mã Flutter/WSS và firmware ESP32/MAX30102. Phần cứng, độ chính xác và môi trường VPS còn cần kiểm chứng. Đã có [quy trình sao lưu và khôi phục trên Windows](storage-recovery.md) và [bài thử mất tệp trên bản riêng](../output/storage-recovery-verification.json). Chưa thử sự cố mất điện, phục hồi trên máy khác hoặc tự động chuyển sang hệ thống dự phòng.

Bộ Maven dùng Moquette làm broker TLS tạm để kiểm tra giao thức và ACL. Broker Mosquitto local là môi trường riêng; kết quả toàn tuyến chỉ được ghi ở `output/local-iot-workflow-verification.json` sau khi toàn bộ kiểm tra và cleanup thành công. Các lựa chọn thời gian trên là mặc định kỹ thuật để thử nghiệm và có thể cần hiệu chỉnh sau kiểm thử thiết bị.
