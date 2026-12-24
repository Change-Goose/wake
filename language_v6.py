"""Wake v6 – neue Texte in language.db ergänzen (nur fehlende Nummern, Vorhandenes bleibt unverändert).
Nummernbereich 700–799 ist für v6 reserviert."""
import os
import sqlite3

BASE = os.path.dirname(os.path.abspath(__file__))

TEXTS = {
    # Seite „Persönliche Daten“
    700: ("Persönliche Daten", "Personal data"),
    701: ("Alles hier ist freiwillig. Webseiten sehen davon nichts, solange du es nicht für jede Webseite einzeln unter „Konten verwalten“ freigibst.",
          "Everything here is optional. Websites see none of it unless you allow it for each website separately under “Manage accounts”."),
    702: ("Vorname(n)", "First name(s)"),
    703: ("Nachname", "Last name"),
    704: ("E-Mail", "Email"),
    705: ("Telefonnummer", "Phone number"),
    706: ("Matrix-Account", "Matrix account"),
    707: ("Nur zum Weitergeben an Webseiten. Hat nichts mit dem Matrix-Konto für Bestätigungscodes zu tun und wird nicht geprüft.",
          "Only to pass on to websites. Unrelated to the Matrix account for confirmation codes and not verified."),
    708: ("Wohnort", "Residence"),
    709: ("Land", "Country"),
    710: ("Bundesstaat", "State / region"),
    711: ("PLZ", "Postal code"),
    712: ("Stadt", "City"),
    713: ("Persönliche Daten gespeichert.", "Personal data saved."),
    714: ("Speichern", "Save"),
    715: ("Von oben nach unten: Bundesstaat nur mit Land, PLZ und Stadt nur mit Bundesstaat.",
          "Top to bottom: a state needs a country, postal code and city need a state."),
    717: ("PLZ und Stadt", "Postal code and city"),
    # Fehler beim Speichern
    720: ("Ungültige E-Mail-Adresse.", "Invalid email address."),
    721: ("Ungültige Telefonnummer.", "Invalid phone number."),
    723: ("Eingabe zu lang oder mit ungültigen Zeichen.", "Input too long or contains invalid characters."),
    724: ("Der Wohnort geht nur von oben nach unten: erst Land, dann Bundesstaat, dann PLZ und Stadt.",
          "Residence works top to bottom only: country first, then state, then postal code and city."),
    725: ("Ungültige Postleitzahl.", "Invalid postal code."),
    # Konten verwalten: Freigaben pro Webseite
    731: ("Was darf diese Webseite abrufen? Standardmäßig nichts.", "What may this website request? Nothing by default."),
    732: ("Noch keine Angaben gemacht.", "Nothing entered yet."),
    733: ("Persönliche Daten ausfüllen", "Fill in personal data"),
    734: ("Zugriff erlauben: {name}", "Allow access: {name}"),
    735: ("Erst die Stufe darüber freigeben (Land → Bundesstaat → PLZ und Stadt).",
          "Allow the level above first (country → state → postal code and city)."),
    # Matrix-Maßnahme
    740: ("Es gibt schon ein Matrix-Konto. Lösche es zuerst, wenn du ein anderes verwenden möchtest.",
          "A Matrix account already exists. Delete it first if you want to use a different one."),
    # Daten-API (Server-zu-Server)
    750: ("Ungültiges oder abgelaufenes Daten-Token.", "Invalid or expired data token."),
}


def apply():
    c = sqlite3.connect(os.path.join(BASE, "language.db"))
    try:
        cols = [r[1] for r in c.execute("PRAGMA table_info(texts)")]
        for i, (de, en) in TEXTS.items():
            row = c.execute("SELECT de, en FROM texts WHERE id=?", (i,)).fetchone()
            if row:
                if (row[0], row[1]) != (de, en):
                    print(f"WARNUNG language_v6: Nummer {i} ist schon belegt und wird nicht überschrieben")
                continue
            names, vals = ["id", "de", "en"], [i, de, en]
            if "note" in cols:
                names.append("note"); vals.append("v6")
            c.execute(f"INSERT INTO texts({','.join(names)}) VALUES({','.join('?' * len(names))})", vals)
        c.commit()
    finally:
        c.close()
