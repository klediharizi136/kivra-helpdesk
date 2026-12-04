"""WSGI-Einstiegspunkt fuer Hosting (PythonAnywhere, gunicorn, waitress ...).
Beispiel:  gunicorn wsgi:application   |   waitress-serve --listen=0.0.0.0:8000 wsgi:application"""
from patchdesk import create_app

application = create_app()
