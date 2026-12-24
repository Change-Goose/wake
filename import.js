'use strict';
document.getElementById('importBtn').onclick = () => document.getElementById('importFile').click();
document.getElementById('importFile').onchange = async e => {
  let r;
  try { r = await api('/api/account/import', {data: JSON.parse(await e.target.files[0].text()), username: document.getElementById('importName').value.trim()}); }
  catch (x) { r = {message: 'Datei ungültig'}; }
  e.target.value = '';
  const m = document.getElementById('msg');
  m.className = 'msg ' + (r.ok ? 'ok' : 'err');
  m.textContent = r.ok ? 'Importiert – jetzt anmelden.' + (r.skipped ? ' Ausgelassene Passkeys: ' + r.skipped : '') : r.message || errMsg(r);
};
