"""Zertifikate für Wake: Let's Encrypt (per certbot), sonst selbst ausgestellt. Manuelle Pfade bleiben unberührt."""
import datetime as dt, ipaddress, os, shlex, socket, subprocess, sys, threading, time
import urllib.parse, urllib.request
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()

def _san(n):
    try:
        return x509.IPAddress(ipaddress.ip_address(n))
    except ValueError:
        return x509.DNSName(n)

def _fresh(crt, key, sans):
    try:
        with open(crt, "rb") as f:
            c = x509.load_pem_x509_certificate(f.read())
        have = c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        left = c.not_valid_after_utc - dt.datetime.now(dt.timezone.utc)
        return os.path.exists(key) and left.days > 30 and all(s in have for s in sans)
    except (OSError, ValueError):
        return False

def _le_paths(base, domain):
    live = os.path.join(base, "certs", "le", "live", domain)
    return os.path.join(live, "fullchain.pem"), os.path.join(live, "privkey.pem")

def letsencrypt(cfg, base):
    """Holt oder erneuert das Zertifikat. certbot tut nichts, solange es noch lange genug gilt."""
    le, domain = cfg["letsencrypt"], cfg["domain"]
    try:
        ipaddress.ip_address(domain)
        public = False
    except ValueError:
        public = "." in domain and not domain.endswith((".local", ".lan", ".box", ".internal"))
    if not public:
        print(f"Let's Encrypt: '{domain}' ist keine öffentliche Domain.", file=sys.stderr)
        return False
    d = os.path.join(base, "certs", "le")
    cmd = ["certbot", "certonly", "--non-interactive", "--agree-tos", "--keep-until-expiring",
           "--cert-name", domain, "-d", domain, "--config-dir", d,
           "--work-dir", os.path.join(d, "work"), "--logs-dir", os.path.join(d, "logs")]
    cmd += ["-m", le["email"]] if le.get("email") else ["--register-unsafely-without-email"]
    env = dict(os.environ)
    if le.get("duckdns_token"):
        if not domain.endswith(".duckdns.org"):
            print("Let's Encrypt: duckdns_token geht nur mit einer .duckdns.org-Domain.", file=sys.stderr)
            return False
        env["WAKE_DUCKDNS_TOKEN"] = le["duckdns_token"]
        hook = f"{shlex.quote(sys.executable)} {shlex.quote(os.path.abspath(__file__))}"
        cmd += ["--manual", "--preferred-challenges", "dns",
                "--manual-auth-hook", hook + " auth", "--manual-cleanup-hook", hook + " cleanup"]
    else:
        cmd += ["--standalone", "--preferred-challenges", "http"]  # braucht Port 80 aus dem Internet
    try:
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=600)
    except FileNotFoundError:
        print("Let's Encrypt: certbot fehlt (apt install certbot).", file=sys.stderr)
        return False
    except subprocess.TimeoutExpired:
        print("Let's Encrypt: certbot hat zu lange gebraucht.", file=sys.stderr)
        return False
    if r.returncode:
        print("Let's Encrypt fehlgeschlagen:\n" + (r.stdout + r.stderr).strip(), file=sys.stderr)
        return False
    return True

def watch(cfg, base, adapter):
    """Prüft alle 12 Stunden und lädt ein neues Zertifikat ohne Neustart."""
    if not cfg.get("letsencrypt", {}).get("enabled"):
        return
    def loop():
        while True:
            time.sleep(12 * 3600)
            try:
                crt, key = _le_paths(base, cfg["domain"])
                if letsencrypt(cfg, base):
                    adapter.context.load_cert_chain(crt, key)
                    cfg.update(tls_cert=crt, tls_key=key)
            except Exception as e:  # der Thread darf nicht sterben
                print("Let's Encrypt, Erneuerung:", e, file=sys.stderr)
    threading.Thread(target=loop, daemon=True).start()

def ensure(cfg, base, user):
    """cfg = wirksame Config, user = Inhalt der config.json. Ergänzt cfg, gespeichert wird in wake.py."""
    crt, key = os.path.join(base, "certs", "auto.crt"), os.path.join(base, "certs", "auto.key")
    pair = (cfg["tls_cert"], cfg["tls_key"])
    le_pair = _le_paths(base, cfg["domain"])
    if cfg.get("letsencrypt", {}).get("enabled"):
        ok = letsencrypt(cfg, base)
        if ok or all(os.path.exists(p) for p in le_pair):
            cfg.update(tls_cert=le_pair[0], tls_key=le_pair[1])
            return
        print("Wake startet vorerst mit selbstsigniertem Zertifikat.", file=sys.stderr)
    elif not cfg.get("auto_tls", True) or pair not in (("", ""), (crt, key), le_pair):
        return
    new = {"tls_cert": crt, "tls_key": key}
    if not user.get("domain"):
        new["domain"] = lan_ip()
    if "public_port" not in user:
        new["public_port"] = cfg["port"]
    cfg.update(new)
    names = dict.fromkeys([cfg["domain"], "localhost", "127.0.0.1", lan_ip(), socket.gethostname()])
    sans = [_san(n) for n in names if n]
    if not _fresh(crt, key, sans):
        os.makedirs(os.path.dirname(crt), exist_ok=True)
        k = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Wake")])
        now = dt.datetime.now(dt.timezone.utc)
        c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
             .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
             .not_valid_after(now + dt.timedelta(days=397))
             .add_extension(x509.SubjectAlternativeName(sans), False).sign(k, hashes.SHA256()))
        with os.fdopen(os.open(key, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
            f.write(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()))
        with open(crt, "wb") as f:
            f.write(c.public_bytes(serialization.Encoding.PEM))

def _duckdns(action):
    """Hook für certbot: setzt bzw. löscht den TXT-Eintrag bei DuckDNS."""
    name = os.environ["CERTBOT_DOMAIN"].removesuffix(".duckdns.org").split(".")[-1]
    q = {"domains": name, "token": os.environ["WAKE_DUCKDNS_TOKEN"],
         "txt": os.environ.get("CERTBOT_VALIDATION", "x")}
    if action == "cleanup":
        q["clear"] = "true"
    url = "https://www.duckdns.org/update?" + urllib.parse.urlencode(q)
    with urllib.request.urlopen(url, timeout=30) as r:
        if r.read().strip() != b"OK":
            sys.exit("DuckDNS lehnt ab: Token oder Domain falsch.")
    if action == "auth":
        time.sleep(60)  # bis der Eintrag überall sichtbar ist

if __name__ == "__main__" and sys.argv[1:] in (["auth"], ["cleanup"]):
    _duckdns(sys.argv[1])
