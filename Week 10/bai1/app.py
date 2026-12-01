from flask import Flask, jsonify

app = Flask(__name__)

ITEMS = [
    {"id": 1, "name": "Notebook"},
    {"id": 2, "name": "Pen"},
    {"id": 3, "name": "Backpack"},
]


@app.get("/healthz")
def healthz():
    return jsonify({"status": "ok"}), 200


@app.get("/items")
def get_items():
    return jsonify(ITEMS), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
