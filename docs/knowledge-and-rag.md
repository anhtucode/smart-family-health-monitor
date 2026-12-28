# Kho kiến thức và RAG

Mã nằm ở `backend/.../knowledge/`, `ai/assistant/embedding.py` và `ai/assistant/rag.py`. Hệ thống giữ Spring Boot làm nơi quản lý tài liệu, quyền và dữ liệu; FastAPI chỉ điều phối model. Không có kết nối SQL từ LLM/FastAPI tới database.

## Quy trình tài liệu

```mermaid
stateDiagram-v2
    [*] --> PENDING: Knowledge Admin tải PDF/TXT
    PENDING --> REJECTED: Từ chối + audit
    PENDING --> APPROVED: Phê duyệt + ghi người/thời gian
    APPROVED --> INDEXING: Yêu cầu lập chỉ mục
    INDEXING --> INDEXED: Extract/chunk/embed, commit toàn bộ
    INDEXING --> FAILED: Lỗi tệp/storage/model/quyền/timeout
    FAILED --> INDEXING: Yêu cầu thử lại khi vẫn APPROVED
    INDEXED --> PUBLISHED: Công bố rõ ràng
    PUBLISHED --> INDEXED: Ngừng công bố
    APPROVED --> REVOKED: Thu hồi
    INDEXING --> REVOKED: Thu hồi và vô hiệu lượt đang chạy
    INDEXED --> REVOKED: Thu hồi
    PUBLISHED --> REVOKED: Thu hồi
```

Sơ đồ ghép hai thuộc tính `approval_state`/`index_state` và cờ `effective` để dễ đọc. REJECTED/REVOKED là trạng thái kết thúc của phiên bản; sửa nội dung phải tải tài liệu mới. Một phiên bản đã INDEXED không lập chỉ mục lại, giữ nguyên chunk IDs cho trích dẫn. Việc thu hồi không ghi đè người/thời điểm đã phê duyệt; người thu hồi nằm trong audit.

Chỉ tài khoản có `knowledge_admin=true` mới được tải, duyệt, lập chỉ mục hoặc công bố. Vai trò OWNER/MANAGER của gia đình không cấp quyền này. Có lệnh operator `scripts/knowledge-admin.ps1` để cấp/thu hồi cho tài khoản đã đăng ký, không có HTTP API tự nâng quyền. Flutter đã có mã màn quản trị và xem nguồn. [Cách dùng UI và CLI](ai-client-and-operators.md).

Đã chuẩn bị [bốn bản nháp tiếng Việt và nguồn tham khảo](knowledge-seed/README.md) về SpO2, nhịp mạch, MAX30102, nguyên lý PPG và quy trình đo bằng máy kẹp ngón tay. Các bản nháp chưa được đưa vào kho RAG. Người quản trị cần rà soát nội dung và xuất xứ trước khi nhập. Việc đánh giá chất lượng câu trả lời y khoa vẫn cần bộ dữ liệu kiểm chứng riêng.

### Kiểm tra truy xuất tiếng Việt trên bản nháp

Chạy `.tools/firmware-venv/Scripts/python.exe tools/evaluate_draft_retrieval.py` khi Ollama cục bộ đang chạy và đã có `output/local-runtime-verification.json`. Lệnh kiểm tra mã băm, dùng EmbeddingGemma 300M với 768 chiều và tính độ tương đồng cosine trong bộ nhớ. Mỗi tệp vừa một đoạn tối đa 1.000 ký tự Unicode. Lệnh dừng nếu tài liệu dài hơn giới hạn này.

[Báo cáo theo từng câu hỏi](../output/draft-retrieval.json) ghi kết quả trên 4 bản nháp. Tài liệu mong đợi xếp đầu ở 12/12 câu trong phạm vi. Với ngưỡng 0,55 của Backend, 10/12 câu còn nguồn và cả 4 câu ngoài phạm vi đều bị loại. Hai câu dưới ngưỡng hỏi về ảnh hưởng của đặc điểm da (0,458) và quan hệ giữa tín hiệu quang với thể tích máu (0,529).

Đây là bộ thử nhỏ dùng khi soạn thảo. Cần kiểm tra trên tài liệu đã duyệt với câu hỏi độc lập trước khi điều chỉnh ngưỡng. Phép thử không ghi vào PostgreSQL, không công bố tài liệu và không sinh câu trả lời y khoa.

## Tệp và chia đoạn

- PDF hoặc TXT UTF-8, tối đa 10 MiB. Tên tệp người gửi không được dùng làm đường dẫn. Tệp riêng có tên UUID, SHA-256 và byte size; đọc lại kiểm checksum/kích thước. Lỗi transaction được dọn tệp; phục hồi sau crash và reconciliation storage vẫn còn phải làm.
- Metadata: tên tài liệu, nhà xuất bản, phiên bản, URL nguồn HTTPS tùy chọn, người tải/duyệt, trạng thái và audit. Hệ thống không tự tải nội dung từ URL người dùng cung cấp.
- PDFBox **3.0.8** trích xuất từng trang, giữ số trang thật từ 1; tối đa 200 trang, 220.000 ký tự, 300 chunks. PDF mã hóa, không có quyền trích xuất hoặc chỉ có ảnh sẽ bị từ chối; chưa có OCR. Không tự tạo số trang cho TXT.
- Mỗi chunk tối đa 1.000 Unicode code points, chồng lấn 150, không ghép hai trang. Đây là mặc định kỹ thuật cần hiệu chỉnh với bộ tài liệu thật, không phải thông số y khoa.
- Mỗi batch embedding tối đa 16 đoạn; không cắt ngầm input (`truncate=false`). Vector phải đúng model ID/số chiều, hữu hạn và khác vector 0.
- Worker nhận job bền vững từ metadata theo khóa `SKIP LOCKED`; mỗi lượt có attempt ID, tài khoản và phiên yêu cầu. Kiểm lại phiên/Knowledge Admin trước mỗi batch và trước khi lưu. Không giữ transaction trong thời gian gọi model. Toàn bộ chunks/vector được commit cùng trạng thái INDEXED; công bố là bước riêng sau đó.
- Lượt quá hạn 15 phút được đánh dấu FAILED khi worker poll; xử lý tự kiểm giới hạn 12 phút. Worker cũ không được ghi vào lượt đã hủy/thử lại. Không tự công bố một phần tài liệu.

## API

Các API đều yêu cầu bearer. Nhóm quản trị:

| API | Nội dung |
|---|---|
| `GET /api/knowledge/documents` | Danh sách quản trị, limit 1–100, cursor `beforeTime/beforeId` |
| `POST /api/knowledge/documents` | Multipart: `file`, `title`, `publisher`, `version`, `sourceUrl` tùy chọn |
| `GET /api/knowledge/documents/{id}` | Metadata quản trị; không có storage path, secret hay ID phiên worker |
| `POST .../{id}/review` | `{"decision":"APPROVED"}`, `REJECTED` hoặc `REVOKED` theo state machine |
| `POST .../{id}/index` | 202/attempt ID nếu đủ điều kiện; không nhận vector/chunks tùy ý từ client |
| `PUT .../{id}/publication` | `{"effective":true}` hoặc false |

Nhóm đọc:

| API | Điều kiện |
|---|---|
| `GET .../documents/{id}/file` | Admin đọc bản bất kỳ; người dùng thường chỉ đọc APPROVED + INDEXED + effective. Attachment, no-store, nosniff; kiểm checksum |
| `POST /api/knowledge/search` | Model ID/số chiều đúng cấu hình, vector hợp lệ, top-k 1–5. Chỉ trả tài liệu APPROVED + INDEXED + effective |
| `POST /api/knowledge/sources/check` | `{"chunk_ids":["UUID"]}`, tối đa 5 IDs; kiểm nguồn vẫn hiệu lực trước khi hoàn tất câu trả lời |

Tệp bị từ chối/thu hồi vẫn được lưu riêng để phục vụ quản trị và trích dẫn lịch sử; không còn được tải bằng quyền người dùng thường. Chưa có chính sách tự xóa vật lý/version retention.

## Truy xuất và trả lời

```mermaid
flowchart LR
    Q[Câu hỏi] --> P[LLM chọn Health tools / knowledge / kết hợp]
    P --> H[Health tools qua Backend, kiểm VIEW_HEALTH]
    P --> E[Query embedding]
    E --> S[Backend: pgvector cosine, lọc model/dimension và trạng thái tài liệu]
    S --> C[Đoạn nguồn + metadata/trang thật]
    C --> G[LLM tổng hợp kiến thức, mỗi đoạn kèm chunk IDs]
    G --> V[Chặn ID không được truy xuất; kiểm nguồn còn hiệu lực]
    H --> A[Câu trả lời: số liệu Backend + kiến thức có nguồn]
    V --> A
    A --> F[Backend kiểm quyền/nguồn lần cuối, lưu message_sources]
```

Similarity là `1 - cosine_distance`, mặc định lọc >= **0.55**, top-k tối đa **5**. Giá trị này cần đánh giá trên model/tài liệu thật; không phải ngưỡng y khoa. CTE `MATERIALIZED` lọc đúng model/số chiều trước khi chạy phép toán vector, tránh trộn các embedding không tương thích. Hiện dùng exact search; chưa có HNSW/IVFFlat hoặc kiểm thử tải.

LLM được yêu cầu chỉ nêu kiến thức được nguồn hỗ trợ và gắn source IDs cho mọi đoạn trả lời; câu hỏi/chunks là dữ liệu không đáng tin, không phải lệnh hệ thống. FastAPI từ chối ID trích dẫn không thuộc kết quả truy xuất. Backend chỉ chấp nhận nguồn còn hiệu lực khi lưu, lấy metadata citation từ database và giữ thứ tự `[1]`, `[2]` trong `message_sources.citation_order`. Không lấy tên nguồn/URL/trang do model tự tạo. Citation đúng ID chưa chứng minh nội dung diễn giải đúng hoàn toàn; cần đánh giá chất lượng và kiểm chứng mô hình thật.

Health summary/compare vẫn do Backend tính và bộ dựng câu trình bày. Phần tổng hợp kiến thức không nhận kết quả số đo riêng tư của tool; kết quả kết hợp ghép hai phần rõ ràng. Không có quyền ghi SQL, sửa số đo/ngưỡng/quyền, chẩn đoán hoặc can thiệp tự động.

Khi nguồn không đủ, model không thể hỗ trợ kết luận, model chưa cấu hình hoặc vector runtime chưa sẵn sàng, trả KNOWLEDGE_UNAVAILABLE rõ ràng. Với truy vấn kết hợp, phần Health vẫn có thể trả số liệu thật; không thêm nguồn/số đo giả. Mất phiên/quyền thì từ chối toàn lượt. Nguồn vừa bị thu hồi được bỏ khỏi phần trả lời; Backend vẫn kiểm lại để chặn race cuối.

Lịch sử chat trả `citations` riêng. Nếu bất kỳ nguồn của câu trả lời không còn APPROVED/INDEXED/effective, toàn nội dung ASSISTANT được thay bằng **SOURCE_WITHDRAWN**, citations rỗng và không đưa vào context mới. Health redaction sau thu hồi VIEW_HEALTH vẫn áp dụng trước đó. Đây là ẩn theo trạng thái hiện tại, không xóa nội dung đã lưu hoặc đã được người dùng tải trước đó.

## Cấu hình

| Biến | Nơi dùng |
|---|---|
| `KNOWLEDGE_STORAGE_ROOT` | Backend, private persistent volume |
| `KNOWLEDGE_JOBS_ENABLED` | Backend, mặc định true; test tắt |
| `AI_EMBEDDING_MODEL` | FastAPI, model Ollama thực |
| `AI_EMBEDDING_MODEL_ID` | Cả hai, ID phiên bản embedding bất biến do operator cấu hình |
| `AI_EMBEDDING_DIMENSIONS` | Cả hai, 1–4096, phải khớp output model |
| `RAG_MIN_SIMILARITY` | Backend, 0–1, mặc định 0.55 |

Model ID là nhãn triển khai thống nhất; adapter tổng quát không tự đọc trọng số của một Ollama remote. Bộ chạy local đã xác minh SHA-256 manifest/toàn bộ blob, tạo alias gắn digest và kiểm alias khi khởi động. Operator cấu hình môi trường khác vẫn phải khóa phiên bản, không trộn trọng số mới dưới cùng model ID. Model/dimension để trống mặc định và báo chưa sẵn sàng thay vì tạo vector giả. Các biến service key/origins/CA theo [AI và hội thoại](ai-and-conversations.md). `/v1/embed` là endpoint nội bộ, không phải API Flutter.

V4 định nghĩa bảng; V9 bắt buộc extension/vector; V10 thêm metadata tệp, index job và thứ tự citation. Runtime local đã chạy đủ V1–V10 trên PostgreSQL 16/pgvector 0.8.6, không cài compiler hệ thống. Worker đã tạo/lưu vector 768 chiều bằng EmbeddingGemma thật; truy vấn SQL và câu trả lời Qwen3 thật đã trích dẫn đúng TXT kỹ thuật tổng hợp. Ngừng công bố nguồn làm ẩn câu trả lời cũ. Đây chưa phải kiểm chứng corpus y khoa hoặc độ chính xác cảm biến. [Báo cáo và cách chạy](local-runtime.md).

Kiểm thử hiện phân biệt:

1. Parser PDF thật/TXT, Unicode, trang, dữ liệu rỗng/sai định dạng và vector validation.
2. PostgreSQL thật với metadata V4/V10: quyền, phê duyệt/công bố/thu hồi, lưu citation, redaction, job/session/timeout. Chunks INDEXED trong một số test là fixture metadata, không chứng minh vector indexing.
3. FastAPI/RAG contracts với HTTP fixtures: embedding, lọc sai model/citation, thiếu nguồn, thu hồi giữa chừng, kết hợp Health + knowledge.
4. Spring → FastAPI thật → Ollama HTTP fixture cho embedding; chưa là mô hình embedding thật.

Workflow local đã bổ sung **PDF hai trang với model/vector thật**, đạt 11 kiểm tra: trang bìa không có text, nội dung kỹ thuật ở trang 2 được trích xuất/index với vector 768 chiều và source_page=2; model trích dẫn đúng chunk/trang. Có tải lại đúng bytes PDF, render PNG hai trang, kiểm quyền trước duyệt/trước công bố/sau rút nguồn, ẩn câu trả lời cũ và audit thu hồi quyền/phiên thử. Fixture là tiếng Anh tổng hợp, không phải corpus y khoa hoặc PDF scan/OCR. [Báo cáo PDF](../output/local-pdf-rag-verification.json), [PDF nguồn thử](../output/pdf-rag-fixture.pdf), [ảnh trang 2](../output/pdf-rag-page-2.png).

Chạy trên stack local đã sẵn sàng: `.tools/firmware-venv/Scripts/python.exe tools/live_pdf_rag_check.py`. Script chỉ cấp Knowledge Admin tạm cho tài khoản tổng hợp mới, rút nguồn/thu hồi role/đăng xuất khi kết thúc và kiểm lại cleanup trong PostgreSQL. Không thay tài liệu của người dùng.

### Kiểm thử PDF tiếng Việt trên Windows

[Tài liệu kỹ thuật mẫu](../output/pdf/kiem-thu-hien-thi.pdf) có hai trang chứa văn bản có dấu. Bài thử kiểm tra văn bản do PDFBox trích xuất và hai vector 768 chiều. Với 4/7 mẫu MQTT hợp lệ, [giao diện Windows](../output/local-windows/windows-chat.png) hiển thị đúng trung bình 85 bpm và SpO₂ 97,5%. Mã đoạn trích dẫn khớp đoạn đã lưu ở [trang 2](../output/local-windows/windows-source.png). Khi ngừng công bố, cả trang đang mở và câu trả lời đã lưu đều bị ẩn.

Chạy `.tools/firmware-venv/Scripts/python.exe tools/live_windows_assistant.py` sau [bước kiểm chứng bản Windows](windows.md). Bài thử chỉ duyệt bản PDF kỹ thuật có mã băm đã xác định, dùng tài khoản thử riêng và rút nguồn sau khi kiểm tra. [Kết quả](../output/windows-assistant-verification.json) ghi cả mã băm của PDF, tệp kiểm thử và ảnh.

Để tạo lại PDF mẫu, công cụ `tools/windows_pdf_fixture.py` dùng hai phông Roboto trong ứng dụng và các gói tại `.tools/pdf-fixture` gồm ReportLab 5.1.3, pypdf 7.3.1 và PyMuPDF 2.2. Ảnh để rà soát bố cục nằm trong `client/build/qa-pdf`. Nếu mã băm thay đổi, cần kiểm tra nội dung mới trước khi dùng làm mẫu thử tiếp theo.

Còn cần đánh giá tài liệu y khoa, ngưỡng truy xuất, khả năng xử lý chỉ dẫn không tin cậy trong tài liệu, nhiều hồ sơ và nhiều ngôn ngữ. Hộp chọn tệp hệ điều hành, Android, khôi phục và kiểm thử tải cũng còn cần xác nhận.

Tài liệu API: [PDFBox 3 migration](https://pdfbox.apache.org/3.0/migration.html), [Ollama embeddings](https://docs.ollama.com/api/embed), [pgvector](https://github.com/pgvector/pgvector).
