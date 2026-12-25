#!/usr/bin/env python3
"""Wake – selbst-hostbarer Anmelde-Server (v11).   Start:  python3 wake.py

Ablauf einer Anmeldung: Nutzername -> Flow mit den Maßnahmen des Ablaufs (von oben nach unten)
-> Sitzung (Wake selbst) oder Einmal-Code für eine fremde Webseite (die ihn über /api/verify einlöst).
"""
import glob
import html
import http.client
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import sqlite3
import ssl
import struct
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
from email.utils import formatdate
from functools import wraps
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import segno
from flask import Flask, Response, abort, g, jsonify, make_response, redirect, request, send_from_directory

import authmethods as am
import autocert
import guard
import db
import wakecrypt as wc
import matrix_out
import stats
import extras
import v11

BASE = os.path.dirname(os.path.abspath(__file__))
log = logging.getLogger("wake")

# ============================================================ Konfiguration
DEFAULTS = {
    "domain": "localhost", "public_port": 443, "listen_host": "0.0.0.0", "port": 8443,
    "tls_cert": "", "tls_key": "", "auto_tls": True,
    "letsencrypt": {"enabled": False, "email": "", "duckdns_token": ""}, "passkey_rp_name": "Wake", "max_per_type": 5, "list_size": 10,
    "flow_ttl_seconds": 1800, "session_ttl_days": 30, "fail_limit": 0,
    "reserve_deleted_names": True, "icon_ttl_hours": 24, "icon_allow_private": True,
    "data_token_ttl_seconds": 600,
    "kuromi_url": "https://kuromi.sanrio.co.jp/en/#project",  # v8: dieser QR-Code entsteht, wenn ein PasQR „Kuromi“ heißt
    "captcha_dir": "captcha",  # v7: Bilder für das Kuromi-Captcha (K001.png = Kuromi, O001.png = anderes)
    "egg_pages": {},  # v7: {"pfad": "ordner"} – z. B. {"jape": "eggs/jape"} liefert /jape/ aus eggs/jape/index.html
    "registration": True, "alt_server": "",  # v11: false = nur noch anmelden
    "matrix": {"homeserver": "", "user": "", "password": "", "encrypt": True},
}


def load_config():
    cfg = json.loads(json.dumps(DEFAULTS))
    path = os.environ.get("WAKE_CONFIG", os.path.join(BASE, "config.json"))
    user = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            try:
                user = json.load(f)
            except json.JSONDecodeError as e:
                sys.exit(f"{path}: Fehler in Zeile {e.lineno}, Spalte {e.colno} (JSON: true/false klein schreiben)")
    def strip(d):  # leere Werte (Vorlage von GitHub) gelten als nicht gesetzt
        return {k: strip(v) if isinstance(v, dict) else v for k, v in d.items() if v != ""}
    user = strip(user)
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    autocert.ensure(cfg, BASE, user)
    if cfg != user:  # fehlende Felder ergänzen, eigene Werte bleiben
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
    return cfg


CFG = load_config()
DOMAIN = CFG["domain"]
TLS = bool(CFG["tls_cert"] and CFG["tls_key"])
_default_port = 443 if TLS else 80
_port = int(CFG.get("public_port") or _default_port)
ORIGIN = f"{'https' if TLS else 'http'}://{DOMAIN}" + ("" if _port == _default_port else f":{_port}")
RP_ID = DOMAIN
ICON_PATH = "/icon-on-wake.png"  # so heißt das Thumbnail, das Clients auf ihrer Seite bereitstellen
ICON_MAX = 256 * 1024
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

app = Flask(__name__, static_folder=None)
app.config["JSON_AS_ASCII"] = False
USER_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
MXID_RE = re.compile(r"^@[A-Za-z0-9._=/+-]+:[A-Za-z0-9.-]+(:\d+)?$")

# ---- v6: persönliche Daten. Freigaben gelten pro Webseite und pro Angabe ("Feld").
# v8: Wohnort-Kette Land -> Bundesstaat -> PLZ und Stadt -> Straße -> Hausnummer (Straße und Hausnummer sind getrennte Angaben)
DATA_FIELDS = ["first_name", "last_name", "email", "phone", "matrix", "country", "state", "zip_city", "street", "house_number", "birth_date", "over16", "over18"]
DATA_PARENT = {"state": "country", "zip_city": "state", "street": "zip_city", "house_number": "street"}  # Wohnort nur von oben nach unten
DATA_CHILDREN = {"country": ["state", "zip_city", "street", "house_number"], "state": ["zip_city", "street", "house_number"],
                 "zip_city": ["street", "house_number"], "street": ["house_number"]}
PROFILE_COLS = ["first_name", "last_name", "email", "phone", "matrix", "country", "state", "zip", "city", "street", "house_number"]
PROFILE_MAX = {"first_name": 100, "last_name": 100, "email": 254, "phone": 30, "matrix": 255,
               "country": 80, "state": 80, "zip": 12, "city": 100, "street": 100, "house_number": 20}
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s.]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9 ()/.\-]{5,30}$")
ZIP_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 \-]{0,11}$")


def now():
    return int(time.time())


# ============================================================ v7: Verschlüsselung (siehe wakecrypt.py)
# Nutzernamen, Webseiten, Hashes, Methodendaten, Profil und Einmalcodes stehen verschlüsselt in den Datenbanken.
# Gesucht wird über Such-Hashes (wc.bi). Nur die NAMEN der Maßnahmen bleiben im Klartext.
def enc_name(name):
    return wc.enc(name, "users.username")


def dec_name(v):
    return wc.dec(v, "users.username")


def uhash(name):
    return wc.bi("user", name.lower())


def site_ctx(uid):
    return f"sites.origin|{uid}"


def add_site(c, uid, origin, is_wake=0, ignore=False):
    cur = c.execute(("INSERT OR IGNORE" if ignore else "INSERT") + " INTO sites(user_id,origin,is_wake,created,ohash) VALUES(?,?,?,?,?)",
              (uid, wc.enc(origin, site_ctx(uid)), is_wake, now(), wc.bi("origin", origin)))
    if not is_wake and cur.rowcount > 0:
        stats.count(uid, "site")


def find_site(c, uid, origin):
    return c.execute("SELECT id FROM sites WHERE user_id=? AND ohash=? AND is_wake=0", (uid, wc.bi("origin", origin))).fetchone()


def dec_method(r):
    """Zeile aus methods mit entschlüsseltem salt/hash/data (rss-Hash ist ein SHA-256 eines Zufalls-Tokens und bleibt)."""
    d = dict(r)
    uid = d["user_id"]
    for col in ("salt", "hash"):
        if d[col] is not None and not (col == "hash" and d["type"] == "rss"):
            d[col] = wc.dec(d[col], f"methods.{col}|{uid}")
    d["data"] = wc.dec(d["data"], f"methods.data|{uid}")
    return d


def set_method_data(c, m, data):
    c.execute("UPDATE methods SET data=? WHERE id=?", (wc.enc(json.dumps(data), f"methods.data|{m['user_id']}"), m["id"]))


# ============================================================ Sprache
_texts = {"mtime": 0, "data": {}}


def _load_texts():
    p = os.path.join(BASE, "language.db")
    m = os.path.getmtime(p)
    if _texts["mtime"] != m:
        c = sqlite3.connect(p)
        c.row_factory = sqlite3.Row
        cols = [r["name"] for r in c.execute("PRAGMA table_info(texts)") if r["name"] not in ("id", "note")]
        data = {l: {} for l in cols}
        for r in c.execute("SELECT * FROM texts"):
            for l in cols:
                if r[l]:
                    data[l][r["id"]] = r[l]
        c.close()
        _texts.update(mtime=m, data=data)
    return _texts["data"]


def pick_lang():
    data = _load_texts()
    q = request.args.get("lang")
    if q in data:
        return q
    c = request.cookies.get("wake_lang")
    if c in data:
        return c
    for tag, _q in request.accept_languages:
        base = tag.split("-")[0].lower()
        if base in data:
            return base
    return "en"  # Fallback


def texts_for(lang):
    data = _load_texts()
    out = dict(data.get("en", {}))
    out.update(data.get(lang, {}))
    return {k: v.replace("{domain}", DOMAIN) for k, v in out.items()}


def render_html(rel):
    with open(os.path.join(BASE, rel), encoding="utf-8") as f:
        s = f.read()
    lang = pick_lang()
    T = texts_for(lang)
    try:
        with open(os.path.join(BASE, "gov_config.json"), encoding="utf-8") as f:
            gov = json.load(f)
    except Exception:
        gov = {}
    s = re.sub(r"\{\{t:(\d+)\}\}", lambda m: html.escape(T.get(int(m.group(1)), ""), quote=True), s)
    s = re.sub(r"\{\{gov:([a-z0-9_]+)\}\}", lambda m: html.escape(str(gov.get(m.group(1), "")), quote=True), s)
    s = s.replace("{{ALT}}", v11.alt_link(CFG, T)).replace("{{DOMAIN}}", html.escape(DOMAIN)).replace("{{ORIGIN}}", ORIGIN).replace("{{LANG}}", lang)
    return Response(s, mimetype="text/html", headers={"Cache-Control": "no-cache"})


# ============================================================ Allgemeines
@app.before_request
def csrf_guard():
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.path not in ("/api/verify", "/api/data"):
        o = request.headers.get("Origin")
        if o and o.split("//", 1)[-1] != request.host:
            return bad(519, 403)


@app.after_request
def headers(resp):
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
        "media-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["Permissions-Policy"] = "camera=(self), usb=(self)"
    if TLS:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.args.get("lang") in _load_texts():
        resp.set_cookie("wake_lang", request.args["lang"], max_age=365 * 86400, samesite="Lax", secure=TLS)
    return resp


def bad(code, status=400, **extra):
    return jsonify({"ok": False, "error": code, **extra}), status


def flow_err(code, state="error"):
    return jsonify({"state": state, "ok": False, "error": code})


def qr_uri(payload):
    return segno.make(payload, error="m").svg_data_uri(scale=6, border=2, dark="#000000", light="#ffffff")


# ============================================================ Sitzungen
def create_session(uid):
    tok = secrets.token_urlsafe(32)
    with db.tx("sessions.db") as c:
        c.execute("INSERT INTO sessions VALUES(?,?,?)", (am.sha(tok), uid, now() + CFG["session_ttl_days"] * 86400))
    return tok


def set_cookie(resp, tok):
    resp.set_cookie("wake_session", tok, max_age=CFG["session_ttl_days"] * 86400, httponly=True,
                    samesite="Lax", secure=TLS, path="/")


def current_user():
    tok = request.cookies.get("wake_session")
    if not tok:
        return None
    with db.tx("sessions.db") as c:
        r = c.execute("SELECT user_id FROM sessions WHERE token_hash=? AND expires>?", (am.sha(tok), now())).fetchone()
    if not r:
        return None
    with db.tx("users.db") as c:
        u = c.execute("SELECT * FROM users WHERE id=?", (r["user_id"],)).fetchone()
    if not u:
        return None
    u = dict(u)
    u["username"] = dec_name(u["username"])
    return u


def login_required(f):
    @wraps(f)
    def w(*a, **k):
        u = current_user()
        if not u:
            return bad(504, 401)
        g.user = u
        return f(*a, **k)
    return w


def cleanup():
    t = now()
    with db.tx("sessions.db") as c:
        c.execute("DELETE FROM sessions WHERE expires<?", (t,))
        c.execute("DELETE FROM pending_codes WHERE flow_id IN (SELECT id FROM flows WHERE expires<?)", (t,))
        c.execute("DELETE FROM flows WHERE expires<?", (t,))
        c.execute("DELETE FROM auth_codes WHERE expires<?", (t,))
        c.execute("DELETE FROM enroll WHERE expires<?", (t,))
        c.execute("DELETE FROM data_tokens WHERE expires<?", (t,))
    with db.tx("users.db") as c:  # Thumbnails von Webseiten, die niemand mehr hat
        c.execute("DELETE FROM site_icons WHERE origin NOT IN (SELECT ohash FROM sites WHERE ohash IS NOT NULL)")


# ============================================================ Seiten & Dateien
@app.get("/")
@app.get("/authorize")
def index():
    return render_html("index.html" if CFG["registration"] else "closed.html")


@app.get("/ui/<page>.html")
def ui_page(page):
    if page not in ("account", "auth", "gov", "personal"):
        abort(404)
    if page != "gov" and not current_user():
        return redirect("/")
    return render_html(f"ui/{page}.html")


@app.get("/static/<path:p>")
def static_files(p):
    return send_from_directory(os.path.join(BASE, "static"), p)


@app.get("/icons/<path:p>")
def icon_files(p):
    return send_from_directory(os.path.join(BASE, "icons"), p)


@app.get("/icon.png")
def icon_main():
    return send_from_directory(BASE, "icon.png")


@app.get("/robots.txt")
def robots():
    with open(os.path.join(BASE, "robots.txt"), encoding="utf-8") as f:
        return Response(f.read().replace("{{ORIGIN}}", ORIGIN), mimetype="text/plain")


@app.get("/sitemaps.xml")
@app.get("/sitemap.xml")
def sitemap():
    with open(os.path.join(BASE, "sitemaps.xml"), encoding="utf-8") as f:
        return Response(f.read().replace("{{ORIGIN}}", ORIGIN), mimetype="application/xml")


@app.get("/api/lang.js")
def lang_js():
    body = "window.T=%s;window.WAKE_DOMAIN=%s;" % (
        json.dumps(texts_for(pick_lang()), ensure_ascii=False), json.dumps(DOMAIN))
    return Response(body, mimetype="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/info")
def info():
    r = jsonify({"app": "wake", "version": 11, "registration": bool(CFG["registration"]), "alt_server": v11.alt_url(CFG), "domain": DOMAIN, "site_icon": ICON_PATH, "data_fields": DATA_FIELDS})
    r.headers["Access-Control-Allow-Origin"] = "*"  # damit wake.html fremder Seiten den Server prüfen kann
    return r


# ============================================================ Anmelde-Flow

def valid_return(url):
    if not isinstance(url, str) or len(url) > 2000:
        return None

    p = urlsplit(url)

    if (
        p.scheme not in ("http", "https")
        or not p.hostname
        or p.username
        or p.password
    ):
        return None

    return f"{p.scheme}://{p.netloc}"


def chain_ids(c, site_id):
    return [r["method_id"] for r in c.execute("SELECT method_id FROM chain WHERE site_id=? ORDER BY pos", (site_id,))]


def load_flow(fid):
    if not isinstance(fid, str):
        return None
    with db.tx("sessions.db") as c:
        f = c.execute("SELECT * FROM flows WHERE id=? AND expires>?", (fid, now())).fetchone()
    if not f:
        return None
    f = dict(f)
    for col in ("return_uri", "state"):  # v7: stehen verschlüsselt in der Datenbank
        if f[col] is not None:
            f[col] = wc.dec(f[col], f"flows.{col}|{f['id']}")
    return f


def get_method(mid, uid):
    with db.tx("users.db") as c:
        m = c.execute("SELECT * FROM methods WHERE id=? AND user_id=?", (mid, uid)).fetchone()
    return dec_method(m) if m else None


def drop_flow(fid):
    with db.tx("sessions.db") as c:
        c.execute("DELETE FROM pending_codes WHERE flow_id=?", (fid,))
        c.execute("DELETE FROM flows WHERE id=?", (fid,))


def delete_flow_forbidden(f):
    """Lösch-Abläufe darf nur die angemeldete Sitzung des Kontos selbst bedienen."""
    if f.get("purpose") != "delete":
        return False
    u = current_user()
    return not u or u["id"] != f["user_id"]


def delete_account(uid):
    """Konto samt Maßnahmen, Webseiten, Abläufen und Sitzungen entfernen (ON DELETE CASCADE)."""
    with db.tx("users.db") as c:
        u = c.execute("SELECT username FROM users WHERE id=?", (uid,)).fetchone()
        if u and CFG["reserve_deleted_names"]:
            # Name sperren: fremde Webseiten kennen das Konto als name@domain – niemand soll es später übernehmen können
            c.execute("INSERT OR REPLACE INTO deleted_names(username,deleted) VALUES(?,?)", (uhash(dec_name(u["username"])), now()))
        c.execute("DELETE FROM users WHERE id=?", (uid,))
        stats.forget(uid)
    with db.tx("sessions.db") as c:
        c.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        c.execute("DELETE FROM pending_codes WHERE flow_id IN (SELECT id FROM flows WHERE user_id=?)", (uid,))
        c.execute("DELETE FROM flows WHERE user_id=?", (uid,))
        c.execute("DELETE FROM auth_codes WHERE user_id=?", (uid,))
        c.execute("DELETE FROM enroll WHERE user_id=?", (uid,))
        c.execute("DELETE FROM data_tokens WHERE user_id=?", (uid,))
    log.info("Konto %s gelöscht", uid)
    return {"state": "done", "ok": True, "redirect": "/?deleted=1", "_clear_session": True}


_checks = {}


@app.post("/api/name")
def name_check():
    k, minute = guard.key(request.remote_addr), now() // 60
    last, n = _checks.get(k, (minute, 0))
    n = n + 1 if last == minute else 1
    _checks[k] = (minute, n)
    if n > 30:
        return jsonify({"state": "busy"}), 429
    name = str((request.get_json(silent=True) or {}).get("username", "")).strip()
    if not USER_RE.match(name):
        return jsonify({"state": "invalid"})
    with db.tx("users.db") as c:
        if c.execute("SELECT 1 FROM users WHERE uhash=?", (uhash(name),)).fetchone():
            return jsonify({"state": "login"})
        gone = c.execute("SELECT 1 FROM deleted_names WHERE username=?", (uhash(name),)).fetchone()
    return jsonify({"state": "locked" if gone or not CFG["registration"] else "register"})


@app.post("/api/flow/start")
def flow_start():
    cleanup()
    d = request.get_json(silent=True) or {}
    name = str(d.get("username", "")).strip()
    if not USER_RE.match(name):
        return flow_err(502, "fatal")
    ret = d.get("return") or None
    state = d.get("state")
    if ret and not valid_return(ret):
        return flow_err(506, "fatal")
    if state is not None and (not isinstance(state, str) or len(state) > 500):
        return flow_err(515, "fatal")
    created = False
    intent = request.cookies.get("wake_intent")
    with db.tx("users.db") as c:
        u = c.execute("SELECT * FROM users WHERE uhash=?", (uhash(name),)).fetchone()
        if not CFG["registration"]:
            intent = None
            if not u:
                return flow_err(800, "fatal")
        if not u:
            if ret or intent != "register":
                return flow_err(505, "fatal")  # fremde Seiten legen keine Konten an
            if c.execute("SELECT 1 FROM deleted_names WHERE username=?", (uhash(name),)).fetchone():
                return flow_err(608, "fatal")  # gelöschte Namen bleiben gesperrt
            try:
                uid = c.execute("INSERT INTO users(username,created,uhash) VALUES(?,?,?)",
                                (enc_name(name), now(), uhash(name))).lastrowid
                add_site(c, uid, "wake", 1)
                created = True
            except sqlite3.IntegrityError:
                return flow_err(515, "fatal")
        else:
            if intent == "register":
                return flow_err(515, "fatal")  # Name inzwischen vergeben
            uid = u["id"]
        wake = c.execute("SELECT id FROM sites WHERE user_id=? AND is_wake=1", (uid,)).fetchone()
        site_id, steps = wake["id"], chain_ids(c, wake["id"])
        if ret:
            s = find_site(c, uid, valid_return(ret))
            if s:
                own = chain_ids(c, s["id"])
                if own:  # eigener Ablauf der Webseite, sonst gilt der von Wake
                    site_id, steps = s["id"], own
    fid = secrets.token_urlsafe(24)
    with db.tx("sessions.db") as c:
        c.execute("INSERT INTO flows(id,user_id,site_id,steps,idx,return_uri,state,expires) VALUES(?,?,?,?,0,?,?,?)",
                  (fid, uid, site_id, json.dumps(steps),
                   wc.enc(ret, f"flows.return_uri|{fid}") if ret else None,
                   wc.enc(state, f"flows.state|{fid}") if state is not None else None, now() + CFG["flow_ttl_seconds"]))
    resp = advance(load_flow(fid))
    resp["created"] = created
    return finish(resp, created)


def finish(resp, created=False):
    tok = resp.pop("_session", None)
    clear = resp.pop("_clear_session", False)
    if created and resp.get("redirect"):
        resp["redirect"] = "/ui/account.html?new=1"
    r = make_response(jsonify(resp))
    if tok:
        set_cookie(r, tok)
    if clear:
        r.delete_cookie("wake_session", path="/")
    return r


def advance(f):
    steps = json.loads(f["steps"])
    if f["idx"] >= len(steps):
        return complete(f)
    m = get_method(steps[f["idx"]], f["user_id"])
    if not m:
        drop_flow(f["id"])
        return {"state": "fatal", "ok": False, "error": 503}
    if is_kuromi(m) and not captcha_available():  # v8: ohne Captcha-Bilder ist das Ei aus – der Schritt hat keinen Code, also nie aussperren
        log.warning("Kuromi-PasQR ohne Captcha-Bilder (Ordner %s): Schritt wird übersprungen", CFG["captcha_dir"])
        return pass_step(f)
    info_ = prepare(f, m)
    resp = {"state": "step", "ok": True, "flow": f["id"], "index": f["idx"] + 1, "total": len(steps),
            "method": {"type": m["type"], "name": m["name"]}, "info": info_}
    if f.get("purpose") in ("delete", "export"):  # Löschen = Ablauf zweimal; Anzeige als „Durchgang 1/2, Schritt i/n“
        r = 2 if f["purpose"] == "delete" else 1
        n = len(steps) // r
        resp.update(round=f["idx"] // n + 1, rounds=r, index=f["idx"] % n + 1, total=n)
    return resp


def prepare(f, m):
    """Wird aufgerufen, sobald ein Schritt an der Reihe ist (Code erzeugen/senden, Passkey-Challenge)."""
    t, info_ = m["type"], {}
    if t == "passkey":
        try:
            opts, ch = am.pk_auth_begin(RP_ID, am.b64u_dec(json.loads(m["data"])["cred_id"]))
            info_["options"] = opts
            with db.tx("sessions.db") as c:
                c.execute("UPDATE flows SET challenge=? WHERE id=?", (am.b64u_enc(ch), f["id"]))
        except Exception:
            log.exception("passkey prepare")
            info_["warn"] = 513
    elif t == "rss":
        with db.tx("sessions.db") as c:
            if not c.execute("SELECT 1 FROM pending_codes WHERE flow_id=?", (f["id"],)).fetchone():
                n = int(json.loads(m["data"]).get("length", 8))
                c.execute("INSERT INTO pending_codes VALUES(?,?,?,?)",
                          (f["id"], m["id"], wc.enc(am.make_code(n), f"pending|{f['id']}"), now()))
    elif t == "matrix":
        w = send_matrix(f, m)
        if w:
            info_["warn"] = w
    elif captcha_needed(f, m):
        cap = new_captcha(f)
        if cap:
            info_["captcha"] = cap
    return info_


def send_matrix(f, m):
    if guard.blocked(request.remote_addr):
        return 0
    code = am.make_code(8)
    with db.tx("sessions.db") as c:
        c.execute("INSERT OR REPLACE INTO pending_codes VALUES(?,?,?,?)",
                  (f["id"], m["id"], wc.enc(code, f"pending|{f['id']}"), now()))
        c.execute("UPDATE flows SET last_send=? WHERE id=?", (now(), f["id"]))
    try:
        matrix_out.send_code(CFG["matrix"], json.loads(m["data"])["mxid"], f"Wake ({DOMAIN}) – Code: {code}")
    except Exception:
        log.exception("matrix senden")
        return 511
    return 0


def complete(f):
    drop_flow(f["id"])
    if f.get("purpose") == "delete":
        return delete_account(f["user_id"])
    if f.get("purpose") == "export":
        return extras.export_ready(f["user_id"])
    stats.count(f["user_id"], "login")
    if f["return_uri"]:
        origin = valid_return(f["return_uri"])
        with db.tx("users.db") as c:
            add_site(c, f["user_id"], origin, 0, ignore=True)
        code = secrets.token_urlsafe(32)
        with db.tx("sessions.db") as c:
            c.execute("INSERT INTO auth_codes VALUES(?,?,?,?)",
                      (am.sha(code), f["user_id"], wc.enc(f["return_uri"], f"auth_codes|{f['user_id']}"), now() + 120))
        p = urlsplit(f["return_uri"])
        q = parse_qsl(p.query, keep_blank_values=True) + [("code", code)]
        if f["state"]:
            q.append(("state", f["state"]))
        return {"state": "done", "ok": True, "redirect": urlunsplit((p.scheme, p.netloc, p.path, urlencode(q), ""))}
    return {"state": "done", "ok": True, "redirect": "/ui/account.html", "_session": create_session(f["user_id"])}


def use_list_code(mid, val):
    code = am.norm_code(am.strip_payload(val, "q"))
    if not code:
        return False
    with db.tx("users.db") as c:
        for it in c.execute("SELECT * FROM list_items WHERE method_id=? AND used=0", (mid,)).fetchall():
            if am.sh_check(code, wc.dec(it["salt"], f"list_items.salt|{mid}"), wc.dec(it["hash"], f"list_items.hash|{mid}")):
                return c.execute("UPDATE list_items SET used=1 WHERE id=? AND used=0", (it["id"],)).rowcount == 1
    return False


def verify_step(f, m, d):
    t = m["type"]
    val = d.get("value")
    val = val[:2048] if isinstance(val, str) else ""
    if t in ("password", "usb", "nfc"):
        return bool(val) and am.dhash_check(val, m["salt"], m["hash"])
    if t == "pasqr":
        return bool(val) and am.dhash_check(am.strip_payload(val, "pq"), m["salt"], m["hash"])
    if t in ("qrlist", "otplist"):
        return use_list_code(m["id"], val)
    if t == "totp":
        data = json.loads(m["data"])
        counter = am.totp_verify(data["secret"], val, data.get("last", 0))
        if counter is None:
            return False
        data["last"] = counter
        with db.tx("users.db") as c:
            set_method_data(c, m, data)
        return True
    if t in ("rss", "matrix"):
        with db.tx("sessions.db") as c:
            p = c.execute("SELECT code FROM pending_codes WHERE flow_id=? AND method_id=?", (f["id"], m["id"])).fetchone()
        return (bool(p) and bool(am.norm_code(val))
                and am.norm_code(val) == am.norm_code(wc.dec(p["code"], f"pending|{f['id']}")))
    if t == "passkey":
        cred = d.get("credential")
        if not isinstance(cred, dict) or not f.get("challenge"):
            return False
        data = json.loads(m["data"])
        try:
            new_count = am.pk_auth_finish(cred, am.b64u_dec(f["challenge"]), RP_ID, ORIGIN,
                                          am.b64u_dec(data["public_key"]), data.get("sign_count", 0))
        except Exception:
            log.info("passkey verify failed", exc_info=True)
            return False
        data["sign_count"] = new_count
        with db.tx("users.db") as c:
            set_method_data(c, m, data)
        return True
    return False


@app.post("/api/flow/step")
def flow_step():
    d = request.get_json(silent=True) or {}
    f = load_flow(d.get("flow"))
    if not f:
        return flow_err(503, "fatal")
    if delete_flow_forbidden(f):
        return flow_err(504, "fatal")
    steps = json.loads(f["steps"])
    m = get_method(steps[f["idx"]], f["user_id"]) if f["idx"] < len(steps) else None
    if not m:
        drop_flow(f["id"])
        return flow_err(503, "fatal")
    if is_kuromi(m):  # v8: Kuromi-PasQR: nur das Bilderrätsel, kein Scan (zählt nicht als Fehlversuch)
        return finish(captcha_step(f, d) if captcha_available() else pass_step(f))
    ip = request.remote_addr
    with guard.lock(ip):
        banned = guard.blocked(ip)
        ok = not banned and verify_step(f, m, d)
        if not ok and not banned:
            guard.fail(ip)
    if banned:
        return flow_err(501)  # Gesperrte merken nichts und bleiben in der Oberfläche
    if not ok:
        fails = f["fails"] + 1
        limit = int(CFG.get("fail_limit", 0))
        if limit and fails >= limit:
            drop_flow(f["id"])
            return flow_err(514, "fatal")
        with db.tx("sessions.db") as c:
            c.execute("UPDATE flows SET fails=? WHERE id=?", (fails, f["id"]))
        return flow_err(501)
    with db.tx("sessions.db") as c:
        c.execute("DELETE FROM pending_codes WHERE flow_id=?", (f["id"],))
        c.execute("UPDATE flows SET idx=idx+1 WHERE id=?", (f["id"],))
    return finish(advance(load_flow(f["id"])))


@app.post("/api/flow/recover")
def flow_recover():
    """Support-Token (v8: bei JEDEM Schritt): Einmal-Token aus support.py überspringt den aktuellen Schritt.
    Token „s-…“ überspringt genau diesen einen Schritt, Token „a-…“ (support.py --alles) alle restlichen Schritte."""
    d = request.get_json(silent=True) or {}
    f = load_flow(d.get("flow"))
    if not f or f.get("purpose") != "login":  # nie zum Löschen eines Kontos
        return flow_err(503, "fatal")
    steps = json.loads(f["steps"])
    if f["idx"] >= len(steps):
        return flow_err(515)
    token = d.get("token")
    token = token[:200].strip() if isinstance(token, str) else ""
    ip = request.remote_addr
    with guard.lock(ip):  # gleiche IP-Sperren wie beim Passwort
        if guard.blocked(ip):
            return flow_err(501)
        with db.tx("users.db") as c:  # prüfen und verbrauchen in einem Schritt
            ok = c.execute("DELETE FROM support_tokens WHERE user_id=? AND token_hash=? AND expires>?",
                           (f["user_id"], am.sha(token), now())).rowcount == 1
        if not ok:
            guard.fail(ip)
            return flow_err(501)
    log.info("Support-Token (%s) für Konto %s bei Schritt %s/%s eingelöst",
             "alles" if token.startswith("a-") else "ein Schritt", f["user_id"], f["idx"] + 1, len(steps))
    if token.startswith("a-"):  # alle restlichen Schritte überspringen -> normaler Abschluss (Sitzung bzw. Rücksprung zur Webseite)
        with db.tx("sessions.db") as c:
            c.execute("DELETE FROM pending_codes WHERE flow_id=?", (f["id"],))
            c.execute("UPDATE flows SET idx=? WHERE id=?", (len(steps), f["id"]))
        return finish(advance(load_flow(f["id"])))
    return finish(pass_step(f))


@app.post("/api/flow/resend")
def flow_resend():
    d = request.get_json(silent=True) or {}
    f = load_flow(d.get("flow"))
    if not f:
        return flow_err(503, "fatal")
    if delete_flow_forbidden(f):
        return flow_err(504, "fatal")
    steps = json.loads(f["steps"])
    m = get_method(steps[f["idx"]], f["user_id"]) if f["idx"] < len(steps) else None
    if not m or m["type"] != "matrix":
        return flow_err(515)
    if now() - f["last_send"] < 10:
        return flow_err(517)
    w = send_matrix(f, m)
    return jsonify({"state": "info", "ok": not w, **({"error": w} if w else {})})


@app.post("/api/verify")
def api_verify():
    """Server-zu-Server: die fremde Webseite löst den Code aus der Rücksprung-URL ein (einmalig, 2 Min.)."""
    d = request.get_json(silent=True) or {}
    code, ret = d.get("code"), d.get("return")
    if not isinstance(code, str) or not isinstance(ret, str):
        return jsonify({"ok": False}), 400
    h = am.sha(code)
    with db.tx("sessions.db") as c:
        r = c.execute("SELECT * FROM auth_codes WHERE code_hash=?", (h,)).fetchone()
        c.execute("DELETE FROM auth_codes WHERE code_hash=?", (h,))
    if not r or r["expires"] < now() or wc.dec(r["return_uri"], f"auth_codes|{r['user_id']}") != ret:
        return jsonify({"ok": False}), 400
    with db.tx("users.db") as c:
        u = c.execute("SELECT username FROM users WHERE id=?", (r["user_id"],)).fetchone()
    uname = dec_name(u["username"])
    # v6: Token, mit dem die Webseite (server-zu-server) einzelne persönliche Angaben anfragen kann
    ttl = int(CFG["data_token_ttl_seconds"])
    dtok = secrets.token_urlsafe(32)
    with db.tx("sessions.db") as c:
        c.execute("INSERT INTO data_tokens VALUES(?,?,?,?)", (am.sha(dtok), r["user_id"], wc.bi("origin", valid_return(ret)), now() + ttl))
    return jsonify({"ok": True, "username": uname, "sub": f"{uname}@{DOMAIN}", "server": DOMAIN,
                    "data_token": dtok, "data_token_expires_in": ttl})


@app.get("/rss/<token>.xml")
def rss_feed(token):
    with db.tx("users.db") as c:
        m = c.execute("SELECT id FROM methods WHERE type='rss' AND hash=?", (am.sha(token),)).fetchone()
    if not m:
        abort(404)
    with db.tx("sessions.db") as c:
        rows = c.execute("SELECT p.code,p.created,p.flow_id FROM pending_codes p JOIN flows f ON f.id=p.flow_id "
                         "WHERE p.method_id=? AND f.expires>? ORDER BY p.created DESC", (m["id"], now())).fetchall()
    esc = html.escape
    rows = [dict(r, code=wc.dec(r["code"], f"pending|{r['flow_id']}")) for r in rows]
    items = "".join(
        f"<item><title>{esc('Wake-Code: ' + r['code'])}</title><description>{esc(r['code'])}</description>"
        f"<guid isPermaLink=\"false\">{esc(am.sha(r['flow_id'])[:16])}</guid>"
        f"<pubDate>{formatdate(r['created'], usegmt=True)}</pubDate></item>" for r in rows)
    xml = ("<?xml version=\"1.0\" encoding=\"UTF-8\"?><rss version=\"2.0\"><channel>"
           f"<title>Wake on {esc(DOMAIN)}</title><link>{esc(ORIGIN)}</link>"
           f"<description>Wake one-time codes</description><ttl>1</ttl>{items}</channel></rss>")
    return Response(xml, mimetype="application/rss+xml", headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


# ============================================================ Konto & Sitzung
@app.get("/api/me")
@login_required
def api_me():
    with db.tx("users.db") as c:
        w = c.execute("SELECT id FROM sites WHERE user_id=? AND is_wake=1", (g.user["id"],)).fetchone()
        empty = not chain_ids(c, w["id"])
    return jsonify({"ok": True, "username": g.user["username"], "domain": DOMAIN, "wake_chain_empty": empty})


@app.post("/api/logout")
def api_logout():
    tok = request.cookies.get("wake_session")
    if tok:
        with db.tx("sessions.db") as c:
            c.execute("DELETE FROM sessions WHERE token_hash=?", (am.sha(tok),))
    r = jsonify({"ok": True})
    r.delete_cookie("wake_session", path="/")
    return r


# ---- Konto löschen: das Wake-Anmeldeverfahren zweimal hintereinander.
# Technisch ein normaler Ablauf (purpose='delete') mit verdoppelten Schritten; am Ende steht statt der Sitzung die Löschung.
@app.post("/api/account/delete/start")
@login_required
def account_delete_start():
    cleanup()
    uid = g.user["id"]
    with db.tx("users.db") as c:
        w = c.execute("SELECT id FROM sites WHERE user_id=? AND is_wake=1", (uid,)).fetchone()
        steps = chain_ids(c, w["id"])
    fid = secrets.token_urlsafe(24)
    with db.tx("sessions.db") as c:  # alte, nicht beendete Löschversuche verwerfen
        c.execute("DELETE FROM pending_codes WHERE flow_id IN (SELECT id FROM flows WHERE user_id=? AND purpose='delete')", (uid,))
        c.execute("DELETE FROM flows WHERE user_id=? AND purpose='delete'", (uid,))
        c.execute("INSERT INTO flows(id,user_id,site_id,steps,idx,return_uri,state,expires,purpose) VALUES(?,?,?,?,0,NULL,NULL,?,'delete')",
                  (fid, uid, w["id"], json.dumps(steps * 2), now() + CFG["flow_ttl_seconds"]))
    return finish(advance(load_flow(fid)))


@app.post("/api/account/delete/cancel")
@login_required
def account_delete_cancel():
    f = load_flow((request.get_json(silent=True) or {}).get("flow"))
    if f and f["purpose"] == "delete" and f["user_id"] == g.user["id"]:
        drop_flow(f["id"])
    return jsonify({"ok": True})


# ============================================================ Maßnahmen verwalten
def count_type(c, uid, t):
    return c.execute("SELECT COUNT(*) FROM methods WHERE user_id=? AND type=?", (uid, t)).fetchone()[0]


def clean_name(d):
    return str(d.get("name", "")).strip()[:40]


def limit_hit(c, uid, t):
    return count_type(c, uid, t) >= CFG["max_per_type"]


def new_method(c, uid, t, name, salt=None, h=None, data=None):
    stats.count(uid, "method")
    es = wc.enc(salt, f"methods.salt|{uid}") if salt is not None else None
    eh = h if (h is None or t == "rss") else wc.enc(h, f"methods.hash|{uid}")  # rss: SHA-256 eines Zufalls-Tokens, wird gesucht
    ed = wc.enc(json.dumps(data or {}), f"methods.data|{uid}")
    return c.execute("INSERT INTO methods(user_id,type,name,salt,hash,data,created) VALUES(?,?,?,?,?,?,?)",
                     (uid, t, name, es, eh, ed, now())).lastrowid


@app.get("/api/methods")
@login_required
def api_methods():
    with db.tx("users.db") as c:
        out = []
        for r in c.execute("SELECT * FROM methods WHERE user_id=? ORDER BY id", (g.user["id"],)).fetchall():
            it = {"id": r["id"], "type": r["type"], "name": r["name"]}
            data = json.loads(wc.dec(r["data"], f"methods.data|{g.user['id']}"))
            if r["type"] in ("qrlist", "otplist"):
                it["left"] = c.execute("SELECT COUNT(*) FROM list_items WHERE method_id=? AND used=0", (r["id"],)).fetchone()[0]
            elif r["type"] == "matrix":
                it["mxid"] = data.get("mxid")
            elif r["type"] == "rss":
                it["length"] = data.get("length")
            out.append(it)
    return jsonify({"ok": True, "methods": out, "max": CFG["max_per_type"], "list_size": CFG["list_size"],
                    "matrix": matrix_out.available(CFG["matrix"])})


@app.post("/api/methods")
@login_required
def api_method_add():
    d = request.get_json(silent=True) or {}
    t, uid, name = d.get("type"), g.user["id"], clean_name(d)
    if t not in ("password", "usb", "nfc", "pasqr", "rss"):
        return bad(515)
    if not name:
        return bad(508)
    val = d.get("value")
    with db.tx("users.db") as c:
        if limit_hit(c, uid, t):
            return bad(507, max=CFG["max_per_type"])
    if t == "password":
        if not isinstance(val, str) or not val or len(val) > 1024:
            return bad(515)
        salt, h = am.dhash_new(val)
        with db.tx("users.db") as c:
            mid = new_method(c, uid, t, name, salt, h)
        return jsonify({"ok": True, "id": mid})
    if t in ("usb", "nfc"):
        if not isinstance(val, str) or not val.strip() or len(val) > 512:
            return bad(515)
        salt, h = am.dhash_new(val.strip())
        with db.tx("users.db") as c:
            mid = new_method(c, uid, t, name, salt, h)
        return jsonify({"ok": True, "id": mid})
    if t == "pasqr":
        secret = secrets.token_urlsafe(32)
        salt, h = am.dhash_new(secret)
        with db.tx("users.db") as c:
            mid = new_method(c, uid, t, name, salt, h)
        if is_kuromi_name(name):  # v8: Ei – statt des Wake-Codes ein QR zur Kuromi-Seite; das Geheimnis oben wird nie gezeigt
            url = kuromi_url()
            return jsonify({"ok": True, "id": mid, "payload": url, "qr": qr_uri(url), "kuromi": True})
        payload = f"wake1:pq:{secret}"
        return jsonify({"ok": True, "id": mid, "payload": payload, "qr": qr_uri(payload)})
    # rss
    try:
        length = int(d.get("length", 8))
    except (TypeError, ValueError):
        return bad(516)
    if not 4 <= length <= 64:
        return bad(516)
    token = secrets.token_urlsafe(24)
    with db.tx("users.db") as c:
        mid = new_method(c, uid, t, name, None, am.sha(token), {"length": length})
    url = f"{ORIGIN}/rss/{token}.xml"
    return jsonify({"ok": True, "id": mid, "url": url, "qr": qr_uri(url)})


def make_list(kind):
    uid, n = g.user["id"], CFG["list_size"]
    codes = []
    with db.tx("users.db") as c:
        m = c.execute("SELECT id FROM methods WHERE user_id=? AND type=?", (uid, kind)).fetchone()
        if m:
            mid = m["id"]
            c.execute("DELETE FROM list_items WHERE method_id=?", (mid,))
        else:
            mid = new_method(c, uid, kind, "")
        for _ in range(n):
            raw = am.make_code(20 if kind == "qrlist" else 12)
            salt, h = am.sh_new(raw)
            c.execute("INSERT INTO list_items(method_id,salt,hash) VALUES(?,?,?)",
                      (mid, wc.enc(salt, f"list_items.salt|{mid}"), wc.enc(h, f"list_items.hash|{mid}")))
            codes.append(raw)
    if kind == "qrlist":
        items = [{"code": r, "qr": qr_uri(f"wake1:q:{r}")} for r in codes]
    else:
        items = [{"code": am.fmt_code(r)} for r in codes]
    return jsonify({"ok": True, "id": mid, "items": items})


@app.post("/api/methods/qrlist")
@login_required
def api_qrlist():
    return make_list("qrlist")


@app.post("/api/methods/otplist")
@login_required
def api_otplist():
    return make_list("otplist")


@app.patch("/api/methods/<int:mid>")
@login_required
def api_method_rename(mid):
    name = clean_name(request.get_json(silent=True) or {})
    if not name:
        return bad(508)
    with db.tx("users.db") as c:
        old = c.execute("SELECT type,name FROM methods WHERE id=? AND user_id=?", (mid, g.user["id"])).fetchone()
        if old and old["type"] == "pasqr" and is_kuromi_name(old["name"]) and not is_kuromi_name(name):
            return bad(774)  # v8: ein Kuromi-PasQR hat keinen scanbaren Code – umbenannt wäre der Schritt nie mehr lösbar
        r = c.execute("UPDATE methods SET name=? WHERE id=? AND user_id=? AND type NOT IN ('qrlist','otplist','matrix')",
                      (name, mid, g.user["id"]))
    return jsonify({"ok": True}) if r.rowcount else bad(509, 404)


@app.delete("/api/methods/<int:mid>")
@login_required
def api_method_delete(mid):
    with db.tx("users.db") as c:
        r = c.execute("DELETE FROM methods WHERE id=? AND user_id=?", (mid, g.user["id"]))
    return jsonify({"ok": True}) if r.rowcount else bad(509, 404)


def put_enroll(kind, data):
    tok = secrets.token_urlsafe(24)
    with db.tx("sessions.db") as c:
        c.execute("INSERT INTO enroll VALUES(?,?,?,?,?)", (tok, g.user["id"], kind, wc.enc(json.dumps(data), f"enroll|{g.user['id']}"), now() + 600))
    return tok


def take_enroll(tok, kind):
    if not isinstance(tok, str):
        return None
    with db.tx("sessions.db") as c:
        r = c.execute("SELECT * FROM enroll WHERE token=? AND user_id=? AND kind=? AND expires>?",
                      (tok, g.user["id"], kind, now())).fetchone()
        if r:
            c.execute("DELETE FROM enroll WHERE token=?", (tok,))
    return json.loads(wc.dec(r["data"], f"enroll|{g.user['id']}")) if r else None


# ---- Passkey
@app.post("/api/passkey/begin")
@login_required
def pk_begin():
    d = request.get_json(silent=True) or {}
    name, uid = clean_name(d), g.user["id"]
    if not name:
        return bad(508)
    with db.tx("users.db") as c:
        if limit_hit(c, uid, "passkey"):
            return bad(507, max=CFG["max_per_type"])
        ex = [am.b64u_dec(json.loads(wc.dec(r["data"], f"methods.data|{uid}"))["cred_id"]) for r in
              c.execute("SELECT data FROM methods WHERE user_id=? AND type='passkey'", (uid,))]
    try:
        opts, ch = am.pk_register_begin(RP_ID, CFG["passkey_rp_name"], uid, g.user["username"], ex)
    except Exception:
        log.exception("passkey begin")
        return bad(513, 500)
    return jsonify({"ok": True, "token": put_enroll("passkey", {"name": name, "challenge": am.b64u_enc(ch)}),
                    "options": opts})


@app.post("/api/passkey/finish")
@login_required
def pk_finish():
    d = request.get_json(silent=True) or {}
    e = take_enroll(d.get("token"), "passkey")
    if not e or not isinstance(d.get("credential"), dict):
        return bad(503)
    try:
        cid, pub, cnt = am.pk_register_finish(d["credential"], am.b64u_dec(e["challenge"]), RP_ID, ORIGIN)
    except Exception:
        log.info("passkey register failed", exc_info=True)
        return bad(513)
    with db.tx("users.db") as c:
        mid = new_method(c, g.user["id"], "passkey", e["name"], None, None,
                         {"cred_id": am.b64u_enc(cid), "public_key": am.b64u_enc(pub), "sign_count": cnt})
    return jsonify({"ok": True, "id": mid})


# ---- TOTP
@app.post("/api/totp/begin")
@login_required
def totp_begin():
    import pyotp
    name, uid = clean_name(request.get_json(silent=True) or {}), g.user["id"]
    if not name:
        return bad(508)
    with db.tx("users.db") as c:
        if limit_hit(c, uid, "totp"):
            return bad(507, max=CFG["max_per_type"])
    secret = pyotp.random_base32()
    uri = pyotp.TOTP(secret).provisioning_uri(name=g.user["username"], issuer_name=f"Wake ({DOMAIN})")
    return jsonify({"ok": True, "token": put_enroll("totp", {"name": name, "secret": secret}),
                    "secret": secret, "uri": uri, "qr": qr_uri(uri)})


@app.post("/api/totp/finish")
@login_required
def totp_finish():
    d = request.get_json(silent=True) or {}
    tok = d.get("token")
    with db.tx("sessions.db") as c:  # erst prüfen, dann verbrauchen: bei falschem Code darf man es nochmal versuchen
        r = c.execute("SELECT data FROM enroll WHERE token=? AND user_id=? AND kind='totp' AND expires>?",
                      (tok if isinstance(tok, str) else "", g.user["id"], now())).fetchone()
    if not r:
        return bad(503)
    e = json.loads(wc.dec(r["data"], f"enroll|{g.user['id']}"))
    counter = am.totp_verify(e["secret"], str(d.get("code", "")), 0)
    if counter is None:
        return bad(501)
    take_enroll(tok, "totp")
    with db.tx("users.db") as c:
        mid = new_method(c, g.user["id"], "totp", e["name"], None, None, {"secret": e["secret"], "last": counter})
    return jsonify({"ok": True, "id": mid})


# ---- Matrix
@app.post("/api/matrix/begin")
@login_required
def mx_begin():
    if not matrix_out.available(CFG["matrix"]):
        return bad(510)
    with db.tx("users.db") as c:  # v6: schon eins vorhanden -> erst löschen
        if c.execute("SELECT 1 FROM methods WHERE user_id=? AND type='matrix'", (g.user["id"],)).fetchone():
            return bad(740)
    mxid = str((request.get_json(silent=True) or {}).get("mxid", "")).strip()
    if not MXID_RE.match(mxid) or len(mxid) > 255:
        return bad(512)
    code = am.make_code(8)
    try:
        matrix_out.send_code(CFG["matrix"], mxid, f"Wake ({DOMAIN}) – Code: {code}")
    except Exception:
        log.exception("matrix test")
        return bad(511, 502)
    return jsonify({"ok": True, "token": put_enroll("matrix", {"mxid": mxid, "code": code})})


@app.post("/api/matrix/finish")
@login_required
def mx_finish():
    d = request.get_json(silent=True) or {}
    tok = d.get("token")
    with db.tx("sessions.db") as c:
        r = c.execute("SELECT data FROM enroll WHERE token=? AND user_id=? AND kind='matrix' AND expires>?",
                      (tok if isinstance(tok, str) else "", g.user["id"], now())).fetchone()
    if not r:
        return bad(503)
    e = json.loads(wc.dec(r["data"], f"enroll|{g.user['id']}"))
    if am.norm_code(str(d.get("code", ""))) != am.norm_code(e["code"]):
        return bad(501)
    take_enroll(tok, "matrix")
    with db.tx("users.db") as c:
        if c.execute("SELECT 1 FROM methods WHERE user_id=? AND type='matrix'", (g.user["id"],)).fetchone():
            return bad(740)
        mid = new_method(c, g.user["id"], "matrix", "", None, None, {"mxid": e["mxid"]})
    return jsonify({"ok": True, "id": mid})


# ============================================================ Webseiten & Abläufe
@app.get("/api/sites")
@login_required
def api_sites():
    with db.tx("users.db") as c:
        rows = c.execute("SELECT * FROM sites WHERE user_id=? ORDER BY is_wake DESC, id", (g.user["id"],)).fetchall()
        gr = {}
        for r in c.execute("SELECT site_id, field FROM grants WHERE site_id IN (SELECT id FROM sites WHERE user_id=?)",
                           (g.user["id"],)):
            gr.setdefault(r["site_id"], set()).add(r["field"])
        out = [{"id": r["id"], "origin": wc.dec(r["origin"], site_ctx(g.user["id"])), "is_wake": bool(r["is_wake"]), "chain": chain_ids(c, r["id"]),
                "grants": [f for f in DATA_FIELDS if f in gr.get(r["id"], ())]} for r in rows]
    return jsonify({"ok": True, "sites": out})


@app.put("/api/sites/<int:sid>/chain")
@login_required
def api_chain(sid):
    ids = (request.get_json(silent=True) or {}).get("methods")
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids) or len(set(ids)) != len(ids):
        return bad(515)
    uid = g.user["id"]
    with db.tx("users.db") as c:
        if not c.execute("SELECT 1 FROM sites WHERE id=? AND user_id=?", (sid, uid)).fetchone():
            return bad(509, 404)
        own = {r["id"] for r in c.execute("SELECT id FROM methods WHERE user_id=?", (uid,))}
        if not set(ids) <= own:
            return bad(515)
        c.execute("DELETE FROM chain WHERE site_id=?", (sid,))
        for pos, mid in enumerate(ids):
            c.execute("INSERT INTO chain VALUES(?,?,?)", (sid, pos, mid))
    return jsonify({"ok": True})


@app.delete("/api/sites/<int:sid>")
@login_required
def api_site_delete(sid):
    with db.tx("users.db") as c:
        r = c.execute("DELETE FROM sites WHERE id=? AND user_id=? AND is_wake=0", (sid, g.user["id"]))
    return jsonify({"ok": True}) if r.rowcount else bad(509, 404)


# ============================================================ v6: persönliche Daten
def clean_profile(d):
    """Gibt (Werte, None, None) oder (None, Fehlercode, Feldname) zurück."""
    out = {}
    for k in PROFILE_COLS:
        v = d.get(k, "")
        if v is None:
            v = ""
        if not isinstance(v, str):
            return None, 515, k
        v = " ".join(v.split())
        if len(v) > PROFILE_MAX[k] or (v and not v.isprintable()):
            return None, 723, k
        out[k] = v
    if out["email"] and not EMAIL_RE.match(out["email"]):
        return None, 720, "email"
    if out["phone"] and (not PHONE_RE.match(out["phone"]) or sum(ch.isdigit() for ch in out["phone"]) < 5):
        return None, 721, "phone"
    if out["matrix"] and not MXID_RE.match(out["matrix"]):
        return None, 512, "matrix"
    if out["zip"] and not ZIP_RE.match(out["zip"]):
        return None, 725, "zip"
    if (out["state"] or out["zip"] or out["city"]) and not out["country"]:
        return None, 724, "country"
    if (out["zip"] or out["city"]) and not out["state"]:
        return None, 724, "state"
    if out["street"] and not (out["zip"] or out["city"]):
        return None, 772, "street"  # v8: Straße nur mit PLZ oder Stadt
    if out["house_number"] and not out["street"]:
        return None, 773, "house_number"  # v8: Hausnummer nur mit Straße
    return out, None, None


def load_profile(c, uid):
    r = c.execute("SELECT * FROM profile WHERE user_id=?", (uid,)).fetchone()
    # v8: Spalten, die erst mit v8 dazukamen, sind bei alten Zeilen NULL
    return {**{k: (wc.dec(r[k], f"profile.{k}|{uid}") if r and r[k] is not None else "") for k in PROFILE_COLS}, **v11.birth(c, uid)}


@app.get("/api/profile")
@login_required
def api_profile():
    with db.tx("users.db") as c:
        return jsonify({"ok": True, "profile": load_profile(c, g.user["id"])})


@app.put("/api/profile")
@login_required
def api_profile_put():
    vals, code, fld = clean_profile(request.get_json(silent=True) or {})
    if code:
        return bad(code, field=fld)
    with db.tx("users.db") as c:
        c.execute("INSERT OR REPLACE INTO profile(user_id," + ",".join(PROFILE_COLS) + ",updated) VALUES(?"
                  + ",?" * len(PROFILE_COLS) + ",?)",
                  (g.user["id"], *[wc.enc(vals[k], f"profile.{k}|{g.user['id']}") for k in PROFILE_COLS], now()))
    return jsonify({"ok": True})


@app.put("/api/sites/<int:sid>/grants")
@login_required
def api_grant(sid):
    """Eine Angabe für eine Webseite erlauben/sperren. Wohnort: nur von oben nach unten."""
    d = request.get_json(silent=True) or {}
    field, allowed = d.get("field"), d.get("allowed")
    if field not in DATA_FIELDS or not isinstance(allowed, bool):
        return bad(515)
    with db.tx("users.db") as c:
        if not c.execute("SELECT 1 FROM sites WHERE id=? AND user_id=? AND is_wake=0", (sid, g.user["id"])).fetchone():
            return bad(509, 404)  # bei Wake selbst gibt es keine Freigaben
        have = {r["field"] for r in c.execute("SELECT field FROM grants WHERE site_id=?", (sid,))}
        if allowed:
            if DATA_PARENT.get(field) and DATA_PARENT[field] not in have:
                return bad(735)
            c.execute("INSERT OR IGNORE INTO grants(site_id,field) VALUES(?,?)", (sid, field))
            have.add(field)
        else:
            for f in [field] + DATA_CHILDREN.get(field, []):
                c.execute("DELETE FROM grants WHERE site_id=? AND field=?", (sid, f))
                have.discard(f)
    return jsonify({"ok": True, "grants": [f for f in DATA_FIELDS if f in have]})


@app.post("/api/data")
def api_data():
    """Server-zu-Server: die Webseite fragt mit dem Token aus /api/verify einzelne Angaben an.
    Jede Angabe wird einzeln beantwortet: granted (mit value) | denied | empty | unknown."""
    d = request.get_json(silent=True) or {}
    tok = d.get("token")
    req = d.get("fields") if "fields" in d else d.get("field")
    if isinstance(req, str):
        req = [req]
    if (not isinstance(tok, str) or not isinstance(req, list) or not req or len(req) > 32
            or not all(isinstance(x, str) and len(x) < 40 for x in req)):
        return bad(515, reason="bad_request")
    with db.tx("sessions.db") as c:
        t = c.execute("SELECT user_id, origin FROM data_tokens WHERE token_hash=? AND expires>?",
                      (am.sha(tok), now())).fetchone()
    if not t:
        return bad(750, 401, reason="invalid_token")
    with db.tx("users.db") as c:
        u = c.execute("SELECT username FROM users WHERE id=?", (t["user_id"],)).fetchone()
        site = c.execute("SELECT id FROM sites WHERE user_id=? AND ohash=? AND is_wake=0", (t["user_id"], t["origin"])).fetchone()
        grants = {r["field"] for r in c.execute("SELECT field FROM grants WHERE site_id=?", (site["id"],))} if site else set()
        prof = load_profile(c, t["user_id"])
    if not u:
        return bad(750, 401, reason="invalid_token")

    def allowed(f):
        while f:  # jede Stufe darüber muss auch freigegeben sein
            if f not in grants:
                return False
            f = DATA_PARENT.get(f)
        return True

    out = {}
    for f in dict.fromkeys(req):
        if f not in DATA_FIELDS:
            out[f] = {"status": "unknown"}
        elif not allowed(f):
            out[f] = {"status": "denied"}  # verrät nicht, ob die Angabe existiert
        else:
            val = {"zip": prof["zip"], "city": prof["city"]} if f == "zip_city" else prof[f]
            empty = not (prof["zip"] or prof["city"]) if f == "zip_city" else not val
            out[f] = {"status": "empty"} if empty else {"status": "granted", "value": val}
    stats.count(t["user_id"], "api")
    v11.log_access(t["user_id"], t["origin"], {f: v["status"] for f, v in out.items()})
    r = jsonify({"ok": True, "sub": f"{dec_name(u['username'])}@{DOMAIN}", "data": out})
    r.headers["Cache-Control"] = "no-store"
    return r


# ---- Thumbnails: Clients, die Wake unterstützen, liefern <origin>/icon-on-wake.png
# Wake holt das Bild serverseitig (der Browser des Nutzers kontaktiert die fremde Seite nie), prüft es streng
# (nur PNG, klein, nur öffentliche Adressen, keine Weiterleitungen) und liefert es aus dem Zwischenspeicher aus.
def _safe_socket(host, port, timeout):
    last = OSError("keine Adresse")
    for fam, typ, proto, _n, sa in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        ip = ipaddress.ip_address(sa[0].split("%")[0])
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not CFG["icon_allow_private"] and not ip.is_global:
            last = OSError("keine öffentliche Adresse")  # Schutz vor Zugriffen auf interne Dienste (SSRF)
            continue
        s = socket.socket(fam, typ, proto)
        s.settimeout(timeout)
        try:
            s.connect(sa)
            return s
        except OSError as e:
            s.close()
            last = e
    raise last


class _SafeHTTP(http.client.HTTPConnection):
    def connect(self):
        self.sock = _safe_socket(self.host, self.port, self.timeout)


class _SafeHTTPS(http.client.HTTPSConnection):
    def connect(self):
        raw = _safe_socket(self.host, self.port, self.timeout)
        try:
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


def fetch_site_icon(origin):
    """PNG-Bytes, None (kein gültiges Icon) – oder OSError bei Netzwerkproblemen.
    v6: Weiterleitungen (z. B. http -> https) werden bis zu 2x verfolgt, aber nur innerhalb derselben Domain."""
    cur, path, buf = urlsplit(origin), ICON_PATH, None
    host0 = (cur.hostname or "").lower()
    for _hop in range(3):
        https = cur.scheme == "https"
        conn = (_SafeHTTPS if https else _SafeHTTP)(cur.hostname, cur.port or (443 if https else 80), timeout=5)
        try:
            conn.request("GET", path, headers={"User-Agent": f"Wake/8 (+{ORIGIN})", "Accept": "image/png"})
            r = conn.getresponse()
            if r.status in (301, 302, 303, 307, 308):
                nxt = urlsplit(urljoin(f"{cur.scheme}://{cur.netloc}{path}", r.getheader("Location") or ""))
                if (nxt.scheme not in ("http", "https") or (nxt.hostname or "").lower() != host0
                        or nxt.username or nxt.password):
                    return None
                cur, path = nxt, (nxt.path or "/") + (f"?{nxt.query}" if nxt.query else "")
                continue
            if r.status != 200:
                return None
            deadline, buf = time.monotonic() + 8, b""
            while len(buf) <= ICON_MAX:
                chunk = r.read(8192)
                if not chunk:
                    break
                buf += chunk
                if time.monotonic() > deadline:
                    raise OSError("Zeitüberschreitung")
            break
        finally:
            conn.close()
    if buf is None or len(buf) > ICON_MAX or not buf.startswith(PNG_MAGIC) or buf[12:16] != b"IHDR":
        return None
    wd, ht = struct.unpack(">II", buf[16:24])
    return buf if 0 < wd <= 1024 and 0 < ht <= 1024 else None


def site_icon(origin):
    ttl = int(CFG["icon_ttl_hours"]) * 3600
    with db.tx("users.db") as c:
        row = c.execute("SELECT png,fetched FROM site_icons WHERE origin=?", (wc.bi("origin", origin),)).fetchone()
    if row and now() - row["fetched"] < (ttl if row["png"] else min(ttl, 3600)):
        return row["png"]
    try:
        png = fetch_site_icon(origin)
    except (OSError, ValueError, http.client.HTTPException):
        log.info("Icon von %s nicht abrufbar", origin, exc_info=True)
        png = row["png"] if row else None  # bei Netzwerkfehlern das alte Bild behalten
    with db.tx("users.db") as c:
        c.execute("INSERT OR REPLACE INTO site_icons(origin,png,fetched) VALUES(?,?,?)", (wc.bi("origin", origin), png, now()))
    return png


@app.get("/api/sites/<int:sid>/icon")
@login_required
def api_site_icon(sid):
    with db.tx("users.db") as c:
        s = c.execute("SELECT origin,is_wake FROM sites WHERE id=? AND user_id=?", (sid, g.user["id"])).fetchone()
    if not s:
        abort(404)
    if s["is_wake"]:
        return send_from_directory(BASE, "icon.png")
    png = site_icon(wc.dec(s["origin"], site_ctx(g.user["id"])))
    if not png:
        abort(404)
    return Response(png, mimetype="image/png", headers={"Cache-Control": "private, max-age=3600"})


# ============================================================ v7: Kuromi-Captcha (Easter Egg)
# Ein PasQR mit dem Namen „Kuromi“ verlangt vor dem Scannen ein Bilderrätsel: 4×4 Felder, alle mit Kuromi anklicken.
# Die Bilder liegen in captcha/ und heißen K001.png (Kuromi) oder O001.png (anderes). Es ist ein Spaß, keine Sicherheit:
# der Ablauf ist ohnehin durch die anderen Maßnahmen geschützt. Gleiche Dateinamen werden nie nach außen gegeben.
CAPTCHA_RE = re.compile(r"^[KO]\d{1,6}\.png$")
CAPTCHA_N = 16


def is_kuromi_name(name):
    return isinstance(name, str) and name.strip().casefold() == "kuromi"


def is_kuromi(m):
    return m["type"] == "pasqr" and is_kuromi_name(m["name"])


def kuromi_url():
    u = str(CFG.get("kuromi_url") or "")
    return u if u.startswith(("https://", "http://")) else DEFAULTS["kuromi_url"]


def captcha_files():
    d = os.path.join(BASE, CFG["captcha_dir"])
    try:
        names = sorted(n for n in os.listdir(d) if CAPTCHA_RE.match(n))
    except OSError:
        return [], []
    return [n for n in names if n[0] == "K"], [n for n in names if n[0] == "O"]


def captcha_range():
    k, o = captcha_files()
    return max(2, CAPTCHA_N - len(o)), min(6, len(k))  # erlaubte Anzahl Kuromi-Felder (von, bis)


def captcha_available():
    lo, hi = captcha_range()
    return lo <= hi


def captcha_needed(f, m):
    """Nur wenn genug Bilder da sind (sonst ist das Ei aus – niemand wird ausgesperrt)."""
    return is_kuromi(m) and captcha_available()


def pass_step(f):
    """Aktuellen Schritt als erledigt werten und zum nächsten gehen (Kuromi-Captcha gelöst, Support-Token)."""
    with db.tx("sessions.db") as c:
        c.execute("DELETE FROM pending_codes WHERE flow_id=?", (f["id"],))
        c.execute("UPDATE flows SET idx=idx+1, captcha=NULL WHERE id=?", (f["id"],))
    return advance(load_flow(f["id"]))


def new_captcha(f):
    k, o = captcha_files()
    lo, hi = captcha_range()
    if lo > hi:
        return None
    rnd = secrets.SystemRandom()
    nk = rnd.randint(lo, hi)
    tiles = rnd.sample(k, nk) + rnd.sample(o, CAPTCHA_N - nk)
    rnd.shuffle(tiles)
    with db.tx("sessions.db") as c:
        c.execute("UPDATE flows SET captcha=? WHERE id=?", (json.dumps(tiles), f["id"]))
    return {"n": CAPTCHA_N, "flow": f["id"]}


def captcha_step(f, d):
    """Antwort auf ein Captcha: richtig -> nächster Schritt (v8: kein Scan mehr), falsch -> neues Bild (mit Hinweis)."""
    if "picks" not in d:  # z. B. ein Scan-Wert vor dem Captcha: einfach wieder das Rätsel zeigen
        return advance(f)
    picks = d.get("picks")
    tiles = json.loads(f.get("captcha") or "[]")
    if (isinstance(picks, list) and len(tiles) == CAPTCHA_N and len(picks) <= CAPTCHA_N
            and all(type(i) is int for i in picks)):
        want = {i for i, n in enumerate(tiles) if n[0] == "K"}
        if len(set(picks)) == len(picks) and set(picks) == want:
            return pass_step(f)  # v8: richtig gelöst = Schritt bestanden, es wird nichts gescannt
    resp = advance(f)  # neues Bild
    if resp.get("state") == "step":
        resp["info"]["warn"] = 761
    return resp


@app.get("/api/captcha/<flow>/<int:i>.png")
def captcha_tile(flow, i):
    f = load_flow(flow)
    if not f or delete_flow_forbidden(f):
        abort(404)
    tiles = json.loads(f.get("captcha") or "[]")
    if not 0 <= i < len(tiles) or not CAPTCHA_RE.match(tiles[i]):
        abort(404)
    r = send_from_directory(os.path.join(BASE, CFG["captcha_dir"]), tiles[i])
    r.headers["Cache-Control"] = "no-store"
    return r


# ============================================================ v7: versteckte Nachrichten-Seiten (Easter Egg)
# config.json:  "egg_pages": {"jape": "egg.html"}       ->  /jape/ zeigt egg.html (liegt neben wake.py, wird wie die anderen
#                                                         Seiten ausgefüllt: {{DOMAIN}}, {{ORIGIN}}, {{LANG}}, {{t:1}} …)
#               "egg_pages": {"jape": "eggs/jape"}      ->  /jape/ zeigt eggs/jape/index.html (Ordner mit Bildern/CSS daneben)
# Nicht in robots.txt/sitemaps, mit noindex. Skripte sind durch die CSP gesperrt (nur Text, Bilder, CSS).
# Es werden nur .html-Dateien ausgefüllt bzw. Dateien aus dem genannten Ordner geliefert – nie config.json oder Datenbanken.
EGG_RESERVED = {"api", "ui", "static", "icons", "rss", "authorize", "icon", "robots", "sitemap", "sitemaps", "wake", "captcha"}
EGG_NAME_RE = re.compile(r"^[a-z0-9-]{1,32}$")


def egg_target(name):
    """('file', relativer Pfad) für eine einzelne .html neben wake.py, ('dir', Pfad) für einen Ordner, sonst None."""
    name = name.lower()
    val = (CFG.get("egg_pages") or {}).get(name)
    if not val or not isinstance(val, str) or not EGG_NAME_RE.match(name) or name in EGG_RESERVED:
        return None
    base = os.path.realpath(BASE)
    path = os.path.realpath(os.path.join(BASE, val))
    if not path.startswith(base + os.sep):
        return None
    if val.lower().endswith(".html"):
        return ("file", os.path.relpath(path, base)) if os.path.isfile(path) else None
    return ("dir", path) if os.path.isdir(path) else None


@app.get("/<name>/")
@app.get("/<name>/<path:f>")
def egg_page(name, f=""):
    t = egg_target(name)
    if not t:
        abort(404)
    if t[0] == "file":
        if f not in ("", "index.html"):
            abort(404)
        r = render_html(t[1])
    else:
        r = send_from_directory(t[1], f or "index.html")
    r.headers["X-Robots-Tag"] = "noindex, nofollow"
    r.headers["Cache-Control"] = "no-cache"
    return r


# ============================================================ Start
def migrate_v8():
    """v8: Spalten für Straße und Hausnummer in der Profil-Tabelle ergänzen (bei Neuinstallationen und Updates gleich)."""
    with db.tx("users.db") as c:
        have = {r[1] for r in c.execute("PRAGMA table_info(profile)")}
        if not have:
            return
        for col in ("street", "house_number"):
            if col not in have:
                c.execute(f"ALTER TABLE profile ADD COLUMN {col} TEXT")
                log.info("Datenbank: Spalte profile.%s ergänzt", col)


def add_texts():
    """v9: fehlende Beschriftungen in language.db nachtragen"""
    c = sqlite3.connect(os.path.join(BASE, "language.db"))
    with c:
        for i, de, en in ((770, "Straße", "Street"), (771, "Hausnummer", "House number")):
            c.execute("INSERT OR IGNORE INTO texts(id,de,en) VALUES(?,?,?)", (i, de, en))
            c.execute("UPDATE texts SET de=?, en=? WHERE id=? AND IFNULL(de,'')=''", (de, en, i))
    c.close()


# ---------- v11.4: Auto-Update über install.sh ----------
INSTALL_URL = "https://github.com/Change-Goose/wake/raw/refs/heads/main/install.sh"
VERSION_URL = "https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/version.txt"


def _fetch(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read()


def _text(name):
    try:
        with open(os.path.join(BASE, name), encoding="utf-8") as f:
            return f.read().strip()
    except FileNotFoundError:
        return ""


def _code_files():
    names = ["*.py", "*.html", "icon.png", "version.txt", "static/*", "ui/*", "icons/*"]
    files = {}
    for pattern in names:
        for p in glob.glob(os.path.join(BASE, pattern)):
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    files[p] = f.read()
    return files


def _broken(p, old):
    """wget -O hinterlässt bei Fehlern leere Dateien"""
    try:
        with open(p, "rb") as f:
            new = f.read()
        if p.endswith(".py"):
            compile(new, p, "exec")
        return bool(old) and not new
    except (OSError, SyntaxError, ValueError):
        return True


def _backup():
    os.makedirs(os.path.join(BASE, "backups"), mode=0o700, exist_ok=True)
    p = os.path.join(BASE, "backups", time.strftime("%Y%m%d-%H%M%S") + ".tar.gz")
    with tarfile.open(p, "w:gz") as t:
        os.chmod(p, 0o600)  # enthält Schlüssel und Datenbanken
        t.add(BASE, "wake", filter=lambda i: None if "/backups" in i.name else i)


def update_once():
    """Weicht version.txt von GitHub ab: install.sh holen und ausführen. True = neu starten."""
    have = _text("version.txt")
    if not have:
        return False  # ohne lokale version.txt: aus
    try:
        new = _fetch(VERSION_URL).decode().strip()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        raise
    # jede Version nur einmal versuchen, sonst Neustart-Schleife
    if not new or new in (have, _text("update_tried.txt")):
        return False
    script = _fetch(INSTALL_URL).decode().replace("\r\n", "\n")
    if not re.search(rf"(?m)^\s*cd\s+{re.escape(BASE)}/?\s*$", script):
        log.error("Update übersprungen: install.sh installiert nicht nach %s", BASE)
        return False
    # configurate.py braucht eine Tastatur; systemctl restart würde das Skript mitsamt Wake beenden
    run = re.sub(r"(?m)^[ \t]*(sudo[ \t]+)*(python3[ \t]+\S*configurate\.py|systemctl[ \t]+(re)?(start|stop))\b.*$", ":", script)
    run_path = os.path.join(BASE, ".update_run.sh")
    with open(run_path, "w", encoding="utf-8") as f:
        f.write(run)
    subprocess.run(["bash", "-n", run_path], check=True)
    _backup()
    before = _code_files()
    with open(os.path.join(BASE, "install.sh"), "w", encoding="utf-8") as f:
        f.write(script)
    with open(os.path.join(BASE, "update_tried.txt"), "w", encoding="utf-8") as f:
        f.write(new)
    log.info("Update %s -> %s", have, new)
    with open(os.path.join(BASE, "update.log"), "w", encoding="utf-8") as out:
        subprocess.run(["bash", run_path], cwd=BASE, stdin=subprocess.DEVNULL, stdout=out,
                       stderr=subprocess.STDOUT, timeout=1800, check=False)
    os.remove(run_path)
    if any(_broken(p, old) for p, old in before.items()):
        for p, old in before.items():
            with open(p, "wb") as f:
                f.write(old)
        log.error("Update fehlerhaft, alter Stand wiederhergestellt (siehe update.log)")
        return False
    return True


def update_loop():
    while True:
        try:
            if update_once():
                os.execv(sys.executable, [sys.executable, os.path.join(BASE, "wake.py")])
        except Exception:
            log.exception("update")
        time.sleep(86400)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--unban":
        guard.unban(sys.argv[2])
        return print("Entsperrt:", sys.argv[2])
    extras.init(globals())
    v11.init(globals())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    db.init()
    migrate_v8()
    add_texts()
    v11.setup()
    threading.Thread(target=update_loop, daemon=True).start()
    from cheroot.wsgi import Server
    server = Server((CFG["listen_host"], int(CFG["port"])), app, numthreads=16)
    if TLS:
        from cheroot.ssl.builtin import BuiltinSSLAdapter
        server.ssl_adapter = BuiltinSSLAdapter(CFG["tls_cert"], CFG["tls_key"])
        autocert.watch(CFG, BASE, server.ssl_adapter)
    else:
        print("WARNUNG: kein TLS konfiguriert (tls_cert/tls_key). Passkeys, Kamera, WebUSB und NFC "
              "funktionieren im Browser nur über HTTPS (oder auf localhost).", file=sys.stderr)
    print(f"Wake läuft auf {ORIGIN}  (lauscht auf {CFG['listen_host']}:{CFG['port']})")
    try:
        server.start()
    except KeyboardInterrupt:
        server.stop()


if __name__ == "__main__":
    main()#!/usr/bin/env python3
"""Wake – selbst-hostbarer Anmelde-Server (v11).   Start:  python3 wake.py

Ablauf einer Anmeldung: Nutzername -> Flow mit den Maßnahmen des Ablaufs (von oben nach unten)
-> Sitzung (Wake selbst) oder Einmal-Code für eine fremde Webseite (die ihn über /api/verify einlöst).
"""
import html
import http.client
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import sqlite3
import ssl
import struct
import sys
import time
from email.utils import formatdate
from functools import wraps
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import segno
from flask import Flask, Response, abort, g, jsonify, make_response, redirect, request, send_from_directory

import authmethods as am
import autocert
import guard
import db
import wakecrypt as wc
import matrix_out
import stats
import extras
import v11

BASE = os.path.dirname(os.path.abspath(__file__))
log = logging.getLogger("wake")

# ============================================================ Konfiguration
DEFAULTS = {
    "domain": "localhost", "public_port": 443, "listen_host": "0.0.0.0", "port": 8443,
    "tls_cert": "", "tls_key": "", "auto_tls": True,
    "letsencrypt": {"enabled": False, "email": "", "duckdns_token": ""}, "passkey_rp_name": "Wake", "max_per_type": 5, "list_size": 10,
    "flow_ttl_seconds": 1800, "session_ttl_days": 30, "fail_limit": 0,
    "reserve_deleted_names": True, "icon_ttl_hours": 24, "icon_allow_private": True,
    "data_token_ttl_seconds": 600,
    "kuromi_url": "https://kuromi.sanrio.co.jp/en/#project",  # v8: dieser QR-Code entsteht, wenn ein PasQR „Kuromi“ heißt
    "captcha_dir": "captcha",  # v7: Bilder für das Kuromi-Captcha (K001.png = Kuromi, O001.png = anderes)
    "egg_pages": {},  # v7: {"pfad": "ordner"} – z. B. {"jape": "eggs/jape"} liefert /jape/ aus eggs/jape/index.html
    "registration": True, "alt_server": "",  # v11: false = nur noch anmelden
    "matrix": {"homeserver": "", "user": "", "password": "", "encrypt": True},
}


def load_config():
    cfg = json.loads(json.dumps(DEFAULTS))
    path = os.environ.get("WAKE_CONFIG", os.path.join(BASE, "config.json"))
    user = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            try:
                user = json.load(f)
            except json.JSONDecodeError as e:
                sys.exit(f"{path}: Fehler in Zeile {e.lineno}, Spalte {e.colno} (JSON: true/false klein schreiben)")
    def strip(d):  # leere Werte (Vorlage von GitHub) gelten als nicht gesetzt
        return {k: strip(v) if isinstance(v, dict) else v for k, v in d.items() if v != ""}
    user = strip(user)
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    autocert.ensure(cfg, BASE, user)
    if cfg != user:  # fehlende Felder ergänzen, eigene Werte bleiben
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
    return cfg


CFG = load_config()
DOMAIN = CFG["domain"]
TLS = bool(CFG["tls_cert"] and CFG["tls_key"])
_default_port = 443 if TLS else 80
_port = int(CFG.get("public_port") or _default_port)
ORIGIN = f"{'https' if TLS else 'http'}://{DOMAIN}" + ("" if _port == _default_port else f":{_port}")
RP_ID = DOMAIN
ICON_PATH = "/icon-on-wake.png"  # so heißt das Thumbnail, das Clients auf ihrer Seite bereitstellen
ICON_MAX = 256 * 1024
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

app = Flask(__name__, static_folder=None)
app.config["JSON_AS_ASCII"] = False
USER_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
MXID_RE = re.compile(r"^@[A-Za-z0-9._=/+-]+:[A-Za-z0-9.-]+(:\d+)?$")

# ---- v6: persönliche Daten. Freigaben gelten pro Webseite und pro Angabe ("Feld").
# v8: Wohnort-Kette Land -> Bundesstaat -> PLZ und Stadt -> Straße -> Hausnummer (Straße und Hausnummer sind getrennte Angaben)
DATA_FIELDS = ["first_name", "last_name", "email", "phone", "matrix", "country", "state", "zip_city", "street", "house_number", "birth_date", "over16", "over18"]
DATA_PARENT = {"state": "country", "zip_city": "state", "street": "zip_city", "house_number": "street"}  # Wohnort nur von oben nach unten
DATA_CHILDREN = {"country": ["state", "zip_city", "street", "house_number"], "state": ["zip_city", "street", "house_number"],
                 "zip_city": ["street", "house_number"], "street": ["house_number"]}
PROFILE_COLS = ["first_name", "last_name", "email", "phone", "matrix", "country", "state", "zip", "city", "street", "house_number"]
PROFILE_MAX = {"first_name": 100, "last_name": 100, "email": 254, "phone": 30, "matrix": 255,
               "country": 80, "state": 80, "zip": 12, "city": 100, "street": 100, "house_number": 20}
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s.]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9 ()/.\-]{5,30}$")
ZIP_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 \-]{0,11}$")


def now():
    return int(time.time())


# ============================================================ v7: Verschlüsselung (siehe wakecrypt.py)
# Nutzernamen, Webseiten, Hashes, Methodendaten, Profil und Einmalcodes stehen verschlüsselt in den Datenbanken.
# Gesucht wird über Such-Hashes (wc.bi). Nur die NAMEN der Maßnahmen bleiben im Klartext.
def enc_name(name):
    return wc.enc(name, "users.username")


def dec_name(v):
    return wc.dec(v, "users.username")


def uhash(name):
    return wc.bi("user", name.lower())


def site_ctx(uid):
    return f"sites.origin|{uid}"


def add_site(c, uid, origin, is_wake=0, ignore=False):
    cur = c.execute(("INSERT OR IGNORE" if ignore else "INSERT") + " INTO sites(user_id,origin,is_wake,created,ohash) VALUES(?,?,?,?,?)",
              (uid, wc.enc(origin, site_ctx(uid)), is_wake, now(), wc.bi("origin", origin)))
    if not is_wake and cur.rowcount > 0:
        stats.count(uid, "site")


def find_site(c, uid, origin):
    return c.execute("SELECT id FROM sites WHERE user_id=? AND ohash=? AND is_wake=0", (uid, wc.bi("origin", origin))).fetchone()


def dec_method(r):
    """Zeile aus methods mit entschlüsseltem salt/hash/data (rss-Hash ist ein SHA-256 eines Zufalls-Tokens und bleibt)."""
    d = dict(r)
    uid = d["user_id"]
    for col in ("salt", "hash"):
        if d[col] is not None and not (col == "hash" and d["type"] == "rss"):
            d[col] = wc.dec(d[col], f"methods.{col}|{uid}")
    d["data"] = wc.dec(d["data"], f"methods.data|{uid}")
    return d


def set_method_data(c, m, data):
    c.execute("UPDATE methods SET data=? WHERE id=?", (wc.enc(json.dumps(data), f"methods.data|{m['user_id']}"), m["id"]))


# ============================================================ Sprache
_texts = {"mtime": 0, "data": {}}


def _load_texts():
    p = os.path.join(BASE, "language.db")
    m = os.path.getmtime(p)
    if _texts["mtime"] != m:
        c = sqlite3.connect(p)
        c.row_factory = sqlite3.Row
        cols = [r["name"] for r in c.execute("PRAGMA table_info(texts)") if r["name"] not in ("id", "note")]
        data = {l: {} for l in cols}
        for r in c.execute("SELECT * FROM texts"):
            for l in cols:
                if r[l]:
                    data[l][r["id"]] = r[l]
        c.close()
        _texts.update(mtime=m, data=data)
    return _texts["data"]


def pick_lang():
    data = _load_texts()
    q = request.args.get("lang")
    if q in data:
        return q
    c = request.cookies.get("wake_lang")
    if c in data:
        return c
    for tag, _q in request.accept_languages:
        base = tag.split("-")[0].lower()
        if base in data:
            return base
    return "en"  # Fallback


def texts_for(lang):
    data = _load_texts()
    out = dict(data.get("en", {}))
    out.update(data.get(lang, {}))
    return {k: v.replace("{domain}", DOMAIN) for k, v in out.items()}


def render_html(rel):
    with open(os.path.join(BASE, rel), encoding="utf-8") as f:
        s = f.read()
    lang = pick_lang()
    T = texts_for(lang)
    try:
        with open(os.path.join(BASE, "gov_config.json"), encoding="utf-8") as f:
            gov = json.load(f)
    except Exception:
        gov = {}
    s = re.sub(r"\{\{t:(\d+)\}\}", lambda m: html.escape(T.get(int(m.group(1)), ""), quote=True), s)
    s = re.sub(r"\{\{gov:([a-z0-9_]+)\}\}", lambda m: html.escape(str(gov.get(m.group(1), "")), quote=True), s)
    s = s.replace("{{ALT}}", v11.alt_link(CFG, T)).replace("{{DOMAIN}}", html.escape(DOMAIN)).replace("{{ORIGIN}}", ORIGIN).replace("{{LANG}}", lang)
    return Response(s, mimetype="text/html", headers={"Cache-Control": "no-cache"})


# ============================================================ Allgemeines
@app.before_request
def csrf_guard():
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.path not in ("/api/verify", "/api/data"):
        o = request.headers.get("Origin")
        if o and o.split("//", 1)[-1] != request.host:
            return bad(519, 403)


@app.after_request
def headers(resp):
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
        "media-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["Permissions-Policy"] = "camera=(self), usb=(self)"
    if TLS:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.args.get("lang") in _load_texts():
        resp.set_cookie("wake_lang", request.args["lang"], max_age=365 * 86400, samesite="Lax", secure=TLS)
    return resp


def bad(code, status=400, **extra):
    return jsonify({"ok": False, "error": code, **extra}), status


def flow_err(code, state="error"):
    return jsonify({"state": state, "ok": False, "error": code})


def qr_uri(payload):
    return segno.make(payload, error="m").svg_data_uri(scale=6, border=2, dark="#000000", light="#ffffff")


# ============================================================ Sitzungen
def create_session(uid):
    tok = secrets.token_urlsafe(32)
    with db.tx("sessions.db") as c:
        c.execute("INSERT INTO sessions VALUES(?,?,?)", (am.sha(tok), uid, now() + CFG["session_ttl_days"] * 86400))
    return tok


def set_cookie(resp, tok):
    resp.set_cookie("wake_session", tok, max_age=CFG["session_ttl_days"] * 86400, httponly=True,
                    samesite="Lax", secure=TLS, path="/")


def current_user():
    tok = request.cookies.get("wake_session")
    if not tok:
        return None
    with db.tx("sessions.db") as c:
        r = c.execute("SELECT user_id FROM sessions WHERE token_hash=? AND expires>?", (am.sha(tok), now())).fetchone()
    if not r:
        return None
    with db.tx("users.db") as c:
        u = c.execute("SELECT * FROM users WHERE id=?", (r["user_id"],)).fetchone()
    if not u:
        return None
    u = dict(u)
    u["username"] = dec_name(u["username"])
    return u


def login_required(f):
    @wraps(f)
    def w(*a, **k):
        u = current_user()
        if not u:
            return bad(504, 401)
        g.user = u
        return f(*a, **k)
    return w


def cleanup():
    t = now()
    with db.tx("sessions.db") as c:
        c.execute("DELETE FROM sessions WHERE expires<?", (t,))
        c.execute("DELETE FROM pending_codes WHERE flow_id IN (SELECT id FROM flows WHERE expires<?)", (t,))
        c.execute("DELETE FROM flows WHERE expires<?", (t,))
        c.execute("DELETE FROM auth_codes WHERE expires<?", (t,))
        c.execute("DELETE FROM enroll WHERE expires<?", (t,))
        c.execute("DELETE FROM data_tokens WHERE expires<?", (t,))
    with db.tx("users.db") as c:  # Thumbnails von Webseiten, die niemand mehr hat
        c.execute("DELETE FROM site_icons WHERE origin NOT IN (SELECT ohash FROM sites WHERE ohash IS NOT NULL)")


# ============================================================ Seiten & Dateien
@app.get("/")
@app.get("/authorize")
def index():
    return render_html("index.html" if CFG["registration"] else "closed.html")


@app.get("/ui/<page>.html")
def ui_page(page):
    if page not in ("account", "auth", "gov", "personal"):
        abort(404)
    if page != "gov" and not current_user():
        return redirect("/")
    return render_html(f"ui/{page}.html")


@app.get("/static/<path:p>")
def static_files(p):
    return send_from_directory(os.path.join(BASE, "static"), p)


@app.get("/icons/<path:p>")
def icon_files(p):
    return send_from_directory(os.path.join(BASE, "icons"), p)


@app.get("/icon.png")
def icon_main():
    return send_from_directory(BASE, "icon.png")


@app.get("/robots.txt")
def robots():
    with open(os.path.join(BASE, "robots.txt"), encoding="utf-8") as f:
        return Response(f.read().replace("{{ORIGIN}}", ORIGIN), mimetype="text/plain")


@app.get("/sitemaps.xml")
@app.get("/sitemap.xml")
def sitemap():
    with open(os.path.join(BASE, "sitemaps.xml"), encoding="utf-8") as f:
        return Response(f.read().replace("{{ORIGIN}}", ORIGIN), mimetype="application/xml")


@app.get("/api/lang.js")
def lang_js():
    body = "window.T=%s;window.WAKE_DOMAIN=%s;" % (
        json.dumps(texts_for(pick_lang()), ensure_ascii=False), json.dumps(DOMAIN))
    return Response(body, mimetype="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/info")
def info():
    r = jsonify({"app": "wake", "version": 11, "registration": bool(CFG["registration"]), "alt_server": v11.alt_url(CFG), "domain": DOMAIN, "site_icon": ICON_PATH, "data_fields": DATA_FIELDS})
    r.headers["Access-Control-Allow-Origin"] = "*"  # damit wake.html fremder Seiten den Server prüfen kann
    return r


# ============================================================ Anmelde-Flow

def valid_return(url):
    if not isinstance(url, str) or len(url) > 2000:
        return None

    p = urlsplit(url)

    if (
        p.scheme not in ("http", "https")
        or not p.hostname
        or p.username
        or p.password
    ):
        return None

    return f"{p.scheme}://{p.netloc}"


def chain_ids(c, site_id):
    return [r["method_id"] for r in c.execute("SELECT method_id FROM chain WHERE site_id=? ORDER BY pos", (site_id,))]


def load_flow(fid):
    if not isinstance(fid, str):
        return None
    with db.tx("sessions.db") as c:
        f = c.execute("SELECT * FROM flows WHERE id=? AND expires>?", (fid, now())).fetchone()
    if not f:
        return None
    f = dict(f)
    for col in ("return_uri", "state"):  # v7: stehen verschlüsselt in der Datenbank
        if f[col] is not None:
            f[col] = wc.dec(f[col], f"flows.{col}|{f['id']}")
    return f


def get_method(mid, uid):
    with db.tx("users.db") as c:
        m = c.execute("SELECT * FROM methods WHERE id=? AND user_id=?", (mid, uid)).fetchone()
    return dec_method(m) if m else None


def drop_flow(fid):
    with db.tx("sessions.db") as c:
        c.execute("DELETE FROM pending_codes WHERE flow_id=?", (fid,))
        c.execute("DELETE FROM flows WHERE id=?", (fid,))


def delete_flow_forbidden(f):
    """Lösch-Abläufe darf nur die angemeldete Sitzung des Kontos selbst bedienen."""
    if f.get("purpose") != "delete":
        return False
    u = current_user()
    return not u or u["id"] != f["user_id"]


def delete_account(uid):
    """Konto samt Maßnahmen, Webseiten, Abläufen und Sitzungen entfernen (ON DELETE CASCADE)."""
    with db.tx("users.db") as c:
        u = c.execute("SELECT username FROM users WHERE id=?", (uid,)).fetchone()
        if u and CFG["reserve_deleted_names"]:
            # Name sperren: fremde Webseiten kennen das Konto als name@domain – niemand soll es später übernehmen können
            c.execute("INSERT OR REPLACE INTO deleted_names(username,deleted) VALUES(?,?)", (uhash(dec_name(u["username"])), now()))
        c.execute("DELETE FROM users WHERE id=?", (uid,))
        stats.forget(uid)
    with db.tx("sessions.db") as c:
        c.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        c.execute("DELETE FROM pending_codes WHERE flow_id IN (SELECT id FROM flows WHERE user_id=?)", (uid,))
        c.execute("DELETE FROM flows WHERE user_id=?", (uid,))
        c.execute("DELETE FROM auth_codes WHERE user_id=?", (uid,))
        c.execute("DELETE FROM enroll WHERE user_id=?", (uid,))
        c.execute("DELETE FROM data_tokens WHERE user_id=?", (uid,))
    log.info("Konto %s gelöscht", uid)
    return {"state": "done", "ok": True, "redirect": "/?deleted=1", "_clear_session": True}


_checks = {}


@app.post("/api/name")
def name_check():
    k, minute = guard.key(request.remote_addr), now() // 60
    last, n = _checks.get(k, (minute, 0))
    n = n + 1 if last == minute else 1
    _checks[k] = (minute, n)
    if n > 30:
        return jsonify({"state": "busy"}), 429
    name = str((request.get_json(silent=True) or {}).get("username", "")).strip()
    if not USER_RE.match(name):
        return jsonify({"state": "invalid"})
    with db.tx("users.db") as c:
        if c.execute("SELECT 1 FROM users WHERE uhash=?", (uhash(name),)).fetchone():
            return jsonify({"state": "login"})
        gone = c.execute("SELECT 1 FROM deleted_names WHERE username=?", (uhash(name),)).fetchone()
    return jsonify({"state": "locked" if gone or not CFG["registration"] else "register"})


@app.post("/api/flow/start")
def flow_start():
    cleanup()
    d = request.get_json(silent=True) or {}
    name = str(d.get("username", "")).strip()
    if not USER_RE.match(name):
        return flow_err(502, "fatal")
    ret = d.get("return") or None
    state = d.get("state")
    if ret and not valid_return(ret):
        return flow_err(506, "fatal")
    if state is not None and (not isinstance(state, str) or len(state) > 500):
        return flow_err(515, "fatal")
    created = False
    intent = request.cookies.get("wake_intent")
    with db.tx("users.db") as c:
        u = c.execute("SELECT * FROM users WHERE uhash=?", (uhash(name),)).fetchone()
        if not CFG["registration"]:
            intent = None
            if not u:
                return flow_err(800, "fatal")
        if not u:
            if ret or intent != "register":
                return flow_err(505, "fatal")  # fremde Seiten legen keine Konten an
            if c.execute("SELECT 1 FROM deleted_names WHERE username=?", (uhash(name),)).fetchone():
                return flow_err(608, "fatal")  # gelöschte Namen bleiben gesperrt
            try:
                uid = c.execute("INSERT INTO users(username,created,uhash) VALUES(?,?,?)",
                                (enc_name(name), now(), uhash(name))).lastrowid
                add_site(c, uid, "wake", 1)
                created = True
            except sqlite3.IntegrityError:
                return flow_err(515, "fatal")
        else:
            if intent == "register":
                return flow_err(515, "fatal")  # Name inzwischen vergeben
            uid = u["id"]
        wake = c.execute("SELECT id FROM sites WHERE user_id=? AND is_wake=1", (uid,)).fetchone()
        site_id, steps = wake["id"], chain_ids(c, wake["id"])
        if ret:
            s = find_site(c, uid, valid_return(ret))
            if s:
                own = chain_ids(c, s["id"])
                if own:  # eigener Ablauf der Webseite, sonst gilt der von Wake
                    site_id, steps = s["id"], own
    fid = secrets.token_urlsafe(24)
    with db.tx("sessions.db") as c:
        c.execute("INSERT INTO flows(id,user_id,site_id,steps,idx,return_uri,state,expires) VALUES(?,?,?,?,0,?,?,?)",
                  (fid, uid, site_id, json.dumps(steps),
                   wc.enc(ret, f"flows.return_uri|{fid}") if ret else None,
                   wc.enc(state, f"flows.state|{fid}") if state is not None else None, now() + CFG["flow_ttl_seconds"]))
    resp = advance(load_flow(fid))
    resp["created"] = created
    return finish(resp, created)


def finish(resp, created=False):
    tok = resp.pop("_session", None)
    clear = resp.pop("_clear_session", False)
    if created and resp.get("redirect"):
        resp["redirect"] = "/ui/account.html?new=1"
    r = make_response(jsonify(resp))
    if tok:
        set_cookie(r, tok)
    if clear:
        r.delete_cookie("wake_session", path="/")
    return r


def advance(f):
    steps = json.loads(f["steps"])
    if f["idx"] >= len(steps):
        return complete(f)
    m = get_method(steps[f["idx"]], f["user_id"])
    if not m:
        drop_flow(f["id"])
        return {"state": "fatal", "ok": False, "error": 503}
    if is_kuromi(m) and not captcha_available():  # v8: ohne Captcha-Bilder ist das Ei aus – der Schritt hat keinen Code, also nie aussperren
        log.warning("Kuromi-PasQR ohne Captcha-Bilder (Ordner %s): Schritt wird übersprungen", CFG["captcha_dir"])
        return pass_step(f)
    info_ = prepare(f, m)
    resp = {"state": "step", "ok": True, "flow": f["id"], "index": f["idx"] + 1, "total": len(steps),
            "method": {"type": m["type"], "name": m["name"]}, "info": info_}
    if f.get("purpose") in ("delete", "export"):  # Löschen = Ablauf zweimal; Anzeige als „Durchgang 1/2, Schritt i/n“
        r = 2 if f["purpose"] == "delete" else 1
        n = len(steps) // r
        resp.update(round=f["idx"] // n + 1, rounds=r, index=f["idx"] % n + 1, total=n)
    return resp


def prepare(f, m):
    """Wird aufgerufen, sobald ein Schritt an der Reihe ist (Code erzeugen/senden, Passkey-Challenge)."""
    t, info_ = m["type"], {}
    if t == "passkey":
        try:
            opts, ch = am.pk_auth_begin(RP_ID, am.b64u_dec(json.loads(m["data"])["cred_id"]))
            info_["options"] = opts
            with db.tx("sessions.db") as c:
                c.execute("UPDATE flows SET challenge=? WHERE id=?", (am.b64u_enc(ch), f["id"]))
        except Exception:
            log.exception("passkey prepare")
            info_["warn"] = 513
    elif t == "rss":
        with db.tx("sessions.db") as c:
            if not c.execute("SELECT 1 FROM pending_codes WHERE flow_id=?", (f["id"],)).fetchone():
                n = int(json.loads(m["data"]).get("length", 8))
                c.execute("INSERT INTO pending_codes VALUES(?,?,?,?)",
                          (f["id"], m["id"], wc.enc(am.make_code(n), f"pending|{f['id']}"), now()))
    elif t == "matrix":
        w = send_matrix(f, m)
        if w:
            info_["warn"] = w
    elif captcha_needed(f, m):
        cap = new_captcha(f)
        if cap:
            info_["captcha"] = cap
    return info_


def send_matrix(f, m):
    if guard.blocked(request.remote_addr):
        return 0
    code = am.make_code(8)
    with db.tx("sessions.db") as c:
        c.execute("INSERT OR REPLACE INTO pending_codes VALUES(?,?,?,?)",
                  (f["id"], m["id"], wc.enc(code, f"pending|{f['id']}"), now()))
        c.execute("UPDATE flows SET last_send=? WHERE id=?", (now(), f["id"]))
    try:
        matrix_out.send_code(CFG["matrix"], json.loads(m["data"])["mxid"], f"Wake ({DOMAIN}) – Code: {code}")
    except Exception:
        log.exception("matrix senden")
        return 511
    return 0


def complete(f):
    drop_flow(f["id"])
    if f.get("purpose") == "delete":
        return delete_account(f["user_id"])
    if f.get("purpose") == "export":
        return extras.export_ready(f["user_id"])
    stats.count(f["user_id"], "login")
    if f["return_uri"]:
        origin = valid_return(f["return_uri"])
        with db.tx("users.db") as c:
            add_site(c, f["user_id"], origin, 0, ignore=True)
        code = secrets.token_urlsafe(32)
        with db.tx("sessions.db") as c:
            c.execute("INSERT INTO auth_codes VALUES(?,?,?,?)",
                      (am.sha(code), f["user_id"], wc.enc(f["return_uri"], f"auth_codes|{f['user_id']}"), now() + 120))
        p = urlsplit(f["return_uri"])
        q = parse_qsl(p.query, keep_blank_values=True) + [("code", code)]
        if f["state"]:
            q.append(("state", f["state"]))
        return {"state": "done", "ok": True, "redirect": urlunsplit((p.scheme, p.netloc, p.path, urlencode(q), ""))}
    return {"state": "done", "ok": True, "redirect": "/ui/account.html", "_session": create_session(f["user_id"])}


def use_list_code(mid, val):
    code = am.norm_code(am.strip_payload(val, "q"))
    if not code:
        return False
    with db.tx("users.db") as c:
        for it in c.execute("SELECT * FROM list_items WHERE method_id=? AND used=0", (mid,)).fetchall():
            if am.sh_check(code, wc.dec(it["salt"], f"list_items.salt|{mid}"), wc.dec(it["hash"], f"list_items.hash|{mid}")):
                return c.execute("UPDATE list_items SET used=1 WHERE id=? AND used=0", (it["id"],)).rowcount == 1
    return False


def verify_step(f, m, d):
    t = m["type"]
    val = d.get("value")
    val = val[:2048] if isinstance(val, str) else ""
    if t in ("password", "usb", "nfc"):
        return bool(val) and am.dhash_check(val, m["salt"], m["hash"])
    if t == "pasqr":
        return bool(val) and am.dhash_check(am.strip_payload(val, "pq"), m["salt"], m["hash"])
    if t in ("qrlist", "otplist"):
        return use_list_code(m["id"], val)
    if t == "totp":
        data = json.loads(m["data"])
        counter = am.totp_verify(data["secret"], val, data.get("last", 0))
        if counter is None:
            return False
        data["last"] = counter
        with db.tx("users.db") as c:
            set_method_data(c, m, data)
        return True
    if t in ("rss", "matrix"):
        with db.tx("sessions.db") as c:
            p = c.execute("SELECT code FROM pending_codes WHERE flow_id=? AND method_id=?", (f["id"], m["id"])).fetchone()
        return (bool(p) and bool(am.norm_code(val))
                and am.norm_code(val) == am.norm_code(wc.dec(p["code"], f"pending|{f['id']}")))
    if t == "passkey":
        cred = d.get("credential")
        if not isinstance(cred, dict) or not f.get("challenge"):
            return False
        data = json.loads(m["data"])
        try:
            new_count = am.pk_auth_finish(cred, am.b64u_dec(f["challenge"]), RP_ID, ORIGIN,
                                          am.b64u_dec(data["public_key"]), data.get("sign_count", 0))
        except Exception:
            log.info("passkey verify failed", exc_info=True)
            return False
        data["sign_count"] = new_count
        with db.tx("users.db") as c:
            set_method_data(c, m, data)
        return True
    return False


@app.post("/api/flow/step")
def flow_step():
    d = request.get_json(silent=True) or {}
    f = load_flow(d.get("flow"))
    if not f:
        return flow_err(503, "fatal")
    if delete_flow_forbidden(f):
        return flow_err(504, "fatal")
    steps = json.loads(f["steps"])
    m = get_method(steps[f["idx"]], f["user_id"]) if f["idx"] < len(steps) else None
    if not m:
        drop_flow(f["id"])
        return flow_err(503, "fatal")
    if is_kuromi(m):  # v8: Kuromi-PasQR: nur das Bilderrätsel, kein Scan (zählt nicht als Fehlversuch)
        return finish(captcha_step(f, d) if captcha_available() else pass_step(f))
    ip = request.remote_addr
    with guard.lock(ip):
        banned = guard.blocked(ip)
        ok = not banned and verify_step(f, m, d)
        if not ok and not banned:
            guard.fail(ip)
    if banned:
        return flow_err(501)  # Gesperrte merken nichts und bleiben in der Oberfläche
    if not ok:
        fails = f["fails"] + 1
        limit = int(CFG.get("fail_limit", 0))
        if limit and fails >= limit:
            drop_flow(f["id"])
            return flow_err(514, "fatal")
        with db.tx("sessions.db") as c:
            c.execute("UPDATE flows SET fails=? WHERE id=?", (fails, f["id"]))
        return flow_err(501)
    with db.tx("sessions.db") as c:
        c.execute("DELETE FROM pending_codes WHERE flow_id=?", (f["id"],))
        c.execute("UPDATE flows SET idx=idx+1 WHERE id=?", (f["id"],))
    return finish(advance(load_flow(f["id"])))


@app.post("/api/flow/recover")
def flow_recover():
    """Support-Token (v8: bei JEDEM Schritt): Einmal-Token aus support.py überspringt den aktuellen Schritt.
    Token „s-…“ überspringt genau diesen einen Schritt, Token „a-…“ (support.py --alles) alle restlichen Schritte."""
    d = request.get_json(silent=True) or {}
    f = load_flow(d.get("flow"))
    if not f or f.get("purpose") != "login":  # nie zum Löschen eines Kontos
        return flow_err(503, "fatal")
    steps = json.loads(f["steps"])
    if f["idx"] >= len(steps):
        return flow_err(515)
    token = d.get("token")
    token = token[:200].strip() if isinstance(token, str) else ""
    ip = request.remote_addr
    with guard.lock(ip):  # gleiche IP-Sperren wie beim Passwort
        if guard.blocked(ip):
            return flow_err(501)
        with db.tx("users.db") as c:  # prüfen und verbrauchen in einem Schritt
            ok = c.execute("DELETE FROM support_tokens WHERE user_id=? AND token_hash=? AND expires>?",
                           (f["user_id"], am.sha(token), now())).rowcount == 1
        if not ok:
            guard.fail(ip)
            return flow_err(501)
    log.info("Support-Token (%s) für Konto %s bei Schritt %s/%s eingelöst",
             "alles" if token.startswith("a-") else "ein Schritt", f["user_id"], f["idx"] + 1, len(steps))
    if token.startswith("a-"):  # alle restlichen Schritte überspringen -> normaler Abschluss (Sitzung bzw. Rücksprung zur Webseite)
        with db.tx("sessions.db") as c:
            c.execute("DELETE FROM pending_codes WHERE flow_id=?", (f["id"],))
            c.execute("UPDATE flows SET idx=? WHERE id=?", (len(steps), f["id"]))
        return finish(advance(load_flow(f["id"])))
    return finish(pass_step(f))


@app.post("/api/flow/resend")
def flow_resend():
    d = request.get_json(silent=True) or {}
    f = load_flow(d.get("flow"))
    if not f:
        return flow_err(503, "fatal")
    if delete_flow_forbidden(f):
        return flow_err(504, "fatal")
    steps = json.loads(f["steps"])
    m = get_method(steps[f["idx"]], f["user_id"]) if f["idx"] < len(steps) else None
    if not m or m["type"] != "matrix":
        return flow_err(515)
    if now() - f["last_send"] < 10:
        return flow_err(517)
    w = send_matrix(f, m)
    return jsonify({"state": "info", "ok": not w, **({"error": w} if w else {})})


@app.post("/api/verify")
def api_verify():
    """Server-zu-Server: die fremde Webseite löst den Code aus der Rücksprung-URL ein (einmalig, 2 Min.)."""
    d = request.get_json(silent=True) or {}
    code, ret = d.get("code"), d.get("return")
    if not isinstance(code, str) or not isinstance(ret, str):
        return jsonify({"ok": False}), 400
    h = am.sha(code)
    with db.tx("sessions.db") as c:
        r = c.execute("SELECT * FROM auth_codes WHERE code_hash=?", (h,)).fetchone()
        c.execute("DELETE FROM auth_codes WHERE code_hash=?", (h,))
    if not r or r["expires"] < now() or wc.dec(r["return_uri"], f"auth_codes|{r['user_id']}") != ret:
        return jsonify({"ok": False}), 400
    with db.tx("users.db") as c:
        u = c.execute("SELECT username FROM users WHERE id=?", (r["user_id"],)).fetchone()
    uname = dec_name(u["username"])
    # v6: Token, mit dem die Webseite (server-zu-server) einzelne persönliche Angaben anfragen kann
    ttl = int(CFG["data_token_ttl_seconds"])
    dtok = secrets.token_urlsafe(32)
    with db.tx("sessions.db") as c:
        c.execute("INSERT INTO data_tokens VALUES(?,?,?,?)", (am.sha(dtok), r["user_id"], wc.bi("origin", valid_return(ret)), now() + ttl))
    return jsonify({"ok": True, "username": uname, "sub": f"{uname}@{DOMAIN}", "server": DOMAIN,
                    "data_token": dtok, "data_token_expires_in": ttl})


@app.get("/rss/<token>.xml")
def rss_feed(token):
    with db.tx("users.db") as c:
        m = c.execute("SELECT id FROM methods WHERE type='rss' AND hash=?", (am.sha(token),)).fetchone()
    if not m:
        abort(404)
    with db.tx("sessions.db") as c:
        rows = c.execute("SELECT p.code,p.created,p.flow_id FROM pending_codes p JOIN flows f ON f.id=p.flow_id "
                         "WHERE p.method_id=? AND f.expires>? ORDER BY p.created DESC", (m["id"], now())).fetchall()
    esc = html.escape
    rows = [dict(r, code=wc.dec(r["code"], f"pending|{r['flow_id']}")) for r in rows]
    items = "".join(
        f"<item><title>{esc('Wake-Code: ' + r['code'])}</title><description>{esc(r['code'])}</description>"
        f"<guid isPermaLink=\"false\">{esc(am.sha(r['flow_id'])[:16])}</guid>"
        f"<pubDate>{formatdate(r['created'], usegmt=True)}</pubDate></item>" for r in rows)
    xml = ("<?xml version=\"1.0\" encoding=\"UTF-8\"?><rss version=\"2.0\"><channel>"
           f"<title>Wake on {esc(DOMAIN)}</title><link>{esc(ORIGIN)}</link>"
           f"<description>Wake one-time codes</description><ttl>1</ttl>{items}</channel></rss>")
    return Response(xml, mimetype="application/rss+xml", headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


# ============================================================ Konto & Sitzung
@app.get("/api/me")
@login_required
def api_me():
    with db.tx("users.db") as c:
        w = c.execute("SELECT id FROM sites WHERE user_id=? AND is_wake=1", (g.user["id"],)).fetchone()
        empty = not chain_ids(c, w["id"])
    return jsonify({"ok": True, "username": g.user["username"], "domain": DOMAIN, "wake_chain_empty": empty})


@app.post("/api/logout")
def api_logout():
    tok = request.cookies.get("wake_session")
    if tok:
        with db.tx("sessions.db") as c:
            c.execute("DELETE FROM sessions WHERE token_hash=?", (am.sha(tok),))
    r = jsonify({"ok": True})
    r.delete_cookie("wake_session", path="/")
    return r


# ---- Konto löschen: das Wake-Anmeldeverfahren zweimal hintereinander.
# Technisch ein normaler Ablauf (purpose='delete') mit verdoppelten Schritten; am Ende steht statt der Sitzung die Löschung.
@app.post("/api/account/delete/start")
@login_required
def account_delete_start():
    cleanup()
    uid = g.user["id"]
    with db.tx("users.db") as c:
        w = c.execute("SELECT id FROM sites WHERE user_id=? AND is_wake=1", (uid,)).fetchone()
        steps = chain_ids(c, w["id"])
    fid = secrets.token_urlsafe(24)
    with db.tx("sessions.db") as c:  # alte, nicht beendete Löschversuche verwerfen
        c.execute("DELETE FROM pending_codes WHERE flow_id IN (SELECT id FROM flows WHERE user_id=? AND purpose='delete')", (uid,))
        c.execute("DELETE FROM flows WHERE user_id=? AND purpose='delete'", (uid,))
        c.execute("INSERT INTO flows(id,user_id,site_id,steps,idx,return_uri,state,expires,purpose) VALUES(?,?,?,?,0,NULL,NULL,?,'delete')",
                  (fid, uid, w["id"], json.dumps(steps * 2), now() + CFG["flow_ttl_seconds"]))
    return finish(advance(load_flow(fid)))


@app.post("/api/account/delete/cancel")
@login_required
def account_delete_cancel():
    f = load_flow((request.get_json(silent=True) or {}).get("flow"))
    if f and f["purpose"] == "delete" and f["user_id"] == g.user["id"]:
        drop_flow(f["id"])
    return jsonify({"ok": True})


# ============================================================ Maßnahmen verwalten
def count_type(c, uid, t):
    return c.execute("SELECT COUNT(*) FROM methods WHERE user_id=? AND type=?", (uid, t)).fetchone()[0]


def clean_name(d):
    return str(d.get("name", "")).strip()[:40]


def limit_hit(c, uid, t):
    return count_type(c, uid, t) >= CFG["max_per_type"]


def new_method(c, uid, t, name, salt=None, h=None, data=None):
    stats.count(uid, "method")
    es = wc.enc(salt, f"methods.salt|{uid}") if salt is not None else None
    eh = h if (h is None or t == "rss") else wc.enc(h, f"methods.hash|{uid}")  # rss: SHA-256 eines Zufalls-Tokens, wird gesucht
    ed = wc.enc(json.dumps(data or {}), f"methods.data|{uid}")
    return c.execute("INSERT INTO methods(user_id,type,name,salt,hash,data,created) VALUES(?,?,?,?,?,?,?)",
                     (uid, t, name, es, eh, ed, now())).lastrowid


@app.get("/api/methods")
@login_required
def api_methods():
    with db.tx("users.db") as c:
        out = []
        for r in c.execute("SELECT * FROM methods WHERE user_id=? ORDER BY id", (g.user["id"],)).fetchall():
            it = {"id": r["id"], "type": r["type"], "name": r["name"]}
            data = json.loads(wc.dec(r["data"], f"methods.data|{g.user['id']}"))
            if r["type"] in ("qrlist", "otplist"):
                it["left"] = c.execute("SELECT COUNT(*) FROM list_items WHERE method_id=? AND used=0", (r["id"],)).fetchone()[0]
            elif r["type"] == "matrix":
                it["mxid"] = data.get("mxid")
            elif r["type"] == "rss":
                it["length"] = data.get("length")
            out.append(it)
    return jsonify({"ok": True, "methods": out, "max": CFG["max_per_type"], "list_size": CFG["list_size"],
                    "matrix": matrix_out.available(CFG["matrix"])})


@app.post("/api/methods")
@login_required
def api_method_add():
    d = request.get_json(silent=True) or {}
    t, uid, name = d.get("type"), g.user["id"], clean_name(d)
    if t not in ("password", "usb", "nfc", "pasqr", "rss"):
        return bad(515)
    if not name:
        return bad(508)
    val = d.get("value")
    with db.tx("users.db") as c:
        if limit_hit(c, uid, t):
            return bad(507, max=CFG["max_per_type"])
    if t == "password":
        if not isinstance(val, str) or not val or len(val) > 1024:
            return bad(515)
        salt, h = am.dhash_new(val)
        with db.tx("users.db") as c:
            mid = new_method(c, uid, t, name, salt, h)
        return jsonify({"ok": True, "id": mid})
    if t in ("usb", "nfc"):
        if not isinstance(val, str) or not val.strip() or len(val) > 512:
            return bad(515)
        salt, h = am.dhash_new(val.strip())
        with db.tx("users.db") as c:
            mid = new_method(c, uid, t, name, salt, h)
        return jsonify({"ok": True, "id": mid})
    if t == "pasqr":
        secret = secrets.token_urlsafe(32)
        salt, h = am.dhash_new(secret)
        with db.tx("users.db") as c:
            mid = new_method(c, uid, t, name, salt, h)
        if is_kuromi_name(name):  # v8: Ei – statt des Wake-Codes ein QR zur Kuromi-Seite; das Geheimnis oben wird nie gezeigt
            url = kuromi_url()
            return jsonify({"ok": True, "id": mid, "payload": url, "qr": qr_uri(url), "kuromi": True})
        payload = f"wake1:pq:{secret}"
        return jsonify({"ok": True, "id": mid, "payload": payload, "qr": qr_uri(payload)})
    # rss
    try:
        length = int(d.get("length", 8))
    except (TypeError, ValueError):
        return bad(516)
    if not 4 <= length <= 64:
        return bad(516)
    token = secrets.token_urlsafe(24)
    with db.tx("users.db") as c:
        mid = new_method(c, uid, t, name, None, am.sha(token), {"length": length})
    url = f"{ORIGIN}/rss/{token}.xml"
    return jsonify({"ok": True, "id": mid, "url": url, "qr": qr_uri(url)})


def make_list(kind):
    uid, n = g.user["id"], CFG["list_size"]
    codes = []
    with db.tx("users.db") as c:
        m = c.execute("SELECT id FROM methods WHERE user_id=? AND type=?", (uid, kind)).fetchone()
        if m:
            mid = m["id"]
            c.execute("DELETE FROM list_items WHERE method_id=?", (mid,))
        else:
            mid = new_method(c, uid, kind, "")
        for _ in range(n):
            raw = am.make_code(20 if kind == "qrlist" else 12)
            salt, h = am.sh_new(raw)
            c.execute("INSERT INTO list_items(method_id,salt,hash) VALUES(?,?,?)",
                      (mid, wc.enc(salt, f"list_items.salt|{mid}"), wc.enc(h, f"list_items.hash|{mid}")))
            codes.append(raw)
    if kind == "qrlist":
        items = [{"code": r, "qr": qr_uri(f"wake1:q:{r}")} for r in codes]
    else:
        items = [{"code": am.fmt_code(r)} for r in codes]
    return jsonify({"ok": True, "id": mid, "items": items})


@app.post("/api/methods/qrlist")
@login_required
def api_qrlist():
    return make_list("qrlist")


@app.post("/api/methods/otplist")
@login_required
def api_otplist():
    return make_list("otplist")


@app.patch("/api/methods/<int:mid>")
@login_required
def api_method_rename(mid):
    name = clean_name(request.get_json(silent=True) or {})
    if not name:
        return bad(508)
    with db.tx("users.db") as c:
        old = c.execute("SELECT type,name FROM methods WHERE id=? AND user_id=?", (mid, g.user["id"])).fetchone()
        if old and old["type"] == "pasqr" and is_kuromi_name(old["name"]) and not is_kuromi_name(name):
            return bad(774)  # v8: ein Kuromi-PasQR hat keinen scanbaren Code – umbenannt wäre der Schritt nie mehr lösbar
        r = c.execute("UPDATE methods SET name=? WHERE id=? AND user_id=? AND type NOT IN ('qrlist','otplist','matrix')",
                      (name, mid, g.user["id"]))
    return jsonify({"ok": True}) if r.rowcount else bad(509, 404)


@app.delete("/api/methods/<int:mid>")
@login_required
def api_method_delete(mid):
    with db.tx("users.db") as c:
        r = c.execute("DELETE FROM methods WHERE id=? AND user_id=?", (mid, g.user["id"]))
    return jsonify({"ok": True}) if r.rowcount else bad(509, 404)


def put_enroll(kind, data):
    tok = secrets.token_urlsafe(24)
    with db.tx("sessions.db") as c:
        c.execute("INSERT INTO enroll VALUES(?,?,?,?,?)", (tok, g.user["id"], kind, wc.enc(json.dumps(data), f"enroll|{g.user['id']}"), now() + 600))
    return tok


def take_enroll(tok, kind):
    if not isinstance(tok, str):
        return None
    with db.tx("sessions.db") as c:
        r = c.execute("SELECT * FROM enroll WHERE token=? AND user_id=? AND kind=? AND expires>?",
                      (tok, g.user["id"], kind, now())).fetchone()
        if r:
            c.execute("DELETE FROM enroll WHERE token=?", (tok,))
    return json.loads(wc.dec(r["data"], f"enroll|{g.user['id']}")) if r else None


# ---- Passkey
@app.post("/api/passkey/begin")
@login_required
def pk_begin():
    d = request.get_json(silent=True) or {}
    name, uid = clean_name(d), g.user["id"]
    if not name:
        return bad(508)
    with db.tx("users.db") as c:
        if limit_hit(c, uid, "passkey"):
            return bad(507, max=CFG["max_per_type"])
        ex = [am.b64u_dec(json.loads(wc.dec(r["data"], f"methods.data|{uid}"))["cred_id"]) for r in
              c.execute("SELECT data FROM methods WHERE user_id=? AND type='passkey'", (uid,))]
    try:
        opts, ch = am.pk_register_begin(RP_ID, CFG["passkey_rp_name"], uid, g.user["username"], ex)
    except Exception:
        log.exception("passkey begin")
        return bad(513, 500)
    return jsonify({"ok": True, "token": put_enroll("passkey", {"name": name, "challenge": am.b64u_enc(ch)}),
                    "options": opts})


@app.post("/api/passkey/finish")
@login_required
def pk_finish():
    d = request.get_json(silent=True) or {}
    e = take_enroll(d.get("token"), "passkey")
    if not e or not isinstance(d.get("credential"), dict):
        return bad(503)
    try:
        cid, pub, cnt = am.pk_register_finish(d["credential"], am.b64u_dec(e["challenge"]), RP_ID, ORIGIN)
    except Exception:
        log.info("passkey register failed", exc_info=True)
        return bad(513)
    with db.tx("users.db") as c:
        mid = new_method(c, g.user["id"], "passkey", e["name"], None, None,
                         {"cred_id": am.b64u_enc(cid), "public_key": am.b64u_enc(pub), "sign_count": cnt})
    return jsonify({"ok": True, "id": mid})


# ---- TOTP
@app.post("/api/totp/begin")
@login_required
def totp_begin():
    import pyotp
    name, uid = clean_name(request.get_json(silent=True) or {}), g.user["id"]
    if not name:
        return bad(508)
    with db.tx("users.db") as c:
        if limit_hit(c, uid, "totp"):
            return bad(507, max=CFG["max_per_type"])
    secret = pyotp.random_base32()
    uri = pyotp.TOTP(secret).provisioning_uri(name=g.user["username"], issuer_name=f"Wake ({DOMAIN})")
    return jsonify({"ok": True, "token": put_enroll("totp", {"name": name, "secret": secret}),
                    "secret": secret, "uri": uri, "qr": qr_uri(uri)})


@app.post("/api/totp/finish")
@login_required
def totp_finish():
    d = request.get_json(silent=True) or {}
    tok = d.get("token")
    with db.tx("sessions.db") as c:  # erst prüfen, dann verbrauchen: bei falschem Code darf man es nochmal versuchen
        r = c.execute("SELECT data FROM enroll WHERE token=? AND user_id=? AND kind='totp' AND expires>?",
                      (tok if isinstance(tok, str) else "", g.user["id"], now())).fetchone()
    if not r:
        return bad(503)
    e = json.loads(wc.dec(r["data"], f"enroll|{g.user['id']}"))
    counter = am.totp_verify(e["secret"], str(d.get("code", "")), 0)
    if counter is None:
        return bad(501)
    take_enroll(tok, "totp")
    with db.tx("users.db") as c:
        mid = new_method(c, g.user["id"], "totp", e["name"], None, None, {"secret": e["secret"], "last": counter})
    return jsonify({"ok": True, "id": mid})


# ---- Matrix
@app.post("/api/matrix/begin")
@login_required
def mx_begin():
    if not matrix_out.available(CFG["matrix"]):
        return bad(510)
    with db.tx("users.db") as c:  # v6: schon eins vorhanden -> erst löschen
        if c.execute("SELECT 1 FROM methods WHERE user_id=? AND type='matrix'", (g.user["id"],)).fetchone():
            return bad(740)
    mxid = str((request.get_json(silent=True) or {}).get("mxid", "")).strip()
    if not MXID_RE.match(mxid) or len(mxid) > 255:
        return bad(512)
    code = am.make_code(8)
    try:
        matrix_out.send_code(CFG["matrix"], mxid, f"Wake ({DOMAIN}) – Code: {code}")
    except Exception:
        log.exception("matrix test")
        return bad(511, 502)
    return jsonify({"ok": True, "token": put_enroll("matrix", {"mxid": mxid, "code": code})})


@app.post("/api/matrix/finish")
@login_required
def mx_finish():
    d = request.get_json(silent=True) or {}
    tok = d.get("token")
    with db.tx("sessions.db") as c:
        r = c.execute("SELECT data FROM enroll WHERE token=? AND user_id=? AND kind='matrix' AND expires>?",
                      (tok if isinstance(tok, str) else "", g.user["id"], now())).fetchone()
    if not r:
        return bad(503)
    e = json.loads(wc.dec(r["data"], f"enroll|{g.user['id']}"))
    if am.norm_code(str(d.get("code", ""))) != am.norm_code(e["code"]):
        return bad(501)
    take_enroll(tok, "matrix")
    with db.tx("users.db") as c:
        if c.execute("SELECT 1 FROM methods WHERE user_id=? AND type='matrix'", (g.user["id"],)).fetchone():
            return bad(740)
        mid = new_method(c, g.user["id"], "matrix", "", None, None, {"mxid": e["mxid"]})
    return jsonify({"ok": True, "id": mid})


# ============================================================ Webseiten & Abläufe
@app.get("/api/sites")
@login_required
def api_sites():
    with db.tx("users.db") as c:
        rows = c.execute("SELECT * FROM sites WHERE user_id=? ORDER BY is_wake DESC, id", (g.user["id"],)).fetchall()
        gr = {}
        for r in c.execute("SELECT site_id, field FROM grants WHERE site_id IN (SELECT id FROM sites WHERE user_id=?)",
                           (g.user["id"],)):
            gr.setdefault(r["site_id"], set()).add(r["field"])
        out = [{"id": r["id"], "origin": wc.dec(r["origin"], site_ctx(g.user["id"])), "is_wake": bool(r["is_wake"]), "chain": chain_ids(c, r["id"]),
                "grants": [f for f in DATA_FIELDS if f in gr.get(r["id"], ())]} for r in rows]
    return jsonify({"ok": True, "sites": out})


@app.put("/api/sites/<int:sid>/chain")
@login_required
def api_chain(sid):
    ids = (request.get_json(silent=True) or {}).get("methods")
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids) or len(set(ids)) != len(ids):
        return bad(515)
    uid = g.user["id"]
    with db.tx("users.db") as c:
        if not c.execute("SELECT 1 FROM sites WHERE id=? AND user_id=?", (sid, uid)).fetchone():
            return bad(509, 404)
        own = {r["id"] for r in c.execute("SELECT id FROM methods WHERE user_id=?", (uid,))}
        if not set(ids) <= own:
            return bad(515)
        c.execute("DELETE FROM chain WHERE site_id=?", (sid,))
        for pos, mid in enumerate(ids):
            c.execute("INSERT INTO chain VALUES(?,?,?)", (sid, pos, mid))
    return jsonify({"ok": True})


@app.delete("/api/sites/<int:sid>")
@login_required
def api_site_delete(sid):
    with db.tx("users.db") as c:
        r = c.execute("DELETE FROM sites WHERE id=? AND user_id=? AND is_wake=0", (sid, g.user["id"]))
    return jsonify({"ok": True}) if r.rowcount else bad(509, 404)


# ============================================================ v6: persönliche Daten
def clean_profile(d):
    """Gibt (Werte, None, None) oder (None, Fehlercode, Feldname) zurück."""
    out = {}
    for k in PROFILE_COLS:
        v = d.get(k, "")
        if v is None:
            v = ""
        if not isinstance(v, str):
            return None, 515, k
        v = " ".join(v.split())
        if len(v) > PROFILE_MAX[k] or (v and not v.isprintable()):
            return None, 723, k
        out[k] = v
    if out["email"] and not EMAIL_RE.match(out["email"]):
        return None, 720, "email"
    if out["phone"] and (not PHONE_RE.match(out["phone"]) or sum(ch.isdigit() for ch in out["phone"]) < 5):
        return None, 721, "phone"
    if out["matrix"] and not MXID_RE.match(out["matrix"]):
        return None, 512, "matrix"
    if out["zip"] and not ZIP_RE.match(out["zip"]):
        return None, 725, "zip"
    if (out["state"] or out["zip"] or out["city"]) and not out["country"]:
        return None, 724, "country"
    if (out["zip"] or out["city"]) and not out["state"]:
        return None, 724, "state"
    if out["street"] and not (out["zip"] or out["city"]):
        return None, 772, "street"  # v8: Straße nur mit PLZ oder Stadt
    if out["house_number"] and not out["street"]:
        return None, 773, "house_number"  # v8: Hausnummer nur mit Straße
    return out, None, None


def load_profile(c, uid):
    r = c.execute("SELECT * FROM profile WHERE user_id=?", (uid,)).fetchone()
    # v8: Spalten, die erst mit v8 dazukamen, sind bei alten Zeilen NULL
    return {**{k: (wc.dec(r[k], f"profile.{k}|{uid}") if r and r[k] is not None else "") for k in PROFILE_COLS}, **v11.birth(c, uid)}


@app.get("/api/profile")
@login_required
def api_profile():
    with db.tx("users.db") as c:
        return jsonify({"ok": True, "profile": load_profile(c, g.user["id"])})


@app.put("/api/profile")
@login_required
def api_profile_put():
    vals, code, fld = clean_profile(request.get_json(silent=True) or {})
    if code:
        return bad(code, field=fld)
    with db.tx("users.db") as c:
        c.execute("INSERT OR REPLACE INTO profile(user_id," + ",".join(PROFILE_COLS) + ",updated) VALUES(?"
                  + ",?" * len(PROFILE_COLS) + ",?)",
                  (g.user["id"], *[wc.enc(vals[k], f"profile.{k}|{g.user['id']}") for k in PROFILE_COLS], now()))
    return jsonify({"ok": True})


@app.put("/api/sites/<int:sid>/grants")
@login_required
def api_grant(sid):
    """Eine Angabe für eine Webseite erlauben/sperren. Wohnort: nur von oben nach unten."""
    d = request.get_json(silent=True) or {}
    field, allowed = d.get("field"), d.get("allowed")
    if field not in DATA_FIELDS or not isinstance(allowed, bool):
        return bad(515)
    with db.tx("users.db") as c:
        if not c.execute("SELECT 1 FROM sites WHERE id=? AND user_id=? AND is_wake=0", (sid, g.user["id"])).fetchone():
            return bad(509, 404)  # bei Wake selbst gibt es keine Freigaben
        have = {r["field"] for r in c.execute("SELECT field FROM grants WHERE site_id=?", (sid,))}
        if allowed:
            if DATA_PARENT.get(field) and DATA_PARENT[field] not in have:
                return bad(735)
            c.execute("INSERT OR IGNORE INTO grants(site_id,field) VALUES(?,?)", (sid, field))
            have.add(field)
        else:
            for f in [field] + DATA_CHILDREN.get(field, []):
                c.execute("DELETE FROM grants WHERE site_id=? AND field=?", (sid, f))
                have.discard(f)
    return jsonify({"ok": True, "grants": [f for f in DATA_FIELDS if f in have]})


@app.post("/api/data")
def api_data():
    """Server-zu-Server: die Webseite fragt mit dem Token aus /api/verify einzelne Angaben an.
    Jede Angabe wird einzeln beantwortet: granted (mit value) | denied | empty | unknown."""
    d = request.get_json(silent=True) or {}
    tok = d.get("token")
    req = d.get("fields") if "fields" in d else d.get("field")
    if isinstance(req, str):
        req = [req]
    if (not isinstance(tok, str) or not isinstance(req, list) or not req or len(req) > 32
            or not all(isinstance(x, str) and len(x) < 40 for x in req)):
        return bad(515, reason="bad_request")
    with db.tx("sessions.db") as c:
        t = c.execute("SELECT user_id, origin FROM data_tokens WHERE token_hash=? AND expires>?",
                      (am.sha(tok), now())).fetchone()
    if not t:
        return bad(750, 401, reason="invalid_token")
    with db.tx("users.db") as c:
        u = c.execute("SELECT username FROM users WHERE id=?", (t["user_id"],)).fetchone()
        site = c.execute("SELECT id FROM sites WHERE user_id=? AND ohash=? AND is_wake=0", (t["user_id"], t["origin"])).fetchone()
        grants = {r["field"] for r in c.execute("SELECT field FROM grants WHERE site_id=?", (site["id"],))} if site else set()
        prof = load_profile(c, t["user_id"])
    if not u:
        return bad(750, 401, reason="invalid_token")

    def allowed(f):
        while f:  # jede Stufe darüber muss auch freigegeben sein
            if f not in grants:
                return False
            f = DATA_PARENT.get(f)
        return True

    out = {}
    for f in dict.fromkeys(req):
        if f not in DATA_FIELDS:
            out[f] = {"status": "unknown"}
        elif not allowed(f):
            out[f] = {"status": "denied"}  # verrät nicht, ob die Angabe existiert
        else:
            val = {"zip": prof["zip"], "city": prof["city"]} if f == "zip_city" else prof[f]
            empty = not (prof["zip"] or prof["city"]) if f == "zip_city" else not val
            out[f] = {"status": "empty"} if empty else {"status": "granted", "value": val}
    stats.count(t["user_id"], "api")
    v11.log_access(t["user_id"], t["origin"], {f: v["status"] for f, v in out.items()})
    r = jsonify({"ok": True, "sub": f"{dec_name(u['username'])}@{DOMAIN}", "data": out})
    r.headers["Cache-Control"] = "no-store"
    return r


# ---- Thumbnails: Clients, die Wake unterstützen, liefern <origin>/icon-on-wake.png
# Wake holt das Bild serverseitig (der Browser des Nutzers kontaktiert die fremde Seite nie), prüft es streng
# (nur PNG, klein, nur öffentliche Adressen, keine Weiterleitungen) und liefert es aus dem Zwischenspeicher aus.
def _safe_socket(host, port, timeout):
    last = OSError("keine Adresse")
    for fam, typ, proto, _n, sa in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        ip = ipaddress.ip_address(sa[0].split("%")[0])
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not CFG["icon_allow_private"] and not ip.is_global:
            last = OSError("keine öffentliche Adresse")  # Schutz vor Zugriffen auf interne Dienste (SSRF)
            continue
        s = socket.socket(fam, typ, proto)
        s.settimeout(timeout)
        try:
            s.connect(sa)
            return s
        except OSError as e:
            s.close()
            last = e
    raise last


class _SafeHTTP(http.client.HTTPConnection):
    def connect(self):
        self.sock = _safe_socket(self.host, self.port, self.timeout)


class _SafeHTTPS(http.client.HTTPSConnection):
    def connect(self):
        raw = _safe_socket(self.host, self.port, self.timeout)
        try:
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


def fetch_site_icon(origin):
    """PNG-Bytes, None (kein gültiges Icon) – oder OSError bei Netzwerkproblemen.
    v6: Weiterleitungen (z. B. http -> https) werden bis zu 2x verfolgt, aber nur innerhalb derselben Domain."""
    cur, path, buf = urlsplit(origin), ICON_PATH, None
    host0 = (cur.hostname or "").lower()
    for _hop in range(3):
        https = cur.scheme == "https"
        conn = (_SafeHTTPS if https else _SafeHTTP)(cur.hostname, cur.port or (443 if https else 80), timeout=5)
        try:
            conn.request("GET", path, headers={"User-Agent": f"Wake/8 (+{ORIGIN})", "Accept": "image/png"})
            r = conn.getresponse()
            if r.status in (301, 302, 303, 307, 308):
                nxt = urlsplit(urljoin(f"{cur.scheme}://{cur.netloc}{path}", r.getheader("Location") or ""))
                if (nxt.scheme not in ("http", "https") or (nxt.hostname or "").lower() != host0
                        or nxt.username or nxt.password):
                    return None
                cur, path = nxt, (nxt.path or "/") + (f"?{nxt.query}" if nxt.query else "")
                continue
            if r.status != 200:
                return None
            deadline, buf = time.monotonic() + 8, b""
            while len(buf) <= ICON_MAX:
                chunk = r.read(8192)
                if not chunk:
                    break
                buf += chunk
                if time.monotonic() > deadline:
                    raise OSError("Zeitüberschreitung")
            break
        finally:
            conn.close()
    if buf is None or len(buf) > ICON_MAX or not buf.startswith(PNG_MAGIC) or buf[12:16] != b"IHDR":
        return None
    wd, ht = struct.unpack(">II", buf[16:24])
    return buf if 0 < wd <= 1024 and 0 < ht <= 1024 else None


def site_icon(origin):
    ttl = int(CFG["icon_ttl_hours"]) * 3600
    with db.tx("users.db") as c:
        row = c.execute("SELECT png,fetched FROM site_icons WHERE origin=?", (wc.bi("origin", origin),)).fetchone()
    if row and now() - row["fetched"] < (ttl if row["png"] else min(ttl, 3600)):
        return row["png"]
    try:
        png = fetch_site_icon(origin)
    except (OSError, ValueError, http.client.HTTPException):
        log.info("Icon von %s nicht abrufbar", origin, exc_info=True)
        png = row["png"] if row else None  # bei Netzwerkfehlern das alte Bild behalten
    with db.tx("users.db") as c:
        c.execute("INSERT OR REPLACE INTO site_icons(origin,png,fetched) VALUES(?,?,?)", (wc.bi("origin", origin), png, now()))
    return png


@app.get("/api/sites/<int:sid>/icon")
@login_required
def api_site_icon(sid):
    with db.tx("users.db") as c:
        s = c.execute("SELECT origin,is_wake FROM sites WHERE id=? AND user_id=?", (sid, g.user["id"])).fetchone()
    if not s:
        abort(404)
    if s["is_wake"]:
        return send_from_directory(BASE, "icon.png")
    png = site_icon(wc.dec(s["origin"], site_ctx(g.user["id"])))
    if not png:
        abort(404)
    return Response(png, mimetype="image/png", headers={"Cache-Control": "private, max-age=3600"})


# ============================================================ v7: Kuromi-Captcha (Easter Egg)
# Ein PasQR mit dem Namen „Kuromi“ verlangt vor dem Scannen ein Bilderrätsel: 4×4 Felder, alle mit Kuromi anklicken.
# Die Bilder liegen in captcha/ und heißen K001.png (Kuromi) oder O001.png (anderes). Es ist ein Spaß, keine Sicherheit:
# der Ablauf ist ohnehin durch die anderen Maßnahmen geschützt. Gleiche Dateinamen werden nie nach außen gegeben.
CAPTCHA_RE = re.compile(r"^[KO]\d{1,6}\.png$")
CAPTCHA_N = 16


def is_kuromi_name(name):
    return isinstance(name, str) and name.strip().casefold() == "kuromi"


def is_kuromi(m):
    return m["type"] == "pasqr" and is_kuromi_name(m["name"])


def kuromi_url():
    u = str(CFG.get("kuromi_url") or "")
    return u if u.startswith(("https://", "http://")) else DEFAULTS["kuromi_url"]


def captcha_files():
    d = os.path.join(BASE, CFG["captcha_dir"])
    try:
        names = sorted(n for n in os.listdir(d) if CAPTCHA_RE.match(n))
    except OSError:
        return [], []
    return [n for n in names if n[0] == "K"], [n for n in names if n[0] == "O"]


def captcha_range():
    k, o = captcha_files()
    return max(2, CAPTCHA_N - len(o)), min(6, len(k))  # erlaubte Anzahl Kuromi-Felder (von, bis)


def captcha_available():
    lo, hi = captcha_range()
    return lo <= hi


def captcha_needed(f, m):
    """Nur wenn genug Bilder da sind (sonst ist das Ei aus – niemand wird ausgesperrt)."""
    return is_kuromi(m) and captcha_available()


def pass_step(f):
    """Aktuellen Schritt als erledigt werten und zum nächsten gehen (Kuromi-Captcha gelöst, Support-Token)."""
    with db.tx("sessions.db") as c:
        c.execute("DELETE FROM pending_codes WHERE flow_id=?", (f["id"],))
        c.execute("UPDATE flows SET idx=idx+1, captcha=NULL WHERE id=?", (f["id"],))
    return advance(load_flow(f["id"]))


def new_captcha(f):
    k, o = captcha_files()
    lo, hi = captcha_range()
    if lo > hi:
        return None
    rnd = secrets.SystemRandom()
    nk = rnd.randint(lo, hi)
    tiles = rnd.sample(k, nk) + rnd.sample(o, CAPTCHA_N - nk)
    rnd.shuffle(tiles)
    with db.tx("sessions.db") as c:
        c.execute("UPDATE flows SET captcha=? WHERE id=?", (json.dumps(tiles), f["id"]))
    return {"n": CAPTCHA_N, "flow": f["id"]}


def captcha_step(f, d):
    """Antwort auf ein Captcha: richtig -> nächster Schritt (v8: kein Scan mehr), falsch -> neues Bild (mit Hinweis)."""
    if "picks" not in d:  # z. B. ein Scan-Wert vor dem Captcha: einfach wieder das Rätsel zeigen
        return advance(f)
    picks = d.get("picks")
    tiles = json.loads(f.get("captcha") or "[]")
    if (isinstance(picks, list) and len(tiles) == CAPTCHA_N and len(picks) <= CAPTCHA_N
            and all(type(i) is int for i in picks)):
        want = {i for i, n in enumerate(tiles) if n[0] == "K"}
        if len(set(picks)) == len(picks) and set(picks) == want:
            return pass_step(f)  # v8: richtig gelöst = Schritt bestanden, es wird nichts gescannt
    resp = advance(f)  # neues Bild
    if resp.get("state") == "step":
        resp["info"]["warn"] = 761
    return resp


@app.get("/api/captcha/<flow>/<int:i>.png")
def captcha_tile(flow, i):
    f = load_flow(flow)
    if not f or delete_flow_forbidden(f):
        abort(404)
    tiles = json.loads(f.get("captcha") or "[]")
    if not 0 <= i < len(tiles) or not CAPTCHA_RE.match(tiles[i]):
        abort(404)
    r = send_from_directory(os.path.join(BASE, CFG["captcha_dir"]), tiles[i])
    r.headers["Cache-Control"] = "no-store"
    return r


# ============================================================ v7: versteckte Nachrichten-Seiten (Easter Egg)
# config.json:  "egg_pages": {"jape": "egg.html"}       ->  /jape/ zeigt egg.html (liegt neben wake.py, wird wie die anderen
#                                                         Seiten ausgefüllt: {{DOMAIN}}, {{ORIGIN}}, {{LANG}}, {{t:1}} …)
#               "egg_pages": {"jape": "eggs/jape"}      ->  /jape/ zeigt eggs/jape/index.html (Ordner mit Bildern/CSS daneben)
# Nicht in robots.txt/sitemaps, mit noindex. Skripte sind durch die CSP gesperrt (nur Text, Bilder, CSS).
# Es werden nur .html-Dateien ausgefüllt bzw. Dateien aus dem genannten Ordner geliefert – nie config.json oder Datenbanken.
EGG_RESERVED = {"api", "ui", "static", "icons", "rss", "authorize", "icon", "robots", "sitemap", "sitemaps", "wake", "captcha"}
EGG_NAME_RE = re.compile(r"^[a-z0-9-]{1,32}$")


def egg_target(name):
    """('file', relativer Pfad) für eine einzelne .html neben wake.py, ('dir', Pfad) für einen Ordner, sonst None."""
    name = name.lower()
    val = (CFG.get("egg_pages") or {}).get(name)
    if not val or not isinstance(val, str) or not EGG_NAME_RE.match(name) or name in EGG_RESERVED:
        return None
    base = os.path.realpath(BASE)
    path = os.path.realpath(os.path.join(BASE, val))
    if not path.startswith(base + os.sep):
        return None
    if val.lower().endswith(".html"):
        return ("file", os.path.relpath(path, base)) if os.path.isfile(path) else None
    return ("dir", path) if os.path.isdir(path) else None


@app.get("/<name>/")
@app.get("/<name>/<path:f>")
def egg_page(name, f=""):
    t = egg_target(name)
    if not t:
        abort(404)
    if t[0] == "file":
        if f not in ("", "index.html"):
            abort(404)
        r = render_html(t[1])
    else:
        r = send_from_directory(t[1], f or "index.html")
    r.headers["X-Robots-Tag"] = "noindex, nofollow"
    r.headers["Cache-Control"] = "no-cache"
    return r


# ============================================================ Start
def migrate_v8():
    """v8: Spalten für Straße und Hausnummer in der Profil-Tabelle ergänzen (bei Neuinstallationen und Updates gleich)."""
    with db.tx("users.db") as c:
        have = {r[1] for r in c.execute("PRAGMA table_info(profile)")}
        if not have:
            return
        for col in ("street", "house_number"):
            if col not in have:
                c.execute(f"ALTER TABLE profile ADD COLUMN {col} TEXT")
                log.info("Datenbank: Spalte profile.%s ergänzt", col)


def add_texts():
    """v9: fehlende Beschriftungen in language.db nachtragen"""
    c = sqlite3.connect(os.path.join(BASE, "language.db"))
    with c:
        for i, de, en in ((770, "Straße", "Street"), (771, "Hausnummer", "House number")):
            c.execute("INSERT OR IGNORE INTO texts(id,de,en) VALUES(?,?,?)", (i, de, en))
            c.execute("UPDATE texts SET de=?, en=? WHERE id=? AND IFNULL(de,'')=''", (de, en, i))
    c.close()


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--unban":
        guard.unban(sys.argv[2])
        return print("Entsperrt:", sys.argv[2])
    extras.init(globals())
    v11.init(globals())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    db.init()
    migrate_v8()
    add_texts()
    v11.setup()
    from cheroot.wsgi import Server
    server = Server((CFG["listen_host"], int(CFG["port"])), app, numthreads=16)
    if TLS:
        from cheroot.ssl.builtin import BuiltinSSLAdapter
        server.ssl_adapter = BuiltinSSLAdapter(CFG["tls_cert"], CFG["tls_key"])
        autocert.watch(CFG, BASE, server.ssl_adapter)
    else:
        print("WARNUNG: kein TLS konfiguriert (tls_cert/tls_key). Passkeys, Kamera, WebUSB und NFC "
              "funktionieren im Browser nur über HTTPS (oder auf localhost).", file=sys.stderr)
    print(f"Wake läuft auf {ORIGIN}  (lauscht auf {CFG['listen_host']}:{CFG['port']})")
    try:
        server.start()
    except KeyboardInterrupt:
        server.stop()


if __name__ == "__main__":
    main()
