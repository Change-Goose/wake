"""Wake – Texte für language.db.

Jeder Text hat eine Nummer (id) und dahinter die Wörter in allen Sprachen.
In den HTML-Dateien steht {{t:NUMMER}}, im JavaScript t(NUMMER).
Neue Sprache: Spalte in TEXTS_COLUMNS ergänzen + Tupel erweitern, dann
`python3 language_seed.py` ausführen (baut language.db neu).
Platzhalter wie {user}, {site}, {n} füllt das JavaScript, nur {domain} der Server.
Nummernbereiche: 1-99 allgemein | 100-199 Startseite | 200-299 account.html |
300-399 auth.html | 400-499 gov.html | 500-599 Fehlermeldungen
"""
import os
import sqlite3

LANGS = ["de", "en"]

# (id, notiz, de, en)
TEXTS = [
    # --- allgemein -------------------------------------------------------
    (1, "Kopfzeile", "Wake on {domain}", "Wake on {domain}"),
    (2, "Seitentitel", "Wake – Anmelden ohne Google & Co.", "Wake – sign in without the big platforms"),
    (3, "Link Rechtliches", "Rechtliches", "Legal"),
    (4, "Abmelden", "Abmelden", "Log out"),
    (5, "Weiter", "Weiter", "Continue"),
    (6, "Zurück", "Zurück", "Back"),
    (7, "Speichern", "Speichern", "Save"),
    (8, "Abbrechen", "Abbrechen", "Cancel"),
    (9, "Löschen", "Löschen", "Delete"),
    (10, "Umbenennen", "Umbenennen", "Rename"),
    (11, "Name", "Name", "Name"),
    (12, "Fehler", "Fehler", "Error"),
    (13, "Laden", "Laden …", "Loading …"),
    (14, "Kopieren", "Kopieren", "Copy"),
    (15, "Kopiert", "Kopiert!", "Copied!"),
    (16, "Drucken", "Drucken", "Print"),
    (17, "Schließen", "Schließen", "Close"),
    (20, "Löschen bestätigen", "Wirklich löschen?", "Really delete?"),
    (21, "Angemeldet als", "Angemeldet als {user}", "Signed in as {user}"),
    (22, "Neu anlegen", "Neu anlegen", "Add new"),
    (23, "Neu generieren", "Neu generieren", "Generate new"),

    # --- Startseite ------------------------------------------------------
    (100, "Index Überschrift", "Willkommen bei Wake", "Welcome to Wake"),
    (101, "Index Erklärung",
     "Gib deinen Nutzernamen ein. Gibt es ihn schon, meldest du dich an – sonst wird er neu angelegt.",
     "Enter your username. If it exists you sign in – otherwise it gets created."),
    (102, "Nutzername", "Nutzername", "Username"),
    (103, "Los", "Los", "Go"),
    (104, "Anmeldung bei Webseite", "Anmeldung bei {site}", "Signing in to {site}"),
    (105, "Schritt i von n", "Schritt {i} von {n}", "Step {i} of {n}"),
    (106, "Neues Konto Warnung",
     "Konto angelegt. Richte jetzt Anmeldeverfahren ein – bis dahin kommt jeder mit diesem Namen ohne Passwort hinein!",
     "Account created. Set up sign-in methods now – until then anyone using this name gets in without a password!"),
    (107, "Passwort Aufforderung", "Gib dein Passwort „{name}“ ein.", "Enter your password “{name}”."),
    (108, "Passwort", "Passwort", "Password"),
    (110, "Passkey Aufforderung", "Bestätige mit deinem Passkey „{name}“.", "Confirm with your passkey “{name}”."),
    (111, "Passkey Knopf", "Passkey verwenden", "Use passkey"),
    (112, "USB Aufforderung", "Stecke den USB-Stick „{name}“ ein und wähle ihn aus.",
     "Plug in the USB stick “{name}” and select it."),
    (113, "USB Knopf", "USB-Stick auswählen", "Select USB stick"),
    (114, "NFC Aufforderung", "Halte den NFC-Tag „{name}“ an dein Gerät.", "Hold the NFC tag “{name}” to your device."),
    (115, "NFC Knopf", "NFC scannen", "Scan NFC"),
    (116, "PasQR Aufforderung", "Scanne deinen PasQR „{name}“ mit der Kamera.", "Scan your PasQR “{name}” with the camera."),
    (117, "QR-Liste Aufforderung", "Scanne einen noch unbenutzten QR-Code aus deiner Liste.",
     "Scan an unused QR code from your list."),
    (118, "Einmalcode Aufforderung", "Gib einen deiner Einmalcodes ein.", "Enter one of your one-time codes."),
    (119, "Code", "Code", "Code"),
    (120, "RSS Aufforderung", "Der Code liegt in deinem RSS-Feed „{name}“. Gib ihn hier ein.",
     "The code is in your RSS feed “{name}”. Enter it here."),
    (121, "Matrix Aufforderung", "Der Code wurde per Matrix gesendet. Gib ihn hier ein.",
     "The code was sent via Matrix. Enter it here."),
    (122, "Code erneut senden", "Code erneut senden", "Send code again"),
    (123, "TOTP Aufforderung", "Gib den Code aus deiner Authenticator-App „{name}“ ein.",
     "Enter the code from your authenticator app “{name}”."),
    (124, "Kamera starten", "Kamera starten", "Start camera"),
    (125, "Code von Hand", "Oder Code von Hand eingeben", "Or enter the code by hand"),
    (126, "Kamera nicht verfügbar", "Kamera nicht verfügbar – gib den Code von Hand ein.",
     "Camera not available – enter the code by hand."),
    (127, "Angemeldet", "Angemeldet! Weiterleitung …", "Signed in! Redirecting …"),
    (129, "Bestätigen", "Bestätigen", "Confirm"),
    (130, "WebUSB fehlt", "Dein Browser unterstützt WebUSB nicht (Chrome oder Edge).",
     "Your browser does not support WebUSB (Chrome or Edge)."),
    (131, "Web NFC fehlt", "Dein Browser unterstützt Web NFC nicht (Chrome auf Android).",
     "Your browser does not support Web NFC (Chrome on Android)."),
    (132, "Passkey fehlt", "Dein Browser unterstützt keine Passkeys.", "Your browser does not support passkeys."),

    # --- account.html ----------------------------------------------------
    (200, "Menü Konten", "Konten verwalten", "Manage accounts"),
    (201, "Konten Erklärung",
     "Hier stehen alle Webseiten, bei denen du dich mit Wake anmeldest. Klicke eine an, um ihren Anmeldeablauf festzulegen.",
     "These are all the websites where you sign in with Wake. Click one to set its sign-in sequence."),
    (202, "Warnung Wake leer",
     "Warnung: Für „Wake“ ist noch kein Anmeldeverfahren festgelegt. Jeder, der deinen Nutzernamen eintippt, kommt ohne Passwort hinein. Lege jetzt einen Ablauf fest!",
     "Warning: no sign-in sequence is set for “Wake” yet. Anyone who types your username gets in without a password. Set one now!"),
    (203, "Ablauf links", "Anmeldeablauf (von oben nach unten)", "Sign-in sequence (top to bottom)"),
    (204, "Pool rechts", "Verfügbare Maßnahmen", "Available methods"),
    (205, "Drag-Hinweis",
     "Ziehe Maßnahmen von rechts nach links oder nutze die Knöpfe. Beim Anmelden werden sie von oben nach unten durchlaufen.",
     "Drag methods from right to left or use the buttons. When signing in they run from top to bottom."),
    (206, "Leer Wake", "Leer: Ohne Maßnahmen kommt jeder ohne Passwort hinein!",
     "Empty: without methods anyone gets in without a password!"),
    (207, "Leer andere Seite", "Leer: Es gilt der Ablauf von „Wake“.", "Empty: the sequence of “Wake” applies."),
    (208, "Pool leer (alle im Ablauf)", "Alle Maßnahmen sind schon im Ablauf.", "All methods are already in the sequence."),
    (209, "Pool leer (nichts angelegt)", "Noch keine Maßnahmen angelegt. Lege sie unter „Anmeldeoptionen verwalten“ an.",
     "No methods yet. Create them under “Manage sign-in options”."),
    (210, "Webseite entfernen", "Webseite entfernen", "Remove website"),
    (211, "Wake Beschreibung", "Dein Konto auf diesem Server", "Your account on this server"),
    (212, "Nach oben", "Nach oben", "Move up"),
    (213, "Nach unten", "Nach unten", "Move down"),
    (214, "Entfernen", "Aus Ablauf entfernen", "Remove from sequence"),
    (215, "Hinzufügen", "Zum Ablauf hinzufügen", "Add to sequence"),
    (216, "Gespeichert", "Gespeichert", "Saved"),
    (217, "Webseite entfernen Frage", "Diese Webseite wirklich entfernen? Sie muss sich beim nächsten Mal neu verbinden.",
     "Really remove this website? It has to reconnect next time."),

    # --- auth.html -------------------------------------------------------
    (300, "Menü Anmeldeoptionen", "Anmeldeoptionen verwalten", "Manage sign-in options"),
    (301, "Auth Erklärung", "Lege hier Maßnahmen an. Von jeder Art sind bis zu {max} möglich, jede bekommt einen Namen.",
     "Create methods here. You can have up to {max} of each kind, each with its own name."),
    (303, "Nichts angelegt", "Noch nichts angelegt.", "Nothing created yet."),
    (304, "Name Platzhalter", "Name, z. B. „Passwort 1 von 5“", "Name, e.g. “Password 1 of 5”"),
    (306, "Einmal sichtbar",
     "Nur jetzt sichtbar: Speichere oder drucke das jetzt. Es wird nur als Hash gespeichert und kann später nicht mehr angezeigt werden.",
     "Visible only now: save or print it. It is stored only as a hash and cannot be shown again."),
    (308, "Codes übrig", "{n} Codes übrig", "{n} codes left"),
    (309, "Passkey erstellen", "Passkey erstellen", "Create passkey"),
    (320, "Titel Passwort", "Passwort", "Password"),
    (321, "Text Passwort", "Wird doppelt mit bcrypt gehasht gespeichert.", "Stored double-hashed with bcrypt."),
    (322, "Titel Passkey", "Passkey", "Passkey"),
    (323, "Text Passkey", "Fingerabdruck, Gesicht, Gerätesperre oder Sicherheitsschlüssel (WebAuthn).",
     "Fingerprint, face, device lock or security key (WebAuthn)."),
    (324, "Titel USB", "USB-Stick", "USB stick"),
    (325, "Text USB", "Die Geräte-ID wird doppelt gehasht gespeichert (WebUSB, nur Chrome oder Edge).",
     "The device ID is stored double-hashed (WebUSB, Chrome or Edge only)."),
    (326, "Titel NFC", "NFC", "NFC"),
    (327, "Text NFC", "Die Tag-ID wird doppelt gehasht gespeichert (Web NFC, nur Chrome auf Android).",
     "The tag ID is stored double-hashed (Web NFC, Chrome on Android only)."),
    (328, "Titel PasQR", "PasQR", "PasQR"),
    (329, "Text PasQR", "Ein QR-Code, den du beliebig oft scannen kannst.", "A QR code you can scan as often as you like."),
    (330, "Titel QR-Liste", "QR-Codes (einmalig)", "QR codes (single use)"),
    (331, "Text QR-Liste", "Eine Liste von QR-Codes, jeder nur einmal nutzbar.", "A list of QR codes, each usable once."),
    (332, "Titel Einmalcodes", "Einmalcodes", "One-time codes"),
    (333, "Text Einmalcodes", "Eine Liste von Codes, jeder nur einmal nutzbar.", "A list of codes, each usable once."),
    (334, "Titel RSS", "RSS", "RSS"),
    (335, "Text RSS", "Den Einmalcode bekommst du in einem privaten RSS-Feed.", "You get the one-time code in a private RSS feed."),
    (336, "Titel TOTP", "Authenticator-App", "Authenticator app"),
    (337, "Text TOTP", "TOTP: Ente Auth, Google Authenticator, Microsoft Authenticator und andere.",
     "TOTP: Ente Auth, Google Authenticator, Microsoft Authenticator and others."),
    (338, "Titel Matrix", "Matrix", "Matrix"),
    (339, "Text Matrix", "Den Einmalcode bekommst du als Matrix-Nachricht (nur 1 Konto).",
     "You get the one-time code as a Matrix message (1 account only)."),
    (340, "Passwort Feld", "Passwort (bleibt verborgen)", "Password (stays hidden)"),
    (341, "Passwort wiederholen", "Passwort wiederholen", "Repeat password"),
    (342, "Gerät auswählen", "Gerät auswählen", "Select device"),
    (343, "Jetzt scannen", "Jetzt scannen", "Scan now"),
    (344, "Feed-Adresse", "Feed-Adresse", "Feed address"),
    (345, "Code-Länge", "Länge des Codes (4–64)", "Code length (4–64)"),
    (346, "Geheimer Schlüssel", "Geheimer Schlüssel", "Secret key"),
    (347, "Code aus App", "Code aus der App", "Code from the app"),
    (348, "TOTP Hinweis", "Scanne den QR-Code in der App oder tippe den Schlüssel ein.",
     "Scan the QR code in the app or type in the key."),
    (349, "Matrix-ID Platzhalter", "Matrix-ID, z. B. @name:server.org", "Matrix ID, e.g. @name:server.org"),
    (350, "Testcode senden", "Testcode senden", "Send test code"),
    (351, "Code aus Matrix", "Code aus der Matrix-Nachricht", "Code from the Matrix message"),
    (352, "Matrix nicht eingerichtet", "Matrix ist auf diesem Server nicht eingerichtet.",
     "Matrix is not set up on this server."),
    (353, "PasQR erzeugen", "PasQR erzeugen", "Create PasQR"),
    (355, "Passkey läuft", "Passkey wird erstellt …", "Creating passkey …"),
    (356, "Matrix verbunden", "Verbunden mit {mxid}", "Connected to {mxid}"),
    (357, "Gerät erkannt", "Erkannt! Gib dem Gerät einen Namen und speichere.", "Detected! Give the device a name and save."),
    (359, "Anzahl", "{n} von {max}", "{n} of {max}"),
    (360, "Löschen Hinweis", "Löschen entfernt die Maßnahme auch aus allen Abläufen.",
     "Deleting also removes the method from all sequences."),

    # --- gov.html --------------------------------------------------------
    (400, "Menü Rechtliches", "Rechtliches", "Legal"),
    (401, "Impressum", "Impressum", "Legal notice"),
    (403, "Betreiber", "Betreiber dieser Instanz", "Operator of this instance"),
    (404, "Anschrift", "Anschrift", "Address"),
    (405, "Kontakt", "Kontakt", "Contact"),
    (406, "Datenschutz", "Datenschutz", "Privacy"),
    (407, "Datenschutz 1",
     "Wake speichert nur, was für die Anmeldung nötig ist: deinen Nutzernamen, die von dir angelegten Maßnahmen, die Liste deiner verbundenen Webseiten und deren Abläufe. Passwörter, Geräte-IDs und Codes liegen nur als Hash vor. TOTP-Geheimnisse und die Matrix-ID liegen im Klartext, sonst ließen sie sich nicht prüfen.",
     "Wake stores only what sign-in needs: your username, the methods you created, the list of connected websites and their sequences. Passwords, device IDs and codes are stored only as hashes. TOTP secrets and the Matrix ID are stored in plain text, otherwise they could not be checked."),
    (408, "Datenschutz 2",
     "Beim Anmelden wird ein Cookie gesetzt, das dich nur eingeloggt hält. Es gibt kein Tracking und keine Werbung.",
     "Signing in sets one cookie that only keeps you logged in. There is no tracking and no advertising."),
    (409, "Datenschutz 3",
     "Meldest du dich mit Wake bei einer anderen Webseite an, erfährt sie nur deinen Nutzernamen und den Namen dieses Servers.",
     "If you sign in to another website with Wake, it learns only your username and this server's name."),
    (410, "Datenschutz 4",
     "Für Matrix-Codes wird deine Matrix-ID an den vom Betreiber eingestellten Matrix-Server übermittelt.",
     "For Matrix codes your Matrix ID is sent to the Matrix server set up by the operator."),
    (411, "Datenschutz Hinweis",
     "Rechtsgrundlagen, Speicherfristen und Betroffenenrechte muss der Betreiber ergänzen. Dies ist ein Platzhaltertext und keine Rechtsberatung.",
     "The operator must add legal bases, retention periods and data subject rights. This is placeholder text, not legal advice."),
    (412, "Support", "Hilfe und Support", "Help and support"),
    (413, "Support Text", "Passwort vergessen oder ausgesperrt? Schreibe dem Support per Matrix:",
     "Forgot your password or locked out? Write to support on Matrix:"),
    (414, "Support Link", "Matrix-Support", "Matrix support"),
    (415, "Zur Startseite", "Zur Startseite", "Back to start"),

    # --- Fehlermeldungen -------------------------------------------------
    (500, "Fehler unbekannt", "Unbekannter Fehler.", "Unknown error."),
    (501, "Fehler falsch", "Falsch. Versuche es noch einmal.", "Wrong. Try again."),
    (502, "Fehler Nutzername", "Ungültiger Nutzername: 3–32 Zeichen, erlaubt sind Buchstaben, Zahlen sowie _ - .",
     "Invalid username: 3–32 characters, letters, digits and _ - . are allowed."),
    (503, "Fehler Ablauf abgelaufen", "Der Ablauf ist abgelaufen. Beginne bitte neu.", "The sequence expired. Please start again."),
    (504, "Fehler nicht angemeldet", "Du bist nicht angemeldet.", "You are not signed in."),
    (505, "Fehler Konto fehlt", "Dieses Konto gibt es auf diesem Server nicht. Lege es zuerst direkt hier an.",
     "This account does not exist on this server. Create it here first."),
    (506, "Fehler Rücksprung", "Ungültige Rücksprung-Adresse.", "Invalid return address."),
    (507, "Fehler Maximum", "Du hast schon die maximale Anzahl dieser Maßnahme ({max}).",
     "You already have the maximum number of this method ({max})."),
    (508, "Fehler Name fehlt", "Bitte gib einen Namen an.", "Please enter a name."),
    (509, "Fehler nicht gefunden", "Nicht gefunden.", "Not found."),
    (510, "Fehler Matrix aus", "Matrix ist auf diesem Server nicht eingerichtet.", "Matrix is not set up on this server."),
    (511, "Fehler Matrix senden", "Die Matrix-Nachricht konnte nicht gesendet werden.", "The Matrix message could not be sent."),
    (512, "Fehler Matrix-ID", "Ungültige Matrix-ID, Beispiel: @name:server.org", "Invalid Matrix ID, example: @name:server.org"),
    (513, "Fehler Passkey", "Passkey-Prüfung fehlgeschlagen.", "Passkey check failed."),
    (514, "Fehler zu viele Versuche", "Zu viele Fehlversuche. Beginne bitte neu.", "Too many failed attempts. Please start again."),
    (515, "Fehler Eingabe", "Ungültige Eingabe.", "Invalid input."),
    (516, "Fehler Länge", "Die Länge muss zwischen 4 und 64 liegen.", "The length must be between 4 and 64."),
    (517, "Fehler warten", "Bitte warte kurz, bevor du erneut sendest.", "Please wait a moment before sending again."),
    (518, "Fehler Passwörter", "Die Passwörter stimmen nicht überein.", "The passwords do not match."),
    (519, "Fehler Origin", "Die Anfrage kam von einer anderen Adresse und wurde abgelehnt.",
     "The request came from a different address and was rejected."),
]


def build(path=None):
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "language.db")
    if os.path.exists(path):
        os.remove(path)
    cols = ", ".join(f"{l} TEXT" for l in LANGS)
    c = sqlite3.connect(path)
    c.execute(f"CREATE TABLE texts(id INTEGER PRIMARY KEY, note TEXT, {cols})")
    ids = set()
    for row in TEXTS:
        assert row[0] not in ids, f"doppelte id {row[0]}"
        assert len(row) == 2 + len(LANGS), f"falsche Spaltenzahl bei id {row[0]}"
        ids.add(row[0])
        c.execute(f"INSERT INTO texts VALUES({','.join('?' * len(row))})", row)
    c.commit()
    c.close()
    return path


if __name__ == "__main__":
    print("language.db gebaut:", build(), f"({len(TEXTS)} Texte)")
