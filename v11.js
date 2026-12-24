'use strict';
/* v11: Geburtsdatum auf „Persönliche Daten“ */
(async function () {
  if (!location.pathname.endsWith('/personal.html')) return;
  const r = await api('/api/profile');
  if (!r.ok) return;
  const input = h('input', {type: 'date', id: 'birth', min: '1900-01-01', value: r.profile.birth_date});
  (document.querySelector('main') || document.body).append(h('section', {class: 'card'},
    h('label', {for: 'birth'}, t(801)), input,
    h('button', {class: 'btn', type: 'button', onclick: async () => {
      const s = await api('/api/birth', {value: input.value}, 'PUT');
      toast(s.ok ? t(216) : errMsg(s));
    }}, t(812))));
})();
