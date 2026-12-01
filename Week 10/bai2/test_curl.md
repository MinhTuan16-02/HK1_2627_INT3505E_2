# Hướng dẫn test nhanh bằng `curl.exe` (Windows PowerShell)

## Chuẩn bị & chạy server

```powershell
cd "d:\Kiến trúc hướng dịch vụ\Week 10\bai2"
Copy-Item .env.example .env
pip install -r requirements.txt
python app.py
```

Mở một cửa sổ PowerShell khác để chạy 5 lệnh test bên dưới:

---

### (a) Xem Security Headers (`200 OK`)

```powershell
curl.exe -i http://127.0.0.1:5000/items
```

Kiểm tra response headers có: `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Content-Security-Policy: default-src 'none'`.

---

### (b) Gọi `POST /items` thiếu token (`401 Unauthorized`)

```powershell
'{"name":"Laptop"}' | curl.exe -i -X POST http://127.0.0.1:5000/items -H "Content-Type: application/json" -d "@-"
```

---

### (c) Login lấy token và gửi sai input (`400 Bad Request`)

```powershell
$TOKEN = ('{"username":"alice"}' | curl.exe -s -X POST http://127.0.0.1:5000/login -H "Content-Type: application/json" -d "@-" | ConvertFrom-Json).access_token
'{"name":""}' | curl.exe -i -X POST http://127.0.0.1:5000/items -H "Content-Type: application/json" -H "Authorization: Bearer $TOKEN" -d "@-"
```

---

### (d) Gửi đúng input có token (`201 Created`)

```powershell
'{"name":"Laptop"}' | curl.exe -i -X POST http://127.0.0.1:5000/items -H "Content-Type: application/json" -H "Authorization: Bearer $TOKEN" -d "@-"
```

---

### (e) Gọi liên tiếp vượt rate limit `5/minute` (`429 Too Many Requests`)

```powershell
1..6 | ForEach-Object {
    Write-Host "`n--- Request $_ ---"
    "{`"name`":`"Item $_`"}" | curl.exe -i -X POST http://127.0.0.1:5000/items -H "Content-Type: application/json" -H "Authorization: Bearer $TOKEN" -d "@-"
}
```
