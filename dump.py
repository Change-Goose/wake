#!/usr/bin/env python3
"""Alle Wake-Datenbanken entschlüsselt im Terminal ausgeben. Im Wake-Ordner als Dienst-Nutzer starten: python3 dump.py"""
import glob, json, os, sqlite3
import wake

W = wake
CTX = {("users", "username"): lambda r: "users.username",
       ("sites", "origin"): lambda r: W.site_ctx(r["user_id"])}
for col in ("salt", "hash", "data"):
    CTX["methods", col] = lambda r, c=col: f"methods.{c}|{r['user_id']}"
for col in ("salt", "hash"):
    CTX["list_items", col] = lambda r, c=col: f"list_items.{c}|{r['method_id']}"
for col in W.PROFILE_COLS:
    CTX["profile", col] = lambda r, c=col: f"profile.{c}|{r['user_id']}"

def show(table, col, row):
    v = row[col]
    if v is not None and (table, col) in CTX and not (col == "hash" and table == "methods" and row["type"] == "rss"):
        try:
            v = W.wc.dec(v, CTX[table, col](row))
        except Exception:
            return "<nicht entschlüsselbar>"
    if table == "methods" and col == "data":
        try:
            d = json.loads(v)
            if "secret" in d: d["secret"] = "<verborgen>"  # TOTP-Schlüssel wäre Klartext
            return d
        except Exception:
            return "<verborgen>"
    return v.hex() if isinstance(v, bytes) else v

for path in sorted(glob.glob(os.path.join(W.BASE, "**", "*.db"), recursive=True)):
    if path.endswith("language.db"): continue  # nur Oberflächentexte
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    for (table,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        print(f"\n=== {os.path.basename(path)} / {table} ===")
        for row in c.execute(f'SELECT * FROM "{table}"'):
            print(json.dumps({k: show(table, k, row) for k in row.keys()}, ensure_ascii=False, default=str))
    c.close()
