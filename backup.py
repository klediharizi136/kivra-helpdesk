"""Sicherung des Datenordners (Datenbank, Uploads, Logo, Schlüssel) als ZIP.
  python backup.py [--data ORDNER] [--out ORDNER] [--keep TAGE] [--copy-to ORDNER]
Standard: PATCHDESK_DATA bzw. ./instance ; Ziel ./backups ; 14 Tage Aufbewahrung."""
import argparse
import os
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))


def make_backup(data, out, keep_days=14, copy_to=None, now=None):
    """Erstellt ein Backup; gibt den Pfad der ZIP-Datei zurück. Löst bei Fehlern eine Ausnahme aus."""
    now = now or datetime.now()
    db_path = os.path.join(data, "patchdesk.sqlite")
    if not os.path.isfile(db_path):
        raise FileNotFoundError("Datenbank nicht gefunden: " + db_path)
    os.makedirs(out, exist_ok=True)
    name = "patchdesk-backup-%s.zip" % now.strftime("%Y%m%d-%H%M%S")
    target = os.path.join(out, name)
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, "patchdesk.sqlite")
        src = sqlite3.connect(db_path)
        dst = sqlite3.connect(copy)
        with dst:
            src.backup(dst)  # konsistente Kopie, auch während der Betrieb läuft
        src.close()
        check = dst.execute("PRAGMA integrity_check").fetchone()[0]
        dst.close()
        if check != "ok":
            raise RuntimeError("Datenbank-Prüfung fehlgeschlagen: " + check)
        partial = target + ".part"
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(copy, "data/patchdesk.sqlite")
            for rel in ("uploads", "brand"):
                base = os.path.join(data, rel)
                for d, _dirs, files in os.walk(base):
                    for f in files:
                        full = os.path.join(d, f)
                        z.write(full, "data/" + os.path.relpath(full, data).replace(os.sep, "/"))
            for single in ("secret.key",):
                p = os.path.join(data, single)
                if os.path.isfile(p):
                    z.write(p, "data/" + single)
        with zipfile.ZipFile(partial) as z:
            if z.testzip() is not None:
                raise RuntimeError("ZIP-Prüfung fehlgeschlagen")
        os.replace(partial, target)
    prune(out, keep_days, now)
    if copy_to:
        os.makedirs(copy_to, exist_ok=True)
        shutil.copy2(target, os.path.join(copy_to, name))
        prune(copy_to, keep_days, now)
    return target


def prune(folder, keep_days, now):
    """Löscht Backups, die älter als keep_days sind – die letzten 3 bleiben immer."""
    files = sorted(f for f in os.listdir(folder)
                   if f.startswith("patchdesk-backup-") and f.endswith(".zip"))
    for f in files[:-3]:
        full = os.path.join(folder, f)
        if datetime.fromtimestamp(os.path.getmtime(full)) < now - timedelta(days=keep_days):
            os.remove(full)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.environ.get("PATCHDESK_DATA") or os.path.join(HERE, "instance"))
    ap.add_argument("--out", default=os.environ.get("PATCHDESK_BACKUP_DIR") or os.path.join(HERE, "backups"))
    ap.add_argument("--keep", type=int, default=int(os.environ.get("PATCHDESK_BACKUP_KEEP_DAYS", "14")))
    ap.add_argument("--copy-to", default=os.environ.get("PATCHDESK_BACKUP_COPY") or None)
    a = ap.parse_args(argv)
    try:
        path = make_backup(a.data, a.out, a.keep, a.copy_to)
    except Exception as e:
        print("FEHLER:", e, file=sys.stderr)
        return 1
    print("Backup erstellt:", path, "(%d KB)" % (os.path.getsize(path) // 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main())
