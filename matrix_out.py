"""Wake – Matrix-Versand von Einmalcodes (Option 1: vorhandener Bot-Account aus config.json).

Versucht zuerst eine Ende-zu-Ende-verschlüsselte Direktnachricht (braucht matrix-nio[e2e] + libolm
und dass der Nutzer die Einladung schon angenommen hat). Klappt das nicht, geht die Nachricht
unverschlüsselt raus.
"""
import asyncio
import json
import logging
import os
import threading

BASE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(BASE, "matrix_state.json")
_lock = threading.Lock()
log = logging.getLogger("wake.matrix")


def available(cfg: dict) -> bool:
    return bool(cfg.get("homeserver") and cfg.get("user") and cfg.get("password"))


def _load():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save(st):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(st, f)
    try:
        os.chmod(STATE, 0o600)
    except OSError:
        pass


async def _deliver(cfg, mxid, text, encrypted):
    import nio
    st = _load()
    store = os.path.join(BASE, "matrix_store")
    if encrypted:
        os.makedirs(store, exist_ok=True)
    conf = nio.AsyncClientConfig(encryption_enabled=encrypted, store_sync_tokens=True)
    client = nio.AsyncClient(cfg["homeserver"], cfg["user"], store_path=store if encrypted else "", config=conf)
    try:
        if st.get("token") and st.get("user") == cfg["user"] and st.get("homeserver") == cfg["homeserver"]:
            client.restore_login(st["user_id"], st["device_id"], st["token"])
        else:
            r = await client.login(cfg["password"], device_name="wake")
            if isinstance(r, nio.LoginError):
                raise RuntimeError(f"login: {r.message}")
            st = {"user": cfg["user"], "homeserver": cfg["homeserver"], "user_id": r.user_id,
                  "device_id": r.device_id, "token": r.access_token, "rooms": {}}
            _save(st)
        if encrypted and client.should_upload_keys:
            await client.keys_upload()
        await client.sync(timeout=5000, full_state=True)
        rooms = st.setdefault("rooms", {})
        key = ("e:" if encrypted else "p:") + mxid
        rid = rooms.get(key)
        if rid not in client.rooms:
            init = ([{"type": "m.room.encryption", "state_key": "",
                      "content": {"algorithm": "m.megolm.v1.aes-sha2"}}] if encrypted else [])
            r = await client.room_create(visibility=nio.RoomVisibility.private, name="Wake",
                                         is_direct=True, invite=[mxid], initial_state=init)
            if isinstance(r, nio.RoomCreateError):
                raise RuntimeError(f"room: {r.message}")
            rid = r.room_id
            rooms[key] = rid
            _save(st)
            await client.sync(timeout=3000)
        if encrypted:
            room = client.rooms.get(rid)
            if not room or mxid not in room.users:
                raise RuntimeError("Einladung noch nicht angenommen (für E2EE nötig)")
        r = await client.room_send(rid, "m.room.message", {"msgtype": "m.text", "body": text},
                                   ignore_unverified_devices=True)
        if isinstance(r, nio.RoomSendError):
            raise RuntimeError(f"send: {r.message}")
    finally:
        await client.close()


def send_code(cfg: dict, mxid: str, text: str) -> str:
    """Blockiert, bis die Nachricht gesendet ist. Gibt 'e2ee' oder 'plain' zurück, wirft bei Fehler."""
    if not available(cfg):
        raise RuntimeError("Matrix nicht konfiguriert")
    with _lock:
        import nio  # ImportError → Aufrufer meldet Fehler 511
        want = bool(cfg.get("encrypt", True)) and getattr(getattr(nio, "crypto", None), "ENCRYPTION_ENABLED", False)
        if want:
            try:
                asyncio.run(asyncio.wait_for(_deliver(cfg, mxid, text, True), 40))
                return "e2ee"
            except Exception as e:
                log.warning("Matrix-E2EE fehlgeschlagen (%s) – sende unverschlüsselt", e)
        asyncio.run(asyncio.wait_for(_deliver(cfg, mxid, text, False), 40))
        return "plain"
