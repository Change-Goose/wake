"""Wake – Kryptografie und Prüfung der einzelnen Maßnahmen."""
import base64
import hashlib
import hmac
import secrets
import time
from collections.abc import Mapping

import bcrypt
import pyotp

ROUNDS = 12
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # ohne 0/O/1/I
TYPES = ["password", "passkey", "usb", "nfc", "pasqr", "qrlist", "otplist", "rss", "totp", "matrix"]
SINGLE = {"qrlist", "otplist", "matrix"}  # nur 1x pro Nutzer, nicht benennbar


# ---------- Hilfen ----------------------------------------------------------
def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def b64u_enc(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def b64u_dec(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_code(n: int) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(n))


def fmt_code(raw: str) -> str:
    return "-".join(raw[i:i + 4] for i in range(0, len(raw), 4))


def norm_code(s: str) -> str:
    return "".join(ch for ch in s.upper() if ch.isalnum())


def strip_payload(v: str, kind: str) -> str:
    v = v.strip()
    p = f"wake1:{kind}:"
    return v[len(p):] if v.startswith(p) else v


# ---------- Doppel-bcrypt (Passwort, USB, NFC, PasQR) -------------------------
# hash1 = bcrypt(Eingabe, salt1)   -> salt1 wird gespeichert
# hash2 = bcrypt(hash1, salt2)     -> das ist der Hash, der in der DB liegt
def _pre(secret: str) -> bytes:
    # SHA-256 vorab: umgeht bcrypts 72-Byte-Grenze und NUL-Bytes
    return base64.b64encode(hashlib.sha256(secret.encode()).digest())


def dhash_new(secret: str):
    salt1 = bcrypt.gensalt(rounds=ROUNDS)
    h1 = bcrypt.hashpw(_pre(secret), salt1)
    h2 = bcrypt.hashpw(h1, bcrypt.gensalt(rounds=ROUNDS))
    return salt1.decode(), h2.decode()


def dhash_check(secret: str, salt1: str, h2: str) -> bool:
    try:
        h1 = bcrypt.hashpw(_pre(secret), salt1.encode())
        return bcrypt.checkpw(h1, h2.encode())
    except Exception:
        return False


# ---------- schneller Salz-Hash für zufällige Geheimnisse (Listen) ------------
def sh_new(secret: str):
    salt = secrets.token_hex(8)
    return salt, sha(salt + secret)


def sh_check(secret: str, salt: str, h: str) -> bool:
    return hmac.compare_digest(sha(salt + secret), h)


# ---------- TOTP ----------------------------------------------------------------
def totp_verify(secret: str, code: str, last_counter: int = 0):
    """Gibt den verwendeten Zähler zurück oder None. Verhindert Wiederverwendung."""
    code = "".join(ch for ch in code if ch.isdigit())
    if len(code) != 6:
        return None
    totp = pyotp.TOTP(secret)
    now = int(time.time())
    for off in (-1, 0, 1):
        t = now + off * 30
        if hmac.compare_digest(totp.at(t), code) and t // 30 > last_counter:
            return t // 30
    return None


# ---------- Passkey (WebAuthn) mit python3-fido2 aus apt -----------------------
def _server(rp_id, rp_name="Wake", origin=None):
    import fido2.features
    from fido2.server import Fido2Server
    from fido2.webauthn import PublicKeyCredentialRpEntity
    try:
        fido2.features.webauthn_json_mapping.enabled = True  # nur fido2 1.x, nur einmal setzbar
    except (AttributeError, ValueError):
        pass
    return Fido2Server(PublicKeyCredentialRpEntity(name=rp_name, id=rp_id), verify_origin=lambda o: o == origin)


def _plain(v):
    """fido2-Objekte in reines JSON (bytes als base64url)"""
    if isinstance(v, Mapping):
        return {k: _plain(x) for k, x in v.items() if x is not None}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return b64u_enc(v) if isinstance(v, bytes) else v


def _desc(cred_id):
    from fido2.webauthn import PublicKeyCredentialDescriptor
    return PublicKeyCredentialDescriptor(type="public-key", id=cred_id)


def pk_register_begin(rp_id, rp_name, user_id, username, existing_ids):
    server = _server(rp_id, rp_name)
    from fido2.webauthn import PublicKeyCredentialUserEntity
    user = PublicKeyCredentialUserEntity(name=username, id=str(user_id).encode(), display_name=username)
    opts, state = server.register_begin(user, [_desc(i) for i in existing_ids],
                                        resident_key_requirement="preferred", user_verification="preferred")
    return _plain(opts["publicKey"]), b64u_dec(state["challenge"])


def _state(challenge):
    return {"challenge": b64u_enc(challenge), "user_verification": "preferred"}


def pk_register_finish(credential, challenge, rp_id, origin):
    server = _server(rp_id, origin=origin)
    from fido2 import cbor
    data = server.register_complete(_state(challenge), credential)
    cred = data.credential_data
    return cred.credential_id, cbor.encode(cred.public_key), data.counter


def pk_auth_begin(rp_id, cred_id):
    opts, state = _server(rp_id).authenticate_begin([_desc(cred_id)], user_verification="preferred")
    return _plain(opts["publicKey"]), b64u_dec(state["challenge"])


def pk_auth_finish(credential, challenge, rp_id, origin, public_key, sign_count):
    server = _server(rp_id, origin=origin)
    from fido2 import cbor
    from fido2.cose import CoseKey
    from fido2.webauthn import AttestedCredentialData, AuthenticatorData
    cred_id = b64u_dec(credential["rawId"])
    known = AttestedCredentialData.create(bytes(16), cred_id, CoseKey.parse(cbor.decode(public_key)))
    server.authenticate_complete(_state(challenge), [known], credential)
    count = AuthenticatorData(b64u_dec(credential["response"]["authenticatorData"])).counter
    if (count or sign_count) and count <= sign_count:  # Zähler muss steigen (geklonter Schlüssel)
        raise ValueError("sign_count")
    return count
