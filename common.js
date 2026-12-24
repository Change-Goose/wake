'use strict';
/* gemeinsame Helfer für alle Seiten: Texte, DOM, API, Passkey-Umwandlung, Kopfzeile */
const $ = (s, r = document) => r.querySelector(s);

function t(id, v) {
  let s = (window.T && window.T[id]) || '';
  if (v) for (const k in v) s = s.split('{' + k + '}').join(v[k]);
  return s;
}

function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const k in (attrs || {})) {
    const v = attrs[k];
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) e.setAttribute(k, v === true ? '' : v);
  }
  for (const c of kids.flat(Infinity)) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(c));
  return e;
}

async function api(path, body, method) {
  const o = {method: method || (body === undefined ? 'GET' : 'POST'), credentials: 'same-origin', headers: {}};
  if (body !== undefined) { o.headers['Content-Type'] = 'application/json'; o.body = JSON.stringify(body); }
  let j = {}, r = null;
  try { r = await fetch(path, o); j = await r.json(); } catch (e) { j = {ok: false, error: 500}; }
  if (r) j._status = r.status;
  return j;
}
const errMsg = j => t((j && j.error) || 500, j && j.max ? {max: j.max} : null) || t(500);

/* Maßnahmen-Typen: Titel-ID in language.db, Beschreibung ist immer Titel-ID + 1 */
const TYPES = ['password', 'passkey', 'usb', 'nfc', 'pasqr', 'qrlist', 'otplist', 'rss', 'totp', 'matrix'];
const TITLE = {password: 320, passkey: 322, usb: 324, nfc: 326, pasqr: 328, qrlist: 330, otplist: 332, rss: 334, totp: 336, matrix: 338};
const typeTitle = ty => t(TITLE[ty]);
const typeDesc = ty => t(TITLE[ty] + 1);
const typeIcon = ty => '/icons/m_' + ty + '.png';

/* v6/v8: persönliche Daten – Reihenfolge, Textnummern und Wohnort-Stufen (Land -> Bundesstaat -> PLZ und Stadt -> Straße -> Hausnummer) */
const DATA_FIELDS = ['first_name', 'last_name', 'email', 'phone', 'matrix', 'country', 'state', 'zip_city', 'street', 'house_number', 'birth_date', 'over16', 'over18'];
const DATA_LABEL = {first_name: 702, last_name: 703, email: 704, phone: 705, matrix: 706, country: 709, state: 710, zip_city: 717, street: 770, house_number: 771, birth_date: 801, over16: 802, over18: 803};
const DATA_PARENT = {state: 'country', zip_city: 'state', street: 'zip_city', house_number: 'street'};
const DATA_RESIDENCE = ['country', 'state', 'zip_city', 'street', 'house_number'];

let _toast;
function toast(text) {
  if (!_toast) { _toast = h('div', {class: 'toast hidden', role: 'status'}); document.body.append(_toast); }
  _toast.textContent = text; _toast.classList.remove('hidden');
  clearTimeout(_toast._t); _toast._t = setTimeout(() => _toast.classList.add('hidden'), 2400);
}

async function copyText(text, btn) {
  try { await navigator.clipboard.writeText(text); } catch (e) {
    const ta = h('textarea', {}, text); document.body.append(ta); ta.select(); document.execCommand('copy'); ta.remove();
  }
  toast(t(15));
}

/* WebAuthn: base64url <-> ArrayBuffer */
const b64uToBuf = s => { s = s.replace(/-/g, '+').replace(/_/g, '/'); const bin = atob(s + '='.repeat((4 - s.length % 4) % 4)); return Uint8Array.from(bin, c => c.charCodeAt(0)).buffer; };
const bufToB64u = b => { let s = ''; new Uint8Array(b).forEach(x => s += String.fromCharCode(x)); return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''); };
function prepCreate(o) { o.challenge = b64uToBuf(o.challenge); o.user.id = b64uToBuf(o.user.id); (o.excludeCredentials || []).forEach(c => c.id = b64uToBuf(c.id)); return o; }
function prepGet(o) { o.challenge = b64uToBuf(o.challenge); (o.allowCredentials || []).forEach(c => c.id = b64uToBuf(c.id)); return o; }
function credToJSON(c) {
  const r = c.response, out = {id: c.id, rawId: bufToB64u(c.rawId), type: c.type, response: {},
    clientExtensionResults: c.getClientExtensionResults ? c.getClientExtensionResults() : {}};
  if (c.authenticatorAttachment) out.authenticatorAttachment = c.authenticatorAttachment;
  for (const k of ['clientDataJSON', 'attestationObject', 'authenticatorData', 'signature', 'userHandle']) if (r[k]) out.response[k] = bufToB64u(r[k]);
  if (r.getTransports) out.response.transports = r.getTransports();
  return out;
}

/* Kopfzeile der Benutzeroberfläche (account.html / auth.html) */
function setWarn(show) { const w = $('#warn'); if (w) w.classList.toggle('hidden', !show); }
async function refreshMe() { const me = await api('/api/me'); if (me.ok) setWarn(me.wake_chain_empty); }
async function initUI() {
  const me = await api('/api/me');
  if (!me.ok) { location.href = '/'; return null; }
  $('#who').textContent = t(21, {user: me.username});
  $('#logout').addEventListener('click', async () => { await api('/api/logout', {}); location.href = '/'; });
  setWarn(me.wake_chain_empty);
  return me;
}

/* v10.3: Glocke getrennt laden, damit sie die Anmeldung nie stören kann */
document.head.append(h('script', {src: '/static/bell.js'}));
document.head.append(h('script', {src: '/static/v11.js'}));
