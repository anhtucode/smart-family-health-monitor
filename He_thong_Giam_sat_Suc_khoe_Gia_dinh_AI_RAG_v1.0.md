# BÁO CÁO PHÂN TÍCH VÀ THIẾT KẾ HỆ THỐNG

## HỆ THỐNG GIÁM SÁT SỨC KHỎE GIA ĐÌNH THÔNG MINH TÍCH HỢP IoT VÀ TRỢ LÝ AI SỬ DỤNG RAG

*Smart Family Health Monitoring System with IoT and RAG-based AI Assistant*

---

## MỤC LỤC

1. [Tổng quan hệ thống](#1-tổng-quan-hệ-thống)
2. [Kiến trúc và luồng hoạt động](#2-kiến-trúc-và-luồng-hoạt-động)
3. [Actors và Use Cases](#3-actors-và-use-cases)
4. [Activity Diagrams](#4-activity-diagrams)
5. [Sequence Diagrams](#5-sequence-diagrams)
6. [Database và ERD](#6-database-và-erd)
7. [Framework và kiến trúc phần mềm](#7-framework-và-kiến-trúc-phần-mềm)
8. [Thiết kế AI Assistant và RAG](#8-thiết-kế-ai-assistant-và-rag)

---

# 1. TỔNG QUAN HỆ THỐNG

## 1.1. Bài toán thực tế

Việc theo dõi sức khỏe cơ bản của các thành viên trong gia đình gặp khó khăn khi những người thân sống xa nhau hoặc không thường xuyên sử dụng điện thoại. Số liệu từ cảm biến/thiết bị đo thường được xem tại chỗ, thiếu lịch sử tập trung, thiếu cơ chế chia sẻ có kiểm soát, ít hỗ trợ so sánh xu hướng và giải thích kiến thức sức khỏe.

Đồ án đề xuất một nền tảng kết hợp **thiết bị IoT — Backend — ứng dụng Android/Windows — AI Assistant/RAG**. Mỗi người được theo dõi sử dụng **một ESP32 + MAX30102 riêng**, hệ thống thu nhận dữ liệu liên tục khi chức năng giám sát được bật. Người thân được cấp quyền có thể xem dữ liệu theo thời gian thực, lịch sử và cảnh báo từ xa. AI giúp hỏi đáp trên dữ liệu đã lưu, trong khi RAG tìm thông tin từ tài liệu đã được duyệt.

## 1.2. Mục tiêu

1. Quản lý một tài khoản tham gia **nhiều gia đình**, nhưng **quyền dữ liệu sức khỏe được cấp riêng theo hồ sơ**.
2. Đăng ký, gán và theo dõi **một ESP32 riêng cho mỗi hồ sơ sức khỏe** tại một thời điểm.
3. Truyền qua **MQTT over TLS** cả **HR, SpO₂, trạng thái chất lượng** và **tín hiệu PPG RED/IR thô**.
4. Lưu và biểu diễn số liệu realtime, lịch sử, biểu đồ, trạng thái kết nối/tiếp xúc và cảnh báo ngưỡng.
5. Dùng trợ lý AI hỗ trợ truy vấn, thống kê, so sánh dữ liệu qua các **Backend Functions được cho phép**.
6. Dùng **RAG** để trả lời kiến thức HR, SpO₂, PPG và quy trình đo dựa trên tài liệu được phê duyệt, có dẫn nguồn.
7. Thể hiện rõ phương pháp **phân tích và thiết kế OOP**: Actors, Use Cases, Activity, Sequence, Domain/Class Model, ERD, component và framework.

## 1.3. Phạm vi

| Bắt buộc | Chức năng |
|---|---|
| M1 | Quản lý tài khoản, gia đình, hồ sơ sức khỏe và quyền theo dõi |
| M2 | Quản lý ESP32; giám sát liên tục; nhận/lưu HR, SpO₂ và RED/IR thô |
| M3 | Lịch sử, biểu đồ, thống kê, cảnh báo theo ngưỡng và thông báo In-app/Push |
| M4 | AI Assistant hỏi dữ liệu sức khỏe thông qua Function Calling được kiểm soát |
| M5 | RAG quản lý kho tri thức, tìm tài liệu, giải đáp có dẫn nguồn |

**Mở rộng tùy tiến độ:** AI phát hiện bất thường cá nhân, AI đánh giá chất lượng tín hiệu PPG từ RED/IR. **Không thuộc phạm vi:** chẩn đoán bệnh, kê đơn, can thiệp y tế tự động, cam kết giám sát cấp cứu và độ chính xác y tế khi chưa được kiểm chứng.

## 1.4. Các quyết định thiết kế đã chốt

| Nhóm | Quyết định |
|---|---|
| Tài khoản | Một `UserAccount` có thể tham gia nhiều `Family` |
| Hồ sơ | `HealthProfile` tồn tại độc lập với tài khoản/gia đình; người không có tài khoản vẫn có hồ sơ |
| Vai trò | `OWNER`, `MANAGER`, `MEMBER` theo từng gia đình |
| Quyền | Chia sẻ theo từng hồ sơ và theo nhóm quyền (xem, nhận cảnh báo, quản lý ngưỡng/hồ sơ) |
| Thiết bị | Mỗi hồ sơ có tối đa một thiết bị đang gán; một thiết bị không gán đồng thời cho nhiều hồ sơ |
| Giám sát | Bật Monitoring một lần; thiết bị tự thu thập liên tục khi điều kiện tín hiệu cho phép |
| Phiên | `MonitoringSession` quản lý theo lần bật/tắt, không tự kết thúc chỉ vì mất tiếp xúc ngắn |
| Truyền dữ liệu | **MQTT over TLS**, gồm HR/SpO₂/quality/contact và **RED/IR thô theo chunk** |
| Ứng dụng | Flutter **Android + Windows**, dùng chung Backend, REST + WebSocket |
| Cảnh báo | Ngưỡng + điều kiện duy trì; In-app + Push |
| AI | Hội thoại nhiều lượt, Health Query bằng Function Calling, không tự thực thi SQL tự do |
| RAG | Knowledge Admin tải lên/phê duyệt tài liệu, truy xuất vector và trích dẫn nguồn |
| Server | Java Spring Boot + AI Service Python FastAPI |
| Database | PostgreSQL + pgvector; File/Object Storage cho PPG thô và tài liệu |
| Triển khai | Cloud/VPS; phát triển cục bộ trước khi triển khai |
| Xác thực | Email/mật khẩu cho người dùng; thiết bị có danh tính và credentials riêng |

## 1.5. Actors và nhóm người sử dụng

| Actor | Trách nhiệm |
|---|---|
| Guest | Đăng ký/đăng nhập |
| Authenticated User | Xem tài khoản; tham gia gia đình; sử dụng AI |
| Family Owner / Manager | Quản lý gia đình, thành viên và vai trò trong phạm vi được phân quyền |
| Profile Owner / Guardian | Quản lý hồ sơ, cấp/thu hồi quyền, quản lý thiết bị theo thẩm quyền |
| Authorized Viewer | Xem dữ liệu, biểu đồ, lịch sử, nhận cảnh báo nếu có grant |
| Knowledge Admin | Tải, duyệt, cập nhật/lập chỉ mục tài liệu RAG |
| ESP32 Device | Nhận lệnh Monitoring, publish dữ liệu đo và trạng thái |
| LLM/Push Provider | Dịch vụ bên ngoài cung cấp mô hình ngôn ngữ/đẩy thông báo |

**Lưu ý:** Actor là vai trò tương tác, không nhất thiết là bảng người dùng riêng. Một tài khoản có thể là Owner ở gia đình A, Member ở gia đình B, nhưng chỉ xem dữ liệu sức khỏe của người nào đã được cấp quyền. Mobile/Windows App là giao diện, không phải Actors con người.

---

# 2. KIẾN TRÚC VÀ LUỒNG HOẠT ĐỘNG

## 2.1. Sơ đồ tổng thể

```mermaid
flowchart TB
    subgraph EDGE["Tầng thiết bị IoT"]
      SENSOR["MAX30102 — PPG RED/IR"] -->|I²C| ESP["ESP32: lấy mẫu, HR/SpO₂, đóng gói chunk"]
    end
    BROKER["MQTT Broker — TLS"]
    subgraph CORE["Spring Boot Backend"]
      MQTT["MQTT Ingestion + Device Validation"]
      AUTH["Auth / Profile Permission"]
      MON["Monitoring + PPG Storage"]
      ALERT["Alert + Notification"]
      API["REST API + WebSocket"]
      AIGW["AI Gateway"]
    end
    subgraph DATA["Tầng dữ liệu"]
      PG[("PostgreSQL")]
      OBJ[("File / Object Storage: RED/IR & tài liệu")]
      VEC[("pgvector")]
    end
    subgraph AI["FastAPI AI Service"]
      Q["Health Query Tools"]
      R["RAG Retrieval / Ingestion"]
      L["LLM / Embedding API"]
    end
    subgraph CLIENT["Ứng dụng người dùng"]
      MOB["Flutter Android"]
      WIN["Flutter Windows"]
    end
    ESP <-->|"MQTT/TLS"| BROKER
    BROKER --> MQTT
    MQTT --> MON
    MON --> PG
    MON --> OBJ
    MON --> ALERT
    ALERT --> PG
    MOB <-->|"HTTPS + WSS"| API
    WIN <-->|"HTTPS + WSS"| API
    API --> AUTH
    API --> MON
    API --> ALERT
    API --> AIGW
    AIGW --> Q
    AIGW --> R
    Q -->|"Qua Backend có phân quyền"| API
    R --> VEC
    R --> OBJ
    Q --> L
    R --> L
```

Trong thiết kế, **Spring Boot là nơi chịu trách nhiệm nghiệp vụ và kiểm soát quyền**; FastAPI làm AI orchestration/RAG nhưng không nhận quyền SQL toàn cục vào dữ liệu sức khỏe. PostgreSQL quản lý bảng quan hệ và metadata, còn kho file/object lưu payload raw lớn.

## 2.2. Luồng giám sát liên tục: từ cảm biến đến ứng dụng

1. Chủ hồ sơ/người có thẩm quyền bật giám sát trên Flutter; Backend xác minh quyền, trạng thái thiết bị và tạo `MonitoringSession`.
2. Backend phát lệnh qua MQTT Broker; ESP32 kích hoạt quá trình đo khi đủ điều kiện hoạt động.
3. MAX30102 thu tín hiệu PPG **RED/IR**. ESP32 xử lý cửa sổ mẫu để ước tính HR/SpO₂ và đánh dấu chất lượng, tiếp xúc.
4. ESP32 publish **hai luồng logic**: (a) kết quả HR/SpO₂/quality; (b) các khối RED/IR thô theo thứ tự/timestamp.
5. Backend xác thực thiết bị qua kết nối MQTT, đối chiếu `DeviceAssignment` và `MonitoringSession`, kiểm tra schema, thứ tự và chống ghi trùng.
6. Backend lưu `health_measurements` vào PostgreSQL; lưu PPG raw trong storage và metadata `ppg_recordings`, `ppg_chunks`.
7. Backend đánh giá `AlertRule` chỉ khi số đo hợp lệ; tạo `AlertEvent` khi thỏa điều kiện và gửi thông báo cho người có quyền.
8. Backend cập nhật Flutter qua WebSocket có kiểm tra quyền; REST phục vụ truy vấn lịch sử và biểu đồ.
9. Khi mất tiếp xúc/offline/đo lỗi, UI hiển thị **NO_CONTACT/OFFLINE/INVALID/STALE** thay vì tiếp tục xem giá trị cũ là realtime.

## 2.3. Dữ liệu truyền qua MQTT

Các topic tham khảo (chưa khóa đường dẫn/topic ACL cuối cùng):

```text
devices/{deviceId}/commands
devices/{deviceId}/status
devices/{deviceId}/events
devices/{deviceId}/telemetry/measurements
devices/{deviceId}/telemetry/ppg-chunks
```

**Message kết quả (minh họa):**

```json
{
  "schema_version": 1,
  "device_id": "DEV-001",
  "assignment_id": "ASG-001",
  "session_id": "SES-001",
  "message_id": "MSG-218",
  "sequence_no": 218,
  "measured_at": "2026-11-24T02:33:00Z",
  "heart_rate": 76.0,
  "spo2": 98.0,
  "quality": "VALID",
  "contact_detected": true
}
```

**PPG chunk (minh họa, số mẫu rút gọn):**

```json
{
  "schema_version": 1,
  "device_id": "DEV-001",
  "session_id": "SES-001",
  "recording_id": "REC-001",
  "chunk_sequence": 42,
  "sample_rate_hz": 100,
  "start_sample_offset": 4200,
  "measured_start_at": "2026-11-24T02:33:00Z",
  "sample_count": 3,
  "samples": [
    {"red": 80122, "ir": 92711},
    {"red": 80231, "ir": 92790},
    {"red": 80310, "ir": 92902}
  ]
}
```

`sample_rate_hz=100` ở ví dụ **không phải tốc độ lấy mẫu đã chốt**. Khi MQTT phát lại bản tin, Backend sử dụng khóa idempotency để tránh sinh bản ghi/file logic trùng. Không tin danh tính người được đo chỉ do thiết bị tự khai trong payload.

## 2.4. Các trạng thái quan trọng

| Đối tượng/trạng thái | Giá trị cơ sở | Ý nghĩa |
|---|---|---|
| `MonitoringSession` | `ACTIVE`, `COMPLETED`, `INTERRUPTED` | Một giai đoạn theo dõi theo lần bật/tắt |
| `connection_state` | `ONLINE`, `OFFLINE` | Thiết bị kết nối hay ngắt khỏi MQTT |
| `contact_state` | `CONTACT`, `NO_CONTACT`, `UNKNOWN` | Cảm biến có tiếp xúc quang phù hợp hay không |
| `measurement_quality` | `VALID`, `INVALID`, `UNCERTAIN` | Chất lượng của kết quả đo |
| `freshness` | `CURRENT`, `STALE` | Dữ liệu còn đủ mới để gọi là realtime hay không |
| `AlertEvent` | `ACTIVE`, `CLEARED` | Tình trạng cảnh báo đang mở hay đã kết thúc |
| `Notification` | unread/read/acknowledged | Trạng thái riêng của từng người nhận |

---

# 3. ACTORS VÀ USE CASES

## 3.1. Danh mục 26 Use Case chính thức

### A. Tài khoản, gia đình và quyền (8 Use Cases)

| ID | Use Case | Actor chủ yếu |
|---|---|---|
| UC-A01 | Đăng ký, đăng nhập, đăng xuất | Guest/User |
| UC-A02 | Xem và cập nhật tài khoản | User |
| UC-A03 | Tạo/chỉnh sửa gia đình | Owner |
| UC-A04 | Mời, chấp nhận lời mời, rời gia đình | Owner/Manager/User |
| UC-A05 | Quản lý vai trò thành viên | Owner/Manager |
| UC-A06 | Tạo/quản lý hồ sơ sức khỏe | Profile Owner/Guardian |
| UC-A07 | Liên kết hồ sơ với gia đình | Profile Owner/Guardian |
| UC-A08 | Cấp/thu hồi quyền theo dõi hồ sơ | Profile Owner/Guardian |

### B. Thiết bị và giám sát (7 Use Cases)

| ID | Use Case | Actor chủ yếu |
|---|---|---|
| UC-B01 | Đăng ký thiết bị bằng mã/QR | Người quản lý thiết bị |
| UC-B02 | Gán/hủy gán thiết bị với hồ sơ | Profile Owner/Guardian |
| UC-B03 | Bật/tắt Monitoring | Người có quyền |
| UC-B04 | Gửi HR, SpO₂, quality, RED/IR qua MQTT | ESP32 |
| UC-B05 | Xem số đo mới nhất/realtime và trạng thái giám sát | Viewer được cấp quyền |
| UC-B06 | Xem biểu đồ dữ liệu giám sát | Viewer được cấp quyền |
| UC-B07 | Xem tình trạng thiết bị và lần kết nối gần nhất | Viewer được cấp quyền |

### C. Lịch sử, cảnh báo và thông báo (5 Use Cases)

| ID | Use Case | Actor chủ yếu |
|---|---|---|
| UC-C01 | Xem, lọc lịch sử và thống kê | Viewer được cấp quyền |
| UC-C02 | Thiết lập/cập nhật quy tắc cảnh báo | Người có `MANAGE_ALERT` |
| UC-C03 | Xem danh sách và chi tiết cảnh báo | Viewer được cấp quyền |
| UC-C04 | Nhận thông báo In-app/Push | Người có `RECEIVE_ALERT` |
| UC-C05 | Xác nhận đã xem cảnh báo | Người nhận thông báo |

### D. AI Assistant và RAG (6 Use Cases)

| ID | Use Case | Actor chủ yếu |
|---|---|---|
| UC-D01 | Đặt câu hỏi cho AI Assistant | User |
| UC-D02 | AI truy vấn/thống kê/so sánh dữ liệu sức khỏe | User có quyền hồ sơ |
| UC-D03 | Giải đáp kiến thức sức khỏe bằng RAG | User |
| UC-D04 | Hỏi câu kết hợp Health Query + RAG | User có quyền hồ sơ |
| UC-D05 | Xem/quản lý lịch sử hội thoại | User |
| UC-D06 | Quản lý, duyệt và lập chỉ mục tài liệu RAG | Knowledge Admin |

## 3.2. Use Case Diagram tổng quan

Bản vẽ UML dùng **PlantUML**; danh sách trên là catalog đầy đủ 26 UC, còn sơ đồ này chỉ hiển thị các ca sử dụng đại diện để dễ đọc khi trình bày.

```plantuml
@startuml
left to right direction
skinparam packageStyle rectangle
actor "Guest" as Guest
actor "Người dùng" as User
actor "Owner/Manager" as FamilyAdmin
actor "Chủ hồ sơ/Giám hộ" as Guardian
actor "Người xem có quyền" as Viewer
actor "Knowledge Admin" as KAdmin
actor "ESP32" as Esp
FamilyAdmin -|> User
Guardian -|> User
Viewer -|> User
KAdmin -|> User
rectangle "Smart Family Health" {
 package "Gia đình & hồ sơ" {
  usecase "Đăng nhập" as Login
  usecase "Quản lý gia đình" as Family
  usecase "Quản lý hồ sơ" as Profile
  usecase "Cấp/thu hồi quyền" as Grant
 }
 package "Giám sát IoT" {
  usecase "Đăng ký/gán thiết bị" as Assign
  usecase "Bật/tắt giám sát" as Monitor
  usecase "Gửi dữ liệu HR/SpO2/PPG" as Publish
  usecase "Xem realtime" as Live
 }
 package "Lịch sử & cảnh báo" {
  usecase "Xem lịch sử/biểu đồ" as Hist
  usecase "Cấu hình ngưỡng" as Rule
  usecase "Nhận/xác nhận cảnh báo" as Notif
 }
 package "AI / RAG" {
  usecase "Hỏi AI về dữ liệu" as AIQ
  usecase "Tra cứu kiến thức RAG" as RAG
  usecase "Quản lý tài liệu" as Docs
 }
}
Guest --> Login
User --> Login
FamilyAdmin --> Family
Guardian --> Profile
Guardian --> Grant
Guardian --> Assign
Guardian --> Monitor
Esp --> Publish
Viewer --> Live
Viewer --> Hist
Guardian --> Rule
Viewer --> Notif
Viewer --> AIQ
User --> RAG
KAdmin --> Docs
@enduml
```

## 3.3. Đặc tả ngắn 5 Use Case trọng tâm

| Use Case | Tiền điều kiện | Luồng chính | Ngoại lệ điển hình | Hậu điều kiện |
|---|---|---|---|---|
| **UC-A08 Cấp quyền** | Người thao tác có thẩm quyền trên hồ sơ | Chọn hồ sơ → chọn người nhận và nhóm quyền → Backend kiểm tra → lưu grant/audit | Không có thẩm quyền; grant không hợp lệ; người nhận không tồn tại | Grant `ACTIVE`/`REVOKED` được ghi nhận |
| **UC-B02 Gán thiết bị** | Thiết bị hợp lệ; hồ sơ có người quản lý hợp lệ | Chọn thiết bị và hồ sơ → xác nhận → tạo assignment → đồng bộ cấu hình | Thiết bị đang gán người khác; hồ sơ đã có thiết bị active; device offline | Assignment mới hiệu lực, không có gán chồng |
| **UC-B03 Bật Monitoring** | Có assignment; người thao tác có quyền; thiết bị sẵn sàng | App yêu cầu → tạo session → gửi MQTT command → ESP32 xác nhận và bắt đầu | Thiết bị offline; timeout; lệnh lặp; session đang ACTIVE | Giám sát ACTIVE hoặc thất bại có lý do |
| **UC-C02 Quy tắc cảnh báo** | Có quyền `MANAGE_ALERT` | Tạo/sửa metric, ngưỡng, điều kiện duy trì → validate → lưu phiên bản rule | Ngưỡng vô lý; không có quyền; xung đột sửa | Rule hợp lệ áp dụng cho kết quả mới |
| **UC-D02 AI Health Query** | Đã đăng nhập; có quyền `VIEW_HEALTH` | Gửi câu hỏi → AI chọn tool → Backend kiểm quyền → truy vấn/thống kê → LLM diễn đạt | Thiếu quyền; hồ sơ mơ hồ; thiếu dữ liệu; lỗi LLM | Trả câu trả lời dựa trên số liệu có căn cứ |

**Quy tắc chung:** Không xem việc kiểm tra quyền, validate, deduplicate, suy luận AI hay indexing là Use Case riêng nếu không có mục tiêu tương tác bên ngoài; các bước này thuộc Activity/Sequence và nghiệp vụ nội bộ.

---
# 4. ACTIVITY DIAGRAMS

Các sơ đồ Activity mô tả **quy trình nghiệp vụ, quyết định và nhánh ngoại lệ**, khác với Sequence Diagram vốn tập trung vào thông điệp giữa các thành phần.

## 4.1. ACT-01 — Quản lý và chia sẻ hồ sơ sức khỏe

```mermaid
flowchart TD
    A([Bắt đầu]) --> B[Chọn HealthProfile]
    B --> C{Có thẩm quyền quản lý?}
    C -->|Không| X[Từ chối + ghi audit] --> Z([Kết thúc])
    C -->|Có| D[Chọn người nhận và nhóm quyền]
    D --> E{Thông tin và chính sách hợp lệ?}
    E -->|Không| F[Thông báo lỗi, sửa yêu cầu] --> D
    E -->|Có| G[Lưu ProfileAccessGrant]
    G --> H[Ghi lịch sử cấp/thu hồi quyền]
    H --> I[Cập nhật quyền truy cập của người nhận]
    I --> Z
```

**Điểm cần nhấn mạnh:** `FamilyMembership` không tự tạo `ProfileAccessGrant`; người thuộc cùng gia đình vẫn có thể không có quyền xem dữ liệu sức khỏe.

## 4.2. ACT-02 — Giám sát liên tục và lưu HR/SpO₂ + PPG raw

```mermaid
flowchart TD
    A([Monitoring ACTIVE]) --> B[ESP32 lấy mẫu RED/IR]
    B --> C{Có tiếp xúc phù hợp?}
    C -->|Không| D[Gửi trạng thái NO_CONTACT]
    D --> B
    C -->|Có| E[Đệm mẫu PPG thành chunk]
    E --> F[Ước tính HR/SpO₂ và chất lượng]
    F --> G[Publish measurement + PPG chunks qua MQTT/TLS]
    G --> H{Backend xác thực device và session?}
    H -->|Không| I[Từ chối và ghi log]
    I --> B
    H -->|Có| J{Bản tin đã nhận?}
    J -->|Có| K[Bỏ qua dữ liệu lặp]
    K --> B
    J -->|Chưa| L[Lưu measurement vào PostgreSQL]
    L --> M[Lưu PPG raw và metadata/chunk]
    M --> N{Measurement VALID?}
    N -->|Có| O[Đánh giá AlertRule]
    N -->|Không| P[Không đánh giá ngưỡng sinh lý]
    O --> Q[WebSocket cập nhật người có quyền]
    P --> Q
    Q --> B
```

**Nhánh ngoại lệ quan trọng:** Nếu storage raw không thành công, phải ghi nhận trạng thái khối PPG lỗi và hỗ trợ retry/đối soát theo chính sách; không được báo đã lưu toàn bộ dữ liệu khi vẫn thiếu chunk. Thiết kế cuối cùng cần quy định xử lý giao dịch giữa PostgreSQL và file storage.

## 4.3. ACT-03 — Đánh giá cảnh báo và gửi thông báo

```mermaid
flowchart TD
    A([Nhận measurement]) --> B{Hợp lệ và đủ mới?}
    B -->|Không| C[Không đánh giá ngưỡng sinh lý] --> Z([Kết thúc])
    B -->|Có| D[Lấy AlertRule của profile]
    D --> E{Vượt ngưỡng?}
    E -->|Không| F[Cập nhật tình trạng / điều kiện cleared]
    F --> Z
    E -->|Có| G[Kiểm tra điều kiện duy trì]
    G --> H{Đã thỏa điều kiện?}
    H -->|Không| Z
    H -->|Có| I{Đã có AlertEvent ACTIVE cùng loại?}
    I -->|Có| J[Cập nhật event, tránh nhân bản] --> Z
    I -->|Không| K[Tạo AlertEvent ACTIVE]
    K --> L[Tra cứu người có quyền RECEIVE_ALERT]
    L --> M[Tạo Notification In-app]
    M --> N[Gửi Push tới endpoint hợp lệ]
    N --> O[Lưu trạng thái gửi và hiển thị]
    O --> Z
```

**Nguyên tắc:** `AlertEvent.lifecycle_state` (điều kiện cảnh báo) khác với trạng thái đã đọc/đã xác nhận của `Notification` (từng người nhận). Mất kết nối và mất tiếp xúc được phân loại riêng, không được diễn giải thành bất thường sinh lý.

## 4.4. ACT-04 — AI Assistant kết hợp truy vấn dữ liệu và RAG

```mermaid
flowchart TD
    A([Người dùng đặt câu hỏi]) --> B[Backend xác thực + lưu message]
    B --> C[FastAPI phân loại ý định]
    C --> D{Loại câu hỏi?}
    D -->|Số liệu cá nhân| E[Chọn Health Query Tool]
    D -->|Kiến thức| F[Truy xuất RAG]
    D -->|Kết hợp| G[Chạy hai nhánh phù hợp]
    E --> H[Backend kiểm tra quyền từng profile]
    H --> I{Có quyền?}
    I -->|Không| J[Từ chối dữ liệu không được phép]
    I -->|Có| K[Query SQL + thống kê có kiểm chứng]
    F --> L[Lấy chunks đã duyệt từ pgvector]
    G --> H
    G --> L
    K --> M[Tổng hợp dữ liệu + ngữ cảnh]
    L --> M
    J --> M
    M --> N{Có đủ căn cứ?}
    N -->|Không| O[Thông báo thiếu quyền/dữ liệu/nguồn]
    N -->|Có| P[LLM tạo câu trả lời + trích dẫn]
    O --> Q[Lưu câu trả lời và trạng thái]
    P --> Q
    Q --> R([Hiển thị trong Flutter])
```

RAG không có quyền tự mở khóa dữ liệu cá nhân. Các đoạn văn bản tìm từ nguồn ngoài được xem là **dữ liệu tham khảo không đáng tin để thực thi lệnh**.

## 4.5. Các Activity khác nên có khi hoàn thiện báo cáo môn học

- Gia nhập/rời gia đình và quản lý vai trò (`UC-A03/A04/A05`).
- Đăng ký bằng QR và gán thiết bị cho hồ sơ (`UC-B01/B02`).
- Quản trị tài liệu RAG: tải lên → kiểm duyệt → chia chunk → embedding → index → xuất bản (`UC-D06`).

---

# 5. SEQUENCE DIAGRAMS

Các sơ đồ sau mô tả tuần tự thông điệp giữa **Actor/App → Backend → Broker/ESP32 → Database/AI**. Chúng là các kịch bản đại diện; bản thiết kế chuyên đề có thể phân rã thêm theo ngoại lệ.

## 5.1. SEQ-01 — Bật Monitoring

```mermaid
sequenceDiagram
    actor U as Người quản lý hồ sơ
    participant App as Flutter
    participant BE as Spring Boot
    participant DB as PostgreSQL
    participant MQ as MQTT Broker
    participant D as ESP32
    U->>App: Bật giám sát hồ sơ
    App->>BE: POST startMonitoring(profileId)
    BE->>BE: Xác thực + kiểm quyền + kiểm assignment
    alt Không hợp lệ
        BE-->>App: 403/409 + lý do
    else Hợp lệ
        BE->>DB: Tạo MonitoringSession (pending/active theo chính sách)
        BE->>MQ: Publish start command(sessionId)
        MQ->>D: start command
        D->>MQ: acknowledgement/status
        MQ->>BE: acknowledgement/status
        BE->>DB: Cập nhật session/status
        BE-->>App: Monitoring status
    end
```

Việc chuyển session từ pending sang active phụ thuộc cơ chế xác nhận lệnh cụ thể, sẽ khóa ở thiết kế kỹ thuật.

## 5.2. SEQ-02 — Nhận dữ liệu và lưu PPG RED/IR

```mermaid
sequenceDiagram
    participant D as ESP32
    participant MQ as MQTT Broker
    participant BE as Spring Boot MQTT Adapter
    participant DB as PostgreSQL
    participant FS as Raw PPG Storage
    participant AL as AlertService
    participant WS as WebSocket Gateway
    participant App as Flutter
    D->>MQ: Publish HR/SpO2 + quality
    D->>MQ: Publish PPG chunk(s)
    MQ->>BE: Deliver messages
    BE->>BE: Xác thực danh tính device
    BE->>DB: Kiểm tra assignment/session/idempotency
    alt Sai assignment, hết session hoặc trùng
        BE-->>BE: Reject hoặc bỏ qua bản tin
    else Hợp lệ
        BE->>DB: Lưu health_measurements
        BE->>FS: Lưu chunk raw RED/IR
        FS-->>BE: storage_ref/checksum
        BE->>DB: Lưu ppg_recordings/ppg_chunks metadata
        BE->>AL: Evaluate valid measurement
        AL-->>BE: AlertEvent nếu thỏa rule
        BE->>WS: Authorized data/alert update
        WS-->>App: Cập nhật realtime
    end
```

Lưu kết quả và lưu raw là hai đường lưu trữ riêng: **cần đối soát khi một bên thành công còn bên kia thất bại**. Sơ đồ trình bày luồng thành công; các thông tin `PENDING/FAILED/STORED` cho chunks giúp phát hiện thiếu dữ liệu.

## 5.3. SEQ-03 — Cấp quyền theo hồ sơ

```mermaid
sequenceDiagram
    actor U as Chủ hồ sơ/Người giám hộ
    participant App as Flutter
    participant API as Spring Boot
    participant P as PermissionService
    participant DB as PostgreSQL
    U->>App: Cấp VIEW_HEALTH cho người thân
    App->>API: POST profile grant
    API->>P: authorize(grantor, profile)
    alt Không đủ thẩm quyền
        P-->>API: Deny
        API-->>App: 403 Forbidden
    else Hợp lệ
        P->>DB: Insert/Update ProfileAccessGrant
        P->>DB: Insert AuditLog
        API-->>App: Thành công + phạm vi quyền
    end
```

Quyền người xem trên một `HealthProfile` không phụ thuộc duy nhất vào việc họ có mặt trong cùng một `Family`.

## 5.4. SEQ-04 — AI hỏi số liệu sức khỏe (Function Calling)

```mermaid
sequenceDiagram
    actor U as Người dùng
    participant App as Flutter
    participant BE as Spring Boot AI Gateway
    participant AI as FastAPI Orchestrator
    participant LLM as LLM API
    participant Tool as Authorized Health Tool
    participant Health as Spring Boot HealthService
    participant DB as PostgreSQL
    U->>App: Nhịp tim của ông tuần này?
    App->>BE: POST /ai/chat
    BE->>BE: Auth + liên kết hội thoại
    BE->>AI: Request + caller context hạn chế
    AI->>LLM: Câu hỏi + schema các tool được phép
    LLM-->>AI: Tool call: getHealthStatistics(profile, period)
    AI->>Tool: Invoke allowed tool
    Tool->>Health: Internal API + caller identity
    Health->>Health: Check VIEW_HEALTH trên profile
    alt Không có quyền
        Health-->>Tool: Access denied
        Tool-->>AI: Tool error
    else Có quyền
        Health->>DB: Query các measurement hợp lệ
        DB-->>Health: Thống kê chuẩn hóa
        Health-->>Tool: Kết quả tính sẵn + khoảng thời gian
        Tool-->>AI: Structured result
    end
    AI->>LLM: Ngữ cảnh đã được kiểm soát
    LLM-->>AI: Câu trả lời
    AI-->>BE: Answer + status
    BE->>DB: Lưu ai_messages
    BE-->>App: Kết quả cho người dùng
```

Các phép tính phải được chương trình thực hiện; **LLM không được tự bịa kết quả đo hoặc thực thi SQL tùy ý**.

## 5.5. SEQ-05 — RAG giải đáp kiến thức

```mermaid
sequenceDiagram
    actor U as Người dùng
    participant App as Flutter
    participant BE as Spring Boot
    participant AI as FastAPI RAG Service
    participant Emb as Embedding API
    participant DB as PostgreSQL + pgvector
    participant LLM as LLM API
    U->>App: SpO2 có ý nghĩa gì?
    App->>BE: POST /ai/chat
    BE->>AI: RAG request
    AI->>Emb: Embed question
    Emb-->>AI: Query vector
    AI->>DB: Search chunks của tài liệu APPROVED/INDEXED
    DB-->>AI: Relevant chunks + metadata
    alt Không đủ tài liệu liên quan
        AI-->>BE: Không có căn cứ phù hợp
    else Có tài liệu
        AI->>LLM: Question + retrieved chunks + giới hạn trả lời
        LLM-->>AI: Answer
        AI-->>BE: Answer + source references
    end
    BE-->>App: Câu trả lời và nguồn
```

---

# 6. DATABASE VÀ ERD

## 6.1. Công nghệ và chiến lược lưu trữ

- **PostgreSQL (ĐÃ CHỐT):** tài khoản, gia đình, quyền, thiết bị, phiên, chỉ số HR/SpO₂, cảnh báo, lịch sử hội thoại, metadata tài liệu và PPG.
- **pgvector (ĐÃ CHỐT):** vector embedding trong bảng `document_chunks`, phục vụ truy xuất ngữ nghĩa cho RAG.
- **File/Object Storage (THIẾT KẾ CƠ SỞ):** payload **RED/IR thô** và tệp tài liệu gốc; PostgreSQL giữ `storage_ref`, timestamp, sequence, số mẫu, checksum.
- **Quy mô logic:** **24 bảng**, chưa cố định kiểu khóa vật lý hoặc chính sách phân vùng/retention.

Ưu điểm là dữ liệu quan hệ có ràng buộc nhất quán, còn tín hiệu thô dung lượng lớn không bị chia thành một hàng SQL cho mỗi mẫu. pgvector không phải một hệ quản trị NoSQL độc lập mà là extension vector search của PostgreSQL.

## 6.2. Danh sách 24 bảng logic

### Nhóm 1 — Identity, Family, Profile (7 bảng)

| Bảng | Khóa và quan hệ chính | Vai trò |
|---|---|---|
| `user_accounts` | PK `user_id`; unique `email` | Tài khoản đăng nhập |
| `families` | PK `family_id`; FK `created_by` | Nhóm gia đình |
| `family_memberships` | FK `user_id`, `family_id` | Vai trò và trạng thái thành viên trong gia đình |
| `health_profiles` | PK `profile_id`; FK `linked_user_id` nullable | Hồ sơ sức khỏe độc lập |
| `family_profile_links` | FK `family_id`, `profile_id` | Một hồ sơ xuất hiện trong nhiều gia đình được phép |
| `profile_manager_grants` | FK `profile_id`, `manager_user_id` | Quyền quản lý/giám hộ hồ sơ |
| `profile_access_grants` | FK `profile_id`, `viewer_user_id` | Quyền xem dữ liệu/nhận cảnh báo/quản lý |

### Nhóm 2 — Device, Monitoring, PPG (7 bảng)

| Bảng | Khóa và quan hệ chính | Vai trò |
|---|---|---|
| `devices` | PK `device_id`; unique `serial_number` | Thiết bị ESP32, kết nối, phiên bản firmware |
| `device_enrollment_tokens` | FK `device_id` | Mã/QR claim thiết bị có thời hạn (lưu hash secret) |
| `device_assignments` | FK `device_id`, `profile_id` | Lịch sử gán thiết bị cho người được theo dõi |
| `monitoring_sessions` | FK `assignment_id` | Giai đoạn Monitoring theo bật/tắt |
| `health_measurements` | FK `session_id`, `device_id` | HR/SpO₂/quality/timestamp/sequence |
| `ppg_recordings` | FK `session_id` | Metadata một đoạn PPG: sample rate, start time, số mẫu |
| `ppg_chunks` | FK `recording_id` | Thứ tự chunk, offset, checksum, storage path, trạng thái |

### Nhóm 3 — Alert & Notification (4 bảng)

| Bảng | Khóa và quan hệ chính | Vai trò |
|---|---|---|
| `alert_rules` | FK `profile_id` | Metric, min/max, điều kiện duy trì và trạng thái kích hoạt |
| `alert_events` | FK `profile_id`; FK `rule_id` nullable | Sự kiện cảnh báo sinh lý/offline/no-contact |
| `notifications` | FK `alert_id`, `recipient_user_id` | In-app/Push và trạng thái đọc/xác nhận của người nhận |
| `push_endpoints` | FK `user_id` | Endpoint/token nhận thông báo của ứng dụng |

### Nhóm 4 — AI, RAG, Audit (6 bảng)

| Bảng | Khóa và quan hệ chính | Vai trò |
|---|---|---|
| `ai_conversations` | FK `user_id` | Hội thoại AI của người dùng |
| `ai_messages` | FK `conversation_id` | Các message USER/ASSISTANT/TOOL |
| `knowledge_documents` | FK `uploaded_by`, `approved_by` | Nguồn, phiên bản, trạng thái duyệt và lập chỉ mục |
| `document_chunks` | FK `document_id`; `embedding` | Đoạn tài liệu và vector tìm kiếm |
| `message_sources` | FK `message_id`, `chunk_id` | Liên hệ câu trả lời AI với nguồn RAG |
| `audit_logs` | FK `actor_user_id` nullable | Lịch sử các thay đổi quyền, thiết bị, ngưỡng, tài liệu |

**Tổng: 7 + 7 + 4 + 6 = 24 bảng.** Tên bảng và trường là cấu trúc logic tham chiếu, có thể hoàn thiện kiểu dữ liệu trong migration.

## 6.3. ERD — Người dùng, gia đình và quyền

```mermaid
erDiagram
    USER_ACCOUNTS ||--o{ FAMILY_MEMBERSHIPS : joins
    FAMILIES ||--o{ FAMILY_MEMBERSHIPS : has
    USER_ACCOUNTS |o--o| HEALTH_PROFILES : linked_to
    FAMILIES ||--o{ FAMILY_PROFILE_LINKS : references
    HEALTH_PROFILES ||--o{ FAMILY_PROFILE_LINKS : shared_in
    USER_ACCOUNTS ||--o{ PROFILE_MANAGER_GRANTS : manages
    HEALTH_PROFILES ||--o{ PROFILE_MANAGER_GRANTS : has
    USER_ACCOUNTS ||--o{ PROFILE_ACCESS_GRANTS : receives
    HEALTH_PROFILES ||--o{ PROFILE_ACCESS_GRANTS : grants
    USER_ACCOUNTS {
      uuid user_id PK
      string email UK
      string password_hash
    }
    FAMILY_MEMBERSHIPS {
      uuid membership_id PK
      uuid family_id FK
      uuid user_id FK
      string role
    }
    HEALTH_PROFILES {
      uuid profile_id PK
      uuid linked_user_id FK
      string full_name
    }
    PROFILE_ACCESS_GRANTS {
      uuid grant_id PK
      uuid profile_id FK
      uuid viewer_user_id FK
      boolean can_view_health
      boolean can_receive_alert
    }
```

## 6.4. ERD — Giám sát, PPG và cảnh báo

```mermaid
erDiagram
    HEALTH_PROFILES ||--o{ DEVICE_ASSIGNMENTS : owns_data
    DEVICES ||--o{ DEVICE_ASSIGNMENTS : assigned
    DEVICES ||--o{ DEVICE_ENROLLMENT_TOKENS : enrolled_by
    DEVICE_ASSIGNMENTS ||--o{ MONITORING_SESSIONS : starts
    MONITORING_SESSIONS ||--o{ HEALTH_MEASUREMENTS : contains
    MONITORING_SESSIONS ||--o{ PPG_RECORDINGS : contains
    PPG_RECORDINGS ||--o{ PPG_CHUNKS : contains
    HEALTH_PROFILES ||--o{ ALERT_RULES : configures
    HEALTH_PROFILES ||--o{ ALERT_EVENTS : has
    ALERT_RULES |o--o{ ALERT_EVENTS : triggers
    ALERT_EVENTS ||--o{ NOTIFICATIONS : generates
    USER_ACCOUNTS ||--o{ NOTIFICATIONS : receives
    USER_ACCOUNTS ||--o{ PUSH_ENDPOINTS : owns
    DEVICES {
      uuid device_id PK
      string serial_number UK
      string connection_state
    }
    DEVICE_ASSIGNMENTS {
      uuid assignment_id PK
      uuid device_id FK
      uuid profile_id FK
      datetime assigned_at
      datetime ended_at
    }
    MONITORING_SESSIONS {
      uuid session_id PK
      uuid assignment_id FK
      string state
    }
    HEALTH_MEASUREMENTS {
      uuid measurement_id PK
      uuid session_id FK
      int sequence_no
      decimal heart_rate
      decimal spo2
      string quality
    }
    PPG_RECORDINGS {
      uuid recording_id PK
      uuid session_id FK
      int sample_rate_hz
    }
    PPG_CHUNKS {
      uuid chunk_id PK
      uuid recording_id FK
      int chunk_sequence
      int sample_count
      string storage_ref
    }
```

## 6.5. ERD — AI/RAG

```mermaid
erDiagram
    USER_ACCOUNTS ||--o{ AI_CONVERSATIONS : owns
    AI_CONVERSATIONS ||--o{ AI_MESSAGES : contains
    KNOWLEDGE_DOCUMENTS ||--o{ DOCUMENT_CHUNKS : splits_into
    AI_MESSAGES ||--o{ MESSAGE_SOURCES : cites
    DOCUMENT_CHUNKS ||--o{ MESSAGE_SOURCES : referenced_in
    USER_ACCOUNTS |o--o{ AUDIT_LOGS : actions
    AI_CONVERSATIONS {
      uuid conversation_id PK
      uuid user_id FK
      string title
    }
    AI_MESSAGES {
      uuid message_id PK
      uuid conversation_id FK
      string role
      text content
    }
    KNOWLEDGE_DOCUMENTS {
      uuid document_id PK
      string title
      string approval_state
      string index_state
    }
    DOCUMENT_CHUNKS {
      uuid chunk_id PK
      uuid document_id FK
      text content
      string embedding_model
    }
```

## 6.6. Ràng buộc dữ liệu quan trọng

1. Unique email, serial number; mỗi cặp `(user_id, family_id)` không có hai membership đang active.
2. Một thiết bị tối đa một `device_assignments` active; một hồ sơ tối đa một assignment active trong MVP. Có lịch sử gán khi chuyển thiết bị.
3. Dedupe measurement theo `(device_id, session_id, sequence_no)`; dedupe PPG theo `(recording_id, chunk_sequence)`.
4. Dữ liệu phép đo gắn với **session/assignment có hiệu lực tại thời điểm đo**; tái gán thiết bị không chuyển lịch sử cho người mới.
5. RED/IR raw có thông tin sample order, sample rate, timestamp đầu, count, checksum, trạng thái lưu. Thiếu chunk phải có dấu vết, không tự nội suy như dữ liệu thật.
6. Phân quyền thực hiện ở **Backend**, kể cả REST, WebSocket và AI tools; chỉ được đọc raw PPG theo quyền hồ sơ tương ứng.
7. Chỉ đánh giá cảnh báo sinh lý trên kết quả hợp lệ, đủ mới. Không tự kết luận bệnh từ dữ liệu mất/thiếu.
8. Quản lý tài liệu RAG theo trạng thái duyệt/index; không truy xuất tài liệu chưa duyệt hoặc đã thu hồi.

---
# 7. FRAMEWORK VÀ KIẾN TRÚC PHẦN MỀM

## 7.1. Technology Stack

| Thành phần | Công nghệ | Trách nhiệm | Trạng thái |
|---|---|---|---|
| Cảm biến | MAX30102 (I²C) | Tạo mẫu RED/IR PPG | ĐÃ CHỐT |
| Vi điều khiển | ESP32 (C/C++) | Thu mẫu, tính HR/SpO₂, buffer và publish | ĐÃ CHỐT; ESP-IDF/Arduino `TBD` |
| IoT Broker | MQTT over TLS | Truyền dữ liệu và lệnh hai chiều | ĐÃ CHỐT; Mosquitto là lựa chọn triển khai đề xuất |
| Ứng dụng | Flutter Android + Windows | Giao diện chung, trạng thái, biểu đồ và AI chat | ĐÃ CHỐT |
| App ↔ Backend | HTTPS REST + Secure WebSocket (WSS) | Tương tác nghiệp vụ và realtime | ĐÃ CHỐT |
| Backend | Java Spring Boot | API, Auth/Permission, Device, Monitoring, Alert, Audit | ĐÃ CHỐT |
| AI Service | Python FastAPI | Phân loại câu hỏi, Function Calling, retrieval, sinh câu trả lời | ĐÃ CHỐT |
| SQL | PostgreSQL | Lưu dữ liệu quan hệ và metadata | ĐÃ CHỐT |
| Vector Search | pgvector | Embeddings và tìm kiếm đoạn tài liệu liên quan | ĐÃ CHỐT |
| Tệp | File/Object Storage | Lưu raw PPG và tài liệu gốc | THIẾT KẾ CƠ SỞ; provider `TBD` |
| Push | In-app + Push | Thông báo cho người có quyền | ĐÃ CHỐT; provider `TBD` |
| Hạ tầng | Cloud/VPS | Triển khai truy cập Internet | ĐÃ CHỐT; nhà cung cấp `TBD` |

## 7.2. Phân chia module Backend

Nên triển khai Spring Boot theo kiểu **Modular Monolith**: một ứng dụng deploy chính nhưng phân tách module và dependency rõ ràng; không cần xây dựng nhiều microservice nội bộ ngay từ đầu.

| Module | Thành phần OOP tiêu biểu | Chức năng |
|---|---|---|
| `auth` | `AuthController`, `AuthService` | Xác thực, quản lý phiên, vai trò hệ thống |
| `family` | `FamilyService`, `MembershipService` | Gia đình, lời mời, vai trò |
| `profile` | `HealthProfileService`, `PermissionService` | Hồ sơ, giám hộ, grant và kiểm quyền |
| `device` | `DeviceService`, `EnrollmentService`, `AssignmentService` | Đăng ký QR, gán/hủy gán, command MQTT |
| `monitoring` | `MonitoringService`, `MeasurementService`, `PPGStorageService` | Phiên giám sát, dữ liệu đo, raw PPG |
| `alert` | `AlertRuleService`, `AlertEvaluator`, `NotificationService` | Ngưỡng, sự kiện, thông báo |
| `ai` | `AIGateway`, `ConversationService`, `HealthToolController` | Hội thoại, gọi AI service và các tool đã cho phép |
| `knowledge` | `KnowledgeDocumentService` | Quản trị metadata và duyệt tài liệu |
| `shared` | `AuditService`, security, exception/config | Chức năng nền tảng |

**Các nguyên tắc OOP thể hiện:** đóng gói trạng thái nghiệp vụ; interface và Dependency Injection; Repository Pattern tách dữ liệu; Strategy/Adapter ở kênh notification và nhà cung cấp LLM; một Domain Entity không chỉ là bảng CRUD mà còn có bất biến nghiệp vụ.

## 7.3. Domain Model và Class Diagram (rút gọn)

```mermaid
classDiagram
    class UserAccount {+UUID id;+String email}
    class Family {+UUID id;+String name}
    class FamilyMembership {+FamilyRole role;+MembershipStatus status}
    class HealthProfile {+UUID id;+String fullName}
    class ProfileAccessGrant {+Set permissions;+GrantStatus status}
    class Device {+UUID id;+DeviceStatus status}
    class DeviceAssignment {+DateTime assignedAt;+DateTime endedAt}
    class MonitoringSession {+MonitoringState state;+start();+stop()}
    class HealthMeasurement {+Float heartRate;+Float spo2;+Quality quality}
    class PPGRecording {+int sampleRateHz;+long totalSampleCount}
    class PPGChunk {+int chunkSequence;+String storageRef}
    class AlertRule {+MetricType metric;+Float minValue;+Float maxValue}
    class AlertEvent {+AlertState state}
    class AIConversation {+UUID id}
    class AIMessage {+String role;+String content}
    class KnowledgeDocument {+String approvalState}
    class DocumentChunk {+String content}

    UserAccount "1" --> "0..*" FamilyMembership
    Family "1" --> "0..*" FamilyMembership
    HealthProfile "1" --> "0..*" ProfileAccessGrant
    UserAccount "1" --> "0..*" ProfileAccessGrant
    HealthProfile "1" --> "0..*" DeviceAssignment
    Device "1" --> "0..*" DeviceAssignment
    DeviceAssignment "1" --> "0..*" MonitoringSession
    MonitoringSession "1" *-- "0..*" HealthMeasurement
    MonitoringSession "1" *-- "0..*" PPGRecording
    PPGRecording "1" *-- "0..*" PPGChunk
    HealthProfile "1" --> "0..*" AlertRule
    HealthProfile "1" --> "0..*" AlertEvent
    UserAccount "1" --> "0..*" AIConversation
    AIConversation "1" *-- "0..*" AIMessage
    KnowledgeDocument "1" *-- "0..*" DocumentChunk
```

Sơ đồ trên chỉ hiển thị các quan hệ chính; `FamilyProfileLink`, `ProfileManagerGrant`, notification và các class service không được vẽ đầy đủ để giữ hình dễ đọc. Khi làm Class Diagram chính thức cần mở rộng thuộc tính/phương thức và vẽ các lớp Controller/Service/Repository theo phân hệ.

## 7.4. Component Diagram và ranh giới trách nhiệm

```mermaid
flowchart LR
    subgraph UI["Flutter"]
      PAGE["Screens / Widgets"] --> STATE["State Management"] --> CLIENT["REST + WebSocket Client"]
    end
    subgraph SPRING["Spring Boot"]
      CTRL["REST/WS Controllers"] --> SEC["Auth + Profile Authorization"]
      CTRL --> FAM["Family/Profile"]
      CTRL --> MON["Device/Monitoring"]
      CTRL --> AL["Alert/Push"]
      CTRL --> GATE["AI Gateway"]
      FAM --> REPO["Repository Layer"]
      MON --> REPO
      AL --> REPO
    end
    subgraph FASTAPI["FastAPI AI"]
      ORCH["Intent/Tool Orchestrator"] --> TOOLS["Allowed Health Tools"]
      ORCH --> RAG["RAG Pipeline"]
      ORCH --> MODEL["LLM Adapter"]
    end
    CLIENT --> CTRL
    GATE --> ORCH
    TOOLS -->|"Internal API; caller context"| CTRL
```

- **Flutter:** không kết nối trực tiếp vào PostgreSQL hoặc MQTT Broker; chỉ xem những resource được Backend cho phép.
- **Spring Boot:** là nguồn xác thực nghiệp vụ đối với assignment, profile grants, health query và dữ liệu cảnh báo.
- **FastAPI:** điều phối mô hình AI và retrieval; không nắm quyền tự ý đọc/sửa mọi hồ sơ từ Database.
- **Storage:** không công khai raw PPG bằng URL không bảo vệ; các truy xuất cần qua xác thực/authorization phù hợp.

## 7.5. API chính (mức định hướng, chưa khóa path)

| Nhóm API | Ví dụ tác vụ |
|---|---|
| `/auth/*` | Register, login, logout, refresh |
| `/families/*` | Tạo Family, mời người, quản lý membership |
| `/profiles/*` | Tạo hồ sơ, liên kết gia đình, cấp/thu hồi grant |
| `/devices/*` | Claim bằng QR, gán/hủy gán, xem trạng thái |
| `/monitoring/*` | Bật/tắt Monitoring, xem session |
| `/measurements/*` | Lịch sử/biểu đồ/thống kê (REST) |
| `/ppg/*` | Lấy metadata và tải dữ liệu PPG được cấp quyền |
| `/alerts/*` | AlertRule, AlertEvent, acknowledgement |
| `/notifications/*` | In-app, token push, trạng thái đã đọc |
| `/ai/*` | Chat, conversations, câu hỏi số liệu/kiến thức |
| `/knowledge/*` | Upload, duyệt, index, archive tài liệu |

Tên đường dẫn và DTO cuối cùng là `TBD` ở giai đoạn thiết kế API chi tiết.

---

# 8. THIẾT KẾ AI ASSISTANT VÀ RAG

## 8.1. Hai bài toán AI khác nhau

| Thành phần | Nguồn dữ liệu | Phương pháp | Kết quả |
|---|---|---|---|
| **AI Health Query** | SQL/Health Service với dữ liệu của hồ sơ được cấp quyền | LLM lựa chọn **Function Calling**, Backend truy vấn/tính thống kê | Câu trả lời bằng ngôn ngữ tự nhiên dựa trên số liệu thật |
| **RAG Knowledge Assistant** | Tài liệu đã duyệt, vector trong pgvector | Embedding → retrieve chunks → LLM sinh câu trả lời | Kiến thức sức khỏe kèm nguồn tham khảo |
| **Hybrid Query** | Kết hợp cả hai nguồn | Gọi Health Tools + RAG, hợp nhất ngữ cảnh | Giải thích số liệu cá nhân cùng kiến thức liên quan |

**Ví dụ Health Query:** “Trong 7 ngày qua, nhịp tim trung bình của ông là bao nhiêu?” → LLM chỉ nhận kết quả thống kê đã được Backend tính.

**Ví dụ RAG:** “Những yếu tố nào ảnh hưởng kết quả SpO₂?” → tìm tài liệu đã duyệt và trích dẫn.

**Ví dụ kết hợp:** “SpO₂ gần đây của ông thay đổi thế nào, và chỉ số này có ý nghĩa gì?” → thống kê được phép + tài liệu RAG.

## 8.2. Function Calling có kiểm soát

Các tool ở mức nghiệp vụ (danh sách đề xuất):

```text
getLatestHealthData(profileId)
getHealthHistory(profileId, startTime, endTime)
getHealthStatistics(profileId, startTime, endTime)
compareHealthPeriods(profileId, periodA, periodB)
getAlertHistory(profileId, startTime, endTime)
```

**Quy tắc an toàn và chính xác:**

1. Spring Boot phải kiểm tra quyền với **mỗi** `profileId` của **mỗi** tool call; quyền từ câu hỏi trước không tự kéo dài khi đã thu hồi.
2. Tool giới hạn thời gian, số bản ghi và dữ liệu định danh; các phép tính trung bình/so sánh do Backend thực hiện.
3. AI không tự viết và thực thi SQL tự do; không được cập nhật ngưỡng, quyền hoặc dữ liệu sức khỏe.
4. Khi thiếu hồ sơ, thiếu dữ liệu hoặc nguồn không đủ, AI thông báo rõ; không tạo số đo giả.
5. Lưu hội thoại theo tài khoản, nhưng cần chính sách xử lý dữ liệu sức khỏe tồn tại trong lịch sử sau khi quyền truy cập bị thu hồi (`TBD`).

## 8.3. RAG Ingestion: xây dựng kho kiến thức

```mermaid
flowchart LR
    A["Knowledge Admin tải PDF/TXT"] --> B["Kiểm tra nguồn và nội dung"]
    B --> C{"Được phê duyệt?"}
    C -->|Không| D["Từ chối / sửa tài liệu"]
    C -->|Có| E["Trích xuất văn bản"]
    E --> F["Chia chunk + metadata nguồn/trang"]
    F --> G["Embedding Model"]
    G --> H[("document_chunks + pgvector")]
    H --> I["Đánh dấu INDEXED/PUBLISHED"]
```

Tài liệu lưu tên, tổ chức xuất bản, URL, phiên bản, trạng thái phê duyệt, thông tin trích dẫn và liên kết tới tệp gốc. Các chủ đề MVP gồm HR, SpO₂, nguyên lý PPG, quy trình đo và giới hạn của cảm biến. Không dùng các tài liệu chưa phê duyệt/đã ngừng hiệu lực.

## 8.4. RAG Retrieval: trả lời câu hỏi

```mermaid
flowchart TD
    A["Câu hỏi người dùng"] --> B["Tạo query embedding"]
    B --> C["Vector similarity search"]
    C --> D["Lọc tài liệu APPROVED + INDEXED"]
    D --> E{"Có đoạn liên quan đủ tốt?"}
    E -->|Không| F["Thông báo không đủ căn cứ"]
    E -->|Có| G["Ghép câu hỏi + chunks + metadata nguồn"]
    G --> H["LLM tổng hợp câu trả lời"]
    H --> I["Hiển thị câu trả lời + trích dẫn nguồn"]
```

Trong RAG, **vector search giúp tìm đoạn tài liệu liên quan**, còn **LLM giúp diễn giải**. RAG không phải nơi truy vấn số đo riêng tư; nếu câu hỏi liên quan lịch sử cá nhân, hệ thống phải dùng Health Query Tools.

## 8.5. Những thành phần AI cụ thể

| Class/Component | Trách nhiệm |
|---|---|
| `AIOrchestrator` | Phân loại câu hỏi, chọn nhánh xử lý và tổng hợp kết quả |
| `HealthQueryTool` / `HealthToolClient` | Gọi API nghiệp vụ đã được cấp phép |
| `RAGService` | Truy xuất chunks đã duyệt và tạo ngữ cảnh |
| `DocumentIngestionService` | Tiếp nhận tài liệu, extract/chunk/embed/index |
| `LLMProvider` interface | Trừu tượng hóa nhà cung cấp LLM |
| `EmbeddingProvider` interface | Trừu tượng hóa embedding model |
| `ConversationService` | Quản lý hội thoại và lịch sử tin nhắn |
| `CitationService` | Gắn câu trả lời với nguồn `message_sources` |

---

*Các sơ đồ Mermaid có thể xem qua GitHub Markdown hoặc các extension VS Code hỗ trợ Mermaid; sơ đồ Use Case PlantUML cần plugin/renderer PlantUML tương ứng.*
