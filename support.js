/* Wake v5/v8: Support-Token zum Überspringen – seit v8 bei JEDEM Anmeldeschritt. Liest die Flow-Antworten mit, flowui.js bleibt unverändert. */
(() => {
  const host = document.getElementById('flow');
  const t = id => (window.T || {})[id] || '';
  let flow = null;   // gesetzt, solange ein Schritt offen ist (v8: egal welcher Typ)

  const box = document.createElement('div');
  box.className = 'hidden';
  const open = document.createElement('button');
  const form = document.createElement('form');
  const label = document.createElement('label');
  const input = document.createElement('input');
  const send = document.createElement('button');
  const msg = document.createElement('p');
  open.type = 'button';
  open.className = 'btn small';
  form.className = 'card hidden';
  input.id = label.htmlFor = 'supportToken';
  input.type = 'text';
  input.required = true;
  input.autocomplete = 'off';
  input.spellcheck = false;
  input.setAttribute('autocapitalize', 'none');
  send.type = 'submit';
  send.className = 'btn';
  msg.className = 'msg';
  msg.setAttribute('role', 'status');
  form.append(label, input, send, msg);
  box.append(open, form);
  host.after(box);

  const sync = () => box.classList.toggle('hidden', !(flow && host.childElementCount));
  new MutationObserver(sync).observe(host, {childList: true});

  open.addEventListener('click', () => {
    form.classList.toggle('hidden');
    if (!form.classList.contains('hidden')) input.focus();
  });

  const original = window.fetch.bind(window);
  window.fetch = async (...args) => {
    const res = await original(...args);
    if (String(args[0]?.url || args[0]).includes('/api/flow/')) {
      try {
        const j = await res.clone().json();
        if (j.state === 'step') {
          flow = j.flow;
          open.textContent = t(9001);
          label.textContent = t(9002);
          send.textContent = t(9003);
          msg.textContent = input.value = '';
          form.classList.add('hidden');
        } else if (j.state === 'done' || j.state === 'fatal') flow = null;
        sync();
      } catch (e) { /* keine JSON-Antwort */ }
    }
    return res;
  };

  form.addEventListener('submit', async e => {
    e.preventDefault();
    const res = await original('/api/flow/recover', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({flow, token: input.value.trim()})});
    const j = await res.json().catch(() => ({}));
    if (j.ok) location.href = j.redirect;
    else msg.textContent = t(9004);
  });
})();
