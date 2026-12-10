import os

from flask import Flask, send_from_directory

app = Flask(__name__)
BASE = os.path.dirname(os.path.abspath(__file__))


@app.route("/")
def index():
    return send_from_directory(BASE, "index.html")


@app.route("/api/health")
def health():
    return {"ok": True, "app": "wezest-3d"}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
