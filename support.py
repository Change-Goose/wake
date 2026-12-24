#!/usr/bin/env python3
"""Wake – Support-Token zum Überspringen von Anmeldeschritten:
    python3 support.py nutzername            # Token überspringt EINEN Schritt (bei jeder Maßnahme, nicht nur beim Passwort)
    python3 support.py nutzername --alles    # Token überspringt alle restlichen Schritte der Anmeldung

Gibt einen Einmal-Token aus, den der Nutzer im Anmeldeschritt unter „Nicht weiter?“ eingibt. Pro Konto gilt nur ein Token gleichzeitig.
v7: Nutzernamen sind verschlüsselt, gesucht wird über den Such-Hash (deshalb braucht dieses Skript den Schlüssel).
"""
import re
import secrets
import sys
import time

import authmethods as am
import db
import wakecrypt as wc

TTL_MINUTES = 60
USER_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")


def main():
    args = sys.argv[1:]
    every = "--alles" in args
    args = [a for a in args if a != "--alles"]
    if len(args) != 1 or not USER_RE.match(args[0]):
        sys.exit("Aufruf: python3 support.py nutzername [--alles]")
    name = args[0]
    db.init_schema()
    with db.tx("users.db") as c:
        u = c.execute("SELECT id FROM users WHERE uhash=?", (wc.bi("user", name.lower()),)).fetchone()
        if not u:
            sys.exit(f"Kein Konto mit dem Namen {name!r}.")
        token = ("a-" if every else "s-") + secrets.token_urlsafe(18)  # Präfix = Reichweite; steckt im gehashten Geheimnis, ist also nicht fälschbar
        c.execute("INSERT OR REPLACE INTO support_tokens(user_id,token_hash,expires) VALUES(?,?,?)",
                  (u["id"], am.sha(token), int(time.time()) + TTL_MINUTES * 60))
    print(f"Support-Token für {name} ({'überspringt ALLE restlichen Schritte' if every else 'überspringt einen Schritt'}; "
          f"einmalig, {TTL_MINUTES} Minuten gültig):\n{token}")


if __name__ == "__main__":
    main()
