"""Wake v2 – neue Texte für language.db.

Wird bei jedem Start von db.init() aufgerufen. Fehlende Texte werden ergänzt,
vorhandene (auch von Hand geänderte) bleiben unangetastet.
"""
import os
import sqlite3

BASE = os.path.dirname(os.path.abspath(__file__))

#  id: (Deutsch, Englisch)
TEXTS = {
    600: ("Konto löschen", "Delete account"),
    601: ("Löscht dein Konto mit allen Maßnahmen, Abläufen und Webseiten unwiderruflich. Zur Bestätigung musst du "
          "das Wake-Anmeldeverfahren zweimal hintereinander durchlaufen.",
          "Permanently deletes your account with all methods, flows and sites. To confirm, you have to go through "
          "the Wake login procedure twice in a row."),
    602: ("Konto endgültig löschen", "Delete account permanently"),
    603: ("Willst du dein Konto wirklich unwiderruflich löschen? Alle Maßnahmen, Abläufe und Webseiten-Verknüpfungen "
          "werden entfernt. Das kann nicht rückgängig gemacht werden.",
          "Do you really want to permanently delete your account? All methods, flows and site links will be removed. "
          "This cannot be undone."),
    604: ("Durchgang {round} von {rounds} – Schritt {i} von {n}", "Round {round} of {rounds} – step {i} of {n}"),
    605: ("Abbrechen", "Cancel"),
    606: ("Löschen abgebrochen.", "Deletion cancelled."),
    607: ("Dein Konto wurde gelöscht.", "Your account has been deleted."),
    608: ("Dieser Benutzername ist nicht mehr verfügbar.", "This username is no longer available."),
    609: ("Hinweis: Codes aus Einmalcode-Listen und QR-Listen gelten nur einmal, für den zweiten Durchgang brauchst du "
          "einen neuen. Bei der Auth-App musst du auf den nächsten 6-stelligen Code warten (alle 30 Sekunden).",
          "Note: codes from one-time lists and QR lists work only once, so you need a new one for the second round. "
          "With an authenticator app, wait for the next 6-digit code (every 30 seconds)."),
}


def apply():
    c = sqlite3.connect(os.path.join(BASE, "language.db"))
    try:
        cols = [r[1] for r in c.execute("PRAGMA table_info(texts)")]
        for tid, (de, en) in TEXTS.items():
            if c.execute("SELECT 1 FROM texts WHERE id=?", (tid,)).fetchone():
                continue
            row = {"id": tid, "de": de, "en": en, "note": "v2"}
            use = [k for k in row if k in cols]
            c.execute(f"INSERT INTO texts({','.join(use)}) VALUES({','.join('?' * len(use))})",
                      [row[k] for k in use])
        c.commit()
    finally:
        c.close()
