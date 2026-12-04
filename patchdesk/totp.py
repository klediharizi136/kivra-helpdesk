"""TOTP (RFC 6238) und Wiederherstellungscodes – nur Standardbibliothek."""
import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from urllib.parse import quote

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # ohne verwechselbare Zeichen


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret):
    s = secret.replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def hotp(secret, counter, digits=6):
    mac = hmac.new(_key(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    o = mac[-1] & 0x0F
    num = (struct.unpack(">I", mac[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(num).zfill(digits)


def totp_now(secret, at=None, step=30, digits=6):
    return hotp(secret, int((at if at is not None else time.time()) // step), digits)


def verify(secret, code, at=None, window=1, step=30):
    """Gibt den passenden Zähler zurück (für Replay-Schutz) oder None."""
    code = (code or "").replace(" ", "").replace("-", "")
    if not (code.isdigit() and len(code) == 6) or not secret:
        return None
    now = int((at if at is not None else time.time()) // step)
    for c in range(now - window, now + window + 1):
        if hmac.compare_digest(hotp(secret, c), code):
            return c
    return None


def uri(secret, email, issuer="Patchdesk"):
    return "otpauth://totp/%s:%s?secret=%s&issuer=%s&digits=6&period=30" % (
        quote(issuer), quote(email), secret, quote(issuer))


def group(secret):
    return " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))


# ---- Wiederherstellungscodes ------------------------------------------------
def _hash(code):
    return hashlib.sha256(code.replace("-", "").replace(" ", "").upper().encode()).hexdigest()


def new_recovery_codes(n=8):
    """Gibt (Klartext-Liste, JSON der Hashes) zurück. Klartext wird nur einmal angezeigt."""
    plain = ["".join(secrets.choice(ALPHABET) for _ in range(10)) for _ in range(n)]
    shown = ["%s-%s" % (c[:5], c[5:]) for c in plain]
    return shown, json.dumps([_hash(c) for c in plain])


def use_recovery_code(stored_json, code):
    """Gibt die neue JSON-Liste zurück, wenn der Code gültig war, sonst None."""
    try:
        hashes = json.loads(stored_json or "[]")
    except ValueError:
        return None
    h = _hash(code or "")
    for x in hashes:
        if hmac.compare_digest(x, h):
            hashes.remove(x)
            return json.dumps(hashes)
    return None
