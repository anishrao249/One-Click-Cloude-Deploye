import os
import socket

from flask import Flask, jsonify

app = Flask(__name__)


@app.get("/")
def index():
    return (f"<h1>Hello from DeployEase (Flask)</h1><p>Served by {socket.gethostname()} "
            f"in {os.environ.get('APP_ENV', 'unknown')} mode.</p>")


@app.get("/health")
def health():
    return jsonify(status="ok")


if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 8000)))
