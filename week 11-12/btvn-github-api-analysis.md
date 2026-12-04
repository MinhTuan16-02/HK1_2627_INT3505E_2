# Phân tích GitHub REST API theo API Design Patterns

Bài tập về nhà môn **Kiến trúc hướng dịch vụ (SOA)** — Buổi 11 & 12: *API Design Patterns*.

---

## Phần 1: Tổng quan API

- **Tên API:** GitHub REST API ([docs.github.com/en/rest](https://docs.github.com/en/rest))
- **Mục đích:** Cung cấp giao diện lập trình cho phép tích hợp, tự động hóa và quản lý toàn bộ vòng đời phát triển phần mềm trên GitHub (repository, issue, pull request, GitHub Actions, organization, webhook,...).
- **Base URL:** `https://api.github.com`
- **Versioning & Media Type:** Quản lý phiên bản theo ngày phát hành qua HTTP header thay vì gắn cứng vào URL path:

```http
Accept: application/vnd.github+json
X-GitHub-Api-Version: 2022-11-28
Authorization: Bearer <YOUR-TOKEN>
```

---

## Phần 2: Các API Design Patterns đang sử dụng

| Họ Pattern | Pattern cụ thể | Ví dụ thực tế trên GitHub REST API |
| :--- | :--- | :--- |
| **1. CRUD lõi** | Standard Methods (`GET`, `POST`, `DELETE`) & Partial Update (`PATCH`) | Tạo, đọc, xóa và cập nhật một phần Issue / Repository |
| **2. Truy vấn dữ liệu lớn** | Filtering (Query Params) & Pagination (`Link` header, page/cursor) | Lọc danh sách Issue và phân trang kết quả lớn |
| **3. Quan hệ tài nguyên** | Nested URL, Reference (ID/URL) & Association Resource | Biểu diễn quan hệ Repo–Issue và thành viên Organization |
| **4. Bất đồng bộ & Sự kiện** | Webhook Push (Callback URL + Signature + Delivery ID) | Đẩy sự kiện `push`, `pull_request` theo thời gian thực |
| **5. Tính bền vững (Resilience)** | Rate Limiting (`403` / `429` + RateLimit & Retry headers) | Bảo vệ hệ thống trước lưu lượng truy cập quá tải |

### 1. CRUD lõi (Core CRUD)

- **Standard Methods:** Sử dụng đúng ngữ nghĩa HTTP cho các thao tác cơ bản trên tài nguyên:
  - `GET /repos/{owner}/{repo}/issues/{issue_number}` — Lấy chi tiết một issue.
  - `POST /repos/{owner}/{repo}/issues` — Tạo issue mới (trả về `201 Created`).
  - `DELETE /repos/{owner}/{repo}/issues/comments/{comment_id}` — Xóa bình luận (trả về `204 No Content`).
- **Partial Update (`PATCH`):** Cập nhật một vài trường của issue mà không cần gửi lại toàn bộ đối tượng:

```http
PATCH /repos/octocat/hello-world/issues/42 HTTP/1.1
Host: api.github.com
X-GitHub-Api-Version: 2022-11-28
Content-Type: application/json

{
  "state": "closed",
  "labels": ["bug", "fixed"]
}
```

### 2. Truy vấn dữ liệu lớn (Querying Large Datasets)

- **Filtering & Sorting:** Dùng query parameters trực tiếp trên tập tài nguyên:

```http
GET /repos/octocat/hello-world/issues?state=open&labels=bug&sort=updated&direction=desc&per_page=30&page=2
```

- **Pagination:** Dùng `Link` header theo chuẩn RFC 8288 chứa các đường dẫn `next`, `prev`, `last`, `first` (hỗ trợ cả `page`-based lẫn cursor-based `before`/`after` ở một số endpoint mới như Organization Audit Log hoặc Repositories):

```http
HTTP/1.1 200 OK
Link: <https://api.github.com/repos/octocat/hello-world/issues?page=3&per_page=30>; rel="next",
      <https://api.github.com/repos/octocat/hello-world/issues?page=10&per_page=30>; rel="last"
```

### 3. Quan hệ tài nguyên (Resource Relationships)

- **Nested URL:** Thể hiện quan hệ cha–con rõ ràng trong đường dẫn:
  - `GET /repos/{owner}/{repo}/issues` (Issue thuộc về Repository).
- **Reference bằng ID/URL:** Tránh lồng ghép toàn bộ dữ liệu đối tượng liên quan (giảm kích thước payload) bằng cách trả về `id` và URL tham chiếu:

```json
{
  "id": 102938,
  "number": 42,
  "repository_url": "https://api.github.com/repos/octocat/hello-world",
  "user": {
    "id": 1,
    "login": "octocat",
    "url": "https://api.github.com/users/octocat"
  }
}
```

- **Association Resource:** Mô hình hóa quan hệ nhiều–nhiều có thuộc tính đi kèm (`role`, `state`) thành một tài nguyên độc lập:
  - `GET /orgs/{org}/memberships/{username}`
  - `PUT /orgs/{org}/memberships/{username}`

```json
{
  "url": "https://api.github.com/orgs/octo-org/memberships/octocat",
  "state": "active",
  "role": "admin",
  "organization_url": "https://api.github.com/orgs/octo-org"
}
```

### 4. Bất đồng bộ & Sự kiện (Asynchronous & Event-Driven)

- **Webhook Push:** Thay vì bắt client polling liên tục, client đăng ký callback URL qua `POST /repos/{owner}/{repo}/hooks`. Khi có sự kiện (như `push`, `issues`), GitHub gửi `POST` đến callback URL kèm các header bảo mật và chống xử lý trùng lặp:

```http
POST /webhook-receiver HTTP/1.1
X-GitHub-Event: issues
X-GitHub-Delivery: 72d3162e-cc78-11e3-81ab-4c9367dc0958
X-Hub-Signature-256: sha256=d57c68ca6f92289e6987922ff26938930f6e66a2d161ef06abdf1859230aa23c
Content-Type: application/json
```

  - `X-Hub-Signature-256`: Chữ ký HMAC-SHA256 dùng secret đã cấu hình để xác thực payload từ GitHub.
  - `X-GitHub-Delivery`: GUID duy nhất cho mỗi lần gửi, giúp phía nhận cài đặt idempotency (chống xử lý trùng).

### 5. Tính bền vững (Resilience)

- **Rate Limiting:** Giới hạn số request theo khung giờ (Primary Rate Limit) và chống spam đồng thời (Secondary Rate Limit). Khi vượt ngưỡng, API trả về mã `403 Forbidden` hoặc `429 Too Many Requests` kèm các header điều tiết:

```http
HTTP/1.1 429 Too Many Requests
X-RateLimit-Limit: 5000
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1733310000
Retry-After: 60
```

  - Client dựa vào `X-RateLimit-Remaining` để chủ động giảm tốc và dùng `X-RateLimit-Reset` (Unix timestamp) hoặc `Retry-After` (số giây) để backoff chính xác.

---

## Phần 3: Các Anti-pattern phát hiện được

### Anti-pattern 1: Hierarchies quá sâu (Deeply Nested URLs)

- **Ví dụ thực tế:**
  - `GET /orgs/{org}/teams/{team_slug}/repos/{owner}/{repo}`
  - `GET /repos/{owner}/{repo}/actions/runs/{run_id}/jobs`
- **Vì sao vi phạm Best Practices:**
  - Đường dẫn lồng quá 2–3 cấp tài nguyên tạo ra **sự phụ thuộc chặt (tight coupling)** vào cấu trúc phân cấp hiện tại.
  - Khi người dùng chỉ có `run_id` hoặc `job_id`, họ vẫn bắt buộc phải biết đầy đủ `owner` và `repo` mới gọi được API.
  - Nếu `owner` hoặc tên `repo` đổi tên (hoặc chuyển tổ chức), các URL lưu trữ trước đó dễ bị gãy, khó quản lý cache và định tuyến phức tạp.
- **Đề xuất thiết kế lại:**
  - Làm phẳng cấu trúc (flatten resources), đưa tài nguyên có định danh toàn cục lên cấp cao nhất và dùng query params để lọc khi cần:
    - Thay `/repos/{owner}/{repo}/actions/runs/{run_id}/jobs` thành:
      - `GET /actions/jobs?run_id={run_id}` (lọc danh sách job theo run)
      - `GET /actions/jobs/{job_id}` (truy cập trực tiếp một job)
    - Thay `/orgs/{org}/teams/{team_slug}/repos/{owner}/{repo}` thành:
      - `GET /teams/{team_id}/repositories/{repo_id}`

### Anti-pattern 2: Dùng `PUT` sai ngữ nghĩa thay thế tài nguyên cho hành động Star/Unstar

- **Ví dụ thực tế:**

```http
PUT /user/starred/{owner}/{repo} HTTP/1.1
Content-Length: 0
```

  *(Phản hồi: `204 No Content`. Để bỏ star dùng `DELETE /user/starred/{owner}/{repo}`)*

- **Vì sao vi phạm Best Practices:**
  - Theo đặc tả HTTP (RFC 9110), `PUT` có ngữ nghĩa tạo mới hoặc **thay thế toàn bộ trạng thái (representation)** của tài nguyên đích bằng dữ liệu trong request body.
  - Việc gửi `PUT` với **body rỗng** (`Content-Length: 0`) để thực hiện một hành động gắn cờ (action/command) làm lệch chuẩn ngữ nghĩa HTTP, đồng thời không cho phép mở rộng metadata của hành động star trong tương lai (ví dụ: ghi chú, danh mục star list) một cách tự nhiên.
- **Đề xuất thiết kế lại:**
  - **Cách 1 (Association Resource rõ nghĩa):** Coi lượt star là một tài nguyên liên kết:
    - `POST /user/stars` với body `{"repository_id": 1296269}` (trả `201 Created` kèm `starred_at`).
    - `DELETE /user/stars/{repository_id}` (trả `204 No Content`).
  - **Cách 2 (Custom Method theo Google API Design Guide):**
    - `POST /repos/{owner}/{repo}:star` và `POST /repos/{owner}/{repo}:unstar`.

---

## Phần 4: Đánh giá Trade-offs

Dù tồn tại các anti-pattern trên, GitHub vẫn duy trì chúng vì các đánh đổi thực tế sau:

1. **Tương thích ngược (Backward Compatibility):** GitHub REST API phục vụ hàng triệu client, SDK, script CI/CD và GitHub Actions đã viết từ nhiều năm trước. Việc phá vỡ cấu trúc URL hoặc đổi HTTP method sẽ gây gián đoạn diện rộng cho toàn hệ sinh thái.
2. **Tính tiện dụng & Idempotency so với chuẩn REST thuần túy:** Dùng `PUT /user/starred/{owner}/{repo}` không cần body giúp developer gọi cực nhanh bằng một lệnh `curl`, đồng thời tận dụng trực tiếp tính **idempotent** của `PUT` (gọi star 2 lần liên tiếp vẫn cho kết quả như 1 lần mà không phát sinh lỗi trùng lặp hay tạo bản ghi dư thừa).
3. **URL dễ đọc và phân quyền theo ngữ cảnh:** Đường dẫn chứa `{owner}/{repo}` tuy sâu nhưng khớp với tư duy URL trên trình duyệt của lập trình viên (dễ nhớ, dễ debug hơn chuỗi UUID/ID số), đồng thời giúp tầng API Gateway kiểm tra quyền truy cập (RBAC) theo phạm vi Organization/Repository ngay từ lớp routing.
