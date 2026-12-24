(() => {
  const form = document.getElementById("userForm"), input = document.getElementById("username");
  const btn = form.querySelector("button"), hint = document.getElementById("nameHint");
  const de = document.documentElement.lang.startsWith("de");
  const foreign = new URLSearchParams(location.search).has("return");
  const S = {
    login: ["Anmelden", "Konto existiert. Nicht deins? Wähle einen anderen Namen.", "Log in", "Account exists. Not yours? Pick another name."],
    register: ["Konto erstellen", "Name ist frei.", "Create account", "Name is available."],
    missing: ["Anmelden", "Dieses Konto existiert nicht.", "Log in", "This account does not exist."],
    locked: ["Nicht verfügbar", "Dieser Name ist gesperrt.", "Unavailable", "This name is blocked."],
    invalid: ["Weiter", "3–32 Zeichen: A–Z, 0–9, _ . -", "Continue", "3–32 characters: A–Z, 0–9, _ . -"],
    busy: ["Weiter", "Zu viele Abfragen oder keine Verbindung. Gleich noch einmal.", "Continue", "Too many requests or offline. Try again shortly."]
  };
  let state = "invalid", timer, seq = 0;
  const show = (s) => {
    state = s;
    const t = S[s] || S.busy;
    btn.textContent = t[de ? 0 : 2];
    hint.textContent = input.value ? t[de ? 1 : 3] : "";
    btn.disabled = !(s === "login" || s === "register");
  };
  const check = () => {
    clearTimeout(timer);
    show("invalid");
    const name = input.value.trim(), my = ++seq;
    if (!/^[A-Za-z0-9_.-]{3,32}$/.test(name)) return;
    hint.textContent = "…";
    timer = setTimeout(async () => {
      let s = "busy";
      try {
        const r = await fetch("/api/name", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({username: name})});
        s = (await r.json()).state;
      } catch (e) {}
      if (my !== seq) return;
      show(s === "register" && foreign ? "missing" : s);
    }, 400);
  };
  input.addEventListener("input", check);
  form.addEventListener("submit", (e) => {
    if (state !== "login" && state !== "register") {
      e.preventDefault();
      e.stopImmediatePropagation();
      check();
      return;
    }
    document.cookie = "wake_intent=" + state + "; Max-Age=60; Path=/; SameSite=Strict" + (location.protocol === "https:" ? "; Secure" : "");
  }, true);
  check();
})();
