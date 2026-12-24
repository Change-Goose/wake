#!/usr/bin/env python3
"""Wake konfigurieren (config.json und gov_config.json) in einer Textoberfläche.  Start: python3 configurate.py"""
import ast, curses, json, locale, os, re, textwrap

BASE = os.path.dirname(os.path.abspath(__file__))
FILES = {"c": "config.json", "g": "gov_config.json"}
INFO = {  # Schlüssel: (Beschriftung, Erklärung)
    "domain": ("Domain", "Adresse ohne https://. Passkeys sind an diese Domain gebunden: Ändern macht vorhandene Passkeys ungültig."),
    "public_port": ("Öffentlicher Port", "Port in der Adresse, die Nutzer aufrufen (443 = ohne Portangabe)."),
    "listen_host": ("Lauschadresse", "0.0.0.0 = alle Netzwerke, 127.0.0.1 = nur dieser Rechner."),
    "port": ("Server-Port", "Port, auf dem Wake selbst lauscht. Ports unter 1024 brauchen Sonderrechte."),
    "tls_cert": ("TLS-Zertifikat", "Pfad zur Zertifikatsdatei. Ohne TLS gehen Passkey, Kamera, USB und NFC nur auf localhost."),
    "tls_key": ("TLS-Schlüssel", "Pfad zum privaten Schlüssel des Zertifikats."),
    "auto_tls": ("Zertifikat automatisch", "Wake richtet das Zertifikat selbst ein."),
    "letsencrypt.enabled": ("Let's Encrypt", "Zertifikat von Let's Encrypt holen."),
    "letsencrypt.email": ("Let's-Encrypt-E-Mail", "Kontaktadresse für das Zertifikatskonto."),
    "letsencrypt.duckdns_token": ("DuckDNS-Token", "Token deines DuckDNS-Kontos. Geheim halten."),
    "passkey_rp_name": ("Passkey-Name", "Name, den Browser beim Anlegen eines Passkeys anzeigen."),
    "max_per_type": ("Maßnahmen je Art", "Wie viele Maßnahmen derselben Art ein Konto haben darf."),
    "list_size": ("Codes je Liste", "Anzahl der QR- bzw. Einmalcodes in einer neuen Liste."),
    "flow_ttl_seconds": ("Zeit für Anmeldung (s)", "So lange bleibt ein angefangener Anmeldevorgang gültig."),
    "session_ttl_days": ("Sitzungsdauer (Tage)", "So lange bleibt man bei Wake angemeldet."),
    "fail_limit": ("Fehlversuche je Vorgang", "Nach so vielen Fehlern bricht der Vorgang ab. 0 = kein Limit (IP-Sperren gelten trotzdem)."),
    "reserve_deleted_names": ("Gelöschte Namen sperren", "Verhindert, dass jemand den Namen eines gelöschten Kontos übernimmt."),
    "icon_ttl_hours": ("Icon-Zwischenspeicher (h)", "Wie lange Webseiten-Icons gespeichert bleiben."),
    "icon_allow_private": ("Icons aus dem Heimnetz", "Ja: auch von privaten IP-Adressen laden. Auf öffentlichen Servern besser Nein."),
    "data_token_ttl_seconds": ("Daten-Token gültig (s)", "Wie lange eine Webseite nach der Anmeldung persönliche Angaben abfragen kann."),
    "kuromi_url": ("Kuromi-Link", "Ziel des QR-Codes bei einem PasQR namens Kuromi."),
    "captcha_dir": ("Captcha-Ordner", "Ordner mit den Bildern für das Captcha."),
    "egg_pages": ("Versteckte Seiten", 'JSON, z. B. {"pfad": "ordner"}. {} = keine.'),
    "registration": ("Registrierung erlaubt", "Nein: nur noch Anmelden, Import gesperrt."),
    "alt_server": ("Alternativserver", "https://-Adresse, die bei gesperrter Registrierung angezeigt wird. Leer = keiner."),
    "matrix.homeserver": ("Matrix-Homeserver", "z. B. https://matrix.org. Leer = Matrix aus."),
    "matrix.user": ("Matrix-Konto", "Konto, das die Codes verschickt, z. B. @wake:matrix.org."),
    "matrix.password": ("Matrix-Passwort", "Passwort dieses Kontos. Geheim halten."),
    "matrix.encrypt": ("Matrix verschlüsseln", "Nachrichten Ende-zu-Ende verschlüsseln, wenn möglich."),
}
RULES = {"domain": r"[A-Za-z0-9.-]+", "alt_server": r"https://\S+", "kuromi_url": r"https?://\S+",
         "matrix.homeserver": r"https?://\S+", "matrix.user": r"@\S+:\S+", "letsencrypt.email": r"\S+@\S+\.\S+"}
SECRET = {"letsencrypt.duckdns_token", "matrix.password"}


def read(name):
    p = os.path.join(BASE, name)
    if not os.path.exists(p):
        return {}
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        raise SystemExit(f"{name}: Fehler in Zeile {e.lineno}, Spalte {e.colno}. Bitte zuerst korrigieren.")


def defaults():
    """DEFAULTS aus wake.py lesen, ohne wake.py auszuführen"""
    with open(os.path.join(BASE, "wake.py"), encoding="utf-8") as f:
        for node in ast.parse(f.read()).body:
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "DEFAULTS":
                return ast.literal_eval(node.value)
    raise SystemExit("DEFAULTS in wake.py nicht gefunden.")


def leaves(d, known, prefix=()):
    for k, v in d.items():
        if isinstance(v, dict) and k != "egg_pages" and isinstance(known.get(k, v), dict):
            yield from leaves(v, known.get(k, {}), prefix + (k,))
        else:
            yield prefix + (k,), v


def gov_fields(data):
    """Felder aus gov_config.json und den {{gov:…}}-Platzhaltern in ui/gov.html, mit Textstelle als Info"""
    found = {k: "" for k in data}
    try:
        with open(os.path.join(BASE, "ui", "gov.html"), encoding="utf-8") as f:
            for line in f:
                for k in re.findall(r"\{\{gov:([a-z0-9_]+)\}\}", line):
                    ctx = " ".join(re.sub(r"<[^>]*>|\{\{t:\d+\}\}", " ", line).split())
                    found[k] = found.get(k) or ctx
    except OSError:
        pass
    return [{"file": "g", "path": (k,), "label": k.replace("_", " ").capitalize(), "default": "",
             "info": "Rechtliches (Impressum/Datenschutz)." + (f" Stelle in gov.html: {c}" if c else "")}
            for k, c in found.items()]


def build(data):
    base = defaults()
    known = dict(leaves(base, base))
    rows = [{"head": "NORMAL – config.json"}]
    for path, default in {**known, **{p: v for p, v in leaves(data["c"], base) if p not in known}}.items():
        key = ".".join(path)
        label, info = INFO.get(key, (key, "Weitere Einstellung ohne Beschreibung."))
        rows.append({"file": "c", "path": path, "label": label, "info": info,
                     "default": default if path in known else type(default)()})
    rows.append({"head": "GOV – gov_config.json"})
    rows += gov_fields(data["g"]) or [{"head": "  (keine Felder gefunden)"}]
    return rows + [{"action": "save", "label": "[ Speichern ]"}, {"action": "quit", "label": "[ Beenden ]"}]


def get(data, f):
    d = data[f["file"]]
    for k in f["path"]:
        d = d.get(k) if isinstance(d, dict) else None
    return d


def put(data, f, value):
    d = data[f["file"]]
    for k in f["path"][:-1]:
        if not isinstance(d.get(k), dict):
            d[k] = {}
        d = d[k]
    d[f["path"][-1]] = value


def show(f, v):
    if v is None or v == "":
        v = f["default"]
    if isinstance(v, bool):
        return "Ja" if v else "Nein"
    if ".".join(f["path"]) in SECRET and v:
        return "********"
    return json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)


def parse(f, text):
    """Text -> Wert; ValueError mit Meldung. Leer = Standard."""
    key, default = ".".join(f["path"]), f["default"]
    if text.strip() == "":
        return ""
    if isinstance(default, int):
        if not text.strip().isdigit() or ("port" in key and not 0 < int(text) < 65536):
            raise ValueError("Bitte eine gültige Zahl eingeben.")
        return int(text)
    if isinstance(default, (dict, list, float)):
        try:
            v = json.loads(text)
        except json.JSONDecodeError:
            raise ValueError("Kein gültiges JSON.")
        if type(v) is not type(default):
            raise ValueError("Falsche Art von Wert.")
        return v
    if f["file"] == "c" and key in RULES and not re.fullmatch(RULES[key], text.strip()):
        raise ValueError("Ungültiges Format, siehe Info.")
    return text if key in SECRET else text.strip()


def write(name, data):
    """atomar, nur für den Besitzer lesbar; Besitzer bleibt auch bei sudo erhalten"""
    p = os.path.join(BASE, name)
    owner = os.stat(p if os.path.exists(p) else BASE)
    fd = os.open(p + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    if os.geteuid() == 0:
        os.chown(p + ".tmp", owner.st_uid, owner.st_gid)
    os.replace(p + ".tmp", p)


def out(scr, y, x, text, attr=0):
    h, w = scr.getmaxyx()
    if 0 <= y < h and x < w - 1:
        try:
            scr.addnstr(y, x, text, w - x - 1, attr)
        except curses.error:
            pass


def cursor(on):
    try:
        curses.curs_set(on)
    except curses.error:
        pass


def edit(scr, y, x, text, secret):
    """Zeileneingabe. Rückgabe (Text oder None bei Esc, Taste: enter/tab/btab)"""
    s, pos = list(text), len(text)
    cursor(1)
    while True:
        width = max(5, scr.getmaxyx()[1] - x - 2)
        off = max(0, pos - width + 1)
        view = "*" * len(s) if secret else "".join(s)
        out(scr, y, x, view[off:off + width].ljust(width), curses.A_UNDERLINE)
        try:
            scr.move(y, x + pos - off)
        except curses.error:
            pass
        k = scr.get_wch()
        if k in ("\n", "\r", curses.KEY_ENTER, "\t", curses.KEY_BTAB, curses.KEY_UP, curses.KEY_DOWN):
            cursor(0)
            nxt = "tab" if k in ("\t", curses.KEY_DOWN) else "btab" if k in (curses.KEY_BTAB, curses.KEY_UP) else "enter"
            return "".join(s), nxt
        if k == "\x1b":
            cursor(0)
            return None, "esc"
        if k in (curses.KEY_BACKSPACE, "\x7f", "\b"):
            if pos:
                pos -= 1
                del s[pos]
        elif k == curses.KEY_DC:
            del s[pos:pos + 1]
        elif k == "\x15":  # Strg+U: Feld leeren
            s, pos = [], 0
        elif k == curses.KEY_LEFT:
            pos = max(0, pos - 1)
        elif k == curses.KEY_RIGHT:
            pos = min(len(s), pos + 1)
        elif k == curses.KEY_HOME:
            pos = 0
        elif k == curses.KEY_END:
            pos = len(s)
        elif isinstance(k, str) and k.isprintable():
            s.insert(pos, k)
            pos += 1


def ui(scr, data):
    rows = build(data)
    start = json.loads(json.dumps(data))
    pick = [i for i, r in enumerate(rows) if "head" not in r]
    cur, top, msg = 0, 0, ""
    cursor(0)
    scr.keypad(True)
    while True:
        h, w = scr.getmaxyx()
        scr.erase()
        sel, space, col = pick[cur], max(1, h - 9), min(30, w // 2)
        if sel < top + 1:
            top = max(0, sel - 1)
        if sel >= top + space:
            top = sel - space + 1
        changed = {f for f in FILES if data[f] != start[f]}
        out(scr, 0, 0, "Wake konfigurieren   * = geändert, abgedunkelt = Standard", curses.A_BOLD)
        for n, i in enumerate(range(top, min(len(rows), top + space))):
            r, y, mark = rows[i], n + 2, curses.A_REVERSE if i == sel else 0
            if "head" in r:
                out(scr, y, 0, r["head"], curses.A_BOLD)
            elif "action" in r:
                out(scr, y, 2, r["label"], mark)
            else:
                v = get(data, r)
                out(scr, y, 0, ("* " if v != get(start, r) else "  ") + r["label"][:col - 3], mark)
                out(scr, y, col, show(r, v), curses.A_DIM if v in (None, "") else 0)
        r = rows[sel]
        if "info" in r:
            d = show(r, None)
            text = r["info"] + f"  [{'.'.join(r['path'])}" + (f", Standard: {d}]" if d else "]")
            out(scr, h - 7, 0, "─" * w)
            for n, line in enumerate(textwrap.wrap(text, max(20, w - 2))[:4]):
                out(scr, h - 6 + n, 1, line)
        out(scr, h - 2, 1, msg, curses.A_BOLD)
        out(scr, h - 1, 0, "Tab/↓ weiter · Shift+Tab/↑ zurück · Enter ändern · Entf Standard · s speichern · q beenden", curses.A_DIM)
        k, msg = scr.get_wch(), ""
        action = r.get("action")
        if k in ("\t", curses.KEY_DOWN):
            cur = (cur + 1) % len(pick)
        elif k in (curses.KEY_BTAB, curses.KEY_UP):
            cur = (cur - 1) % len(pick)
        elif k == curses.KEY_NPAGE:
            cur = min(len(pick) - 1, cur + space)
        elif k == curses.KEY_PPAGE:
            cur = max(0, cur - space)
        elif k == "s" or (action == "save" and k in ("\n", "\r", curses.KEY_ENTER)):
            for f in changed:
                write(FILES[f], data[f])
            start = json.loads(json.dumps(data))
            msg = "Gespeichert. Neustart nötig: sudo systemctl restart wake" if changed else "Nichts geändert."
        elif k == "q" or (action == "quit" and k in ("\n", "\r", curses.KEY_ENTER)):
            if not changed:
                return
            out(scr, h - 2, 1, "Ungespeicherte Änderungen verwerfen? (j/n)".ljust(w), curses.A_BOLD)
            if scr.get_wch() in ("j", "J"):
                return
        elif "path" in r and k == curses.KEY_DC:
            if get(data, r) not in (None, ""):
                put(data, r, "")
        elif "path" in r and k in ("\n", "\r", " ", curses.KEY_ENTER):
            v = get(data, r)
            if isinstance(r["default"], bool):
                put(data, r, not (r["default"] if v in (None, "") else v))
                continue
            if v is None:
                v = ""  # nicht gesetzt: leeres Feld, sonst würde man an den Standard anhängen
            text = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
            y, bad = sel - top + 2, False
            while True:  # Eingabe bleibt stehen, bis sie passt oder mit Esc verworfen wird
                new, key = edit(scr, y, col, text, ".".join(r["path"]) in SECRET)
                if new is None:
                    break
                if new != text or bad:
                    try:
                        put(data, r, parse(r, new))
                    except ValueError as e:
                        out(scr, h - 2, 1, str(e).ljust(w), curses.A_BOLD)
                        text, bad = new, True
                        continue
                cur = (cur + {"tab": 1, "btab": -1}.get(key, 0)) % len(pick)
                break


def main():
    data = {f: read(n) for f, n in FILES.items()}
    locale.setlocale(locale.LC_ALL, "")
    os.environ.setdefault("ESCDELAY", "25")
    try:
        curses.wrapper(ui, data)
    except KeyboardInterrupt:
        print("Abgebrochen, nicht gespeicherte Änderungen verworfen.")


if __name__ == "__main__":
    main()
