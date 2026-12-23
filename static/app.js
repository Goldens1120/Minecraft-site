const $ = s => document.querySelector(s);
let state = {me: null, privileges: [], site: {}}, chatSig = '', lastId = 0;

// Весь пользовательский текст вставляется только через textContent
function el(tag, props = {}, ...kids) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...kids.filter(Boolean));
  return e;
}
function toast(text) {
  const t = $('#toast'); t.textContent = text; t.classList.add('show');
  clearTimeout(t.timer); t.timer = setTimeout(() => t.classList.remove('show'), 2500);
}
async function api(path, body) {
  const r = await fetch('/api/' + path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {});
  const data = await r.json();
  if (!r.ok) { toast(data.error); throw new Error(data.error); }
  return data;
}
function nameTag(u) {
  const box = el('span');
  if (u.owner) box.append(badge('👑 СОЗДАТЕЛЬ', '#f472b6'));
  if (u.priv) box.append(badge(`${u.priv.icon} ${u.priv.name}`, u.priv.color));
  const n = el('span', {className: 'nick', textContent: u.nick});
  n.style.color = u.color;
  box.append(n);
  return box;
}
function badge(text, color) {
  const b = el('span', {className: 'badge', textContent: text}); b.style.color = color; return b;
}
const frameOf = u => u.owner ? 'frame-rainbow' : u.priv ? 'frame-' + u.priv.frame : '';
const btn = (text, onclick, cls = '') => el('button', {type: 'button', className: 'btn ' + cls, textContent: text, onclick});

async function load() {
  state = await api('state');
  const {me, site, privileges} = state;
  $('#siteName').textContent = $('#heroName').textContent = document.title = site.name;
  $('#ip').textContent = site.ip;
  $('#authForm').hidden = !!me;
  $('#account').hidden = !me;
  $('#profileLink').textContent = me ? me.nick : 'Войти';
  $('#adminLink').hidden = !me?.owner;
  if (me) {
    $('#myCard').className = 'panel ' + frameOf(me);
    $('#myCard').replaceChildren(el('h2', {}, nameTag(me)));
    $('#color').value = me.color;
  }
  $('#privList').replaceChildren(...privileges.map(p => privCard(p)));
  if (!privileges.length) $('#privList').append(el('p', {className: 'hint', textContent: 'Привилегий пока нет.'}));
  $('#adminPrivs').replaceChildren(...privileges.map(p => privCard(p, true)));
  const f = $('#settingsForm');
  if (document.activeElement?.form !== f) { f.elements.namedItem('name').value = site.name; f.ip.value = site.ip; }
  chatSig = '';
}
function privCard(p, admin) {
  const title = el('h3', {textContent: `${p.icon} ${p.name}`}); title.style.color = p.color;
  const card = el('div', {className: 'panel frame-' + p.frame}, title,
    el('p', {textContent: p.description}), el('div', {className: 'price', textContent: p.price}));
  if (admin) card.append(
    btn('Изменить', () => {
      const f = $('#privForm');
      for (const k of ['id', 'name', 'icon', 'price', 'description', 'color', 'frame']) f.elements.namedItem(k).value = p[k];
      f.can_delete.checked = !!p.can_delete; f.can_mute.checked = !!p.can_mute;
      $('#privTitle').textContent = 'Изменить привилегию';
      f.scrollIntoView({behavior: 'smooth'});
    }, 'small'),
    btn('Удалить', async () => { if (confirm(`Удалить ${p.name}?`)) { await api('privilege/delete', {id: p.id}); load(); } }, 'small ghost'));
  return card;
}
async function loadChat() {
  const {messages} = await api('chat');
  const sig = JSON.stringify(messages);
  if (sig === chatSig) return;
  chatSig = sig;
  const box = $('#messages'), atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 60, me = state.me;
  box.replaceChildren(...messages.map(m => {
    const u = m.user, actions = el('div', {className: 'actions'});
    if (me?.can_delete) actions.append(btn('Удалить', async () => { await api('delete', {id: m.id}); loadChat(); }, 'small ghost'));
    if (me?.can_mute && u.id !== me.id && !u.owner) actions.append(btn('Мут 10 мин', async () => { await api('mute', {user_id: u.id, minutes: 10}); toast('Мут выдан'); }, 'small ghost'));
    return el('div', {className: `msg ${frameOf(u)} ${m.id > lastId ? 'new' : ''}`},
      nameTag(u), el('time', {textContent: new Date(m.time * 1000).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})}),
      el('div', {textContent: m.text}), actions.childElementCount ? actions : null);
  }));
  if (atBottom || !lastId) box.scrollTop = box.scrollHeight;
  lastId = messages.at(-1)?.id || lastId;
}
async function loadUsers() {
  const {users} = await api('users?q=' + encodeURIComponent($('#search').value));
  $('#userList').replaceChildren(...users.map(u => {
    const card = el('div', {className: 'panel ' + frameOf(u)}, nameTag(u));
    if (state.me?.owner && !u.owner) {
      const sel = el('select', {onchange: async () => { await api('assign', {user_id: u.id, priv_id: +sel.value}); toast('Привилегия обновлена'); loadUsers(); }},
        el('option', {value: 0, textContent: 'Без привилегии'}),
        ...state.privileges.map(p => el('option', {value: p.id, textContent: p.name})));
      sel.value = u.priv?.id || 0;
      card.append(sel, btn('Размутить', async () => { await api('mute', {user_id: u.id, minutes: 0}); toast('Мут снят'); }, 'small ghost'));
    }
    return card;
  }));
}
function route() {
  let id = location.hash.slice(1) || 'home';
  if (!document.querySelector('section#' + CSS.escape(id)) || (id === 'admin' && !state.me?.owner)) id = 'home';
  document.querySelectorAll('section').forEach(s => s.classList.toggle('active', s.id === id));
  document.querySelectorAll('nav a').forEach(a => a.classList.toggle('active', a.hash === '#' + id));
  $('#menu').classList.remove('open'); $('#burger').classList.remove('open');
  window.scrollTo(0, 0);
  if (id === 'chat') { loadChat().then(() => $('#messages').scrollTop = $('#messages').scrollHeight); }
  if (id === 'players') loadUsers();
}

$('#burger').onclick = () => { $('#menu').classList.toggle('open'); $('#burger').classList.toggle('open'); };
$('#copyIp').onclick = () => navigator.clipboard?.writeText(state.site.ip).then(() => toast('IP скопирован'));
$('#search').oninput = loadUsers;
$('#authForm').onsubmit = async e => {
  e.preventDefault();
  const f = e.target;
  await api(e.submitter?.value || 'login', {nick: f.nick.value, password: f.password.value});
  f.reset(); await load(); toast('Привет!'); location.hash = 'chat';
};
$('#sendForm').onsubmit = async e => {
  e.preventDefault();
  if (!state.me) { location.hash = 'profile'; return toast('Сначала войди'); }
  const input = e.target.text;
  await api('send', {text: input.value}); input.value = ''; await loadChat();
  $('#messages').scrollTop = $('#messages').scrollHeight;
};
async function setColor(color) { await api('color', {color}); await load(); toast('Цвет изменён'); }
$('#color').onchange = e => setColor(e.target.value);
for (const c of ['#f87171', '#fb923c', '#fbbf24', '#4ade80', '#2dd4bf', '#7dd3fc', '#818cf8', '#c084fc', '#f472b6', '#ffffff']) {
  const b = btn('', () => setColor(c)); b.className = ''; b.style.background = c; b.title = c; $('#swatches').append(b);
}
$('#passForm').onsubmit = async e => {
  e.preventDefault();
  await api('password', {old: e.target.old.value, password: e.target.password.value});
  e.target.reset(); toast('Пароль изменён');
};
$('#logout').onclick = async () => { await api('logout', {}); await load(); };
$('#privForm').onsubmit = async e => {
  e.preventDefault();
  const f = e.target, data = Object.fromEntries(new FormData(f));
  data.id = +data.id || 0;
  await api('privilege', data); f.reset(); await load(); toast('Сохранено');
};
$('#privForm').onreset = e => { e.target.elements.namedItem('id').value = ''; $('#privTitle').textContent = 'Новая привилегия'; };
$('#settingsForm').onsubmit = async e => {
  e.preventDefault();
  await api('settings', Object.fromEntries(new FormData(e.target))); await load(); toast('Сохранено');
};

// Снег
const canvas = $('#snow'), ctx = canvas.getContext('2d');
let flakes = [];
function resize() {
  canvas.width = innerWidth; canvas.height = innerHeight;
  flakes = Array.from({length: Math.min(180, innerWidth / 7)}, () => ({x: Math.random() * innerWidth, y: Math.random() * innerHeight, r: Math.random() * 2.5 + .7, p: Math.random() * 6}));
}
function snow() {
  ctx.clearRect(0, 0, canvas.width, canvas.height); ctx.fillStyle = '#ffffffb0';
  for (const f of flakes) {
    f.y += f.r * .45; f.p += .01; f.x += Math.sin(f.p) * .4;
    if (f.y > canvas.height) { f.y = -5; f.x = Math.random() * canvas.width; }
    ctx.beginPath(); ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2); ctx.fill();
  }
  requestAnimationFrame(snow);
}
addEventListener('resize', resize); resize(); snow();
addEventListener('hashchange', route);
load().then(route);
setInterval(() => { if ($('#chat').classList.contains('active') && !document.hidden) loadChat(); }, 2000);
