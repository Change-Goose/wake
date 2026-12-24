'use strict';
/* auth.html – Maßnahmen anlegen, benennen, löschen */
(async function () {
  const me = await initUI();
  if (!me) return;
  const root = $('#sections');
  let st = {methods: [], max: 5, matrix: false};
  const SINGLE = ['qrlist', 'otplist', 'matrix'];

  async function load() {
    const r = await api('/api/methods');
    if (!r.ok) return toast(errMsg(r));
    st = r;
    $('#intro').textContent = t(301, {max: st.max});
    root.replaceChildren(...TYPES.map(section));
  }

  const nameInput = () => h('input', {type: 'text', maxlength: '40', placeholder: t(304), 'aria-label': t(11)});
  const done = r => { if (r.ok) { toast(t(216)); load(); } else toast(errMsg(r)); };

  /* Geheimnis, das nur einmal sichtbar ist (QR, Codes, Feed-Adresse) */
  function reveal(add, nodes) {
    add.replaceChildren(h('div', {class: 'reveal'}, h('p', {}, h('b', {}, t(306))), nodes,
      h('div', {class: 'row'}, h('button', {class: 'btn small', type: 'button', onclick: () => window.print()}, t(16)),
        h('button', {class: 'btn small', type: 'button', onclick: load}, t(17)))));
  }

  async function rename(m) {
    const n = prompt(t(11), m.name);
    if (n === null) return;
    done(await api('/api/methods/' + m.id, {name: n}, 'PATCH'));
  }
  async function del(m) {
    if (!confirm(t(20) + ' ' + t(360))) return;
    done(await api('/api/methods/' + m.id, undefined, 'DELETE'));
  }

  function row(m) {
    const single = SINGLE.includes(m.type);
    let extra = '';
    if (m.type === 'qrlist' || m.type === 'otplist') extra = t(308, {n: m.left});
    if (m.type === 'matrix') extra = t(356, {mxid: m.mxid});
    return h('div', {class: 'item'},
      h('span', {class: 'grow'}, m.name ? h('b', {}, m.name) : null, m.name && extra ? ' · ' : null, extra),
      single ? null : h('button', {class: 'btn small', type: 'button', onclick: () => rename(m)}, t(10)),
      h('button', {class: 'btn small danger', type: 'button', onclick: () => del(m)}, t(9)));
  }

  /* ---------- Formulare je Typ ---------- */
  const forms = {
    password(add) {
      const n = nameInput(), p1 = h('input', {type: 'password', autocomplete: 'new-password', placeholder: t(340), 'aria-label': t(340)}),
        p2 = h('input', {type: 'password', autocomplete: 'new-password', placeholder: t(341), 'aria-label': t(341)});
      add.append(n, p1, p2, h('button', {class: 'btn', type: 'button', onclick: async () => {
        if (p1.value !== p2.value) return toast(t(518));
        done(await api('/api/methods', {type: 'password', name: n.value, value: p1.value}));
      }}, t(7)));
    },
    passkey(add) {
      const n = nameInput();
      add.append(n, h('button', {class: 'btn', type: 'button', onclick: async () => {
        if (!window.PublicKeyCredential) return toast(t(132));
        const b = await api('/api/passkey/begin', {name: n.value});
        if (!b.ok) return toast(errMsg(b));
        toast(t(355));
        let cred;
        try { cred = await navigator.credentials.create({publicKey: prepCreate(b.options)}); } catch (e) { return toast(t(513) + ' (' + e.name + ')'); }
        done(await api('/api/passkey/finish', {token: b.token, credential: credToJSON(cred)}));
      }}, t(309)));
    },
    usb: add => deviceForm(add, 'usb', async () => {
      const d = await navigator.usb.requestDevice({filters: []});
      return [d.vendorId, d.productId, d.serialNumber || ''].join(':');
    }, navigator.usb ? null : t(130)),
    nfc: add => deviceForm(add, 'nfc', () => new Promise(async (res, rej) => {
      try { const r = new NDEFReader(); await r.scan(); r.onreading = e => res(e.serialNumber); r.onreadingerror = () => rej(new Error('nfc')); } catch (e) { rej(e); }
    }), 'NDEFReader' in window ? null : t(131)),
    pasqr(add) {
      const n = nameInput();
      add.append(n, h('button', {class: 'btn', type: 'button', onclick: async () => {
        const r = await api('/api/methods', {type: 'pasqr', name: n.value});
        if (!r.ok) return toast(errMsg(r));
        reveal(add, h('div', {class: 'qrone'}, h('img', {src: r.qr, alt: 'PasQR'})));
      }}, t(353)));
    },
    qrlist: add => listForm(add, 'qrlist'),
    otplist: add => listForm(add, 'otplist'),
    rss(add) {
      const n = nameInput(), len = h('input', {type: 'number', min: '4', max: '64', value: '8', 'aria-label': t(345), title: t(345)});
      add.append(n, h('label', {}, t(345)), len, h('button', {class: 'btn', type: 'button', onclick: async () => {
        const r = await api('/api/methods', {type: 'rss', name: n.value, length: parseInt(len.value, 10)});
        if (!r.ok) return toast(errMsg(r));
        const url = h('input', {type: 'text', readonly: true, value: r.url, 'aria-label': t(344)});
        reveal(add, [h('label', {}, t(344)), url,
          h('div', {class: 'row'}, h('button', {class: 'btn small', type: 'button', onclick: () => copyText(r.url)}, t(14))),
          h('div', {class: 'qrone'}, h('img', {src: r.qr, alt: ''}))]);
      }}, t(22)));
    },
    totp(add) {
      const n = nameInput();
      add.append(n, h('button', {class: 'btn', type: 'button', onclick: async () => {
        const b = await api('/api/totp/begin', {name: n.value});
        if (!b.ok) return toast(errMsg(b));
        const code = h('input', {type: 'text', inputmode: 'numeric', autocomplete: 'one-time-code', maxlength: '8', placeholder: t(347), 'aria-label': t(347)});
        add.replaceChildren(h('p', {}, t(348)), h('div', {class: 'qrone'}, h('img', {src: b.qr, alt: ''})),
          h('label', {}, t(346)), h('input', {type: 'text', readonly: true, value: b.secret}), code,
          h('button', {class: 'btn', type: 'button', onclick: async () => done(await api('/api/totp/finish', {token: b.token, code: code.value}))}, t(129)));
      }}, t(5)));
    },
    matrix(add, items) {
      if (!st.matrix) { add.append(h('p', {class: 'dim'}, t(352))); return; }
      const mx = h('input', {type: 'text', placeholder: t(349), 'aria-label': t(349), autocapitalize: 'none', spellcheck: 'false'});
      add.append(mx, h('button', {class: 'btn', type: 'button', onclick: async () => {
        const b = await api('/api/matrix/begin', {mxid: mx.value});
        if (!b.ok) return toast(errMsg(b));
        const code = h('input', {type: 'text', autocomplete: 'one-time-code', placeholder: t(351), 'aria-label': t(351)});
        add.replaceChildren(code, h('button', {class: 'btn', type: 'button', onclick: async () => done(await api('/api/matrix/finish', {token: b.token, code: code.value}))}, t(129)));
      }}, t(350)));
    },
  };

  function deviceForm(add, ty, detect, unsupported) {
    if (unsupported) { add.append(h('p', {class: 'dim'}, unsupported)); return; }
    const n = nameInput(), note = h('p', {class: 'msg ok'});
    let id = null;
    const save = h('button', {class: 'btn', type: 'button', disabled: true, onclick: async () => done(await api('/api/methods', {type: ty, name: n.value, value: id}))}, t(7));
    const scan = h('button', {class: 'btn', type: 'button', onclick: async () => {
      try { id = await detect(); note.textContent = t(357); save.disabled = false; } catch (e) { toast(t(515)); }
    }}, ty === 'usb' ? t(342) : t(343));
    add.append(n, scan, note, save);
  }

  function listForm(add, kind) {
    add.append(h('button', {class: 'btn', type: 'button', onclick: async () => {
      if (st.methods.some(m => m.type === kind) && !confirm(t(20))) return;
      const r = await api('/api/methods/' + kind, {});
      if (!r.ok) return toast(errMsg(r));
      if (kind === 'qrlist') {
        reveal(add, h('div', {class: 'qrgrid'}, r.items.map(i => h('figure', {}, h('img', {src: i.qr, alt: ''}), h('figcaption', {}, i.code)))));
      } else {
        const text = r.items.map(i => i.code).join('\n');
        reveal(add, [h('ul', {class: 'codes'}, r.items.map(i => h('li', {}, i.code))),
          h('div', {class: 'row'}, h('button', {class: 'btn small', type: 'button', onclick: () => copyText(text)}, t(14)))]);
      }
    }}, t(23)));
  }

  function section(ty) {
    const items = st.methods.filter(m => m.type === ty);
    const single = SINGLE.includes(ty);
    const full = !single && items.length >= st.max;
    const add = h('div', {});
    const hasMatrix = ty === 'matrix' && items.length > 0;  // v6: nur 1 Konto, kein „Neu anlegen“
    if (!full && !hasMatrix) forms[ty](add, items);
    else add.append(h('p', {class: 'dim'}, t(507, {max: st.max})));
    const summary = single && items.length ? (ty === 'matrix' ? t(22) : t(23)) : t(22);
    return h('section', {class: 'card'},
      h('div', {class: 'sechead'}, h('img', {src: typeIcon(ty), alt: ''}),
        h('div', {class: 'grow'}, h('h2', {}, typeTitle(ty)), h('p', {class: 'dim'}, typeDesc(ty))),
        single ? null : h('span', {class: 'count'}, t(359, {n: items.length, max: st.max}))),
      items.length ? items.map(row) : h('p', {class: 'dim'}, t(303)),
      hasMatrix ? h('p', {class: 'dim'}, t(740))
        : h('details', {class: 'add'}, h('summary', {}, summary), add));
  }

  load();
})();
