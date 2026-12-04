"""Startet Patchdesk:  python run.py   →  http://localhost:5000"""
import os

from patchdesk import create_app

app = create_app()

if __name__ == "__main__":
    app.run(
        host=os.environ.get("PATCHDESK_HOST", "127.0.0.1"),
        port=int(os.environ.get("PATCHDESK_PORT", "5000")),
        debug=os.environ.get("PATCHDESK_DEBUG", "0") == "1",
    )
