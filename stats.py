"""Wake v9 – Zähler für den Jahresrückblick 2027 (nur zählen, Auslesen kommt später)."""
import logging, os, sqlite3, time

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "jahr.db")
START = time.mktime((2027, 1, 1, 0, 0, 0, 0, 0, -1))
END = time.mktime((2028, 1, 1, 0, 0, 0, 0, 0, -1))

def _run(sql, args):
    try:  # ein Fehler beim Zählen darf nie die Anmeldung stören
        c = sqlite3.connect(PATH, timeout=5)
        with c:
            c.execute("CREATE TABLE IF NOT EXISTS counts(uid INTEGER, what TEXT, n INTEGER, PRIMARY KEY(uid, what))")
            c.execute(sql, args)
        c.close()
        os.chmod(PATH, 0o600)
    except Exception:
        logging.getLogger("wake").exception("Jahreszähler")

def count(uid, what):
    """what: login | method | site | api"""
    if START <= time.time() < END:
        _run("INSERT INTO counts VALUES(?,?,1) ON CONFLICT(uid,what) DO UPDATE SET n=n+1", (uid, what))

def forget(uid):  # Konto gelöscht
    _run("DELETE FROM counts WHERE uid=?", (uid,))
