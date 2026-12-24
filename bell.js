'use strict';
/* v10.1: Glocke unten rechts, Changelogs zum Blättern (← neuer, älter →) */
(async () => {
  const r = await api('/api/changelogs');
  if (!r.ok || !r.items.length) return;
  const latest = r.items[0].name;  // Liste ist vom Server sortiert: neueste zuerst
  let seen = null, at = 0;
  try { seen = localStorage.getItem('wake_seen'); } catch (e) { /* ohne Speicher */ }

  const md = text => text.split('\n').map(line => {
    const l = line.replace(/\*\*|`/g, ''), head = l.match(/^#+\s+(.*)/), li = l.match(/^\s*[-*]\s+(.*)/);
    if (head) return h('h2', {}, head[1]);
    if (li) return h('div', {style: 'padding-left:1.2em;text-indent:-1.2em'}, '• ' + li[1]);
    return l.trim() ? h('p', {}, l) : null;
  }).filter(Boolean);

  const newer = h('button', {class: 'btn small', type: 'button', 'aria-label': 'Nächste (neuere) Version', title: 'Neuere Version'}, '←');
  const older = h('button', {class: 'btn small', type: 'button', 'aria-label': 'Letzte (ältere) Version', title: 'Ältere Version'}, '→');
  const name = h('b', {}), body = h('div', {});
  const show = () => {
    name.textContent = r.items[at].name.replace(/\.md$/i, '');
    body.replaceChildren(...md(r.items[at].text));
    newer.disabled = at === 0;
    older.disabled = at === r.items.length - 1;
  };
  newer.addEventListener('click', () => { at--; show(); });
  older.addEventListener('click', () => { at++; show(); });

  const panel = h('div', {class: 'card hidden', style: 'position:fixed;right:12px;bottom:135px;width:min(420px,92vw);max-height:60vh;overflow:auto;z-index:40;text-align:left'},
    h('h2', {}, 'Changelogs'),
    h('p', {}, h('a', {href: '/news.rss'}, '📡 Hier für RSS-Benachrichtigung klicken')),
    h('div', {style: 'display:flex;justify-content:space-between;align-items:center;gap:.6rem;margin:.6rem 0'}, newer, name, older),
    body);
  const bell = h('button', {class: 'btn', type: 'button', 'aria-label': 'Changelogs', style: 'position:fixed;right:14px;bottom:82px;z-index:40'}, latest === seen ? '🔔' : '🔔 neu');
  bell.addEventListener('click', () => {
    panel.classList.toggle('hidden'); bell.textContent = '🔔';
    try { localStorage.setItem('wake_seen', latest); } catch (e) { /* egal */ }
  });
  show();
  document.body.append(panel, bell);
})();
