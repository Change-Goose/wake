"""Wake v7 – neue Texte in language.db ergänzen (nur fehlende Nummern, Vorhandenes bleibt unverändert).
Nummernbereich 760–799 ist für v7 reserviert."""
import os
import sqlite3

BASE = os.path.dirname(os.path.abspath(__file__))

TEXTS = {
    760: ("Ich bin kein Roboter", "I'm not a robot"),
    761: ("Nicht ganz richtig. Hier ist ein neues Bild.", "Not quite right. Here is a new image."),
    762: ("Wähle alle Felder, auf denen Kuromi zu sehen ist.", "Select every square that shows Kuromi."),
    763: ("Bestätigen", "Confirm"),
    764: ("Feld {n}", "Square {n}"),
}


def apply():
    c = sqlite3.connect(os.path.join(BASE, "language.db"))
    try:
        cols = [r[1] for r in c.execute("PRAGMA table_info(texts)")]
        for i, (de, en) in TEXTS.items():
            row = c.execute("SELECT de, en FROM texts WHERE id=?", (i,)).fetchone()
            if row:
                if (row[0], row[1]) != (de, en):
                    print(f"WARNUNG language_v7: Nummer {i} ist schon belegt und wird nicht überschrieben")
                continue
            names, vals = ["id", "de", "en"], [i, de, en]
            if "note" in cols:
                names.append("note"); vals.append("v7")
            c.execute(f"INSERT INTO texts({','.join(names)}) VALUES({','.join('?' * len(names))})", vals)
        c.commit()
    finally:
        c.close()
