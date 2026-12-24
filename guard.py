"""Brute-Force-Schutz: Fehlversuche pro IP (IPv6: /64), Stufensperren in bans.db."""
import ipaddress, os, sqlite3, threading, time
import wakecrypt
from collections import defaultdict
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bans.db")
DAY = 86400
STEPS = {5: 3600, 10: 50 * 3600, 15: 30 * DAY, 20: 180 * DAY, 25: -1}  # -1 = für immer
_locks = defaultdict(threading.Lock)

def key(ip):
    a = ipaddress.ip_address(ip.split("%")[0])
    if a.version == 6:
        if a.ipv4_mapped:
            return str(a.ipv4_mapped)
        return str(ipaddress.ip_network(f"{a}/64", strict=False))
    return str(a)

def _k(ip):
    """v7: IPs stehen nur als Such-Hash in bans.db (Entsperren per --unban <ip> funktioniert weiter)."""
    return wakecrypt.bi("ip", key(ip))


def _run(sql, args=()):
    c = sqlite3.connect(DB, timeout=10)
    try:
        with c:
            c.execute("CREATE TABLE IF NOT EXISTS bans(ip TEXT PRIMARY KEY, fails INTEGER, until INTEGER)")
            return c.execute(sql, args).fetchone()
    finally:
        c.close()

def lock(ip):
    return _locks[key(ip)]  # verhindert paralleles Durchprobieren

def blocked(ip):
    r = _run("SELECT until FROM bans WHERE ip=?", (_k(ip),))
    return bool(r) and (r[0] == -1 or r[0] > time.time())

def fail(ip):
    r = _run("SELECT fails, until FROM bans WHERE ip=?", (_k(ip),))
    n, until = (r[0] + 1, r[1]) if r else (1, 0)
    if n >= 25:
        until = -1
    elif n in STEPS:
        until = int(time.time()) + STEPS[n]
    _run("INSERT OR REPLACE INTO bans VALUES(?,?,?)", (_k(ip), n, until))

def unban(ip):
    if ip == "all":
        _run("DELETE FROM bans")
    else:
        _run("DELETE FROM bans WHERE ip=?", (_k(ip),))
