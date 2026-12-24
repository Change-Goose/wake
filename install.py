#!/usr/bin/env python3
"""Wake einrichten. Eine Frage pro Schritt, < = zurück. Vorhandene Werte in config.json bleiben."""
import json, os, re, subprocess, sys
BASE = os.path.dirname(os.path.abspath(__file__))
CONF, DRAFT = os.path.join(BASE, "config.json"), os.path.join(BASE, "install_state.json")
yes = lambda v: {"j": True, "n": False}[v.lower()]
def port(v):
    if not 0 < int(v) < 65536: raise ValueError
    return int(v)
def match(rx):
    def f(v):
        if not re.fullmatch(rx, v): raise ValueError
        return v
    return f
STEPS = [("domain", "Domain (ohne https://)", "localhost", match(r"[A-Za-z0-9.-]+")),
         ("port", "Port, auf dem Wake lauscht", "8443", port),
         ("public_port", "Öffentlicher Port", "443", port),
         ("registration", "Registrierung erlauben? (j/n)", "j", yes),
         ("alt_server", "Alternativserver (https://…, - für keinen)", "-", match(r"-|https://\S+")),
         ("auto_update", "Automatisch aktualisieren? (j/n)", "n", yes)]

def load(p):
    if not os.path.exists(p): return {}
    with open(p, encoding="utf-8") as f: return json.load(f)

def save(p, d):
    with open(p, "w", encoding="utf-8") as f:
        os.chmod(p, 0o600)
        json.dump(d, f, indent=2, ensure_ascii=False)

def main():
    old, new, i = load(CONF), load(DRAFT), 0
    todo = [s for s in STEPS if s[0] not in old]
    while i < len(todo):
        key, q, default, check = todo[i]
        cur = new.get(key)
        v = input(f"[{i+1}/{len(todo)}] {q} [{default if cur is None else cur}]: ").strip()
        if v == "<": i = max(0, i - 1); continue
        if not v and cur is not None: i += 1; continue
        try: x = check(v or default)
        except (ValueError, KeyError): print("Ungültig."); continue
        new[key] = "" if x == "-" else x
        save(DRAFT, new); i += 1
    print("Übersicht:", json.dumps(new, indent=2, ensure_ascii=False) if new else "config.json ist schon vollständig.")
    if input("Speichern? (j/n) ").lower() != "j": return
    save(CONF, {**new, **old})
    if os.path.exists(DRAFT): os.remove(DRAFT)
    if input("Python-Pakete installieren? (j/n) ").lower() == "j":
        subprocess.call([sys.executable, "-m", "pip", "install", "-r", os.path.join(BASE, "requirements.txt")])
    print("Fertig. Start: python3 wake.py")

if __name__ == "__main__":
    main()
