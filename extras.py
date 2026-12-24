"""Wake v9 – Export/Import und Update-Infos. init() bekommt die Namen aus wake.py."""
import glob, json, os, re, secrets, threading, time
from email.utils import formatdate
from html import escape
import news
W, tokens = None, {}

def export_ready(uid):
    t = secrets.token_urlsafe(24); tokens[t] = (uid, time.time() + 60)
    return {"state": "done", "ok": True, "redirect": "/api/account/export?t=" + t}

def build(uid):
    wc = W.wc
    with W.db.tx("users.db") as c:
        u = c.execute("SELECT username FROM users WHERE id=?", (uid,)).fetchone()
        ms = [W.dec_method(r) for r in c.execute("SELECT * FROM methods WHERE user_id=?", (uid,)).fetchall()]
        for m in ms:
            m["items"] = [[wc.dec(i["salt"], f"list_items.salt|{m['id']}"), wc.dec(i["hash"], f"list_items.hash|{m['id']}")]
                          for i in c.execute("SELECT * FROM list_items WHERE method_id=? AND used=0", (m["id"],)).fetchall()]
        sites = [{"is_wake": s["is_wake"], "origin": wc.dec(s["origin"], W.site_ctx(uid)), "chain": W.chain_ids(c, s["id"]),
                  "grants": [g["field"] for g in c.execute("SELECT field FROM grants WHERE site_id=?", (s["id"],)).fetchall()]}
                 for s in c.execute("SELECT * FROM sites WHERE user_id=?", (uid,)).fetchall()]
        return {"wake": 9, "domain": W.DOMAIN, "username": W.dec_name(u["username"]), "profile": W.load_profile(c, uid),
                "methods": [{k: m[k] for k in ("id", "type", "name", "salt", "hash", "data", "items")} for m in ms], "sites": sites}

def restore(d, new_name=""):
    if not W.CFG["registration"]: raise ValueError("Kein Registrieren, nur anmelden")
    wc, name = W.wc, new_name or str(d["username"])
    vals, code, _ = W.clean_profile(d["profile"])
    if d["wake"] != 9 or code or not W.USER_RE.match(name): raise ValueError("Datei ungültig")
    ms = [m for m in d["methods"] if m["type"] in W.am.TYPES and (m["type"] != "passkey" or d["domain"] == W.DOMAIN)]
    keep = {m["id"] for m in ms}
    wake = next(s for s in d["sites"] if s["is_wake"])
    if wake["chain"] and not keep & set(wake["chain"]): raise ValueError("Nur Passkeys im Ablauf – Konto wäre ungeschützt")
    with W.db.tx("users.db") as c:
        if (c.execute("SELECT 1 FROM users WHERE uhash=?", (W.uhash(name),)).fetchone()
                or c.execute("SELECT 1 FROM deleted_names WHERE username=?", (W.uhash(name),)).fetchone()):
            raise ValueError("Name ist vergeben oder gesperrt")
        uid = c.execute("INSERT INTO users(username,created,uhash) VALUES(?,?,?)", (W.enc_name(name), W.now(), W.uhash(name))).lastrowid
        ids = {}
        for m in ms:
            t = m["type"]
            es = wc.enc(m["salt"], f"methods.salt|{uid}") if m["salt"] is not None else None
            eh = m["hash"] if m["hash"] is None or t == "rss" else wc.enc(m["hash"], f"methods.hash|{uid}")
            mid = ids[m["id"]] = c.execute("INSERT INTO methods(user_id,type,name,salt,hash,data,created) VALUES(?,?,?,?,?,?,?)",
                (uid, t, str(m["name"] or "")[:40], es, eh, wc.enc(m["data"], f"methods.data|{uid}"), W.now())).lastrowid
            for salt, h in m["items"]:
                c.execute("INSERT INTO list_items(method_id,salt,hash) VALUES(?,?,?)",
                          (mid, wc.enc(salt, f"list_items.salt|{mid}"), wc.enc(h, f"list_items.hash|{mid}")))
        for s in d["sites"]:
            o = "wake" if s["is_wake"] else W.valid_return(s["origin"])
            if not o: continue
            sid = c.execute("INSERT INTO sites(user_id,origin,is_wake,created,ohash) VALUES(?,?,?,?,?)",
                (uid, wc.enc(o, W.site_ctx(uid)), int(bool(s["is_wake"])), W.now(), wc.bi("origin", o))).lastrowid
            for pos, mid in enumerate(x for x in s["chain"] if x in ids):
                c.execute("INSERT INTO chain(site_id,pos,method_id) VALUES(?,?,?)", (sid, pos, ids[mid]))
            for f in s["grants"]:
                if f in W.DATA_FIELDS: c.execute("INSERT OR IGNORE INTO grants(site_id,field) VALUES(?,?)", (sid, f))
        cols = W.PROFILE_COLS
        c.execute(f"INSERT INTO profile(user_id,{','.join(cols)},updated) VALUES(?{',?' * len(cols)},?)",
                  (uid, *[wc.enc(vals[k], f"profile.{k}|{uid}") for k in cols], W.now()))
    W.v11.save_birth(uid, d["profile"].get("birth_date", ""))
    return len(d["methods"]) - len(ms)

def changelogs():
    """alle .md aus changelogs/, höchste Version zuerst (v10 vor v9)"""
    files = glob.glob(os.path.join(W.BASE, "changelogs", "*.md"))
    files.sort(key=lambda p: [int(n) for n in re.findall(r"\d+", os.path.basename(p))], reverse=True)
    out = []
    for p in files:
        with open(p, encoding="utf-8") as f: out.append({"name": os.path.basename(p), "text": f.read().strip()})
    return out

def queue_changelog():
    logs, items = changelogs(), news.load()
    if logs and not any(i.get("file") == logs[0]["name"] for i in items):
        news.save(items + [{"time": time.time(), "text": logs[0]["text"], "file": logs[0]["name"], "sent": False}])

def send_news():
    while True:
        try:
            queue_changelog()
            items = news.load()
            ready = W.matrix_out.available(W.CFG["matrix"])
            for n in [x for x in items if not x["sent"] and ready]:
                to = set()
                with W.db.tx("users.db") as c:
                    for u in c.execute("SELECT id FROM users").fetchall():
                        to.add(W.load_profile(c, u["id"])["matrix"])
                    for r in c.execute("SELECT * FROM methods WHERE type='matrix'").fetchall():
                        to.add(json.loads(W.dec_method(r)["data"])["mxid"])
                n["sent"] = True; news.save(items)
                for mxid in filter(None, to):
                    try: W.matrix_out.send_code(W.CFG["matrix"], mxid, "Wake-Update: " + n["text"])
                    except Exception: W.log.exception("news an Matrix")
        except Exception: W.log.exception("news")
        time.sleep(60)

def init(ns):
    global W
    W = type("W", (), {})()
    W.__dict__.update(ns)
    app, rq = W.app, W.request

    @app.post("/api/account/export/start")
    @W.login_required
    def export_start():
        uid, fid = W.g.user["id"], secrets.token_urlsafe(24)
        with W.db.tx("users.db") as c:
            w = c.execute("SELECT id FROM sites WHERE user_id=? AND is_wake=1", (uid,)).fetchone()
            steps = W.chain_ids(c, w["id"])
        with W.db.tx("sessions.db") as c:
            c.execute("INSERT INTO flows(id,user_id,site_id,steps,idx,return_uri,state,expires,purpose) VALUES(?,?,?,?,0,NULL,NULL,?,'export')",
                      (fid, uid, w["id"], json.dumps(steps), W.now() + W.CFG["flow_ttl_seconds"]))
        return W.finish(W.advance(W.load_flow(fid)))

    @app.get("/api/account/export")
    @W.login_required
    def export_file():
        uid, until = tokens.pop(rq.args.get("t", ""), (None, 0))
        if uid != W.g.user["id"] or until < time.time(): return W.bad(504, 403)
        return W.Response(json.dumps(build(uid), indent=1), mimetype="application/json",
                          headers={"Content-Disposition": "attachment; filename=wake-konto.json", "Cache-Control": "no-store"})

    @app.post("/api/account/import")
    def import_account():
        try: return W.jsonify({"ok": True, "skipped": restore(rq.get_json()["data"], str(rq.get_json().get("username") or "").strip())})
        except ValueError as e: return W.jsonify({"ok": False, "message": str(e)}), 400
        except Exception:
            W.log.info("import", exc_info=True)
            return W.jsonify({"ok": False, "message": "Datei ungültig"}), 400

    @app.get("/api/changelogs")
    def api_changelogs():
        return W.jsonify({"ok": True, "items": changelogs()})

    @app.get("/news.rss")
    def news_rss():
        x = "".join(f"<item><title>{escape(n['text'].splitlines()[0].lstrip('# ') if n['text'] else 'Update')}</title><description>{escape(n['text'])}</description><guid isPermaLink='false'>{n['time']}</guid>"
                    f"<pubDate>{formatdate(n['time'])}</pubDate></item>" for n in reversed(news.load()))
        return W.Response(f"<?xml version='1.0' encoding='utf-8'?><rss version='2.0'><channel><title>Wake Updates</title><link>{W.ORIGIN}</link><description>Wake Updates</description>{x}</channel></rss>",
                          mimetype="application/rss+xml")

    threading.Thread(target=send_news, daemon=True).start()
