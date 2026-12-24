#!/usr/bin/env python3
"""python3 news.py "Text"  – Update-Info veröffentlichen (RSS sofort, Matrix durch den laufenden Wake-Dienst)."""
import json, os, sys, time
P = os.path.join(os.path.dirname(os.path.abspath(__file__)), "news.json")
def load():
    try:
        with open(P, encoding="utf-8") as f: return json.load(f)
    except FileNotFoundError: return []
def save(x):
    with open(P + ".tmp", "w", encoding="utf-8") as f: json.dump(x, f, ensure_ascii=False)
    os.replace(P + ".tmp", P)
if __name__ == "__main__":
    if len(sys.argv) != 2: sys.exit(__doc__)
    save(load() + [{"time": time.time(), "text": sys.argv[1], "sent": False}])
