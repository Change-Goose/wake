'use strict';
/* personal.html – persönliche Angaben pflegen (freiwillig; Webseiten bekommen sie nur nach Freigabe in account.html) */
(async function () {
  const me = await initUI();
  if (!me) return;
  const r0 = await api('/api/profile');
  if (!r0.ok) return toast(errMsg(r0));
  const p = r0.profile, inputs = {};

  function field(key, label, attrs, hint) {
    const id = 'f_' + key;
    const i = h('input', Object.assign({id, type: 'text', value: p[key] || '', maxlength: '100'}, attrs || {}));
    inputs[key] = i;
    return h('div', {class: 'frow'}, h('label', {for: id}, t(label)), i, hint ? h('small', {class: 'dim'}, t(hint)) : null);
  }

  const form = h('form', {novalidate: true},
    h('section', {class: 'card'},
      field('first_name', 702, {autocomplete: 'given-name'}),
      field('last_name', 703, {autocomplete: 'family-name'})),
    h('section', {class: 'card'},
      field('email', 704, {type: 'email', autocomplete: 'email', maxlength: '254', autocapitalize: 'none', spellcheck: 'false'}),
      field('phone', 705, {type: 'tel', autocomplete: 'tel', maxlength: '30'}),
      field('matrix', 706, {maxlength: '255', placeholder: '@name:server.tld', autocapitalize: 'none', spellcheck: 'false'}, 707)),
    h('section', {class: 'card'},
      h('h2', {}, t(708)),
      h('p', {class: 'dim'}, t(715)),
      field('country', 709, {autocomplete: 'country-name', maxlength: '80'}),
      field('state', 710, {autocomplete: 'address-level1', maxlength: '80'}),
      h('div', {class: 'frow2'},
        field('zip', 711, {autocomplete: 'postal-code', maxlength: '12'}),
        field('city', 712, {autocomplete: 'address-level2'})),
      h('div', {class: 'frow2 rev'},
        field('street', 770, {autocomplete: 'address-line1'}),
        field('house_number', 771, {maxlength: '20', autocomplete: 'off'}))),
    h('button', {class: 'btn', type: 'submit'}, t(714)));

  form.addEventListener('submit', async e => {
    e.preventDefault();
    const body = {};
    for (const k in inputs) body[k] = inputs[k].value;
    const r = await api('/api/profile', body, 'PUT');
    if (r.ok) return toast(t(713));
    toast(errMsg(r));
    if (r.field && inputs[r.field]) inputs[r.field].focus();
  });
  $('#form').replaceChildren(form);
})();
