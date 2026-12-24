'use strict';
/* account.html – Webseiten (mit Thumbnail) auflisten, Anmeldeablauf per Drag-and-drop (oder Knöpfe) festlegen, Konto löschen */
(async function () {
  const me = await initUI();
  if (!me) return;
  if (new URLSearchParams(location.search).get('new')) $('#newNote').classList.remove('hidden');

  const box = $('#sites');
  let sites = [], methods = [], sel = null, profile = {};
  const byId = id => methods.find(m => m.id === id);
  const label = m => m.name || typeTitle(m.type);
  const siteName = s => s.is_wake ? t(1) : s.origin.replace(/^https?:\/\//, '');
  /* Thumbnail: Wake holt <Seite>/icon-on-wake.png serverseitig; fehlt es, bleibt das Standard-Symbol */
  const iconFallback = ev => { ev.target.removeEventListener('error', iconFallback); ev.target.src = '/icons/site.png'; };

  async function load() {
    const [s, m, pr] = await Promise.all([api('/api/sites'), api('/api/methods'), api('/api/profile')]);
    sites = s.sites || []; methods = m.methods || []; profile = pr.profile || {};
    if (sel === null || !sites.find(x => x.id === sel)) sel = sites.length ? sites[0].id : null;
    render();
  }

  async function setChain(site, ids) {
    const r = await api('/api/sites/' + site.id + '/chain', {methods: ids}, 'PUT');
    if (!r.ok) return toast(errMsg(r));
    site.chain = ids;
    toast(t(216));
    refreshMe();
    render();
  }

  function chip(m, site, idx) {
    const inChain = idx !== undefined;
    const btn = (txt, title, fn, dis) => h('button', {class: 'btn small', type: 'button', title, 'aria-label': title, disabled: !!dis, onclick: fn}, txt);
    const btns = inChain
      ? [btn('↑', t(212), () => { const a = site.chain.slice(); [a[idx - 1], a[idx]] = [a[idx], a[idx - 1]]; setChain(site, a); }, idx === 0),
         btn('↓', t(213), () => { const a = site.chain.slice(); [a[idx + 1], a[idx]] = [a[idx], a[idx + 1]]; setChain(site, a); }, idx === site.chain.length - 1),
         btn('✕', t(214), () => setChain(site, site.chain.filter(x => x !== m.id)))]
      : [btn('+', t(215), () => setChain(site, site.chain.concat([m.id])))];
    const el = h('div', {class: 'chip', draggable: 'true', 'data-id': m.id},
      h('img', {src: typeIcon(m.type), alt: ''}),
      h('span', {class: 'grow'}, h('b', {}, label(m)), h('br'), h('small', {}, typeTitle(m.type))),
      h('span', {class: 'btns'}, btns));
    el.addEventListener('dragstart', e => { e.dataTransfer.setData('text/plain', String(m.id)); e.dataTransfer.effectAllowed = 'move'; });
    return el;
  }

  function dropZone(site, toChain, children, emptyText) {
    const z = h('div', {class: 'drop'}, children.length ? children : h('div', {class: 'empty'}, emptyText));
    z.addEventListener('dragover', e => { e.preventDefault(); z.classList.add('over'); });
    z.addEventListener('dragleave', () => z.classList.remove('over'));
    z.addEventListener('drop', e => {
      e.preventDefault(); z.classList.remove('over');
      const id = parseInt(e.dataTransfer.getData('text/plain'), 10);
      if (!byId(id)) return;
      const rest = site.chain.filter(x => x !== id);
      if (!toChain) { if (rest.length !== site.chain.length) setChain(site, rest); return; }
      const others = [...z.querySelectorAll('.chip')].filter(c => parseInt(c.dataset.id, 10) !== id);
      let at = others.findIndex(c => { const r = c.getBoundingClientRect(); return e.clientY < r.top + r.height / 2; });
      if (at < 0) at = others.length;
      rest.splice(at, 0, id);
      setChain(site, rest);
    });
    return z;
  }

  /* ---------- v6: persönliche Angaben pro Webseite freigeben ---------- */
  const filled = f => f === 'zip_city' ? !!(profile.zip || profile.city) : !!profile[f];
  const preview = f => f === 'zip_city' ? [profile.zip, profile.city].filter(Boolean).join(' ') : profile[f];

  function grantRow(site, f) {
    const parent = DATA_PARENT[f], on = site.grants.includes(f);
    const locked = !!parent && !site.grants.includes(parent);  // Wohnort nur von oben nach unten
    const input = h('input', {type: 'checkbox', role: 'switch', checked: on, disabled: locked,
      'aria-label': t(734, {name: t(DATA_LABEL[f])}), title: locked ? t(735) : null,
      onchange: async () => {
        const r = await api('/api/sites/' + site.id + '/grants', {field: f, allowed: input.checked}, 'PUT');
        if (!r.ok) { input.checked = !input.checked; return toast(errMsg(r)); }
        site.grants = r.grants; render();
      }});
    return h('label', {class: 'drow' + (locked ? ' locked' : ''), title: locked ? t(735) : null},
      h('span', {class: 'grow'}, h('b', {}, t(DATA_LABEL[f])), h('br'), h('small', {}, preview(f))),
      h('span', {class: 'switch'}, input, h('span', {class: 'knob'})));
  }

  function dataColumn(site) {
    const shown = DATA_FIELDS.filter(filled), plain = shown.filter(f => !DATA_RESIDENCE.includes(f)),
      home = shown.filter(f => DATA_RESIDENCE.includes(f));
    return h('div', {}, h('h2', {}, t(700)), h('p', {class: 'dim'}, t(731)),
      shown.length
        ? [plain.map(f => grantRow(site, f)), home.length ? h('h3', {class: 'dgroup'}, t(708)) : null, home.map(f => grantRow(site, f))]
        : [h('div', {class: 'empty'}, t(732)), h('a', {class: 'btn small', href: '/ui/personal.html'}, t(733))]);
  }

  function accessLog(site) {
    const list = h('div', {});
    return h('details', {ontoggle: async e => {
      if (!e.target.open) return;
      const r = await api('/api/sites/' + site.id + '/access');
      list.replaceChildren(...(r.items && r.items.length ? r.items.map(i => h('p', {}, new Date(i.time * 1000).toLocaleString() + ': ' +
        Object.entries(i.fields).map(([f, s]) => (DATA_LABEL[f] ? t(DATA_LABEL[f]) : f) + ' – ' + (t({granted: 806, denied: 807, empty: 808}[s]) || s)).join(', '))) : [h('p', {class: 'dim'}, t(809))]));
    }}, h('summary', {}, t(804)), list);
  }

  function editor(site) {
    const left = site.chain.map(byId).filter(Boolean).map((m, i) => chip(m, site, i));
    const pool = methods.filter(m => !site.chain.includes(m.id)).map(m => chip(m, site));
    return h('div', {class: 'site-body'},
      h('p', {class: 'dim'}, t(205)),
      h('div', {class: site.is_wake ? 'cols' : 'cols three'},
        h('div', {}, h('h2', {}, t(203)), dropZone(site, true, left, site.is_wake ? t(206) : t(207))),
        h('div', {}, h('h2', {}, t(204)), dropZone(site, false, pool, methods.length ? t(208) : t(209))),
        site.is_wake ? null : dataColumn(site)),  // bei Wake selbst gibt es keine Freigaben (kein Standard)
      site.is_wake ? null : accessLog(site),
      site.is_wake ? null : h('p', {}, h('button', {class: 'btn small danger', type: 'button', onclick: async () => {
        if (!confirm(t(217))) return;
        const r = await api('/api/sites/' + site.id, undefined, 'DELETE');
        r.ok ? load() : toast(errMsg(r));
      }}, t(210))));
  }

  function render() {
    box.replaceChildren(...sites.map(s => {
      const open = s.id === sel;
      return h('section', {class: 'card site-card' + (open ? ' sel' : '')},
        h('button', {class: 'site-head', type: 'button', 'aria-expanded': String(open), onclick: () => { sel = s.id; render(); }},
          h('img', {src: s.is_wake ? '/icon.png' : '/api/sites/' + s.id + '/icon', alt: '', loading: 'lazy', style: 'object-fit:contain', onerror: iconFallback}),
          h('span', {class: 'grow'}, h('b', {}, siteName(s)), s.is_wake ? [h('br'), h('small', {}, t(211))] : null)),
        open ? editor(s) : null);
    }));
  }

  /* ---------- Konto löschen: Wake-Anmeldeverfahren zweimal hintereinander ---------- */
  const dStart = $('#delStart'), dFlow = $('#delFlow'), dMsg = $('#delMsg');
  let dflow = null, dlast = null, dstop = null, dbusy = false;
  const dsay = (text, kind) => { dMsg.textContent = text || ''; dMsg.className = 'msg ' + (kind || ''); };
  const dclean = () => { if (dstop) { dstop(); dstop = null; } };
  function dreset(text, kind) {
    dclean(); dflow = null; dlast = null; dFlow.replaceChildren();
    dStart.classList.remove('hidden'); dsay(text, kind);
  }
  async function dcancel() {
    const f = dflow;
    dreset(t(606));
    if (f) await api('/api/account/delete/cancel', {flow: f});
  }
  function dhandle(res) {
    dclean();
    if (res.state === 'fatal' || (!res.state && res.ok === false)) return dreset(t(res.error || 500), 'err');
    if (res.state === 'error') return dsay(t(res.error), 'err');
    if (res.state === 'done') { if (res.redirect.includes('/export?')) dreset(); location.href = res.redirect; return; }
    if (res.state === 'step') return drender(res);
    dsay(t(500), 'err');
  }
  async function dsubmit(payload) {
    if (dbusy) return;
    dbusy = true; dsay(t(13));
    const res = await api('/api/flow/step', Object.assign({flow: dflow}, payload));
    dbusy = false;
    if (res.state === 'error') { drender(dlast); dsay(t(res.error), 'err'); }
    else dhandle(res);
  }
  const DSTEPS = WakeFlowUI({
    submit: dsubmit, say: dsay,
    setStop: fn => { dstop = fn; },
    resend: async () => {
      const r = await api('/api/flow/resend', {flow: dflow});
      if (r.state === 'fatal') return dreset(t(r.error), 'err');
      dsay(r.ok ? t(121) : t(r.error), r.ok ? 'ok' : 'err');
    },
  });
  function drender(res) {
    dclean();
    dlast = res; dflow = res.flow;
    dStart.classList.add('hidden');
    const box = h('div', {class: 'card'}, h('p', {class: 'dim'}, t(604, {round: res.round, rounds: res.rounds, i: res.index, n: res.total})));
    (DSTEPS[res.method.type] || (() => {}))(box, res.method, res.info || {});
    dFlow.replaceChildren(box, h('button', {class: 'btn small', type: 'button', onclick: dcancel}, t(605)));
    const warn = res.info && res.info.warn;
    dsay(warn ? t(warn) : '', warn ? 'err' : '');
  }
  dStart.addEventListener('click', async () => {
    if (!confirm(t(603))) return;  // „Bist du sicher?“
    dStart.classList.add('hidden'); dsay(t(13));
    dhandle(await api('/api/account/delete/start', {}));
  });

  $('#expStart').addEventListener('click', async () => {
    dsay(t(13)); dhandle(await api('/api/account/export/start', {}));
  });

  load();
})();
