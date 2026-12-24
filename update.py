#!/usr/bin/env python3
"""Wake aktualisieren: gleicht version.txt mit GitHub ab. Fehlt sie lokal oder auf GitHub, passiert nichts."""
import os, tarfile, time, urllib.error, urllib.parse, urllib.request
BASE = os.path.dirname(os.path.abspath(__file__))
URL = "https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/"
KEEP = ("config.json", "gov_config.json", "version.txt")

def get(name):  # alles liegt flach in main
    with urllib.request.urlopen(URL + urllib.parse.quote(os.path.basename(name)), timeout=30) as r: return r.read()

def num(v): return tuple(int(x) for x in v.strip().lstrip("v").split("."))

def backup():
    os.makedirs(os.path.join(BASE, "backups"), mode=0o700, exist_ok=True)
    p = os.path.join(BASE, "backups", time.strftime("%Y%m%d-%H%M%S") + ".tar.gz")
    with tarfile.open(p, "w:gz") as t:
        os.chmod(p, 0o600)  # enthält Schlüssel und Datenbanken
        t.add(BASE, "wake", filter=lambda i: None if "/backups" in i.name else i)

def run():
    local = os.path.join(BASE, "version.txt")
    if not os.path.exists(local): return False
    try: new = get("version.txt").decode().strip()
    except urllib.error.HTTPError as e:
        if e.code == 404: return False
        raise
    with open(local) as f:
        if num(new) <= num(f.read()): return False
    files = {}
    for rel in get("files.txt").decode().split():
        if rel.startswith("/") or ".." in rel.split("/") or rel in KEEP or rel.endswith(".db"): continue
        files[rel] = get(rel)
        if rel.endswith(".py"): compile(files[rel], rel, "exec")  # kaputter Stand: gar nichts ändern
    backup()
    for rel, data in files.items():
        p = os.path.join(BASE, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f: f.write(data)
    with open(local, "w") as f: f.write(new + "\n")  # erst nach Erfolg
    return True

if __name__ == "__main__":
    print("Aktualisiert, bitte Wake neu starten." if run() else "Nichts zu tun.")
