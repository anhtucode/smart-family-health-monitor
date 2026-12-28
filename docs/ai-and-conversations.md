# AI Health Query và hội thoại

Mã ở `ai/assistant/` (FastAPI), `backend/.../ai/` và `backend/.../knowledge/` (Spring Boot). Health Query và RAG đã chạy với model Ollama thật và pgvector local qua một workflow TXT kỹ thuật tổng hợp. Chưa đánh giá corpus y khoa hoặc UI native toàn tuyến. [Chạy stack local và bằng chứng](local-runtime.md), [workflow kiến thức, cấu hình embedding và giới hạn kiểm chứng](knowledge-and-rag.md), [UI Flutter](ai-client-and-operators.md).

## Đường đi dữ liệu

```mermaid
sequenceDiagram
    actor User
    participant App as Flutter / REST client
    participant B as Spring Boot
    participant AI as FastAPI (private)
    participant L as Ollama (configured model)
    participant DB as PostgreSQL
    User->>App: Câu hỏi + chọn rõ hồ sơ
    App->>B: POST conversation messages + bearer
    B->>DB: Kiểm owner/session/grant; lưu câu hỏi PENDING
    B->>AI: Câu hỏi, history đã lọc; bearer + service key trong header
    AI->>B: Kiểm phiên và VIEW_HEALTH từng hồ sơ
    AI->>L: Câu hỏi + schema Intent (không bearer)
    L-->>AI: HEALTH / KNOWLEDGE / MIXED / CLARIFY
    opt HEALTH hoặc MIXED và có hồ sơ được chọn
        AI->>L: Câu hỏi + profile IDs + schema HealthCalls
        L-->>AI: Tối đa 5 business tools
    end
    AI->>AI: Kiểm schema, khoảng ngày, toàn bộ phạm vi hồ sơ
    loop Mỗi tool
        AI->>B: Tool đọc + bearer hiện tại
        B->>DB: Khóa hồ sơ, kiểm lại session/grant, truy vấn/tính toán
        DB-->>B: Dữ liệu thật / thiếu dữ liệu
        B-->>AI: Kết quả có trạng thái
    end
    opt Có kết quả Health Tool
        AI->>B: Kiểm lại phiên/quyền trước khi gửi kết quả cho LLM
        AI->>L: Kết quả được giới hạn trường + schema HealthNarration
        L-->>AI: Diễn đạt chất lượng/phạm vi dữ liệu + health source IDs
        AI->>AI: Kiểm nguồn và nội dung; giữ nguyên khối số liệu chương trình dựng
    end
    AI->>B: Kiểm lại phiên/quyền trước khi trả kết quả
    AI-->>B: Số liệu Backend + diễn đạt có ràng buộc + phần RAG nếu được yêu cầu
    B->>DB: Kiểm lại quyền; lưu ASSISTANT + profile references
    B-->>App: Câu trả lời / 401 / 403 / 503
```

LLM phân loại Intent bằng JSON schema qua Ollama `/api/chat`, rồi đề xuất HealthCalls cho câu hỏi cần dữ liệu cá nhân. Ứng dụng tạo Plan nội bộ từ hai kết quả; kiểm schema, quyền, phạm vi và thời gian trước khi gọi tool. Câu hỏi kiến thức không cần chọn hồ sơ. Câu hỏi cá nhân thiếu lựa chọn hoặc nhắc rõ UUID hồ sơ ngoài lựa chọn phải được làm rõ; không tự chọn hoặc đổi UUID. Ngân sách lập kế hoạch tối đa 75 giây nằm trong giới hạn AI toàn tuyến 100 giây.

### Câu hỏi có hai yêu cầu

Trong một lần thử từ Flutter, mô hình chọn đúng hàm thống kê nhưng bỏ qua vế yêu cầu giải thích có nguồn. Vì vậy, sau khi gọi thành công hàm đọc dữ liệu, `AIOrchestrator` còn kiểm tra các cách diễn đạt tiếng Việt yêu cầu rõ nguồn và có chủ đề riêng. Ví dụ người dùng có thể hỏi “Tính nhịp tim trung bình trong 7 ngày qua và giải thích theo tài liệu khi nào ứng dụng ẩn số đo trực tiếp”.

Nếu tách được vế giải thích, hệ thống chỉ gửi chủ đề của vế đó sang phần tìm kiếm và tổng hợp tài liệu. Không gửi kèm danh sách hồ sơ, lịch sử chat hay số liệu do hàm thống kê vừa trả về. Người dùng vẫn có thể tự gõ thông tin cá nhân trong câu hỏi. Đây là quy tắc bổ sung cho một số cách diễn đạt, chưa bao phủ mọi cách hỏi.

Quy tắc này không tạo thêm lệnh truy vấn hồ sơ. Nếu không có nguồn đạt yêu cầu, hệ thống vẫn trả số liệu đã được phép đọc, ghi trạng thái `KNOWLEDGE_UNAVAILABLE` và để trống danh sách trích dẫn. Câu hỏi thiếu hồ sơ hoặc có yêu cầu làm rõ vẫn đi qua quy trình kiểm quyền và làm rõ trước khi gọi hàm.

Bộ dựng câu tiếng Việt trình bày các giá trị Health Backend đã tính, tránh chèn số đo từ model. Phần kiến thức dùng tổng hợp từ chunks đã duyệt, mỗi đoạn kèm source IDs; FastAPI/Backend kiểm trích dẫn và nguồn còn hiệu lực. Không thay một LLM bằng mock trong cấu hình chạy ứng dụng. Khi thiếu model/provider, báo chưa sẵn sàng; không tạo số đo/vector/nguồn giả.

Sau khi tool trả về, LLM còn nhận kết quả đã giới hạn trường để diễn đạt về dữ liệu quan sát, chất lượng/loại mẫu và giới hạn bao phủ. Bước `HealthNarration` này thực hiện thông điệp AI → LLM sau tool trong SEQ-04 của MD. Các số đo, số mẫu, khoảng thời gian và chênh lệch vẫn được chương trình dựng nguyên vẹn; phần model không thay khối dữ kiện đó. Source IDs phải trùng đúng các tool đã thực hiện. Không gửi token, service key, trường ngoài whitelist hoặc danh sách lịch sử có thể đã cắt để model tự tính thống kê.

Request diễn đạt chỉ chứa các kết quả được giới hạn và nhiệm vụ cố định; không gửi lại câu hỏi gốc. Câu hỏi đã được dùng để chọn tool, phần dữ kiện đã đáp ứng các yêu cầu số lượng/thời gian. Việc tách đầu vào này giảm lặp văn bản người dùng và tránh yêu cầu số lượng của câu hỏi cạnh tranh với ràng buộc của bước diễn đạt.

Ứng dụng kiểm quyền ngay trước diễn đạt và trước trả kết quả. Nội dung model có thêm số lượng, ngày giờ, nguồn lạ hoặc các dạng nhận định/xu hướng/lời khuyên ngoài phạm vi bị loại và trả lỗi; không dùng nó làm câu trả lời thay thế. Các kiểm tra schema/từ khóa này không chứng minh đúng mọi ngữ nghĩa hoặc độ chính xác y khoa. Mỗi bước diễn đạt có hạn 25 giây, vẫn nằm trong ngân sách toàn tuyến 100 giây.

Planner ưu tiên thống kê khi hỏi trung bình/thống kê, kể cả khoảng tương đối; không chọn số đo mới nhất chỉ vì đã chọn hồ sơ. “Trong N ngày qua” được hướng dẫn là cửa sổ lùi đúng N ngày từ `now_utc`, giữ giờ và múi giờ. Ca model đã chọn sai latest cho câu bảy ngày được lưu trong `output/model-evaluations/`; không xóa kết quả thất bại khi sửa prompt.

## API

| API | Nội dung |
|---|---|
| `GET/POST /api/ai/conversations` | Danh sách phân trang tối đa 100/trang, cursor beforeTime/beforeId, trả items/has_more/next_cursor; tạo tiêu đề trung tính |
| `PATCH /api/ai/conversations/{id}` | `{"archived":true}`; mở lại bằng false |
| `DELETE /api/ai/conversations/{id}` | Xóa message sources, messages rồi conversation thuộc tài khoản |
| `GET .../{id}/messages` | Trang tối đa 100; cursor `beforeTime` + `beforeId`; trả thứ tự thời gian trong trang |
| `POST .../{id}/messages` | `{"question":"...","profileIds":["UUID"]}`; 1–4000 ký tự, tối đa 4 hồ sơ |
| `POST /api/ai/tools/{tool}` | Business tool đọc, vẫn yêu cầu bearer và quyền từng lần |

Các tool cố định:

| Tool | Tham số bổ sung ngoài `profileId` |
|---|---|
| `getLatestHealthData` | Không; trả CURRENT hoặc trạng thái không có số đo trực tiếp; không đưa số đo cũ cho AI |
| `getHealthHistory` | `from`, `to`, `limit` 1–200; đánh dấu `has_more`, giữ cờ chất lượng/contact |
| `getHealthStatistics` | `from`, `to`; chỉ VALID/contact; NO_DATA/NO_VALID_DATA không thành 0 |
| `compareHealthPeriods` | Kỳ A `from/to`, kỳ B `periodBFrom/periodBTo`; delta B − A do Java tính; null khi thiếu dữ liệu |
| `getAlertHistory` | `from`, `to`, `limit` 1–200; trạng thái sự kiện, không suy ra đã khỏi bệnh |

Khoảng thời gian `[from,to)` có timezone, tăng và tối đa 31 ngày cho từng kỳ. Không có SQL hoặc URL tùy ý; schema từ chối trường lạ. Model không nhận token, user email, secret MQTT hoặc raw storage path. Tool không ghi dữ liệu, thay rule, cấp quyền hoặc can thiệp thiết bị.

## Chính sách hội thoại

- Chủ hội thoại mới được xem/quản lý; biết UUID không cấp quyền. Tiêu đề mặc định không sinh từ câu hỏi sức khỏe.
- Mỗi câu hỏi và câu trả lời gắn toàn bộ hồ sơ được chọn cho lượt đó. Nếu mất VIEW_HEALTH của bất kỳ hồ sơ liên quan, toàn bộ nội dung message bị thay bằng REDACTED khi đọc; không trả profile IDs bị ẩn. Đây là redaction theo quyền hiện tại, không phải xóa vật lý message. Cấp quyền lại có thể đọc lại.
- Context gửi model chỉ gồm tối đa 12 message/12000 ký tự, quyền còn hiệu lực và tất cả hồ sơ tham chiếu nằm trong lựa chọn hiện tại. Không đưa dữ liệu hồ sơ A sang câu hỏi chỉ chọn B.
- Một lượt PENDING/hội thoại; lượt khác bị 409. Lượt kẹt quá 3 phút chuyển FAILED khi bắt đầu lượt mới. Lượt cũ không thể ghi đè lượt mới.
- Không giữ transaction/khóa database trong lúc chờ model. Trước khi hoàn tất kiểm lại session/grant dưới khóa hồ sơ; thu hồi giữa chừng không được lưu/trả lời như thành công. Lỗi dịch vụ để câu hỏi FAILED, không tạo số liệu thay thế.
- Nội dung do người dùng tự nhập có thể chứa dữ liệu riêng tư không gắn hồ sơ; người dùng chủ động chọn đúng hồ sơ. Redaction theo references không phải phân loại nội dung tự động hay cơ chế xóa dữ liệu đã được người dùng tải trước đó.
- Message có `citations` lấy metadata từ database, thứ tự khớp `[1]`, `[2]`. Nguồn mất hiệu lực làm toàn câu trả lời thành SOURCE_WITHDRAWN và không được dùng lại trong context. USER message không tự gắn trích dẫn của ASSISTANT.

## Chạy dịch vụ AI riêng trong dự án

CPython 3.13 x64, môi trường `.tools/ai-venv`; lock hiện tại là wheel Windows x64. Trên Linux phải giải và khóa dependencies cho nền tảng đó từ `requirements.in`; không dùng wheel Windows để triển khai Linux.

```powershell
python -m venv .tools/ai-venv
.tools/ai-venv/Scripts/python.exe -m pip install --require-hashes --only-binary=:all: -r ai/requirements.txt
```

Cấu hình khóa nội bộ ngẫu nhiên ít nhất 32 ký tự ASCII, cùng giá trị ở hai tiến trình, qua biến môi trường riêng; không đưa khóa thật vào tài liệu/Git. Backend dùng `AI_ENABLED=true`, `AI_ORIGIN` (mặc định `http://127.0.0.1:8090`), `AI_SERVICE_KEY`. FastAPI dùng `AI_SERVICE_KEY`, `BACKEND_ORIGIN` (mặc định `http://127.0.0.1:8080`), `OLLAMA_ORIGIN` (mặc định `http://127.0.0.1:11434`), `AI_CHAT_MODEL`. `AI_CA_FILE` tùy chọn cho CA riêng; không tắt kiểm TLS.

Các tùy chọn model: `AI_CHAT_THINKING` và `AI_INTENT_THINKING` nhận `true`/`false` hoặc để trống theo model; Intent kế thừa lựa chọn chat nếu không đặt riêng. `AI_CHAT_CONTEXT_TOKENS` nhận số nguyên 4096–65536. Stack local đã kiểm chứng dùng Qwen3 1.7B, Intent thinking bật, các bước khác tắt và context 8192; EmbeddingGemma 300M/768 chiều. Helper kiểm hash từng blob và alias ghim digest. Không suy ra model khác có cùng chất lượng; các lần model nhỏ định tuyến sai được giữ trong `output/model-evaluations/`.

```powershell
powershell -NoProfile -File scripts/ai.ps1
powershell -NoProfile -File scripts/ai.ps1 -m pytest -q --junitxml=../output/ai-tests.xml
```

Bind FastAPI/Ollama loopback hoặc mạng nội bộ được bảo vệ, không publish trực tiếp lên Internet. Origin remote phải HTTPS; HTTP chỉ được loopback. Header bearer chỉ đi giữa Backend/FastAPI và API Backend, không đến Ollama. Không theo redirect, không kế thừa HTTP proxy; giới hạn request/response và thời gian toàn tuyến. `/health` chỉ báo trạng thái tiến trình/cấu hình, không chứng minh model/database đang hoạt động. `/v1/embed` chỉ nhận service key, dùng cho tài liệu đã được Backend duyệt; không nhận token người dùng để gửi sang Ollama.

## Schema và kiểm chứng

V4 chứa 5 bảng AI/knowledge metadata (audit ở V1). **V9** thêm `CREATE EXTENSION vector`, cột `embedding vector NOT NULL` và ràng buộc dimension. **V10** thêm metadata tệp, worker job và thứ tự trích dẫn. Cấu hình production mặc định bắt buộc chạy V9. Runtime local PostgreSQL 16/pgvector đã chạy đủ V1–V10 và lưu/tìm kiếm vector thật 768 chiều. Các suite PostgreSQL tạm của Maven vẫn bỏ V9 có chủ đích; bằng chứng runtime được báo riêng. Không sửa checksum bằng Flyway repair trên database người dùng.

Kiểm thử Python dùng ranh giới HTTP giả lập; `AiWireIntegrationTest` khởi động FastAPI thật, Backend HTTP thật và PostgreSQL thật, dùng **Ollama HTTP fixture** cho chọn tool và embedding. Nó xác nhận giao thức/quyền/số liệu, chưa đánh giá mô hình thật. Cần Python venv nêu trên khi chạy Maven toàn bộ; máy khác có thể đặt `AI_TEST_PYTHON` trỏ tới Python có dependencies đã khóa. Các process/broker/database kiểm thử đều tạm và tự dừng.

Ngoài bộ test mặc định, [workflow model thật](../output/local-ai-workflow-verification.json) xác nhận chọn tool đọc, không tạo số đo khi hồ sơ trống, upload/duyệt/index TXT, xuất bản/tải nguồn, trả trích dẫn và ẩn câu trả lời sau thu hồi nguồn. Quyền quản trị tạm và phiên fixture được thu hồi, kiểm lại trực tiếp trong database. Kết quả này chỉ áp dụng ca kỹ thuật tổng hợp; chưa xác nhận độ đúng y khoa, khả năng chống prompt injection toàn diện hoặc chất lượng trên corpus thực.

Nguồn API: [Ollama chat](https://docs.ollama.com/api/chat), [FastAPI testing](https://fastapi.tiangolo.com/tutorial/testing/). Phiên bản gói khóa cùng SHA-256 ở `ai/requirements.txt`; provenance tải từ PyPI trong `.runtime/ai-pip-install.json`.
