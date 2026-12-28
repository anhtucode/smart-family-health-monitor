# Sao lưu và khôi phục dữ liệu trên Windows

Dùng các lệnh dưới đây trong PowerShell tại thư mục Final_Project. Tập lệnh chạy bằng Python, PostgreSQL và pgvector đã có của dự án. Lệnh sao lưu, lập danh sách tệp cần phục hồi và bổ sung tệp cần cơ sở dữ liệu chính đang chạy. Có thể xác minh và dựng lại bản riêng khi cơ sở dữ liệu chính đã dừng.

## Tạo bản sao

```powershell
powershell -NoProfile -File scripts/storage-snapshot.ps1 -Action backup
powershell -NoProfile -File scripts/storage-snapshot.ps1 -Action list
```

Mỗi lần chạy thành công trả về mã `snapshot`. Thay giá trị bên dưới bằng mã muốn kiểm tra. Dòng đầu lấy mã mới nhất trong danh sách. Chọn mã thủ công nếu cần quay lại thời điểm cũ hơn.

```powershell
$banSao = powershell -NoProfile -File scripts/storage-snapshot.ps1 -Action list | Select-Object -Last 1
powershell -NoProfile -File scripts/storage-snapshot.ps1 -Action verify -Snapshot $banSao
```

1. Công cụ dùng [pg_dump](https://www.postgresql.org/docs/16/app-pgdump.html) để sao lưu cơ sở dữ liệu family_health trong lúc ứng dụng đang chạy.
2. Công cụ mã hóa bản sao rồi giải mã và dùng [pg_restore](https://www.postgresql.org/docs/16/app-pgrestore.html) để dựng một cụm PostgreSQL mới trên cổng nội bộ riêng. Danh sách tệp phải sao chép được lấy từ cơ sở dữ liệu vừa dựng. Những lần đo mới hơn thuộc bản sao tiếp theo.
3. Từng tệp PPG có trạng thái STORED và từng tài liệu phải khớp kích thước cùng SHA-256 trong bản dữ liệu đó. Công cụ kiểm tra trước khi sao chép và sau khi giải mã. Nếu thiếu tệp được tham chiếu, thao tác tạo bản sao dừng và giữ nguyên các bản trước.
4. Công cụ đối chiếu phiên đo, kiểm tra Flyway V1–V10, phép tính vector và quyền tài khoản ứng dụng. Nó dừng cụm PostgreSQL tạm và dọn thư mục thử. Các phiên chỉ có số đo hoặc thiếu thông tin kết thúc vẫn được báo riêng trong `findings`.

## Giữ dữ liệu riêng tư

Tệp trong `.runtime/recovery/snapshots/<mã>` được mã hóa AES-256-GCM. Khóa tương ứng nằm tại `.runtime/recovery/keys/<mã>.key`. Thư mục phục hồi giới hạn cho tài khoản Windows hiện tại và SYSTEM. Các tệp nằm trên cùng máy. Mất ổ đĩa có thể làm mất cả bản sao và khóa. Để dự phòng mất máy, cần cất bản sao và khóa ở các nơi lưu trữ được bảo vệ riêng và kiểm thử khôi phục ở nơi đó.

Bản sao có cơ sở dữ liệu, PPG đã lưu và tài liệu nguồn. Mô hình Ollama, bản cài phần mềm, khóa TLS, mật khẩu dịch vụ, cấu hình MQTT và Wi-Fi nằm ngoài phạm vi. Không đưa thư mục .runtime vào Git, bài báo cáo hoặc tệp chia sẻ. Bản dựng phục hồi chứa dữ liệu đã giải mã.

## Diễn tập mất tệp

```powershell
powershell -NoProfile -File scripts/storage-snapshot.ps1 -Action drill -Snapshot $banSao
```

Cần một bản có ít nhất một tệp PPG và một tài liệu. Lệnh dựng lại PostgreSQL ở thư mục tạm, chuyển hai tệp ra khỏi kho thử, xác nhận phát hiện thiếu, giải mã lại từ bản sao, thử khôi phục và so sánh từng byte. Chạy lại lần hai phải ghi thêm 0 tệp. Xem [kết quả diễn tập](../output/storage-recovery-verification.json). Lệnh không ghi vào kho hay cơ sở dữ liệu chính.

## Khi kho chính bị mất tệp

Đầu tiên, chạy các bước chỉ đọc để xem tệp có thể lấy lại từ bản đã chọn.

```powershell
powershell -NoProfile -File scripts/reconcile-storage.ps1
powershell -NoProfile -File scripts/storage-snapshot.ps1 -Action plan -Snapshot $banSao
```

| Trường trong files | Ý nghĩa |
| --- | --- |
| intact | Tệp đang có khớp cơ sở dữ liệu hiện tại |
| recoverable | Tệp đang thiếu và có bản khớp mã bản ghi, tên tệp, dung lượng và SHA-256 |
| not_in_snapshot | Không có bản khớp ở thời điểm đã chọn. Thử mã khác |
| existing_conflict | Tệp đang tồn tại nhưng hỏng, không đọc được hoặc có liên kết. Giữ nguyên để kiểm tra |
| restored | Số tệp thiếu đã thực sự được bổ sung |

Nếu có tệp recoverable cần bổ sung, hãy dừng phiên đo và tránh thay đổi tài liệu trong khi khôi phục. Lệnh repair chỉ tạo tệp còn thiếu được PostgreSQL hiện tại tham chiếu. Lệnh giữ nguyên các tệp đã có và các hàng trong cơ sở dữ liệu. Nếu gián đoạn giữa chừng, chạy lại plan trước khi tiếp tục.

```powershell
powershell -NoProfile -File scripts/storage-snapshot.ps1 -Action repair -Snapshot $banSao
powershell -NoProfile -File scripts/reconcile-storage.ps1
```

Mã thoát 2 của plan hoặc repair báo còn tệp xung đột hoặc thiếu nguồn phù hợp. Mã 1 báo thao tác không hoàn tất. Khôi phục tệp không thể tạo lại các mẫu cảm biến chưa gửi hoặc thông tin kết thúc phiên chưa nhận.

## Khi cần dựng lại cả PostgreSQL

```powershell
powershell -NoProfile -File scripts/storage-snapshot.ps1 -Action stage -Snapshot $banSao
```

Lệnh giữ lại một bản phục hồi độc lập đã dừng tại đường dẫn `.runtime/recovery/staged-...` in trên màn hình. Bên trong có `postgres/data`, `database.json` với thông tin truy cập mới, `raw` và `knowledge`. Chỉ quản trị viên nên sử dụng bản này để kiểm tra hoặc lên kế hoạch chuyển hệ thống. Công cụ không tự thay thế cụm PostgreSQL đang chạy, không chuyển hướng ứng dụng và không tự tái kích hoạt các phiên cũ.
