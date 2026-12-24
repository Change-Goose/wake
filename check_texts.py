"""Prüft, dass jede im Code verwendete Textnummer in language.db existiert (und beide Sprachen gefüllt sind)."""
import glob, os, re, sqlite3, sys
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
db = sqlite3.connect(os.path.join(BASE, "language.db"))
rows = {r[0]: r[1:] for r in db.execute("SELECT id, de, en FROM texts")}
used = {}
def add(i, where): used.setdefault(int(i), set()).add(where)
for p in glob.glob(BASE + "/**/*.html", recursive=True):
    for m in re.finditer(r"\{\{t:(\d+)\}\}", open(p, encoding="utf-8").read()): add(m[1], os.path.relpath(p, BASE))
for p in glob.glob(BASE + "/static/*.js"):
    if p.endswith("jsQR.js"): continue
    s = open(p, encoding="utf-8").read()
    for m in re.finditer(r"\bt\((\d{1,3})\b", s): add(m[1], os.path.relpath(p, BASE))
    for m in re.finditer(r"\b(?:TITLE\s*=\s*\{)([^}]*)\}", s):
        for n in re.findall(r"\d{3}", m[1]): add(n, "TITLE"); add(int(n) + 1, "TITLE+1")
    for m in re.finditer(r"\bDATA_LABEL\s*=\s*\{([^}]*)\}", s):
        for n in re.findall(r"\d{3}", m[1]): add(n, "DATA_LABEL")
for p in glob.glob(BASE + "/*.py"):
    if p.endswith("language_seed.py"): continue
    s = open(p, encoding="utf-8").read()
    for m in re.finditer(r"(?:bad|flow_err)\((\d{3})|\"error\":\s*(\d{3})|warn\"\]\s*=\s*(\d{3})|return\s+(5\d\d)\b|\b(5\d\d)\s*,\s*\"fatal\"", s):
        add(next(g for g in m.groups() if g), os.path.basename(p))
missing = sorted(i for i in used if i not in rows)
empty = sorted(i for i in used if i in rows and not all(rows[i]))
unused = sorted(set(rows) - set(used))
print(f"{len(used)} Nummern im Code benutzt, {len(rows)} in language.db")
if missing: print("FEHLT in language.db:", [(i, sorted(used[i])) for i in missing]); sys.exit(1)
if empty: print("LEER in einer Sprache:", empty); sys.exit(1)
print("ungenutzt (ok, nur zur Info):", unused)
