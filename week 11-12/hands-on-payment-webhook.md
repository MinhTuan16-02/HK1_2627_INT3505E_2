# Hands-on (Slide 33): Thiết kế Webhook cho Hệ thống Thanh toán

**Bối cảnh:** Một cổng thanh toán (Payment Gateway) cần thông báo thời gian thực cho máy chủ của đối tác (Merchant) mỗi khi giao dịch thay đổi trạng thái (`paid`, `failed`, `refunded`) thông qua cơ chế **Webhook** (HTTP `POST` đẩy sự kiện từ Gateway sang Merchant).

---

## Câu a — Payload JSON cho sự kiện `payment.paid`

### Mẫu Payload JSON

```json
{
  "event_id": "evt_01JFK8X9P2M4N6Q8R0S2T4V6W8",
  "event_type": "payment.paid",
  "api_version": "2025-01-01",
  "created_at": "2026-12-04T10:15:30Z",
  "data": {
    "payment_id": "pay_9f8e7d6c5b4a",
    "order_id": "ORD-20261204-0042",
    "merchant_id": "mrc_102938",
    "amount": 500000,
    "currency": "VND",
    "status": "paid",
    "paid_at": "2026-12-04T10:15:29Z"
  }
}
```

### Vai trò của các trường quan trọng

| Trường | Vai trò kỹ thuật |
| :--- | :--- |
| `event_id` | Định danh duy nhất cho **một sự kiện nghiệp vụ** (dùng UUID/ULID). Giá trị này **cố định qua mọi lần retry**, không đổi theo từng lần gửi HTTP — là khóa chính để merchant chống xử lý trùng (idempotency/deduplication). |
| `event_type` | Phân loại sự kiện theo quy ước `<resource>.<action>` (ví dụ: `payment.paid`, `payment.failed`, `payment.refunded`) giúp merchant định tuyến đúng handler. |
| `api_version` | Đánh phiên bản schema của payload, tránh làm vỡ parser phía merchant khi cổng thanh toán nâng cấp cấu trúc dữ liệu. |
| `created_at` | Thời điểm sự kiện được phát sinh theo chuẩn **ISO 8601 UTC**. Giúp merchant phát hiện sự kiện đến sai thứ tự (out-of-order), ví dụ tránh ghi đè trạng thái `refunded` mới hơn bằng một sự kiện `paid` đến trễ. |
| `data.payment_id` | Mã giao dịch duy nhất phía cổng thanh toán, dùng để đối soát hoặc gọi ngược API truy vấn chi tiết khi cần. |
| `data.order_id` | Mã đơn hàng phía merchant, dùng để ánh xạ và cập nhật đúng đơn hàng trong DB merchant. |
| `data.merchant_id` | Định danh merchant sở hữu giao dịch, hữu ích khi một endpoint phục vụ nhiều cửa hàng/tenant. |
| `data.amount` & `data.currency` | Số tiền (khuyến nghị dùng số nguyên theo đơn vị nhỏ nhất để tránh sai số dấu phẩy động) và mã tiền tệ theo ISO 4217, giúp merchant đối chiếu lại với giá trị đơn hàng gốc. |
| `data.status` & `data.paid_at` | Trạng thái hiện tại của giao dịch và mốc thời gian thanh toán thành công thực tế tại ngân hàng/cổng thanh toán. |

---

## Câu b — Xử lý khi endpoint merchant sập ở lần đầu & khi nhận trùng sự kiện

### 1. Phía Cổng thanh toán (Sender) — Khi endpoint merchant sập ở lần đầu

Cổng thanh toán cần tách biệt việc ghi nhận giao dịch với việc gửi webhook bằng một **message queue** (worker bất đồng bộ), áp dụng chiến lược retry an toàn:

- **Điều kiện retry:** Chỉ retry khi gặp lỗi tạm thời: lỗi mạng/timeout kết nối, HTTP `5xx` (`500`, `502`, `503`, `504`), hoặc `429 Too Many Requests` / `408 Request Timeout`.
- **Không retry với lỗi `4xx` phía client:** Các mã như `400 Bad Request`, `401 Unauthorized`, `403 Forbidden`, `404 Not Found` thể hiện lỗi cấu hình/xác thực/URL sai — gửi lại cũng không thành công, nên dừng retry và ghi log cảnh báo cho merchant.
- **Exponential Backoff + Jitter:** Không retry dồn dập gây sập thêm server merchant khi vừa hồi phục. Khoảng chờ tăng theo cấp số nhân cộng thêm độ trễ ngẫu nhiên (jitter) để tránh *thundering herd*:
  - Lần 1: ngay lập tức (`t = 0`)
  - Lần 2: sau ~`1s` (+ jitter)
  - Lần 3: sau ~`2s` (+ jitter)
  - Lần 4: sau ~`4s` (+ jitter)
  - Các lần tiếp theo: `8s`, `16s`, ..., giới hạn trần (ví dụ tối đa 1 giờ/lần) trong khung thời gian 24–72 giờ.
- **Tôn trọng `Retry-After`:** Nếu merchant trả về `503` hoặc `429` kèm header `Retry-After`, worker ưu tiên chờ tối thiểu theo giá trị này trước khi thử lại.
- **Giới hạn số lần thử & Dead Letter Queue (DLQ):** Nếu vượt quá số lần retry tối đa (ví dụ 8–10 lần) mà vẫn thất bại, đẩy sự kiện vào **DLQ**, đánh dấu trạng thái `failed_delivery`, gửi cảnh báo cho merchant và cung cấp nút/API *replay* thủ công khi endpoint đã ổn định.

### 2. Phía Merchant (Receiver) — Khi nhận cùng một sự kiện nhiều lần

Cơ chế retry phía cổng thanh toán chỉ đảm bảo ngữ nghĩa giao nhận **at-least-once** (ít nhất một lần). Tình huống trùng lặp rất dễ xảy ra: ví dụ merchant đã nhận `payment.paid`, cập nhật đơn hàng thành công, nhưng response `200 OK` bị rớt mạng hoặc quá timeout khiến cổng thanh toán tưởng là lỗi và gửi lại cùng `event_id`.

Để xử lý an toàn:
1. **Xử lý theo nguyên tắc Idempotent:** Trước khi thực hiện nghiệp vụ (cộng số dư, đánh dấu đơn hàng đã thanh toán, xuất hàng), merchant kiểm tra xem `event_id` đã từng được xử lý thành công chưa.
2. **Bỏ qua nghiệp vụ nếu đã tồn tại:** Nếu `event_id` đã có trong hệ thống, **không** chạy lại logic cộng tiền/đổi trạng thái để tránh ghi nhận doanh thu hai lần.
3. **Vẫn trả về `200 OK`:** Dù là sự kiện trùng đã xử lý trước đó, merchant vẫn trả `200 OK` (hoặc `204 No Content`) để báo cho cổng thanh toán dừng lịch retry. Nếu trả `4xx`/`5xx`, gateway sẽ coi là lỗi hoặc tiếp tục retry vô ích.
4. **Phản hồi nhanh:** Nếu xử lý nặng (gửi email, tạo hóa đơn), merchant chỉ nên xác thực, lưu sự kiện vào DB/queue nội bộ rồi trả `200 OK` ngay (trong vài trăm ms) để tránh gateway bị timeout.

---

## Câu c — Header xác thực và cơ chế bỏ qua sự kiện đã xử lý

### 1. Bộ HTTP Header xác thực

Mỗi webhook request từ cổng thanh toán gửi tới merchant sẽ đính kèm 3 header cốt lõi:

```http
POST /webhooks/payment HTTP/1.1
Host: api.merchant.example.com
Content-Type: application/json
X-Event-Id: evt_01JFK8X9P2M4N6Q8R0S2T4V6W8
X-Webhook-Timestamp: 1796379330
X-Webhook-Signature: v1=8f4e2a9c1b7d0e6f3a5c8b2d4e7f9a1c3b5d7e9f0a2c4e6b8d1f3a5c7e9b0d2f

{"event_id":"evt_01JFK8X9P2M4N6Q8R0S2T4V6W8","event_type":"payment.paid",...}
```

- **`X-Event-Id`:** Chứa giá trị `event_id`, giúp tầng gateway/middleware log, trace hoặc kiểm tra trùng nhanh trước khi parse sâu.
- **`X-Webhook-Timestamp`:** Unix timestamp (giây, UTC) tại thời điểm cổng thanh toán ký và gửi request. Merchant kiểm tra độ lệch thời gian `|now - timestamp| <= 300s` (5 phút); nếu quá hạn thì từ chối (`401 Unauthorized`) để **chống replay attack**.
- **`X-Webhook-Signature`:** Chữ ký **HMAC-SHA256** (kèm tiền tố phiên bản `v1=` để hỗ trợ xoay vòng khóa/thuật toán) được tính từ `webhook_secret` dùng chung và chuỗi ghép giữa timestamp với **raw request body** nguyên bản:
  ```text
  signed_payload = "{X-Webhook-Timestamp}.{raw_body}"
  expected_sig   = HMAC_SHA256(key = webhook_secret, message = signed_payload)
  ```
  - **Lưu ý bảo mật:**
    - Luôn tính HMAC trên **raw body** (bytes gốc chưa parse/re-serialize JSON) để tránh sai lệch khoảng trắng hoặc thứ tự key.
    - So sánh `expected_sig` với chữ ký nhận được bằng hàm **constant-time** (ví dụ `crypto.timingSafeEqual` trong Node.js, `hmac.compare_digest` trong Python) để chống **timing attack**.

### 2. Cơ chế bỏ qua sự kiện đã xử lý (Deduplication)

#### Cách 1: Dùng bảng Database trong cùng Transaction (Khuyến nghị cho thanh toán)

Tạo bảng lưu các `event_id` đã xử lý với ràng buộc `PRIMARY KEY` (hoặc `UNIQUE`):

```sql
CREATE TABLE processed_webhook_events (
    event_id     VARCHAR(64) PRIMARY KEY,
    event_type   VARCHAR(64) NOT NULL,
    processed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);
```

Gộp bước **ghi `event_id`** và **cập nhật đơn hàng** vào **cùng một database transaction** để đảm bảo tính nguyên tử (atomic) ngay cả khi 2 request trùng đến đồng thời (race condition):

```sql
BEGIN;

-- 1. Cố gắng chèn event_id; nếu đã tồn tại, DB chặn ngay ở mức khóa duy nhất
INSERT INTO processed_webhook_events (event_id, event_type)
VALUES ('evt_01JFK8X9P2M4N6Q8R0S2T4V6W8', 'payment.paid')
ON CONFLICT (event_id) DO NOTHING;

-- 2. Kiểm tra số dòng vừa được insert (row_count):
--    - Nếu row_count == 0 -> Sự kiện đã xử lý rồi -> COMMIT/ROLLBACK và trả HTTP 200 OK ngay.
--    - Nếu row_count == 1 -> Tiếp tục cập nhật nghiệp vụ trong cùng transaction:
UPDATE orders
SET status = 'paid', paid_at = '2026-12-04T10:15:29Z'
WHERE order_id = 'ORD-20261204-0042'
  AND status <> 'paid';

COMMIT;
```

> **Ưu điểm:** Nếu bước `UPDATE orders` gặp lỗi và transaction bị `ROLLBACK`, bản ghi `event_id` cũng tự động được hoàn tác — lần retry sau từ cổng thanh toán vẫn sẽ xử lý lại được bình thường, không bị mất sự kiện.

#### Cách 2: Dùng Redis `SETNX` (Tối ưu cho lưu lượng cao)

Nếu cần lọc trùng nhanh trước khi chạm vào database chính, có thể dùng lệnh nguyên tử `SET ... NX EX`:

```text
SET webhook:evt:evt_01JFK8X9P2M4N6Q8R0S2T4V6W8 "processing" NX EX 259200
```

- Nếu Redis trả về `OK`: sự kiện chưa từng xuất hiện → tiến hành xử lý (TTL 72 giờ tương ứng cửa sổ retry tối đa của gateway).
- Nếu Redis trả về `nil`: sự kiện trùng → bỏ qua nghiệp vụ và trả `200 OK`.
- **Lưu ý:** Khi dùng Redis, nếu DB lỗi giữa chừng cần xóa key để lần retry sau chạy lại được; với hệ thống tài chính, vẫn nên kết hợp ràng buộc `UNIQUE` ở database làm lớp bảo vệ cuối cùng.
