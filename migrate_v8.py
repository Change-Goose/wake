#!/usr/bin/env python3
"""Wake v8 – neue/geänderte Texte in language.db eintragen.   Aufruf (im Wake-Ordner):  python3 migrate_v8.py [pfad/zu/language.db]

- legt vorher eine Sicherung language.db.bak-v8 an
- trägt neue Texte ein (770–774) und passt die zwei Support-Texte 9001/9002 an
- schreibt nur in die Spalten de und en (andere Sprachen fallen auf Englisch zurück)
- kann beliebig oft laufen (vorhandene Nummern werden überschrieben, nichts wird doppelt angelegt)
Die Datenbank-Spalten für Straße/Hausnummer ergänzt wake.py beim Start selbst.
"""
import os
import shutil
import sqlite3
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "language.db")

TEXTS = {
    770: ("Straße", "Street"),
    771: ("Hausnummer", "House number"),
    772: ("Die Straße geht nur zusammen mit PLZ oder Stadt.", "A street needs a ZIP code or a city."),
    773: ("Die Hausnummer geht nur zusammen mit einer Straße.", "A house number needs a street."),
    774: ("Ein Kuromi-PasQR kann nicht umbenannt werden – lege stattdessen einen neuen an.",
          "A Kuromi PasQR cannot be renamed – create a new one instead."),
    9001: ("Nicht weiter? Diesen Schritt mit Support-Token überspringen", "Stuck? Skip this step with a support token"),
    9002: ("Support-Token (überspringt diesen Schritt)", "Support token (skips this step)"),
}


def main():
    if not os.path.isfile(PATH):
        sys.exit(f"{PATH} nicht gefunden – Aufruf: python3 migrate_v8.py pfad/zu/language.db")
    shutil.copy2(PATH, PATH + ".bak-v8")
    c = sqlite3.connect(PATH)
    cols = [r[1] for r in c.execute("PRAGMA table_info(texts)")]
    langs = [l for l in ("de", "en") if l in cols]
    if not langs:
        sys.exit("In der Tabelle texts gibt es keine Spalten de/en – bitte melden.")
    for tid, pair in TEXTS.items():
        vals = dict(zip(("de", "en"), pair))
        if c.execute("SELECT 1 FROM texts WHERE id=?", (tid,)).fetchone():
            c.execute("UPDATE texts SET " + ",".join(f"{l}=?" for l in langs) + " WHERE id=?", [vals[l] for l in langs] + [tid])
        else:
            names = ["id"] + (["note"] if "note" in cols else []) + langs
            c.execute(f"INSERT INTO texts({','.join(names)}) VALUES({','.join('?' * len(names))})",
                      [tid] + (["v8"] if "note" in cols else []) + [vals[l] for l in langs])
    c.commit()
    c.close()
    print(f"{len(TEXTS)} Texte eingetragen (Sicherung: {PATH}.bak-v8)")


if __name__ == "__main__":
    main()
