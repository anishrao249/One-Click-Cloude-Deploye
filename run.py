"""Web entry point.

    python run.py                      # production-style server (waitress), http://127.0.0.1:5000
    flask --app run init-db            # create/verify tables in database/deployease.sqlite
    flask --app run sync-templates     # load deploy_templates/ into the database
"""
import os

from dotenv import load_dotenv

load_dotenv()

from app import create_app  # noqa: E402  (load .env before reading config)

app = create_app()

if __name__ == "__main__":
    from waitress import serve

    host = os.environ.get("DEPLOYEASE_HOST", "127.0.0.1")
    port = int(os.environ.get("DEPLOYEASE_PORT", "5000"))
    print(f"DeployEase web app on http://{host}:{port}  (start the worker too: python worker.py)")
    serve(app, host=host, port=port, threads=8)
