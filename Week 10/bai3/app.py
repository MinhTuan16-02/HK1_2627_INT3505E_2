import random
import time

from flask import Flask, jsonify
from prometheus_flask_exporter import PrometheusMetrics

app = Flask(__name__)
metrics = PrometheusMetrics(app)


@app.route("/health", methods=["GET"])
def health():
    return "ok", 200


@app.route("/orders", methods=["POST"])
def create_order():
    time.sleep(random.uniform(0.05, 0.3))
    return jsonify({"id": 42}), 201


@app.route("/error", methods=["GET"])
def trigger_error():
    return jsonify({"error": "internal server error"}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
