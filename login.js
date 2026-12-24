'use strict';
/* Startseite: Nutzername -> Ablauf mit den Maßnahmen, Schritt für Schritt.
   Die Schritt-Oberflächen selbst liegen in flowui.js (gemeinsam mit „Konto löschen“). */
(function () {
  const params = new URLSearchParams(location.search);
  const ret = params.get('return'), state = params.get('state');
  let site = '';
  if (ret) { try { site = new URL(ret).origin; } catch (e) { /* ungültig – der Server meldet es */ } }

  const userForm = $('#userForm'), flowBox = $('#flow'), msg = $('#msg'), siteBox = $('#siteInfo');
  if (site) { siteBox.textContent = t(104, {site}); siteBox.classList.remove('hidden'); }
  let flow = null, stopScan = null, busy = false, lastStep = null;

  const say = (text, kind) => { msg.textContent = text || ''; msg.className = 'msg ' + (kind || ''); };
  const cleanup = () => { if (stopScan) { stopScan(); stopScan = null; } };
  function reset(code) {
    cleanup(); flow = null; lastStep = null; flowBox.replaceChildren();
    userForm.classList.remove('hidden'); say(code ? t(code) : '', code ? 'err' : '');
    $('#username').focus();
  }

  async function start(name) {
    say(t(13));
    const body = {username: name};
    if (ret) { body.return = ret; if (state) body.state = state; }
    handle(await api('/api/flow/start', body));
  }

  function handle(res) {
    cleanup();
    if (res.state === 'fatal') return reset(res.error);
    if (res.state === 'error') return say(t(res.error), 'err');
    if (res.state === 'done') { say(t(127), 'ok'); location.href = res.redirect; return; }
    if (res.state === 'step') return renderStep(res);
    say(t(500), 'err');
  }

  async function submit(payload) {
    if (busy) return;
    busy = true; say(t(13));
    const res = await api('/api/flow/step', Object.assign({flow}, payload));
    busy = false;
    if (res.state === 'error') { renderStep(lastStep); say(t(res.error), 'err'); }
    else handle(res);
  }

  const STEPS = WakeFlowUI({
    submit, say,
    setStop: fn => { stopScan = fn; },
    resend: async () => {
      const r = await api('/api/flow/resend', {flow});
      if (r.state === 'fatal') return reset(r.error);
      say(r.ok ? t(121) : t(r.error), r.ok ? 'ok' : 'err');
    },
  });

  function renderStep(res) {
    cleanup();
    lastStep = res; flow = res.flow;
    userForm.classList.add('hidden');
    const box = h('div', {class: 'card'}, h('p', {class: 'dim'}, t(105, {i: res.index, n: res.total})));
    (STEPS[res.method.type] || (() => {}))(box, res.method, res.info || {});
    flowBox.replaceChildren(box, h('button', {class: 'btn small', type: 'button', onclick: () => reset()}, t(8)));
    const warn = res.info && res.info.warn;
    say(warn ? t(warn) : '', warn ? 'err' : '');
  }

  userForm.addEventListener('submit', e => {
    e.preventDefault();
    const n = $('#username').value.trim();
    if (n) start(n);
  });
  if (params.get('deleted')) say(t(607), 'ok');  // Weiterleitung nach dem Löschen eines Kontos
  const pre = params.get('u');
  if (pre) { $('#username').value = pre; start(pre); }
  /* v6: ?prefill=name – kommt von „Hier klicken, um sich zu registrieren“ auf Fremdseiten: nur eintragen, nicht starten */
  const prefill = params.get('prefill');
  if (!pre && prefill && /^[A-Za-z0-9_.-]{3,32}$/.test(prefill)) {
    const u = $('#username'); u.value = prefill; u.dispatchEvent(new Event('input'));
  }
})();
