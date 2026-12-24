"""Wake – Kryptografie und Prüfung der einzelnen Maßnahmen."""
import base64
import hashlib
import hmac
import secrets
import time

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


# ---------- Passkey (WebAuthn) ---------------------------------------------------
def _wa():
    import webauthn
    from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor,
                                          ResidentKeyRequirement, UserVerificationRequirement)
    return webauthn, AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor, ResidentKeyRequirement, UserVerificationRequirement


def pk_register_begin(rp_id, rp_name, user_id, username, existing_ids):
    import json
    wa, Sel, Desc, Res, UV = _wa()
    opts = wa.generate_registration_options(
        rp_id=rp_id, rp_name=rp_name, user_name=username, user_id=str(user_id).encode(),
        exclude_credentials=[Desc(id=i) for i in existing_ids],
        authenticator_selection=Sel(resident_key=Res.PREFERRED, user_verification=UV.PREFERRED))
    return json.loads(wa.options_to_json(opts)), opts.challenge


def pk_register_finish(credential, challenge, rp_id, origin):
    wa = _wa()[0]
    v = wa.verify_registration_response(credential=credential, expected_challenge=challenge,
                                        expected_rp_id=rp_id, expected_origin=origin)
    return v.credential_id, v.credential_public_key, v.sign_count


def pk_auth_begin(rp_id, cred_id):
    import json
    wa, _, Desc, _, UV = _wa()
    opts = wa.generate_authentication_options(rp_id=rp_id, allow_credentials=[Desc(id=cred_id)],
                                              user_verification=UV.PREFERRED)
    return json.loads(wa.options_to_json(opts)), opts.challenge


def pk_auth_finish(credential, challenge, rp_id, origin, public_key, sign_count):
    wa = _wa()[0]
    v = wa.verify_authentication_response(credential=credential, expected_challenge=challenge,
                                          expected_rp_id=rp_id, expected_origin=origin,
                                          credential_public_key=public_key,
                                          credential_current_sign_count=sign_count)
    return v.new_sign_count
