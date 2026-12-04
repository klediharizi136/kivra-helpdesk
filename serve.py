"""Produktionsserver (waitress) für Windows und Linux:  python serve.py
Einstellungen über Umgebungsvariablen: PATCHDESK_HOST (Standard 0.0.0.0), PATCHDESK_PORT (8000)."""
import os
import sys

from patchdesk import create_app


def main():
    try:
        from waitress import serve
    except ImportError:
        sys.exit("waitress fehlt. Installieren mit:  python -m pip install waitress")
    host = os.environ.get("PATCHDESK_HOST", "0.0.0.0")
    port = int(os.environ.get("PATCHDESK_PORT", "8000"))
    app = create_app()
    print("Patchdesk laeuft auf http://%s:%d (Beenden mit Strg+C)" % (host, port), flush=True)
    serve(app, host=host, port=port, threads=8, ident="patchdesk")


if __name__ == "__main__":
    main()
