"""Wake v7 – Verschlüsselung ruhender Daten (AES-256-GCM) und Such-Hashes (HMAC-SHA-256).

Ein Hauptschlüssel liegt in  secrets/wake.key  (Ordner 700, Datei 600; andere Stelle: Umgebungsvariable WAKE_KEY_FILE).
Daraus werden zwei Teilschlüssel abgeleitet: einer zum Verschlüsseln, einer für die Such-Hashes.

  enc(wert, kontext)   ->  "v1:<base64url(nonce + chiffrat)>"   (jedes Mal anders, auch bei gleichem Wert)
  dec(text, kontext)   ->  Klartext; ein falscher Kontext (z. B. Wert aus einer anderen Zeile) schlägt fehl
  bi(art, wert)        ->  64 Hex-Zeichen, immer gleich: damit findet man eine Zeile (Nutzername, Webseite, IP),
                           ohne den Klartext zu speichern. Ohne den Schlüssel kann man Namen nicht durchprobieren.

Geht der Schlüssel verloren, sind die verschlüsselten Daten weg. Sichere ihn getrennt von der Datenbank!
"""
import base64
import hashlib
import hmac
import os
import sqlite3
import stat
import sys
import threading

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

BASE = os.path.dirname(os.path.abspath(__file__))
PREFIX = "v1:"
_lock = threading.Lock()
_keys = None


def key_path():
    return os.environ.get("WAKE_KEY_FILE") or os.path.join(BASE, "secrets", "wake.key")


def _b64e(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _db_has_encrypted_users():
    """Gibt es schon verschlüsselte Nutzer? Dann darf NIE still ein neuer Schlüssel entstehen."""
    p = os.path.join(BASE, "users.db")
    if not os.path.exists(p):
        return False
    try:
        c = sqlite3.connect(p)
        try:
            return c.execute("SELECT 1 FROM users WHERE username LIKE 'v1:%' LIMIT 1").fetchone() is not None
        finally:
            c.close()
    except sqlite3.Error:
        return False


def _check_mode(path):
    try:
        st = os.stat(path)
        if st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            os.chmod(path, 0o600)
            print(f"Hinweis: Rechte der Schlüsseldatei {path} auf 600 gesetzt.", file=sys.stderr)
    except OSError:
        pass


def ensure_key(create=True):
    """Lädt den Schlüssel. Fehlt die Datei: neu anlegen, außer es gibt schon verschlüsselte Daten (dann Abbruch)."""
    global _keys
    with _lock:
        if _keys is not None:
            return
        path = key_path()
        if not os.path.exists(path):
            if _db_has_encrypted_users():
                sys.exit(f"FEHLER: {path} fehlt, aber die Datenbank enthält verschlüsselte Daten. "
                         "Schlüssel aus der Sicherung zurückspielen – ein neuer würde alles unlesbar machen.")
            if not create:
                sys.exit(f"FEHLER: Schlüsseldatei {path} fehlt.")
            d = os.path.dirname(path)
            os.makedirs(d, mode=0o700, exist_ok=True)
            try:
                os.chmod(d, 0o700)
            except OSError:
                pass
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(_b64e(os.urandom(32)) + "\n")
            print(f"Neuer Schlüssel angelegt: {path}  – jetzt getrennt von der Datenbank sichern!", file=sys.stderr)
        _check_mode(path)
        with open(path, encoding="ascii") as f:
            master = _b64d(f.read().strip())
        if len(master) != 32:
            sys.exit(f"FEHLER: {path} ist kein gültiger Schlüssel (32 Byte erwartet).")
        def sub(info):
            return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(master)
        _keys = (AESGCM(sub(b"wake-v1-enc")), sub(b"wake-v1-mac"))


def _k():
    if _keys is None:
        ensure_key()
    return _keys


def is_enc(v):
    return isinstance(v, str) and v.startswith(PREFIX)


def enc(value, ctx):
    """value: str. ctx: Ort des Werts (z. B. 'profile.email|12'); wird mitgeprüft."""
    nonce = os.urandom(12)
    ct = _k()[0].encrypt(nonce, value.encode("utf-8"), ctx.encode("utf-8"))
    return PREFIX + _b64e(nonce + ct)


def dec(value, ctx):
    if not is_enc(value):
        raise ValueError(f"Wert in {ctx!r} ist nicht verschlüsselt (Migration nicht gelaufen?)")
    raw = _b64d(value[len(PREFIX):])
    return _k()[0].decrypt(raw[:12], raw[12:], ctx.encode("utf-8")).decode("utf-8")


def bi(kind, value):
    """Such-Hash (blind index). kind trennt die Verwendungen: 'user', 'origin', 'ip'."""
    return hmac.new(_k()[1], (kind + "\0" + value).encode("utf-8"), hashlib.sha256).hexdigest()


def is_bi(v):
    return isinstance(v, str) and len(v) == 64 and all(ch in "0123456789abcdef" for ch in v)
