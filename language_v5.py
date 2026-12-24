"""Wake v5: Texte für den Support-Token ergänzen (ändert nichts Vorhandenes)."""
import db

TEXTS = [
    (9001, "Passwort vergessen – mit Token fortfahren", "Forgot password – continue with token"),
    (9002, "Token vom Support", "Token from support"),
    (9003, "Mit Token anmelden", "Sign in with token"),
    (9004, "Token ungültig oder abgelaufen.", "Token invalid or expired."),
]


def apply():
    with db.tx("language.db") as c:
        for i, de, en in TEXTS:
            c.execute("INSERT INTO texts(id,de,en) SELECT ?,?,? WHERE NOT EXISTS(SELECT 1 FROM texts WHERE id=?)",
                      (i, de, en, i))
