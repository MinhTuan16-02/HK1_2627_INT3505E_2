import os
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from dotenv import load_dotenv
from flask import Flask, g, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_talisman import Talisman

# (1) Đọc cấu hình từ biến môi trường và tắt DEBUG
load_dotenv()
JWT_SECRET = os.environ.get("JWT_SECRET")
if not JWT_SECRET:
    raise RuntimeError("Thiếu biến môi trường JWT_SECRET. Hãy tạo file .env từ .env.example.")

app = Flask(__name__)
app.config["DEBUG"] = False

# (2) Security headers (tắt force_https để test trên localhost HTTP)
Talisman(
    app,
    force_https=False,
    content_security_policy={"default-src": "'none'"},
)


def decode_bearer_token():
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None
    token = auth_header[7:].strip()
    if not token:
        return None
    return jwt.decode(
        token,
        JWT_SECRET,
        algorithms=["HS256"],
        options={"require": ["sub", "exp"]},
    )


def get_user_or_ip():
    try:
        payload = decode_bearer_token()
        if payload and payload.get("sub"):
            return f"user:{payload['sub']}"
    except jwt.PyJWTError:
        pass
    return get_remote_address()


# (3) Rate limiting bằng bộ nhớ tạm, trả kèm rate-limit headers
limiter = Limiter(
    key_func=get_remote_address,
    app=app,
    storage_uri="memory://",
    headers_enabled=True,
)


@app.errorhandler(429)
def handle_rate_limit(error):
    return jsonify({
        "error": "too_many_requests",
        "message": f"Vượt quá giới hạn request: {error.description}",
    }), 429


# (4) Decorator xác thực JWT (HS256, bắt buộc có sub và exp)
def jwt_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            payload = decode_bearer_token()
        except jwt.ExpiredSignatureError:
            return jsonify({"error": "token_expired", "message": "Token đã hết hạn"}), 401
        except jwt.InvalidTokenError:
            return jsonify({"error": "invalid_token", "message": "Token không hợp lệ"}), 401

        if not payload:
            return jsonify({"error": "missing_token", "message": "Thiếu Authorization Bearer token"}), 401

        g.user_id = str(payload["sub"])
        return fn(*args, **kwargs)

    return wrapper


# Lưu tạm danh sách items trong bộ nhớ
items = [
    {"id": 1, "name": "Sample Item", "owner": "system"},
]


@app.post("/login")
@limiter.limit("5/minute", key_func=get_remote_address)
def login():
    data = request.get_json(silent=True) or {}
    username = data.get("username", "demo")
    if not isinstance(username, str) or not username.strip():
        return jsonify({"error": "invalid_input", "message": "username phải là chuỗi không rỗng"}), 400

    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": username.strip(),
            "iat": now,
            "exp": now + timedelta(hours=1),
        },
        JWT_SECRET,
        algorithm="HS256",
    )
    return jsonify({"access_token": token, "token_type": "Bearer"}), 200


@app.get("/items")
def list_items():
    return jsonify({"items": items}), 200


@app.post("/items")
@limiter.limit("5/minute", key_func=get_user_or_ip)
@jwt_required
def create_item():
    data = request.get_json(silent=True) or {}
    name = data.get("name")
    if not isinstance(name, str) or not (1 <= len(name.strip()) <= 64):
        return jsonify({
            "error": "invalid_input",
            "message": "name phải là chuỗi có độ dài từ 1 đến 64 ký tự",
        }), 400

    new_item = {
        "id": len(items) + 1,
        "name": name.strip(),
        "owner": g.user_id,
    }
    items.append(new_item)
    return jsonify(new_item), 201


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
