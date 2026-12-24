"""Wake – Datenbanken: language.db, users.db, sessions.db (SQLite).  v2: Migration für ältere Datenbanken.  v6: Profil, Freigaben, Daten-Token.  v7: Suchspalten für verschlüsselte Daten, Captcha-Spalten."""
import os
import sqlite3
from contextlib import contextmanager

BASE = os.path.dirname(os.path.abspath(__file__))


def _conn(name):
    c = sqlite3.connect(os.path.join(BASE, name), timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c


@contextmanager
def tx(name):
    """Transaktion: commit bei Erfolg, rollback bei Fehler."""
    c = _conn(name)
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


USERS_SQL = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE COLLATE NOCASE,
  created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS methods(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  type TEXT NOT NULL,
  name TEXT NOT NULL DEFAULT '',
  salt TEXT, hash TEXT,
  data TEXT NOT NULL DEFAULT '{}',
  created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS list_items(
  id INTEGER PRIMARY KEY,
  method_id INTEGER NOT NULL REFERENCES methods(id) ON DELETE CASCADE,
  salt TEXT NOT NULL, hash TEXT NOT NULL,
  used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sites(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  origin TEXT NOT NULL,
  is_wake INTEGER NOT NULL DEFAULT 0,
  created INTEGER NOT NULL,
  UNIQUE(user_id, origin));
CREATE TABLE IF NOT EXISTS chain(
  site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
  pos INTEGER NOT NULL,
  method_id INTEGER NOT NULL REFERENCES methods(id) ON DELETE CASCADE,
  PRIMARY KEY(site_id, pos),
  UNIQUE(site_id, method_id));
CREATE TABLE IF NOT EXISTS deleted_names(
  username TEXT PRIMARY KEY COLLATE NOCASE,
  deleted INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS support_tokens(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  token_hash TEXT NOT NULL,
  expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS site_icons(
  origin TEXT PRIMARY KEY,
  png BLOB,
  fetched INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS profile(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  first_name TEXT NOT NULL DEFAULT '', last_name TEXT NOT NULL DEFAULT '',
  email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '', matrix TEXT NOT NULL DEFAULT '',
  country TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT '',
  zip TEXT NOT NULL DEFAULT '', city TEXT NOT NULL DEFAULT '',
  updated INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS grants(
  site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
  field TEXT NOT NULL,
  PRIMARY KEY(site_id, field));
"""

SESSIONS_SQL = """
CREATE TABLE IF NOT EXISTS sessions(
  token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS flows(
  id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, site_id INTEGER NOT NULL,
  steps TEXT NOT NULL, idx INTEGER NOT NULL DEFAULT 0,
  return_uri TEXT, state TEXT, fails INTEGER NOT NULL DEFAULT 0,
  challenge TEXT, expires INTEGER NOT NULL, last_send INTEGER NOT NULL DEFAULT 0,
  purpose TEXT NOT NULL DEFAULT 'login');
CREATE TABLE IF NOT EXISTS pending_codes(
  flow_id TEXT PRIMARY KEY, method_id INTEGER NOT NULL, code TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS auth_codes(
  code_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, return_uri TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS enroll(
  token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, kind TEXT NOT NULL,
  data TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS data_tokens(
  token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, origin TEXT NOT NULL, expires INTEGER NOT NULL);
"""


def _add_column(c, table, col, ddl):
    """Spalte nachrüsten, falls die Datenbank noch von einer älteren Version stammt."""
    if col not in [r["name"] for r in c.execute(f"PRAGMA table_info({table})")]:
        c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def init_schema():
    """Tabellen und Spalten anlegen/nachrüsten (ohne Texte, ohne Prüfung auf unverschlüsselte Altdaten)."""
    with tx("users.db") as c:
        c.executescript(USERS_SQL)
        # v7: Nutzernamen und Webseiten stehen verschlüsselt in der Datenbank; gesucht wird über diese Such-Hashes
        _add_column(c, "users", "uhash", "TEXT")
        _add_column(c, "sites", "ohash", "TEXT")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_uhash ON users(uhash)")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS sites_user_ohash ON sites(user_id, ohash)")
    with tx("sessions.db") as c:
        c.executescript(SESSIONS_SQL)
        _add_column(c, "flows", "purpose", "TEXT NOT NULL DEFAULT 'login'")  # v2: 'login' | 'delete'
        _add_column(c, "flows", "captcha", "TEXT")                           # v7: Kuromi-Captcha (Bilddateien der 16 Felder)
        _add_column(c, "flows", "captcha_ok", "INTEGER NOT NULL DEFAULT -1")  # v7: Schritt, für den das Captcha gelöst ist


PROFILE_COLS = ["first_name", "last_name", "email", "phone", "matrix", "country", "state", "zip", "city"]


def legacy_count():
    """Wie viele Werte liegen noch unverschlüsselt in den Datenbanken? (0 = Migration fertig)"""
    n = 0
    notenc = lambda col: f"({col} IS NULL OR {col} NOT LIKE 'v1:%')"
    with tx("users.db") as c:
        q = lambda sql: c.execute(sql).fetchone()[0]
        n += q(f"SELECT COUNT(*) FROM users WHERE uhash IS NULL OR {notenc('username')}")
        n += q(f"SELECT COUNT(*) FROM sites WHERE ohash IS NULL OR {notenc('origin')}")
        n += q(f"SELECT COUNT(*) FROM methods WHERE {notenc('data')} OR (salt IS NOT NULL AND {notenc('salt')}) "
               f"OR (hash IS NOT NULL AND type!='rss' AND {notenc('hash')})")
        n += q(f"SELECT COUNT(*) FROM list_items WHERE {notenc('salt')} OR {notenc('hash')}")
        n += q("SELECT COUNT(*) FROM profile WHERE " + " OR ".join(notenc(col) for col in PROFILE_COLS))
        n += q("SELECT COUNT(*) FROM deleted_names WHERE length(username)!=64")
        n += q("SELECT COUNT(*) FROM site_icons WHERE length(origin)!=64")
    with tx("sessions.db") as c:  # kurzlebige Vorgänge (Minuten): Geheimnisse und Webseiten nur verschlüsselt
        q = lambda sql: c.execute(sql).fetchone()[0]
        n += q(f"SELECT COUNT(*) FROM enroll WHERE {notenc('data')}")
        n += q(f"SELECT COUNT(*) FROM pending_codes WHERE {notenc('code')}")
        n += q("SELECT COUNT(*) FROM flows WHERE (return_uri IS NOT NULL AND return_uri NOT LIKE 'v1:%') "
               "OR (state IS NOT NULL AND state NOT LIKE 'v1:%')")
        n += q(f"SELECT COUNT(*) FROM auth_codes WHERE {notenc('return_uri')}")
        n += q("SELECT COUNT(*) FROM data_tokens WHERE length(origin)!=64")
    p = os.path.join(BASE, "bans.db")
    if os.path.exists(p):
        b = sqlite3.connect(p)
        try:
            n += b.execute("SELECT COUNT(*) FROM bans WHERE length(ip)!=64").fetchone()[0]
        except sqlite3.Error:
            pass  # Tabelle gibt es erst nach der ersten Sperre
        finally:
            b.close()
    return n


def init():
    init_schema()
    left = legacy_count()
    if left:
        raise SystemExit(f"FEHLER: {left} Werte in den Datenbanken sind noch unverschlüsselt.\n"
                         "Erst den Dienst stoppen und  python3 encrypt_existing.py  ausführen, dann wieder starten.")
    if not os.path.exists(os.path.join(BASE, "language.db")):
        import language_seed
        language_seed.build()
    import language_v2  # v2: neue Texte ergänzen (fehlende IDs, ändert nichts Vorhandenes)
    language_v2.apply()
    import language_v5  # v5: Texte für den Support-Token
    language_v5.apply()
    import language_v6  # v6: Texte für persönliche Daten, Freigaben, Matrix-Hinweis
    language_v6.apply()
    import language_v7  # v7: Texte für das Kuromi-Captcha
    language_v7.apply()
