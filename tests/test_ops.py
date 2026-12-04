"""Backup-, Restore- und Setup-Skripte."""
import os
import sqlite3
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import backup  # noqa: E402
import restore  # noqa: E402


def make_data(d):
    d.mkdir()
    con = sqlite3.connect(d / "patchdesk.sqlite")
    con.execute("CREATE TABLE t(x)")
    con.execute("INSERT INTO t VALUES ('hallo')")
    con.commit()
    con.close()
    (d / "uploads").mkdir()
    (d / "uploads" / "a.txt").write_text("anhang")
    (d / "secret.key").write_text("geheim")


def test_backup_and_restore_roundtrip(tmp_path):
    data = tmp_path / "data"
    make_data(data)
    path = backup.make_backup(str(data), str(tmp_path / "bk"))
    with zipfile.ZipFile(path) as z:
        assert {"data/patchdesk.sqlite", "data/uploads/a.txt", "data/secret.key"} <= set(z.namelist())
    # Daten kaputt machen, zurückspielen
    (data / "uploads" / "a.txt").unlink()
    sqlite3.connect(data / "patchdesk.sqlite").execute("DROP TABLE t").connection.commit()
    old = restore.restore(path, str(data))
    assert os.path.isdir(old)
    assert (data / "uploads" / "a.txt").read_text() == "anhang"
    assert sqlite3.connect(data / "patchdesk.sqlite").execute("SELECT x FROM t").fetchone()[0] == "hallo"


def test_backup_retention_keeps_recent_and_last_three(tmp_path):
    data = tmp_path / "data"
    make_data(data)
    out = tmp_path / "bk"
    out.mkdir()
    base = datetime(2026, 12, 1, 2, 0, 0)
    for i in range(6):  # 6 alte Backups, 30–25 Tage alt
        f = out / ("patchdesk-backup-2026110%d-020000.zip" % (i + 1))
        f.write_bytes(b"x")
        t = (base - timedelta(days=30 - i)).timestamp()
        os.utime(f, (t, t))
    backup.make_backup(str(data), str(out), keep_days=14, now=base)
    left = sorted(os.listdir(out))
    assert len(left) == 3  # die 3 neuesten bleiben immer (inkl. neuem Backup)
    assert left[-1].startswith("patchdesk-backup-20261201")


def test_backup_copy_target_and_missing_db(tmp_path):
    data = tmp_path / "data"
    make_data(data)
    backup.make_backup(str(data), str(tmp_path / "bk"), copy_to=str(tmp_path / "nas"))
    assert len(os.listdir(tmp_path / "nas")) == 1
    with pytest.raises(FileNotFoundError):
        backup.make_backup(str(tmp_path / "leer"), str(tmp_path / "bk2"))
    assert backup.main(["--data", str(tmp_path / "leer"), "--out", str(tmp_path / "bk3")]) == 1


def test_restore_rejects_foreign_and_unsafe_zip(tmp_path):
    bad = tmp_path / "x.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("irgendwas.txt", "1")
    with pytest.raises(RuntimeError):
        restore.restore(str(bad), str(tmp_path / "d"))
    evil = tmp_path / "e.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("data/patchdesk.sqlite", "x")
        z.writestr("data/../../out.txt", "1")
    with pytest.raises(RuntimeError):
        restore.restore(str(evil), str(tmp_path / "d"))


def test_backup_of_real_app_database(app):
    """Das Backup funktioniert mit der echten Datenbank der App (inkl. WAL)."""
    from patchdesk.db import get_db
    with app.app_context():
        get_db().execute("INSERT INTO settings(key,value) VALUES('x','1')")
        get_db().commit()
    data = Path(app.config["DATA_DIR"])
    os.replace(app.config["DATABASE"], data / "patchdesk.sqlite") if not (data / "patchdesk.sqlite").exists() else None
    path = backup.make_backup(str(data), str(data / "bk"))
    assert os.path.getsize(path) > 1000


def test_serve_py_compiles():
    subprocess.run([sys.executable, "-m", "py_compile", str(ROOT / "serve.py")], check=True)
