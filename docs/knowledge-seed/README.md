# Bản nháp nguồn cho kho kiến thức

Bốn tệp TXT là ghi chú tiếng Việt do nhóm đồ án biên soạn. Các ghi chú đang chờ rà soát và chưa được nhập, duyệt, lập chỉ mục hoặc công bố vào ứng dụng.

| File | Nội dung cần người quản trị rà soát | Nguồn |
|---|---|---|
| `spo2-pulse-basics-vi.txt` | Khái niệm SpO2/PR và giới hạn ảnh hưởng phép đo | [FDA – Pulse Oximeter Basics](https://www.fda.gov/consumers/consumer-updates/pulse-oximeter-basics) |
| `max30102-overview-vi.txt` | Thành phần quang, I2C và khả năng cấu hình linh kiện | [Analog Devices – MAX30102](https://www.analog.com/en/products/max30102.html), [datasheet Rev. 1](https://www.analog.com/media/en/technical-documentation/data-sheets/MAX30102.pdf) |
| `ppg-principles-vi.txt` | Tín hiệu quang và hai thành phần AC, DC | [John Allen, Physiological Measurement (2007)](https://pubmed.ncbi.nlm.nih.gov/17322588/) |
| `measurement-process-vi.txt` | Chuẩn bị, đo và ghi nhận kết quả với máy kẹp ngón tay | [FDA – Pulse Oximeter Basics](https://www.fda.gov/consumers/consumer-updates/pulse-oximeter-basics) |

Chạy `python tools/prepare_knowledge_drafts.py --check` từ thư mục dự án để đối chiếu tệp, nguồn và mã băm SHA-256 với `manifest.json`. Lệnh này chỉ đọc các tệp cục bộ. Khi chỉnh sửa ghi chú, cập nhật phiên bản tương ứng trong script rồi chạy lại không kèm `--check`. Phiên bản thuộc về ghi chú của dự án. Các bản nháp không chứa số đo cá nhân hoặc ngưỡng cảnh báo mặc định.

Trên [ứng dụng Windows](../windows.md), người có [quyền quản trị tài liệu](../ai-client-and-operators.md#quản-trị-tài-liệu-trên-máy-windows-của-dự-án) cần rà soát nội dung và nguồn gốc, tải tệp với các trường `title`, `publisher`, `version` và `sourceUrl` trong manifest. Thực hiện riêng từng thao tác duyệt, lập chỉ mục và công bố. Từ chối tài liệu chưa phù hợp. Nếu chỉnh sửa, tạo phiên bản mới. Không có thao tác tự động duyệt các bản nháp này.

Đây là đầu vào ứng viên cho kho tri thức, không phải bằng chứng model trả lời đúng trên corpus y khoa. Các workflow kiểm chứng phần mềm hiện dùng tài liệu kỹ thuật tổng hợp riêng; xem [trạng thái RAG](../knowledge-and-rag.md).
