#!/usr/bin/env python3
"""Wake aktualisieren: python3 update.py  (lädt den Release-Tag v<version.txt>, vorher Backup)"""
import io, os, tarfile, time, urllib.request
BASE = os.path.dirname(os.path.abspath(__file__))
REPO = "Change-Goose/wake"

def get(url):
    with urllib.request.urlopen(url, timeout=30) as r: return r.read()

def num(v): return tuple(int(x) for x in v.strip().lstrip("v").split("."))

def backup():
    os.makedirs(os.path.join(BASE, "backups"), mode=0o700, exist_ok=True)
    p = os.path.join(BASE, "backups", time.strftime("%Y%m%d-%H%M%S") + ".tar.gz")
    with tarfile.open(p, "w:gz") as t:
        os.chmod(p, 0o600)  # enthält Schlüssel und Datenbanken
        t.add(BASE, "wake", filter=lambda i: None if "/backups" in i.name else i)

def run():
    local = os.path.join(BASE, "version.txt")
    with open(local) as f: have = f.read()
    new = get(f"https://raw.githubusercontent.com/{REPO}/main/version.txt").decode().strip()
    if num(new) <= num(have): return False
    files = {}
    with tarfile.open(fileobj=io.BytesIO(get(f"https://github.com/{REPO}/archive/refs/tags/v{new}.tar.gz"))) as t:
        for m in t.getmembers():
            rel = m.name.partition("/")[2]
            if m.isfile() and rel and ".." not in rel.split("/") and rel not in ("config.json", "gov_config.json", "version.txt") and not rel.endswith(".db"):
                files[rel] = t.extractfile(m).read()
    for rel, data in files.items():
        if rel.endswith(".py"): compile(data, rel, "exec")  # kaputter Stand: gar nichts ändern
    backup()
    for rel, data in files.items():
        p = os.path.join(BASE, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f: f.write(data)
    with open(local, "w") as f: f.write(new + "\n")  # erst nach Erfolg
    return True

if __name__ == "__main__":
    print("Aktualisiert, bitte Wake neu starten." if run() else "Schon aktuell.")
