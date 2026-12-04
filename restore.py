"""Backup zurückspielen:  python restore.py BACKUP.zip [--data ORDNER]
Der Server muss vorher gestoppt sein. Der bisherige Datenordner wird nicht gelöscht,
sondern als  <ordner>.vor-restore-<Zeit>  daneben aufbewahrt."""
import argparse
import os
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))


def restore(zip_path, data, now=None):
    now = now or datetime.now()
    with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(data)) or None) as tmp:
        with zipfile.ZipFile(zip_path) as z:
            names = z.namelist()
            if "data/patchdesk.sqlite" not in names:
                raise RuntimeError("Das ist kein Patchdesk-Backup (data/patchdesk.sqlite fehlt).")
            for n in names:  # keine Pfade außerhalb des Zielordners zulassen
                if n.startswith("/") or ".." in n.split("/"):
                    raise RuntimeError("Unsicherer Pfad im Backup: " + n)
            z.extractall(tmp)
        new = os.path.join(tmp, "data")
        con = sqlite3.connect(os.path.join(new, "patchdesk.sqlite"))
        ok = con.execute("PRAGMA integrity_check").fetchone()[0]
        con.close()
        if ok != "ok":
            raise RuntimeError("Datenbank im Backup ist beschädigt: " + ok)
        old = None
        if os.path.isdir(data):
            old = "%s.vor-restore-%s" % (data.rstrip("\\/"), now.strftime("%Y%m%d-%H%M%S"))
            os.replace(data, old)
        shutil.move(new, data)
    return old


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("backup")
    ap.add_argument("--data", default=os.environ.get("PATCHDESK_DATA") or os.path.join(HERE, "instance"))
    a = ap.parse_args(argv)
    try:
        old = restore(a.backup, a.data)
    except Exception as e:
        print("FEHLER:", e, file=sys.stderr)
        return 1
    print("Backup wiederhergestellt nach", a.data)
    if old:
        print("Der bisherige Stand liegt unter", old)
    return 0


if __name__ == "__main__":
    sys.exit(main())
