'use strict';
/* Gemeinsame Schritt-Oberflächen der Anmeldemaßnahmen.
   Genutzt von login.js (Anmeldung) und account.js (Konto löschen).
   ctx = { submit(payload), say(text, kind), setStop(fn), resend() }
   Rückgabe: Objekt  Typ -> (box, method, info) => void */
window.WakeFlowUI = function (ctx) {
  function codeForm(box, prompt, opts) {
    opts = opts || {};
    const input = h('input', {type: opts.password ? 'password' : 'text', autocomplete: opts.password ? 'current-password' : 'one-time-code',
      autocapitalize: 'characters', spellcheck: 'false', 'aria-label': opts.label || t(119)});
    box.append(h('p', {}, prompt),
      h('form', {onsubmit: e => { e.preventDefault(); ctx.submit({value: input.value}); }}, input, h('button', {class: 'btn', type: 'submit'}, t(129))));
    input.focus();
  }

  function scanForm(box, prompt) {
    const video = h('video', {playsinline: true, muted: true});
    const go = async ev => {
      ev.target.disabled = true;
      ctx.setStop(await WakeScan.start(video, text => ctx.submit({value: text}), e => { ctx.say(t(126) + ' (' + e.name + ')', 'err'); ev.target.disabled = false; }));
    };
    box.append(h('p', {}, prompt), h('button', {class: 'btn', type: 'button', onclick: go}, t(124)),
      h('div', {class: 'scan'}, video), h('p', {class: 'dim'}, t(125)));
    codeForm(box, '', {});
  }

  /* v7: Kuromi-Captcha – 4x4 Felder, alle mit Kuromi anklicken. Die Bilder kommen vom Server (Dateinamen bleiben geheim). */
  function captchaForm(box, cap) {
    if (!document.getElementById('v7css')) document.head.append(h('link', {id: 'v7css', rel: 'stylesheet', href: '/static/v7.css'}));
    const sel = new Set();
    const tiles = Array.from({length: cap.n}, (_, i) => {
      const b = h('button', {class: 'ctile', type: 'button', 'aria-pressed': 'false', 'aria-label': t(764, {n: i + 1})},
        h('img', {src: '/api/captcha/' + encodeURIComponent(cap.flow) + '/' + i + '.png', alt: '', draggable: 'false'}));
      b.addEventListener('click', () => {
        if (sel.has(i)) sel.delete(i); else sel.add(i);
        b.classList.toggle('on', sel.has(i)); b.setAttribute('aria-pressed', String(sel.has(i)));
      });
      return b;
    });
    box.append(h('div', {class: 'captcha'}, h('p', {}, h('b', {}, t(760))), h('p', {}, t(762)),
      h('div', {class: 'cgrid'}, tiles),
      h('button', {class: 'btn', type: 'button', onclick: () => ctx.submit({picks: [...sel].sort((a, b) => a - b)})}, t(763))));
  }

  return {
    password: (box, m) => codeForm(box, t(107, {name: m.name}), {password: true, label: t(108)}),
    otplist: box => codeForm(box, t(118)),
    totp: (box, m) => codeForm(box, t(123, {name: m.name})),
    rss: (box, m) => codeForm(box, t(120, {name: m.name})),
    pasqr: (box, m, info) => info && info.captcha ? captchaForm(box, info.captcha) : scanForm(box, t(116, {name: m.name})),
    qrlist: box => scanForm(box, t(117)),
    matrix: box => {
      codeForm(box, t(121));
      box.append(h('button', {class: 'btn small', type: 'button', onclick: () => ctx.resend()}, t(122)));
    },
    passkey: (box, m, info) => {
      box.append(h('p', {}, t(110, {name: m.name})));
      if (!window.PublicKeyCredential) { box.append(h('p', {class: 'msg err'}, t(132))); return; }
      box.append(h('button', {class: 'btn', type: 'button', onclick: async () => {
        try {
          const cred = await navigator.credentials.get({publicKey: prepGet(JSON.parse(JSON.stringify(info.options)))});
          ctx.submit({credential: credToJSON(cred)});
        } catch (e) { ctx.say(t(513) + ' (' + e.name + ')', 'err'); }
      }}, t(111)));
    },
    usb: (box, m) => {
      box.append(h('p', {}, t(112, {name: m.name})));
      if (!navigator.usb) { box.append(h('p', {class: 'msg err'}, t(130))); return; }
      box.append(h('button', {class: 'btn', type: 'button', onclick: async () => {
        try {
          const d = await navigator.usb.requestDevice({filters: []});
          ctx.submit({value: [d.vendorId, d.productId, d.serialNumber || ''].join(':')});
        } catch (e) { ctx.say(t(515), 'err'); }
      }}, t(113)));
    },
    nfc: (box, m) => {
      box.append(h('p', {}, t(114, {name: m.name})));
      if (!('NDEFReader' in window)) { box.append(h('p', {class: 'msg err'}, t(131))); return; }
      box.append(h('button', {class: 'btn', type: 'button', onclick: async ev => {
        ev.target.disabled = true;
        try {
          const r = new NDEFReader(); await r.scan();
          r.onreading = e => ctx.submit({value: e.serialNumber});
        } catch (e) { ctx.say(t(515), 'err'); ev.target.disabled = false; }
      }}, t(115)));
    },
  };
};
