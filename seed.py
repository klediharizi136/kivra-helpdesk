"""Demo-Daten laden:  python seed.py          (nur wenn die Datenbank leer ist)
                    python seed.py --reset  (alles löschen und neu anlegen)"""
import sys

from patchdesk import create_app
from patchdesk.seed import run

if __name__ == "__main__":
    app = create_app()
    with app.app_context():
        run(reset="--reset" in sys.argv)
