#!/usr/bin/env python3
"""Wake v7 – verschlüsselt alle bisher unverschlüsselten Daten (einmalig, vor dem ersten Start von v7).

  1. Dienst stoppen:            sudo systemctl stop wake.service
  2. Probelauf (ändert nichts):  python3 encrypt_existing.py --dry-run
  3. Echter Lauf:                python3 encrypt_existing.py
  4. Danach wake.py starten. Schlüssel (secrets/wake.key) getrennt von der Datenbank sichern!

Das Skript legt vorher eine Sicherung an (ENTHÄLT KLARTEXT – nach erfolgreichem Test von Hand löschen), verschlüsselt alles in
einer Transaktion je Datenbank, prüft jeden Wert durch Entschlüsseln und räumt mit VACUUM auf. Es lässt sich gefahrlos
mehrfach ausführen: schon verschlüsselte Werte bleiben unberührt.

Was verschlüsselt wird:   Nutzernamen (+ Such-Hash), Webseiten (+ Such-Hash), Hashes/Salze und Daten der Maßnahmen,
                          Listen-Codes, persönliche Daten, laufende Einmalcodes, IP-Sperren (nur noch als Hash).
Was bleibt im Klartext:   die Namen der Maßnahmen, Zeitstempel, Zähler, Typen.
"""
import argparse
import datetime
import os
import shutil
import sqlite3
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ("users.db", "sessions.db", "bans.db")


def main():
    ap = argparse.ArgumentParser(description="Wake v7: vorhandene Daten verschlüsseln")
    ap.add_argument("--dry-run", action="store_true", help="Probelauf an Kopien, die echten Dateien bleiben unberührt")
    args = ap.parse_args()

    work = HERE
    if args.dry_run:  # alles an Kopien und mit Wegwerf-Schlüssel durchspielen
        work = tempfile.mkdtemp(prefix="wake-dryrun-")
        for n in FILES:
            src = os.path.join(HERE, n)
            if os.path.exists(src):
                shutil.copy2(src, os.path.join(work, n))
        os.environ["WAKE_KEY_FILE"] = os.path.join(work, "secrets", "wake.key")
    import wakecrypt as wc
    import db
    wc.BASE = db.BASE = work
    wc.ensure_key()

    bak = None
    if not args.dry_run:
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        bak = os.path.join(HERE, f"backup-vor-verschluesselung-{stamp}")
        os.makedirs(bak, mode=0o700)
        for n in FILES:
            src = os.path.join(HERE, n)
            if os.path.exists(src):
                s, d = sqlite3.connect(src), sqlite3.connect(os.path.join(bak, n))
                s.backup(d); d.close(); s.close()
        print(f"Sicherung (mit Klartext!): {bak}")

    db.init_schema()
    before = db.legacy_count()
    print(f"Unverschlüsselte Werte vorher: {before}")
    if not before and not args.dry_run:  # nichts zu tun: die eben angelegte Sicherung wäre nur Ballast
        shutil.rmtree(bak, ignore_errors=True)
        print("Sicherung wieder entfernt (es gab nichts zu verschlüsseln).")
    done = {}

    def count(k):
        done[k + " verschlüsselt"] = done.get(k + " verschlüsselt", 0) + 1

    def enc_if(v, ctx):
        return v if wc.is_enc(v) else wc.enc(v, ctx)

    # ------------------------------------------------------------ users.db
    with db.tx("users.db") as c:
        for r in c.execute("SELECT id, username, uhash FROM users").fetchall():
            name = wc.dec(r["username"], "users.username") if wc.is_enc(r["username"]) else r["username"]
            c.execute("UPDATE users SET username=?, uhash=? WHERE id=?",
                      (enc_if(r["username"], "users.username"), wc.bi("user", name.lower()), r["id"]))
            if not wc.is_enc(r["username"]) or r["uhash"] is None:
                count("Nutzer")
        for r in c.execute("SELECT id, user_id, origin, ohash FROM sites").fetchall():
            ctx = f"sites.origin|{r['user_id']}"
            origin = wc.dec(r["origin"], ctx) if wc.is_enc(r["origin"]) else r["origin"]
            c.execute("UPDATE sites SET origin=?, ohash=? WHERE id=?", (enc_if(r["origin"], ctx), wc.bi("origin", origin), r["id"]))
            if not wc.is_enc(r["origin"]) or r["ohash"] is None:
                count("Webseiten")
        for r in c.execute("SELECT id, user_id, type, salt, hash, data FROM methods").fetchall():
            uid, new = r["user_id"], {}
            if r["salt"] is not None and not wc.is_enc(r["salt"]):
                new["salt"] = wc.enc(r["salt"], f"methods.salt|{uid}")
            if r["hash"] is not None and r["type"] != "rss" and not wc.is_enc(r["hash"]):
                new["hash"] = wc.enc(r["hash"], f"methods.hash|{uid}")
            if not wc.is_enc(r["data"]):
                new["data"] = wc.enc(r["data"] or "{}", f"methods.data|{uid}")
            if new:
                c.execute("UPDATE methods SET " + ",".join(f"{k}=?" for k in new) + " WHERE id=?", (*new.values(), r["id"]))
                count("Maßnahmen")
        for r in c.execute("SELECT id, method_id, salt, hash FROM list_items").fetchall():
            if not (wc.is_enc(r["salt"]) and wc.is_enc(r["hash"])):
                c.execute("UPDATE list_items SET salt=?, hash=? WHERE id=?",
                          (enc_if(r["salt"], f"list_items.salt|{r['method_id']}"),
                           enc_if(r["hash"], f"list_items.hash|{r['method_id']}"), r["id"]))
                count("Listen-Codes")
        for r in c.execute("SELECT * FROM profile").fetchall():
            if not all(wc.is_enc(r[k]) for k in db.PROFILE_COLS):
                c.execute("UPDATE profile SET " + ",".join(f"{k}=?" for k in db.PROFILE_COLS) + " WHERE user_id=?",
                          (*[enc_if(r[k], f"profile.{k}|{r['user_id']}") for k in db.PROFILE_COLS], r["user_id"]))
                count("Profile")
        for r in c.execute("SELECT username, deleted FROM deleted_names").fetchall():
            if not wc.is_bi(r["username"]):
                c.execute("DELETE FROM deleted_names WHERE username=?", (r["username"],))
                c.execute("INSERT OR REPLACE INTO deleted_names(username,deleted) VALUES(?,?)",
                          (wc.bi("user", r["username"].lower()), r["deleted"]))
                count("gesperrte Namen")
        for r in c.execute("SELECT origin, png, fetched FROM site_icons").fetchall():
            if not wc.is_bi(r["origin"]):
                c.execute("DELETE FROM site_icons WHERE origin=?", (r["origin"],))
                c.execute("INSERT OR REPLACE INTO site_icons(origin,png,fetched) VALUES(?,?,?)",
                          (wc.bi("origin", r["origin"]), r["png"], r["fetched"]))
                count("Thumbnails")
    # ------------------------------------------------------------ sessions.db: kurzlebige Vorgänge (Minuten) werden verworfen
    # (laufende Anmeldungen, Einmalcodes, Daten-Token, Anlege-Vorgänge). Wer gerade mitten in einer Anmeldung war, startet neu.
    # Die Sitzungen (angemeldete Browser) bleiben bestehen.
    with db.tx("sessions.db") as c:
        old = 0
        for table in ("flows", "pending_codes", "auth_codes", "data_tokens", "enroll"):
            old += c.execute(f"DELETE FROM {table} WHERE " + {
                "flows": "(return_uri IS NOT NULL AND return_uri NOT LIKE 'v1:%') OR (state IS NOT NULL AND state NOT LIKE 'v1:%')",
                "pending_codes": "code NOT LIKE 'v1:%'", "auth_codes": "return_uri NOT LIKE 'v1:%'",
                "data_tokens": "length(origin)!=64", "enroll": "data NOT LIKE 'v1:%'"}[table]).rowcount
        if old:
            done["kurzlebige Vorgänge verworfen"] = old
    # ------------------------------------------------------------ bans.db
    p = os.path.join(work, "bans.db")
    if os.path.exists(p):
        b = sqlite3.connect(p)
        try:
            with b:
                for ip, fails, until in b.execute("SELECT ip, fails, until FROM bans").fetchall():
                    if not wc.is_bi(ip):
                        b.execute("DELETE FROM bans WHERE ip=?", (ip,))
                        b.execute("INSERT OR REPLACE INTO bans VALUES(?,?,?)", (wc.bi("ip", ip), fails, until))
                        count("IP-Sperren")
        except sqlite3.Error:
            pass  # noch keine Sperren
        finally:
            b.close()

    # ------------------------------------------------------------ Prüfung: alles wieder entschlüsselbar?
    left = db.legacy_count()
    checked = 0
    with db.tx("users.db") as c:
        for r in c.execute("SELECT username FROM users"):
            wc.dec(r["username"], "users.username"); checked += 1
        for r in c.execute("SELECT user_id, origin FROM sites"):
            wc.dec(r["origin"], f"sites.origin|{r['user_id']}"); checked += 1
        for r in c.execute("SELECT user_id, type, salt, hash, data FROM methods"):
            uid = r["user_id"]
            wc.dec(r["data"], f"methods.data|{uid}"); checked += 1
            for col in ("salt", "hash"):
                if r[col] is not None and not (col == "hash" and r["type"] == "rss"):
                    wc.dec(r[col], f"methods.{col}|{uid}"); checked += 1
        for r in c.execute("SELECT method_id, salt, hash FROM list_items"):
            wc.dec(r["salt"], f"list_items.salt|{r['method_id']}"); wc.dec(r["hash"], f"list_items.hash|{r['method_id']}"); checked += 2
        for r in c.execute("SELECT * FROM profile"):
            for k in db.PROFILE_COLS:
                wc.dec(r[k], f"profile.{k}|{r['user_id']}"); checked += 1
    if left:
        sys.exit(f"FEHLER: {left} Werte sind noch unverschlüsselt – nichts wurde freigegeben, Sicherung liegt bereit.")

    # ------------------------------------------------------------ Aufräumen: alte Klartext-Reste aus dem Freispeicher
    for n in FILES:
        pth = os.path.join(work, n)
        if os.path.exists(pth):
            v = sqlite3.connect(pth, isolation_level=None)
            v.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            v.execute("VACUUM")
            v.close()

    print("\nErgebnis:")
    for k, v in sorted(done.items()):
        print(f"  {v:5d}  {k}")
    if not done:
        print("  (nichts zu tun – war schon alles verschlüsselt)")
    print(f"  {checked:5d}  Werte probehalber entschlüsselt, alle in Ordnung")
    if args.dry_run:
        print("\nProbelauf fertig, die echten Dateien sind unverändert.")
        shutil.rmtree(work, ignore_errors=True)
    else:
        print(f"\nFertig. Schlüssel: {wc.key_path()}")
        print("  -> Den Schlüssel JETZT getrennt von der Datenbank sichern (z. B. USB-Stick). Ohne ihn sind die Daten verloren.")
        if before:
            print("  -> Die Sicherung backup-vor-verschluesselung-*/ enthält Klartext: nach einem Test löschen (shred -u / rm -r).")


if __name__ == "__main__":
    main()
