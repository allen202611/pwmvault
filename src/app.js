(() => {
'use strict';

/* ================= 基础 ================= */
const $  = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const TE = new TextEncoder(), TD = new TextDecoder();
const b64 = b => btoa(String.fromCharCode(...new Uint8Array(b)));
const ub64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const uid = () => 'e' + Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
const nowISO = () => new Date().toISOString();
const fmtDate = iso => { if (!iso) return '—'; const d = new Date(iso); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };

const LS = { vault: 'pwm.env.v2', bak: 'pwm.env.v2.bak', paused: 'pwm.paused' };
const KDF = { name: 'argon2id', m: 65536, t: 3, p: 1 };

const TPL = {
  login: { ic: '🔑', name: '登录', acc: '账号 / 用户名' },
  app:   { ic: '📱', name: '程序', acc: '账号 / 用户名' },
  card:  { ic: '💳', name: '银行卡', acc: '卡号' },
  id:    { ic: '🆔', name: '证件', acc: '证件号码' },
  note:  { ic: '🗝', name: '机密笔记', acc: '标题说明' }
};
const TARGET_NAME = { domain: '网站', exe: '程序', window: '窗口标题' };
const FILL_LEVEL_NAME = ['直接写入', '模拟键盘打字', '先点一下再打字', '复制粘贴'];

const S = {
  key: null, kdf: null, saltB64: null,
  data: null, filter: 'all', q: '', active: null, revealed: false,
  last: Date.now(), demo: false, paused: (() => { try { return localStorage.getItem(LS.paused) === '1'; } catch (e) { return false; } })(),
  settings: { autoLock: 300, clipClear: 30, genLen: 18, genSym: true, svcPort: '47851', svcToken: '', svcSubmit: true },
  /* 折叠树：expanded 里记的是已展开的分组，默认全部折叠 */
  expanded: new Set(), treeRows: [], treeSel: -1,
  /* 查看密码：明文状态（按条目记）、主密码校验通过时间 */
  revealedMap: {}, masterOkAt: 0,
  /* 模板面板最近用过（demo 只存内存，不写入库） */
  recentTpl: [],
  /* 自动打字失败计数（按条目 id，会话内记忆） */
  autoFails: {},
  sync: null
};

const REVEAL_SECONDS = 30;
const MASTER_REUSE_MS = 5 * 60 * 1000;

/* ================= 加密：Argon2id + AES-256-GCM ================= */
async function deriveAesKey(password, saltBytes, kdf) {
  const r = await argon2.hash({
    pass: password, salt: saltBytes,
    time: kdf.t, mem: kdf.m, parallelism: kdf.p,
    hashLen: 32, type: argon2.ArgonType.Argon2id
  });
  return crypto.subtle.importKey('raw', r.hash, { name: 'AES-GCM' }, false, ['encrypt', 'decrypt']);
}
async function seal(obj, key, kdf) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: TE.encode('pwm-v2') }, key, TE.encode(JSON.stringify(obj)));
  return { app: 'pwm', v: 2, kdf: { ...kdf }, iv: b64(iv), ct: b64(ct), savedAt: nowISO() };
}
async function unseal(env, key) {
  const pt = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: ub64(env.iv), additionalData: TE.encode('pwm-v2') }, key, ub64(env.ct));
  return JSON.parse(TD.decode(pt));
}
const readEnv = () => { try { return JSON.parse(localStorage.getItem(LS.vault) || 'null'); } catch (e) { return null; } };

/* ================= 存取 ================= */
let saveTimer = null, flashT = null;
function save(now) {
  if (!S.key || !S.data || S.demo) return;
  clearTimeout(saveTimer);
  const run = async () => {
    try {
      const env = await seal({ entries: S.data.entries, settings: S.settings, audit: Array.isArray(S.data.audit) ? S.data.audit : [] }, S.key, S.kdf);
      const old = localStorage.getItem(LS.vault);
      if (old) localStorage.setItem(LS.bak, old);
      localStorage.setItem(LS.vault, JSON.stringify(env));
      const h = $('#savedHint');
      if (h) { h.textContent = '已加密保存'; clearTimeout(flashT); flashT = setTimeout(() => { if (h) h.textContent = '改动自动保存'; }, 1500); }
    } catch (e) { toast('保存失败：' + e.message); }
  };
  if (now) run(); else saveTimer = setTimeout(run, 280);
}

/* ================= 组件 ================= */
function toast(txt, ms = 1900) {
  const host = $('#toastHost'), el = document.createElement('div');
  el.className = 'toast'; el.textContent = txt; host.appendChild(el);
  setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 260); }, ms);
}
function sheet(title, bodyHTML, footHTML) {
  const host = $('#sheetHost');
  host.innerHTML = `<div class="veil"></div><div class="sheet glass">
    <header><h3>${esc(title)}</h3><button class="btn icon ghost" id="sheetX">✕</button></header>
    <div class="body">${bodyHTML}</div>${footHTML ? `<div class="foot">${footHTML}</div>` : ''}</div>`;
  host.classList.add('show');
  $('#sheetX', host).onclick = closeSheet;
  $('.veil', host).onclick = closeSheet;
  return host;
}
function closeSheet() { const h = $('#sheetHost'); h.classList.remove('show'); h.innerHTML = ''; }

/* ================= 剪贴板 ================= */
let clipTimer = null, clipTick = null, clipVal = '';
function fallbackCopy(t) {
  const ta = document.createElement('textarea');
  ta.value = t; ta.style.cssText = 'position:fixed;opacity:0;left:0;top:0';
  document.body.appendChild(ta); ta.select();
  try { document.execCommand('copy'); } catch (e) {}
  ta.remove();
}
async function copyText(text, label, secret) {
  if (!text) { toast('这一项是空的'); return; }
  try { await navigator.clipboard.writeText(text); } catch (e) { fallbackCopy(text); }
  clipVal = text;
  if (secret && S.settings.clipClear > 0) {
    showClipBar(S.settings.clipClear);
    clearTimeout(clipTimer);
    clipTimer = setTimeout(clearClip, S.settings.clipClear * 1000);
  }
  toast(label + '已复制' + (secret && S.settings.clipClear > 0 ? ` · ${S.settings.clipClear} 秒后清空` : ''));
}
async function clearClip() {
  clearInterval(clipTick); $('#clipBar').classList.remove('show');
  if (!clipVal) return;
  clipVal = '';
  try { await navigator.clipboard.writeText(''); } catch (e) { fallbackCopy(' '); }
}
function showClipBar(sec) {
  const bar = $('#clipBar'); bar.classList.add('show');
  let left = sec; $('#clipSec').textContent = left;
  clearInterval(clipTick);
  clipTick = setInterval(() => {
    left--;
    if (left <= 0) { clearInterval(clipTick); bar.classList.remove('show'); }
    else $('#clipSec').textContent = left;
  }, 1000);
}

/* ================= 强度 / 生成 ================= */
function entropyOf(pw) {
  if (!pw) return 0;
  let pool = 0;
  if (/[a-z]/.test(pw)) pool += 26;
  if (/[A-Z]/.test(pw)) pool += 26;
  if (/[0-9]/.test(pw)) pool += 10;
  if (/[^a-zA-Z0-9]/.test(pw)) pool += 32;
  let bits = pw.length * Math.log2(pool || 1);
  if (/^(.)\1+$/.test(pw)) bits = Math.min(bits, 10);
  if (/^(0123|1234|123456|abcdef|qwerty|password|admin|888888)/i.test(pw)) bits = Math.min(bits, 16);
  return Math.round(bits);
}
const strengthLabel = b => b < 36 ? ['很弱', 'var(--danger)'] : b < 56 ? ['偏弱', 'var(--warn)'] : b < 80 ? ['够用', 'var(--ok)'] : ['很强', 'var(--accent)'];
function genPassword(len, sym) {
  const pool = 'abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789' + (sym ? '!@#$%^&*-_=+?' : '');
  const buf = crypto.getRandomValues(new Uint32Array(len));
  let out = ''; for (let i = 0; i < len; i++) out += pool[buf[i] % pool.length];
  return out;
}

/* ================= TOTP ================= */
const B32 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
function base32ToBytes(s) {
  const clean = String(s || '').toUpperCase().replace(/[^A-Z2-7]/g, '');
  let bits = 0, val = 0, out = [];
  for (const ch of clean) {
    val = (val << 5) | B32.indexOf(ch); bits += 5;
    if (bits >= 8) { out.push((val >>> (bits - 8)) & 0xff); bits -= 8; }
  }
  return new Uint8Array(out);
}
async function totpCode(secret, period = 30) {
  const raw = base32ToBytes(secret);
  if (!raw.length) return null;
  const key = await crypto.subtle.importKey('raw', raw, { name: 'HMAC', hash: 'SHA-1' }, false, ['sign']);
  const ctr = Math.floor(Date.now() / 1000 / period);
  const buf = new ArrayBuffer(8); new DataView(buf).setUint32(4, ctr);
  const sig = new Uint8Array(await crypto.subtle.sign('HMAC', key, buf));
  const off = sig[sig.length - 1] & 0xf;
  const code = (((sig[off] & 0x7f) << 24) | (sig[off + 1] << 16) | (sig[off + 2] << 8) | sig[off + 3]) % 1e6;
  return String(code).padStart(6, '0');
}

/* ================= 目标匹配（同域后缀精确匹配 + 显式排除） ================= */
const PUBLIC_SUFFIX = new Set(['com', 'net', 'org', 'cn', 'io', 'co', 'gov', 'edu', 'me', 'app', 'dev', 'cc', 'top', 'xyz', 'info', 'biz',
  'com.cn', 'net.cn', 'org.cn', 'gov.cn', 'edu.cn', 'co.uk', 'co.jp', 'com.hk', 'com.tw', 'co.kr']);

function normHost(v) {
  let s = String(v || '').trim().toLowerCase();
  s = s.replace(/^[a-z]+:\/\//, '').split('/')[0].split('?')[0].split('#')[0];
  s = s.split('@').pop();
  s = s.replace(/:\d+$/, '');
  return s.replace(/\.$/, '');
}
function domainHit(host, target) {
  host = normHost(host); target = normHost(target);
  if (!host || !target) return false;
  return host === target || host.endsWith('.' + target);
}
function basename(p) { return String(p || '').trim().toLowerCase().replace(/^.*[\\\/]/, ''); }

/* ---------- 折叠树分组：取注册域（eTLD+1），无域名目标归「其他程序」 ---------- */
function regDomain(host) {
  const h = normHost(host); if (!h) return null;
  const parts = h.split('.');
  if (parts.length >= 3 && PUBLIC_SUFFIX.has(parts.slice(-2).join('.'))) return parts.slice(-3).join('.');
  return parts.slice(-2).join('.');
}
function groupKey(e) {
  const d = (e.targets || []).find(t => t.type === 'domain');
  if (d && d.value) { const r = regDomain(d.value); if (r && !PUBLIC_SUFFIX.has(r)) return r; }
  return null;
}
const gkOf = k => k || '__other__';
function groupLabel(key) { return key ? key.replace(/^www\./, '') : '其他程序'; }
function entryMatch(e, q) {
  if (!q) return true;
  const hay = [e.title, e.account, e.url, (e.tags || []).join(' '), (e.targets || []).map(t => t.value).join(' ')];
  /* 机密笔记的正文不进搜索，只搜标题和标签 */
  if (e.template !== 'note') hay.push(e.notes);
  return hay.join(' ').toLowerCase().includes(q);
}
function condMatch(e) {
  if (e.deletedAt) return false;
  if (S.filter === 'fav' && !e.fav) return false;
  if (S.filter === 'weak' && entropyOf(e.password) < 56) return false;
  if (['login', 'app', 'card', 'id', 'note'].includes(S.filter) && e.template !== S.filter) return false;
  return true;
}
function expiryInfo(e) {
  if (!e.expiresAt) return null;
  const d = new Date(e.expiresAt); if (isNaN(d)) return null;
  const days = Math.ceil((d - Date.now()) / 864e5);
  if (days < 0) return { cls: 'exp', label: '已过期' };
  if (days <= 7) return { cls: 'soon', label: '即将到期' };
  return null;
}

/** 判断某个身份是否命中目标 */
function hitTarget(e, kind, value) {
  const ex = (e.excludes || []).map(normHost).filter(Boolean);
  if (kind === 'domain' && ex.some(d => domainHit(value, d))) return false;
  return (e.targets || []).some(t => {
    if (t.type === 'domain' && kind === 'domain') return domainHit(value, t.value);
    if (t.type === 'exe' && kind === 'exe') return basename(t.value) === basename(value);
    if (t.type === 'window' && kind === 'window') return !!t.value && String(value).toLowerCase().includes(t.value.toLowerCase());
    return false;
  });
}

/** 三级消歧：上下文 → 浮层选择 → 拒绝填充 */
function resolveIdentity(kind, value) {
  if (S.paused) return { action: 'paused', list: [] };
  const list = allEntries().filter(e => !e.deletedAt && hitTarget(e, kind, value));
  if (!list.length) return { action: 'none', list };
  if (list.length === 1) return { action: 'fill', pick: list[0], list };
  const recent = list.filter(e => e.lastUsedAt && Date.now() - new Date(e.lastUsedAt).getTime() < 7 * 864e5)
    .sort((a, b) => new Date(b.lastUsedAt) - new Date(a.lastUsedAt));
  if (recent.length === 1) return { action: 'fill', pick: recent[0], list, why: '按最近 7 天使用记录' };
  return { action: 'choose', list };
}

/* ================= 查询 ================= */
const allEntries = () => (S.data?.entries || []);
const cur = () => allEntries().find(e => e.id === S.active) || null;
function targetCount(title) {
  return allEntries().filter(e => !e.deletedAt && e.title === title && e.template === 'login').length;
}
function filtered() {
  const q = S.q.trim().toLowerCase();
  let list = allEntries().filter(e => S.filter === 'trash' ? !!e.deletedAt : condMatch(e) && entryMatch(e, q));
  list.sort((a, b) => (b.fav ? 1 : 0) - (a.fav ? 1 : 0) || (a.title || '').localeCompare(b.title || '', 'zh-Hans-CN'));
  return list;
}

/* ================= 渲染 ================= */
function avatarOf(e, t) {
  const chars = [...String(e.title || '').trim()];
  return chars.length ? chars[0].toUpperCase() : (t || {}).ic || '·';
}

function renderNav() {
  const live = allEntries().filter(e => !e.deletedAt);
  const counts = {
    all: live.length, fav: live.filter(e => e.fav).length, weak: live.filter(e => entropyOf(e.password) < 56).length,
    trash: allEntries().length - live.length
  };
  const items = [['all', '📚', '全部'], ['fav', '★', '收藏'], ['weak', '⚠️', '弱密码'],
    ['login', '🔑', '登录'], ['app', '📱', '程序'], ['card', '💳', '银行卡'], ['id', '🆔', '证件'], ['note', '🗝', '机密笔记'],
    ['trash', '🗑', '回收站']];
  $('#side').innerHTML = `<div class="navtitle">身份</div>` + items.map(([k, ic, name]) => {
    const n = counts[k] ?? live.filter(e => e.template === k).length;
    return `<button class="navitem ${S.filter === k ? 'on' : ''}" data-f="${k}"><span class="ic">${ic}</span><span>${name}</span><span class="cnt">${n}</span></button>`;
  }).join('');
  $$('#side .navitem').forEach(b => b.onclick = () => { S.filter = b.dataset.f; renderNav(); renderList(); });
}

/* 搜索命中文字高亮（转义后包 <mark>） */
function hl(text, q) {
  const s = esc(text ?? '');
  if (!q) return s;
  const idx = s.toLowerCase().indexOf(q);
  if (idx < 0) return s;
  return s.slice(0, idx) + '<mark class="hit">' + s.slice(idx, idx + q.length) + '</mark>' + s.slice(idx + q.length);
}

function buildGroups(list) {
  const map = new Map();
  list.forEach(e => {
    const k = groupKey(e);
    if (!map.has(k)) map.set(k, []);
    map.get(k).push(e);
  });
  return [...map.entries()].map(([k, arr]) => ({ key: k, label: groupLabel(k), entries: arr }))
    .sort((a, b) => (b.entries.some(e => e.fav) ? 1 : 0) - (a.entries.some(e => e.fav) ? 1 : 0) || a.label.localeCompare(b.label, 'zh-Hans-CN'));
}

function cardHTML(e, q) {
  const t = TPL[e.template] || TPL.login;
  const exp = expiryInfo(e);
  return `<button class="card ${e.deletedAt ? 'trash' : ''} ${S.active === e.id ? 'on' : ''}" data-id="${e.id}" data-row="child">
    <span class="av" style="background:linear-gradient(160deg,#9be9ff,#7fd0ff)">${esc(avatarOf(e, t))}</span>
    <span class="tx">
      <span class="t1">${hl(e.title || '未命名', q)}${exp ? `<span class="badge-exp ${exp.cls}">${exp.label}</span>` : ''}</span>
      <span class="t2">${hl(e.account || (e.targets || []).map(x => x.value).join(' · ') || t.name, q)}</span>
    </span>
    ${e.fav ? '<span class="star">★</span>' : ''}
  </button>`;
}

function renderList() {
  const box = $('#listBox');
  const q = S.q.trim().toLowerCase();
  const list = filtered();
  S.treeRows = [];

  if (!list.length) {
    box.innerHTML = `<div class="empty"><div class="big">${q ? '🔍' : S.filter === 'trash' ? '🗑' : '🗂'}</div>${
      q ? '没找到匹配的条目' : S.filter === 'trash' ? '回收站是空的' : '这里还空着<br>点右上角「＋ 新建」加第一条'}</div>`;
    return;
  }

  /* 回收站保持平铺，不分组 */
  if (S.filter === 'trash') {
    box.innerHTML = list.map(e => cardHTML(e, q)).join('');
    $$('#listBox [data-row]').forEach((el, i) => S.treeRows.push({ type: 'child', id: el.dataset.id, parentKey: null }));
    $$('#listBox .card').forEach(b => b.onclick = () => openEntry(b.dataset.id));
    paintTreeSel();
    return;
  }

  const groups = buildGroups(list);
  const html = groups.map(g => {
    const nameHit = g.label.toLowerCase().includes(q);
    const kids = g.entries.filter(e => entryMatch(e, q) || nameHit);
    if (q && !kids.length && !nameHit) return '';
    const expanded = q ? true : S.expanded.has(gkOf(g.key));
    return `<div class="tree-group ${expanded ? 'open' : ''}" data-gkey="${esc(gkOf(g.key))}">
      <button class="tree-parent ${expanded ? 'open' : ''}" data-row="parent" data-gkey="${esc(gkOf(g.key))}">
        <span class="arrow">▸</span>
        <span class="gname">${hl(g.label, q)}</span>
        <span class="gmeta">${kids.length} 个身份</span>
      </button>
      <div class="tree-children" ${expanded ? '' : 'hidden'}>
        ${kids.map(e => cardHTML(e, q)).join('')}
      </div>
    </div>`;
  }).join('');
  box.innerHTML = html || `<div class="empty"><div class="big">🔍</div>没找到匹配的条目</div>`;

  /* 登记可见行（父行 + 展开的子行）供键盘导航 */
  $$('#listBox .tree-group').forEach(gEl => {
    const gk = gEl.dataset.gkey;
    const p = $('.tree-parent', gEl);
    if (p) S.treeRows.push({ type: 'parent', key: gk, parentKey: gk });
    if (!p || p.classList.contains('open')) {
      $$('.card', gEl).forEach(c => S.treeRows.push({ type: 'child', id: c.dataset.id, parentKey: gk }));
    }
  });

  $$('#listBox .tree-parent').forEach(b => b.onclick = () => toggleGroup(b.dataset.gkey === '__other__' ? null : b.dataset.gkey));
  $$('#listBox .card').forEach(b => b.onclick = () => openEntry(b.dataset.id));
  paintTreeSel();
}

function toggleGroup(key) {
  const k = gkOf(key);
  S.expanded.has(k) ? S.expanded.delete(k) : S.expanded.add(k);
  renderList();
}

function paintTreeSel() {
  $$('#listBox [data-row]').forEach(el => el.classList.remove('sel'));
  if (S.treeSel < 0 || !S.treeRows[S.treeSel]) return;
  const row = S.treeRows[S.treeSel];
  const el = $(`#listBox [data-row="${row.type === 'parent' ? 'parent' : 'child'}"]${row.type === 'parent' ? `[data-gkey="${row.key}"]` : `[data-id="${row.id}"]`}`);
  if (el) { el.classList.add('sel'); el.scrollIntoView({ block: 'nearest' }); }
}

function handleTreeKey(ev) {
  if (!S.treeRows.length) return false;
  const move = d => {
    S.treeSel = S.treeSel < 0 ? (d > 0 ? 0 : S.treeRows.length - 1) : Math.max(0, Math.min(S.treeRows.length - 1, S.treeSel + d));
    paintTreeSel();
  };
  if (ev.key === 'ArrowDown') { ev.preventDefault(); move(1); return true; }
  if (ev.key === 'ArrowUp') { ev.preventDefault(); move(-1); return true; }
  if (ev.key === 'ArrowRight' || ev.key === 'ArrowLeft') {
    ev.preventDefault();
    const row = S.treeRows[S.treeSel]; if (!row) return true;
    const gk = row.parentKey;
    if (ev.key === 'ArrowRight') {
      if (!S.expanded.has(gk)) { S.expanded.add(gk); renderList(); }
    } else {
      if (S.expanded.has(gk)) { S.expanded.delete(gk); renderList(); }
      if (row.type === 'child') {
        const pi = S.treeRows.findIndex(r => r.type === 'parent' && r.parentKey === gk);
        if (pi >= 0) { S.treeSel = pi; paintTreeSel(); }
      }
    }
    return true;
  }
  if (ev.key === 'Enter') {
    ev.preventDefault();
    const row = S.treeRows[S.treeSel]; if (!row) return true;
    if (row.type === 'parent') toggleGroup(row.key === '__other__' ? null : row.key);
    else openEntry(row.id);
    return true;
  }
  return false;
}

function openEntry(id) {
  Object.values(S.revealedMap).forEach(st => { if (st.timer) clearInterval(st.timer); });
  S.revealedMap = {};
  S.active = id; S.revealed = false;
  renderList(); renderDetail();
  $('#detailBox').classList.add('show');
}

/* ================= 查看密码 / 正文：二次确认 + 30 秒自动隐藏 + 审计 ================= */
const rkey = (e, kind) => e.id + ':' + kind;
function revealBarHTML(e, kind) {
  const st = S.revealedMap[rkey(e, kind)]; if (!st) return '';
  const pct = (st.sec / REVEAL_SECONDS * 100).toFixed(1);
  return `<div class="revealbar">
    <div class="rv-track" id="rvBar"><i style="width:${pct}%"></i></div>
    <span class="rv-sec" id="rvSec">${st.hold ? '已保持显示' : st.sec + ' 秒后自动隐藏'}</span>
    <button class="btn" data-act="hold-reveal" data-kind="${kind}">${st.hold ? '已保持' : '保持显示'}</button>
    <button class="btn ghost" data-act="hide-reveal" data-kind="${kind}">隐藏</button>
  </div>`;
}
function stopRevealTimer(e, kind) {
  const st = S.revealedMap[rkey(e, kind)];
  if (st && st.timer) { clearInterval(st.timer); st.timer = null; }
}
function startReveal(e, kind) {
  stopRevealTimer(e, kind);
  const st = { hold: false, sec: REVEAL_SECONDS, timer: null };
  S.revealedMap[rkey(e, kind)] = st;
  st.timer = setInterval(() => {
    const cur = S.revealedMap[rkey(e, kind)]; if (!cur || cur.hold) return;
    cur.sec--;
    if (cur.sec <= 0) { hideReveal(e, kind); return; }
    const bar = $('#rvBar i'), secEl = $('#rvSec');
    if (bar) bar.style.width = (cur.sec / REVEAL_SECONDS * 100).toFixed(1) + '%';
    if (secEl) secEl.textContent = cur.sec + ' 秒后自动隐藏';
  }, 1000);
  renderDetail();
}
function holdReveal(e, kind) {
  const st = S.revealedMap[rkey(e, kind)]; if (!st) return;
  stopRevealTimer(e, kind);
  st.hold = true;
  renderDetail();
}
function hideReveal(e, kind) {
  stopRevealTimer(e, kind);
  delete S.revealedMap[rkey(e, kind)];
  renderDetail();
}
async function verifyMaster(pw) {
  const env = readEnv(); if (!env) return false;
  const kdf = env.kdf || KDF;
  try {
    const key = await deriveAesKey(pw, ub64(kdf.salt), kdf);
    await unseal(env, key);
    return true;
  } catch (e) { return false; }
}
function addAudit(target, result, kind) {
  if (!S.data) return;
  S.data.audit = Array.isArray(S.data.audit) ? S.data.audit : [];
  S.data.audit.push({ at: nowISO(), kind: kind || 'reveal', target: target || '未命名', result });
  if (S.data.audit.length > 200) S.data.audit = S.data.audit.slice(-200);
  save();
}
function fmtTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso), p = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
function requestReveal(e, kind) {
  const body = kind === 'notes' ? e.notes : e.password;
  if (!body) { toast(kind === 'notes' ? '这条正文是空的' : '这一项没有密码'); return; }
  if (S.revealedMap[rkey(e, kind)]) { hideReveal(e, kind); return; }
  if (S.demo) { addAudit(e.title, 'ok'); startReveal(e, kind); return; }
  if (Date.now() - S.masterOkAt < MASTER_REUSE_MS) { addAudit(e.title, 'ok'); startReveal(e, kind); return; }
  openMasterSheet(e, kind);
}
function openMasterSheet(e, kind) {
  const isNote = kind === 'notes';
  sheet(isNote ? '查看内容前，再输一次主密码' : '查看密码前，再输一次主密码', `
    <div class="note" style="margin-bottom:12px">这一步是防止别人借用你已经解锁的电脑偷看${isNote ? '正文' : '密码'}。主密码只在当场用来解密校验，不会被保存。</div>
    <div class="stack">
      <div><label class="lab">主密码</label><input id="rvPw" type="password" autocomplete="current-password" placeholder="请输入主密码" spellcheck="false"></div>
      <div class="msg" id="rvMsg"></div>
    </div>`,
    `<button class="btn" id="rvCancel">取消</button><button class="btn primary" id="rvOk">确认查看</button>`);
  $('#rvCancel').onclick = closeSheet;
  $('#rvPw').addEventListener('keydown', ev => { if (ev.key === 'Enter') $('#rvOk').click(); });
  $('#rvOk').onclick = async () => {
    const pw = $('#rvPw').value;
    if (!pw) return $('#rvMsg').textContent = '请输入主密码';
    $('#rvOk').disabled = true; $('#rvMsg').textContent = '正在校验…';
    const ok = await verifyMaster(pw);
    if (ok) {
      S.masterOkAt = Date.now();
      addAudit(e.title, 'ok');
      closeSheet(); startReveal(e, kind);
    } else {
      addAudit(e.title, 'wrong-master');
      $('#rvOk').disabled = false;
      $('#rvMsg').textContent = '主密码不对，再试一次';
      $('#rvPw').select();
    }
  };
  setTimeout(() => $('#rvPw').focus(), 60);
}

let totpTimer = null;
function renderDetail() {
  clearInterval(totpTimer);
  const box = $('#detailBox'), e = cur();
  if (!e) {
    box.innerHTML = `<div class="empty" style="margin:auto"><div class="big">🔐</div>
      左边选一条身份，或新建一条<br><span style="font-size:12px;color:#6b7794">所有内容只在这台设备上加密保存，不上传</span></div>`;
    return;
  }
  const t = TPL[e.template] || TPL.login;
  const bits = entropyOf(e.password), [sl, sc] = strengthLabel(bits);
  const hist = e.history || [];
  const targets = e.targets || [];
  const isNote = e.template === 'note';
  const pwRevealed = !!S.revealedMap[rkey(e, 'password')];
  const noteRevealed = !!S.revealedMap[rkey(e, 'notes')];
  const exp = expiryInfo(e);
  box.innerHTML = `<div class="detail-in">
    <div class="dhead">
      <div class="av">${esc(avatarOf(e, t))}</div>
      <div style="min-width:0">
        <h3>${esc(e.title || '未命名')}</h3>
        <div class="meta"><span class="tag">${t.ic} ${t.name}</span>
          ${isNote
            ? (exp ? `<span class="badge-exp ${exp.cls}">${exp.label}</span>` : '<span style="color:#6b7794">机密笔记</span>')
            : (e.password ? `<span style="color:${sc}">${sl} · 强度 ${bits} 分</span>` : '<span style="color:#6b7794">无密码</span>')}
          <span style="color:#5f6c88">更新于 ${fmtDate(e.updatedAt)}</span></div>
      </div>
      <div class="spacer" style="flex:1"></div>
      <button class="btn icon ${e.fav ? '' : 'ghost'}" data-act="fav">${e.fav ? '★' : '☆'}</button>
      <button class="btn icon ghost" data-act="close">✕</button>
    </div>

    <div class="quick">
      ${isNote
        ? '<button class="btn" data-act="copy-note">复制内容</button>'
        : `${e.password ? '<button class="btn primary" data-act="copy-pw">复制密码</button>' : ''}
        ${e.account ? '<button class="btn" data-act="copy-user">复制账号</button>' : ''}
        ${e.password ? '<button class="btn" data-act="copy-both">复制账号+密码</button>' : ''}
        ${e.url ? '<button class="btn" data-act="open">打开</button>' : ''}
        <button class="btn" data-act="gen">${e.password ? '换成强密码' : '生成密码'}</button>`}
    </div>
    <div id="autoFallback"></div>

    <div class="grp">
      <div><label class="lab">名称</label><input data-k="title" value="${esc(e.title)}" placeholder="例如：招商银行 / 微信 / GitHub"></div>
      <div class="row2">
        ${isNote
          ? `<div><label class="lab">到期日（可选）</label><input type="date" data-k="expiresAt" value="${esc(e.expiresAt || '')}"></div>`
          : `<div><label class="lab">${t.acc}</label><input data-k="account" value="${esc(e.account)}" placeholder="手机号 / 邮箱 / 用户名"></div>`}
        <div><label class="lab">类型</label>
          <select data-k="template">${Object.entries(TPL).map(([k, v]) => `<option value="${k}" ${e.template === k ? 'selected' : ''}>${v.ic} ${v.name}</option>`).join('')}</select>
        </div>
      </div>
      ${!isNote ? `<div>
        <label class="lab">密码</label>
        <div class="secretline">
          <div class="ptxt" id="pwText">${pwRevealed ? esc(e.password) : '•'.repeat(Math.min(24, Math.max(8, (e.password || '').length)))}</div>
          <button class="btn" data-act="reveal" data-kind="password">${pwRevealed ? '🙈 隐藏' : '查看密码'}</button>
          <button class="btn icon" data-act="editpw" title="直接编辑">✎</button>
        </div>
        ${pwRevealed ? revealBarHTML(e, 'password') : ''}
        ${S.demo && !isNote ? '<div class="note" style="margin-top:6px">演示数据，不用确认主密码。</div>' : ''}
      </div>` : ''}
      ${e.template === 'login' ? `<div><label class="lab">网址</label><input data-k="url" value="${esc(e.url)}" placeholder="https://…"></div>` : ''}
      ${e.template === 'login' || e.template === 'app' ? `<div>
        <label class="lab">两步验证码（填了就自动出 6 位动态码）</label>
        <input data-k="totp" value="${esc(e.totp)}" placeholder="JBSWY3DPEHPK3PXP" class="mono" spellcheck="false">
      </div><div id="totpBox"></div>` : ''}
      ${isNote ? `<div class="note-body">
        <label class="lab">正文</label>
        ${noteRevealed
          ? `<textarea data-k="notes" id="noteText" rows="10" class="note-ta" placeholder="写在这里…">${esc(e.notes)}</textarea>
             ${revealBarHTML(e, 'notes')}`
          : `<div class="secretline">
              <div class="ptxt">已隐藏 · 共 ${(e.notes || '').length} 字</div>
              <button class="btn" data-act="reveal" data-kind="notes">查看内容</button>
            </div>`}
        ${S.demo ? '<div class="note" style="margin-top:6px">演示数据，不用确认主密码。</div>' : ''}
      </div>` : ''}
    </div>

    ${!isNote ? `<div class="sect">
      <div class="sect-h"><h4>绑定的网站 / 程序</h4><button class="btn" data-act="add-target">＋ 添加</button></div>
      <div id="targetRows">${targets.length ? '' : '<div class="note">还没绑定。绑了网站或程序，自动填的时候才知道该用哪条。</div>'}</div>
      ${e.excludes && e.excludes.length ? `<div class="note" style="margin-top:8px">排除：${e.excludes.map(x => `<span class="tchip">${esc(x)}</span>`).join(' ')}</div>` : ''}
    </div>` : ''}

    ${!isNote ? `<div class="sect">
      <div class="sect-h"><h4>自动填的方式</h4></div>
      <div class="row2">
        <div><select data-k="fillPolicy">
          ${[['auto','自动选最合适的'],['l0','直接写入（最快）'],['l1','模拟键盘打字（兼容性最好）'],['paste','只用复制粘贴']]
            .map(([v,n]) => `<option value="${v}" ${(e.fillPolicy||'auto')===v?'selected':''}>${n}</option>`).join('')}
        </select></div>
        <div class="note" style="align-self:center">${e.lastFill ? `上次方式：${FILL_LEVEL_NAME[e.lastFill.level] || '复制粘贴'} · ${fmtDate(e.lastFill.at)}${e.lastFill.ok ? '' : '（没写进去）'}` : '还没有填充记录'}</div>
      </div>
      <div class="note">填完会检查是否写进去了；写不进就换一种办法；几种都不成才报错，不会闷头乱填。</div>
    </div>` : ''}

    <div class="sect">
      <div class="sect-h"><h4>自定义字段</h4><button class="btn" data-act="add-field">＋ 添加</button></div>
      <div id="fieldRows"></div>
    </div>

    ${hist.length && !isNote ? `<div class="sect">
      <div class="sect-h"><h4>密码历史（${hist.length}）</h4></div>
      <div class="hist">${hist.slice().reverse().map((h, i) => `<div class="h"><code>${esc(h.password.slice(0, 3))}•••${esc(h.password.slice(-2))}</code><span>${fmtDate(h.at)}</span><button class="btn" dataact="restore" data-i="${hist.length - 1 - i}">恢复</button></div>`).join('')}</div>
    </div>` : ''}

    <div class="grp">
      <div><label class="lab">标签（逗号分隔）</label><input data-k="tags" value="${esc((e.tags || []).join(','))}" placeholder="工作, 家庭, 常用"></div>
      ${!isNote ? `<div><label class="lab">备注</label><textarea data-k="notes" placeholder="安全问题、绑定手机、备用码…">${esc(e.notes)}</textarea></div>` : ''}
    </div>

    <div class="dfoot">
      ${e.deletedAt
        ? `<button class="btn" data-act="restore">恢复</button><button class="btn danger" data-act="purge">彻底删除</button>`
        : `<button class="btn danger" data-act="del">移到回收站</button>`}
      <span class="note" id="savedHint">改动自动保存</span>
    </div>
  </div>`;

  renderTargetRows(e);
  renderFieldRows(e);
  if (e.totp) renderTotp(e);
}

function renderTargetRows(e) {
  const box = $('#targetRows'); if (!box) return;
  const list = e.targets || [];
  if (!list.length) { box.innerHTML = '<div class="note" style="margin-bottom:8px">还没绑定目标。绑了域名/程序，填充时才知道该用哪个身份。</div>'; return; }
  box.innerHTML = list.map((t, i) => `<div class="trow" data-i="${i}">
    <select data-tk="type">${Object.entries(TARGET_NAME).map(([k, n]) => `<option value="${k}" ${t.type === k ? 'selected' : ''}>${n}</option>`).join('')}</select>
    <input data-tk="value" value="${esc(t.value)}" placeholder="${t.type === 'domain' ? 'example.com' : t.type === 'exe' ? '微信.exe' : '登录 - 微信'}">
    <button class="btn" data-act="del-target" data-i="${i}">✕</button>
  </div>`).join('');
}

function renderFieldRows(e) {
  const box = $('#fieldRows'); if (!box) return;
  const list = e.fields || [];
  box.innerHTML = (list.length ? list.map((f, i) => `<div class="frow" data-i="${i}">
      <input data-fk="k" value="${esc(f.k)}" placeholder="字段名">
      <input data-fk="v" value="${esc(f.v)}" placeholder="内容" ${f.secret ? 'type="password"' : ''}>
      <button class="btn" data-act="del-field" data-i="${i}">✕</button>
    </div>`).join('') : '<div class="note">没有自定义字段。银行卡的有效期、安全码，证件的发证机关，都可以加在这里。</div>');
}

async function renderTotp(e) {
  const paint = async () => {
    const c = cur(); if (!c || c.id !== e.id) return;
    const box = $('#totpBox'); if (!box) return;
    const code = await totpCode(e.totp);
    const left = 30 - (Math.floor(Date.now() / 1000) % 30);
    if (!code) { box.innerHTML = '<div class="note" style="color:var(--warn)">密钥不像 Base32，检查一下</div>'; return; }
    box.innerHTML = `<div class="totp">
      <div class="code">${code.slice(0, 3)} ${code.slice(3)}</div>
      <div class="bar"><i style="width:${(left / 30 * 100).toFixed(1)}%"></i></div>
      <button class="btn" data-act="copy-totp" data-code="${code}">复制</button></div>`;
  };
  await paint();
  clearInterval(totpTimer);
  totpTimer = setInterval(paint, 1000);
}

/* ================= 详情交互 ================= */
function bindDetail() {
  const box = $('#detailBox');

  box.addEventListener('focusin', ev => {
    if (ev.target.id === 'pwText') return;
  });
  box.addEventListener('input', ev => {
    const e = cur(); if (!e) return;
    const kEl = ev.target.closest('[data-k]');
    if (kEl) {
      const k = kEl.dataset.k, v = kEl.value;
      if (k === 'tags') e.tags = v.split(',').map(s => s.trim()).filter(Boolean);
      else if (k === 'password') e.password = v;
      else e[k] = v;
      e.updatedAt = nowISO();
      save();
      if (k === 'title' || k === 'account' || k === 'template') renderList();
      return;
    }
    const tRow = ev.target.closest('.trow');
    if (tRow && ev.target.dataset.tk) {
      e.targets[+tRow.dataset.i][ev.target.dataset.tk] = ev.target.value;
      e.updatedAt = nowISO(); save();
      if (ev.target.dataset.tk === 'type') renderTargetRows(e);
      return;
    }
    const fRow = ev.target.closest('.frow');
    if (fRow && ev.target.dataset.fk) {
      e.fields[+fRow.dataset.i][ev.target.dataset.fk] = ev.target.value;
      e.updatedAt = nowISO(); save();
    }
  });

  box.addEventListener('change', ev => {
    const e = cur(); if (!e) return;
    const kEl = ev.target.closest('[data-k]');
    if (!kEl) return;
    e[kEl.dataset.k] = kEl.value; e.updatedAt = nowISO(); save();
    if (kEl.dataset.k === 'template') { renderList(); renderDetail(); }
  });

  box.addEventListener('click', async ev => {
    const btn = ev.target.closest('[data-act]'); if (!btn) return;
    const e = cur(); if (!e) return;
    const act = btn.dataset.act;

    if (act === 'reveal') { requestReveal(e, btn.dataset.kind || 'password'); }
    if (act === 'hold-reveal') { holdReveal(e, btn.dataset.kind || 'password'); }
    if (act === 'hide-reveal') { hideReveal(e, btn.dataset.kind || 'password'); }
    if (act === 'copy-note') {
      if (!noteRevealed) { toast('先点「查看内容」再复制'); return; }
      copyText(e.notes, '正文', true);
    }
    if (act === 'editpw') {
      const v = prompt('直接修改密码（原密码会存进历史版本）：', e.password || '');
      if (v === null) return;
      pushHistory(e, v); e.password = v; e.updatedAt = nowISO(); save(true); renderDetail();
    }
    if (act === 'fav') { e.fav = !e.fav; e.updatedAt = nowISO(); save(); renderList(); renderDetail(); }
    if (act === 'close') { S.active = null; box.classList.remove('show'); renderList(); renderDetail(); }
    if (act === 'copy-pw') { markUsed(e); copyText(e.password, '密码', true); }
    if (act === 'copy-user') { copyText(e.account, '账号', false); }
    if (act === 'copy-both') { copyText((e.account || '') + '\n' + (e.password || ''), '账号+密码', true); }
    if (act === 'copy-totp') { copyText(btn.dataset.code, '动态码', true); }
    if (act === 'open') openWithService(e);
    if (act === 'retry-auto') { $('#autoFallback').innerHTML = ''; maybeAutotype(e, normHost(e.url)); }
    if (act === 'gen') {
      const pw = genPassword(S.settings.genLen, S.settings.genSym);
      pushHistory(e, pw); e.password = pw; e.updatedAt = nowISO();
      save(true); renderDetail();
    }
    if (act === 'add-target') { e.targets.push({ type: e.template === 'app' ? 'exe' : 'domain', value: '' }); e.updatedAt = nowISO(); save(); renderDetail(); }
    if (act === 'del-target') { e.targets.splice(+btn.dataset.i, 1); e.updatedAt = nowISO(); save(); renderDetail(); }
    if (act === 'add-field') { e.fields.push({ k: '', v: '', secret: false }); e.updatedAt = nowISO(); save(); renderDetail(); }
    if (act === 'del-field') { e.fields.splice(+btn.dataset.i, 1); e.updatedAt = nowISO(); save(); renderDetail(); }
    if (act === 'restore' && btn.dataset.i !== undefined) {
      const h = e.history[+btn.dataset.i]; if (!h) return;
      pushHistory(e, h.password); e.password = h.password; e.updatedAt = nowISO(); save(true); renderDetail(); toast('已恢复到 ' + fmtDate(h.at) + ' 的密码');
    }
    if (act === 'restore') { e.deletedAt = null; e.updatedAt = nowISO(); save(true); renderNav(); renderList(); renderDetail(); toast('已恢复'); }
    if (act === 'del') { e.deletedAt = nowISO(); save(true); S.active = null; box.classList.remove('show'); renderNav(); renderList(); renderDetail(); toast('已移到回收站'); }
    if (act === 'purge') {
      if (!confirm('彻底删除？这条就再也回不来了。')) return;
      S.data.entries = allEntries().filter(x => x.id !== e.id);
      save(true); S.active = null; renderNav(); renderList(); renderDetail();
    }
  });
}

function pushHistory(e, nextPw) {
  if (!e.password || e.password === nextPw) return;
  e.history = e.history || [];
  e.history.push({ password: e.password, at: nowISO() });
  if (e.history.length > 20) e.history = e.history.slice(-20);
}
function markUsed(e) { e.lastUsedAt = nowISO(); save(); }
function openUrl(u) {
  if (!u) return;
  let url = u.trim();
  if (!/^[a-z]+:\/\//i.test(url)) url = 'https://' + url;
  window.open(url, '_blank', 'noopener');
}

/* ================= 本地服务：票据 + 自动打字 ================= */
const AUTO_MSG = {
  NOT_READY: '这次没有自动登录：页面还没准备好，没敢乱敲。',
  FOCUS_LOST: '这次没有自动登录：焦点跑了（你切了窗口？），没继续输入。',
  BLOCKED: '这次没有自动登录：这个页面的输入框挡着外部输入（安全控件），只能复制粘贴。',
  ABORTED: '这次没有自动登录：等太久了，放弃。',
  DENIED: '这次没有自动登录：票据不被接受，权限不对。',
  PAUSED: '这次没有自动登录：自动填充已暂停。',
  FROZEN: '这次没有自动登录：太频繁了，先歇一下。',
  QUIET: '这次没有自动登录：太频繁了，先歇一下。',
  RATE: '这次没有自动登录：太频繁了，先歇一下。',
  NO_SERVICE: '这次没有自动登录：没连上本地服务，先复制粘贴吧。',
  FUSED: '这次没有自动登录：这条先别自动了，用复制粘贴。',
  NO_CONNECT: '这次没有自动登录：没连上本地服务。下面可以复制账号/密码，粘到网页里就行。'
};
function serviceCfg() {
  const s = S.settings || {};
  return { port: String(s.svcPort || '47851'), token: s.svcToken || '', submit: s.svcSubmit !== false };
}
function svcConnected() { const c = serviceCfg(); return !!c.port && !!c.token; }
async function rpc(method, params) {
  const c = serviceCfg();
  try {
    const r = await fetch(`http://127.0.0.1:${c.port}/rpc`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: c.token, method, params }) });
    return await r.json();
  } catch (e) { return { ok: false, result: 'error', code: 'NO_SERVICE', detail: e.message }; }
}
async function fetchSync() {
  const info = $('#svcInfo'); if (!info) return;
  const r = await rpc('sync', {});
  S.sync = r.ok ? r : null;
  if (!r.ok) { info.textContent = '本地服务没连上，只显示本机文件。'; const ar = $('#adoptRow'); if (ar) ar.hidden = true; return; }
  info.textContent = `数据目录：${r.dataDir || '—'} · 库版本 ${r.version || '—'} · 保存于 ${r.savedAt ? fmtDate(r.savedAt) : '—'}`;
  const adoptRow = $('#adoptRow'); if (adoptRow) adoptRow.hidden = !r.externalChange;
}
const failCount = e => S.autoFails[e.id] || 0;
const isFused = e => failCount(e) >= 3;
function recordFail(e) { S.autoFails[e.id] = failCount(e) + 1; save(); }
function resetFail(e) { if (S.autoFails[e.id]) delete S.autoFails[e.id]; save(); }
function normalizeUrl(u) {
  let url = String(u || '').trim();
  if (!/^[a-z]+:\/\//i.test(url)) url = 'https://' + url;
  return url;
}
async function openWithService(e) {
  if (!e.url) { toast('这条还没填网址'); return; }
  const host = normHost(e.url);
  const bound = (e.targets || []).filter(t => t.type === 'domain').map(t => t.value);
  if (bound.length && !bound.some(d => domainHit(host, d))) {
    addAudit(host, 'denied', 'open');
    toast('这个网址和你绑定的域名对不上，先确认一下');
    return;
  }
  window.open(normalizeUrl(e.url), '_blank', 'noopener');
  addAudit(host, 'ok', 'open');
  await maybeAutotype(e, host);
}
async function maybeAutotype(e, host) {
  if (!svcConnected()) { showFallback(e, 'NO_CONNECT'); return; }
  if (isFused(e)) { showFallback(e, 'FUSED'); return; }
  const tr = await rpc('ticket', { identityId: e.id, target: { kind: 'url', value: e.url }, purpose: '打开' });
  if (!tr.ok) { recordFail(e); addAudit(host, tr.code || 'NO_SERVICE', 'open'); showFallback(e, tr.code || 'NO_SERVICE', tr.detail); return; }
  const ticket = tr.ticket || (tr.result && tr.result.ticket);
  if (!ticket) { recordFail(e); showFallback(e, 'NO_SERVICE', '没拿到一次性票据'); return; }
  const ar = await rpc('autotype', { ticket, waitMs: 8000, submit: serviceCfg().submit, beforeTitle: document.title });
  if (ar.ok) { resetFail(e); markUsed(e); toast('已自动填入账号和密码'); renderDetail(); return; }
  recordFail(e); addAudit(host, ar.code || 'NO_SERVICE', 'open');
  showFallback(e, ar.code || 'NO_SERVICE', ar.detail);
}
function showFallback(e, reason, detail) {
  const box = $('#autoFallback'); if (!box) return;
  const msg = detail || AUTO_MSG[reason] || AUTO_MSG.NO_SERVICE;
  const fused = reason === 'FUSED';
  box.innerHTML = `<div class="note fb-msg">${esc(msg)}</div>
    <div class="quick">
      <button class="btn" data-act="copy-user">复制账号</button>
      <button class="btn" data-act="copy-pw">复制密码</button>
      ${fused ? '<button class="btn" data-act="retry-auto">再打一次</button>' : ''}
    </div>
    <div class="note fb-hint">如果没填上：先点一下网页上的账号框，再点『再打一次』。</div>`;
}

/* ================= 常用模板（写死在本地，不联网） ================= */
const TEMPLATES = [
  { id: 'qq',        name: 'QQ',        kind: 'login', target: 'qq.com',          targetType: 'domain', tags: ['社交'], color: '#12b7f5', glyph: 'Q' },
  { id: 'wechat',    name: '微信',      kind: 'app',   target: 'WeChat.exe',    targetType: 'exe',    tags: ['社交'], color: '#22c55e', glyph: '微' },
  { id: 'douyin',    name: '抖音',      kind: 'login', target: 'douyin.com',    targetType: 'domain', tags: ['社交'], color: '#3a3f4a', glyph: '抖' },
  { id: 'taobao',    name: '淘宝',      kind: 'login', target: 'taobao.com',    targetType: 'domain', tags: ['购物'], color: '#ff6a00', glyph: '淘' },
  { id: 'alipay',    name: '支付宝',    kind: 'login', target: 'alipay.com',    targetType: 'domain', tags: ['支付'], color: '#1677ff', glyph: '支' },
  { id: 'jd',        name: '京东',      kind: 'login', target: 'jd.com',        targetType: 'domain', tags: ['购物'], color: '#e1251b', glyph: '京' },
  { id: 'xhs',       name: '小红书',    kind: 'login', target: 'xiaohongshu.com', targetType: 'domain', tags: ['社交'], color: '#ff2442', glyph: '红' },
  { id: 'bilibili',  name: '哔哩哔哩',  kind: 'login', target: 'bilibili.com',  targetType: 'domain', tags: ['视频'], color: '#fb7299', glyph: 'B' },
  { id: 'weibo',     name: '微博',      kind: 'login', target: 'weibo.com',     targetType: 'domain', tags: ['社交'], color: '#e6162d', glyph: '博' },
  { id: 'zhihu',     name: '知乎',      kind: 'login', target: 'zhihu.com',     targetType: 'domain', tags: ['社区'], color: '#0066ff', glyph: '知' },
  { id: 'baidupan',  name: '百度网盘',  kind: 'login', target: 'pan.baidu.com', targetType: 'domain', tags: ['网盘'], color: '#06a7ff', glyph: '盘' },
  { id: 'microsoft', name: '微软',      kind: 'login', target: 'microsoft.com', targetType: 'domain', tags: ['工具'], color: '#5b9bd5', glyph: '微' },
  { id: 'apple',     name: '苹果',      kind: 'login', target: 'apple.com',     targetType: 'domain', tags: ['工具'], color: '#a2aaad', glyph: '苹' },
  { id: 'google',    name: 'Google',    kind: 'login', target: 'google.com',    targetType: 'domain', tags: ['工具'], color: '#4285f4', glyph: 'G' },
  { id: 'github',    name: 'GitHub',    kind: 'login', target: 'github.com',    targetType: 'domain', tags: ['开发'], color: '#8b949e', glyph: 'G' },
  { id: 'steam',     name: 'Steam',     kind: 'login', target: 'steampowered.com', targetType: 'domain', tags: ['游戏'], color: '#4a6fa5', glyph: 'S' },
  { id: 'dingtalk',  name: '钉钉',      kind: 'login', target: 'dingtalk.com',  targetType: 'domain', tags: ['办公'], color: '#1677ff', glyph: '钉' },
  { id: 'mail163',   name: '163 邮箱', kind: 'login', target: 'mail.163.com',  targetType: 'domain', tags: ['邮箱'], color: '#c8161d', glyph: '邮' },
  { id: 'router',    name: '路由器',    kind: 'login', target: '192.168.1.1',   targetType: 'domain', tags: ['网络'], color: '#38bdf8', glyph: '路' }
];
const RECENT_KEY = 'pwm.tpl.recent';
function getRecent() {
  if (S.demo) return S.recentTpl || [];
  try { return JSON.parse(localStorage.getItem(RECENT_KEY) || '[]'); } catch (e) { return []; }
}
function setRecent(ids) {
  ids = ids.slice(0, 6);
  if (S.demo) { S.recentTpl = ids; return; }
  try { localStorage.setItem(RECENT_KEY, JSON.stringify(ids)); } catch (e) {}
}
function pushRecent(id) {
  setRecent([id, ...getRecent().filter(x => x !== id)]);
}
function tplMatch(t, q) {
  if (!q) return true;
  return [t.name, t.target, ...t.tags].join(' ').toLowerCase().includes(q);
}
function tplCellHTML(t) {
  return `<button class="tpl-cell" data-tid="${t.id}">
    <span class="tpl-badge" style="--c:${t.color}">${esc(t.glyph)}</span>
    <span class="tpl-meta"><span class="tpl-name">${esc(t.name)}</span><span class="tpl-domain">${esc(t.target)}</span></span>
  </button>`;
}
function renderTplGrid() {
  const q = ($('#tplSearch')?.value || '').trim().toLowerCase();
  const recentIds = getRecent();
  const recentTpls = recentIds.map(id => TEMPLATES.find(t => t.id === id)).filter(Boolean).filter(t => tplMatch(t, q));
  const rest = TEMPLATES.filter(t => !recentIds.includes(t.id) && tplMatch(t, q));
  const recentBox = $('#tplRecent'), grid = $('#tplGrid');
  recentBox.innerHTML = recentTpls.length ? `<div class="tpl-sub">最近用过</div><div class="tpl-grid">${recentTpls.map(tplCellHTML).join('')}</div>` : '';
  grid.innerHTML = rest.length ? `<div class="tpl-sub">全部模板</div><div class="tpl-grid">${rest.map(tplCellHTML).join('')}</div>`
    : (recentTpls.length ? '' : '<div class="note" style="padding:20px 0;text-align:center">没找到匹配的模板</div>');
  $$('#tplRecent .tpl-cell, #tplGrid .tpl-cell').forEach(b => b.onclick = () => pickTemplate(b.dataset.tid));
}
function openTemplatePanel() {
  sheet('常用模板', `
    <div class="note" style="margin-bottom:10px">点一个，名字、网址、类型就填好了，你只管填账号密码。</div>
    <input id="tplSearch" class="tpl-search" placeholder="搜名称或域名，如 git / taobao.com / 邮箱" spellcheck="false">
    <div id="tplRecent"></div>
    <div id="tplGrid"></div>
  `, `<button class="btn" id="tplBlank">空白条目（不要模板）</button>`);
  $('#tplSearch').addEventListener('input', renderTplGrid);
  $('#tplBlank').onclick = () => { closeSheet(); addEntry(); };
  renderTplGrid();
  setTimeout(() => $('#tplSearch').focus(), 60);
}
function pickTemplate(id) {
  const t = TEMPLATES.find(x => x.id === id); if (!t) return;
  pushRecent(id);
  closeSheet();
  const host = t.targetType === 'domain' && /^[a-z0-9.-]+\.[a-z]{2,}/i.test(t.target) ? 'https://' + t.target : '';
  addEntry({
    title: t.name,
    template: t.kind,
    targets: [{ type: t.targetType, value: t.target }],
    tags: [...t.tags],
    url: host
  });
  const acc = $('#detailBox [data-k="account"]'); if (acc) acc.focus();
}

/* ================= 新建 ================= */
function addEntry(seed) {
  const e = {
    id: uid(), title: '', template: 'login', account: '', password: '', totp: '', url: '',
    targets: [], excludes: [], fields: [], tags: [], notes: '', fav: false, expiresAt: '',
    createdAt: nowISO(), updatedAt: nowISO(), lastUsedAt: null, deletedAt: null, history: [],
    ...(seed || {})
  };
  S.data.entries.push(e);
  S.q = ''; $('#search').value = ''; S.filter = 'all'; renderNav();
  save(true); S.active = e.id; S.revealed = false;
  renderList(); renderDetail();
  const t = $('#detailBox [data-k="title"]'); if (t) t.focus();
  return e;
}

/* ================= 状态灯 / 暂停填充 ================= */
function paintStatus() {
  const p = $('#statusPill'); if (!p) return;
  p.classList.remove('paused', 'locked');
  if (!S.key) { p.classList.add('locked'); $('#statusTxt').textContent = '已锁定'; return; }
  if (S.paused) { p.classList.add('paused'); $('#statusTxt').textContent = '填充已暂停'; }
  else $('#statusTxt').textContent = '已解锁';
  const dot = $('#svcDot');
  if (dot) {
    const on = svcConnected();
    dot.classList.toggle('on', on);
    dot.title = '服务：' + (on ? '已连接' : '未连接');
  }
}
function togglePause() {
  S.paused = !S.paused;
  localStorage.setItem(LS.paused, S.paused ? '1' : '0');
  paintStatus();
  toast(S.paused ? '自动填充已暂停（再点一次或 Ctrl+Shift+X 恢复）' : '自动填充已恢复');
}

/* ================= 匹配测试 ================= */
function matchSheet() {
  sheet('匹配测试', `
    <div class="note" style="margin-bottom:12px">模拟一次自动填的请求：看看这个网站或程序会用到哪一条，还是用不上。</div>
    <div class="row2">
      <div><label class="lab">类型</label><select id="mKind">
        <option value="domain">网站</option><option value="exe">程序</option><option value="window">窗口标题</option>
      </select></div>
      <div><label class="lab">地址或名字</label><input id="mVal" placeholder="mail.example.com / 微信.exe / 登录 - 微信"></div>
    </div>
    <div class="matchbox" style="margin-top:14px" id="mOut"><div class="note">填好后按回车。</div></div>
    <div class="picklist" id="mPick"></div>
  `, `<button class="btn" id="mClose">关闭</button><button class="btn primary" id="mRun">试一下</button>`);
  const run = () => {
    const kind = $('#mKind').value, value = $('#mVal').value.trim();
    if (!value) return;
    const r = resolveIdentity(kind, value);
    const out = $('#mOut'), pick = $('#mPick');
    pick.innerHTML = '';
    if (r.action === 'paused') out.innerHTML = `<div class="r">自动填处于<b>暂停</b>状态，什么都不会发生。</div>`;
    else if (r.action === 'none') out.innerHTML = `<div class="r">这个网站还没绑到任何账号，先不填。</div>`;
    else if (r.action === 'fill') out.innerHTML = `<div class="r">✓ 找到了唯一一条：<b>${esc(r.pick.title)}</b>${r.why ? `<br><span class="note">依据：${r.why}</span>` : ''}</div>`;
    else {
      out.innerHTML = `<div class="r">这个网站绑了 <b>${r.list.length}</b> 条，需要你选一个（↑↓ 选，回车确认，Esc 放弃）：</div>`;
      pick.innerHTML = r.list.map((x, i) => `<button class="it ${i === 0 ? 'sel' : ''}" data-id="${x.id}">
        <span class="av" style="width:26px;height:26px;border-radius:8px;display:grid;place-items:center;background:linear-gradient(160deg,#9be9ff,#7fd0ff);color:#0a1720;font-weight:700">${esc([...x.title][0] || '?')}</span>
        <span>${esc(x.title)}<span class="note" style="margin-left:8px">${esc(x.account)}</span></span></button>`).join('');
      let idx = 0;
      const items = $$('#mPick .it');
      const paint = () => items.forEach((el, i) => el.classList.toggle('sel', i === idx));
      const keyH = ev => {
        if (ev.key === 'ArrowDown') { idx = Math.min(idx + 1, items.length - 1); paint(); ev.preventDefault(); }
        if (ev.key === 'ArrowUp') { idx = Math.max(idx - 1, 0); paint(); ev.preventDefault(); }
        if (ev.key === 'Enter') { done(items[idx].dataset.id); }
        if (ev.key === 'Escape') { out.innerHTML = '<div class="r">已放弃 —— <b>这次不填充</b>。</div>'; pick.innerHTML = ''; document.removeEventListener('keydown', keyH); }
      };
      const done = id => {
        const x = allEntries().find(y => y.id === id);
        out.innerHTML = `<div class="r">已选：<b>${esc(x.title)}</b>（${esc(x.account)}）<br><span class="note">在真正的填充里，这一步只会把账号密码送进当前窗口，不会显示明文。</span></div>`;
        pick.innerHTML = ''; document.removeEventListener('keydown', keyH);
      };
      items.forEach(el => el.onclick = () => done(el.dataset.id));
      document.addEventListener('keydown', keyH);
    }
  };
  $('#mRun').onclick = run;
  $('#mClose').onclick = closeSheet;
  $('#mVal').addEventListener('keydown', ev => { if (ev.key === 'Enter') run(); });
}

/* ================= 设置 ================= */
function openSettings() {
  const s = S.settings;
  const opt = (v, c, label) => `<option value="${v}" ${String(c) === String(v) ? 'selected' : ''}>${label}</option>`;
  sheet('设置', `
    <div class="setrow"><div class="grow"><div>自动锁定</div><div class="desc">闲置这么久后自动关库，需要重新输主密码</div></div>
      <select id="setAuto">${opt(60, s.autoLock, '1 分钟')}${opt(300, s.autoLock, '5 分钟')}${opt(900, s.autoLock, '15 分钟')}${opt(1800, s.autoLock, '30 分钟')}${opt(0, s.autoLock, '不自动锁')}</select></div>
    <div class="setrow"><div class="grow"><div>剪贴板自动清空</div><div class="desc">复制密码后到点自动抹掉剪贴板内容</div></div>
      <select id="setClip">${opt(15, s.clipClear, '15 秒')}${opt(30, s.clipClear, '30 秒')}${opt(60, s.clipClear, '60 秒')}${opt(0, s.clipClear, '不清空')}</select></div>
    <div class="setrow"><div class="grow"><div>新密码默认长度</div><div class="desc">「换成强密码」和随机生成用这个长度</div></div>
      <select id="setLen">${[12, 16, 18, 20, 24, 32].map(n => opt(n, s.genLen, n + ' 位')).join('')}</select></div>
    <div class="setrow"><div class="grow"><div>改主密码</div><div class="desc">用新主密码把整库重新加密一遍</div></div><button class="btn" id="btnChpw">修改</button></div>
    <div class="setrow"><div class="grow"><div>连接本地服务</div><div class="desc">没配就是「未连接」；填好后详情页「打开」会尝试自动填账号密码</div></div></div>
    <div class="svc-block">
      <div class="svc-row">
        <label class="lab">端口</label><input id="svcPort" style="width:130px" value="${esc(s.svcPort || '47851')}" placeholder="47851">
        <label class="lab">口令</label><input id="svcToken" type="password" value="${esc(s.svcToken || '')}" placeholder="从本地服务 run/token 复制">
      </div>
      <label class="check"><input type="checkbox" id="svcSubmit" ${s.svcSubmit !== false ? 'checked' : ''}><span>填完自动按回车</span></label>
    </div>
    <div class="setrow"><div class="grow"><div>存放与备份</div>
      <div class="desc">库在电脑上是一个加密文件，丢到网盘里也只是一堆乱码，没主密码打不开。等以后用网盘，把这个文件放进网盘的同步文件夹就行。</div>
      <div id="svcInfo" class="note" style="margin-top:10px">读取服务状态…</div>
      <div id="adoptRow" hidden style="margin-top:10px;padding:10px;border:1px solid rgba(251,191,36,.3);border-radius:12px">
        <div class="note" style="margin-bottom:8px">发现两份，请选用哪个：磁盘那份被别的设备改过了，先留着，不会直接覆盖。</div>
        <div class="svc-row" style="gap:10px">
          <button class="btn" id="adoptDisk">改用磁盘那份</button>
          <button class="btn" id="adoptMemory">保留当前这份</button>
        </div>
      </div>
      <div class="svc-row" style="margin-top:10px;gap:10px">
        <button class="btn" id="btnBackupSave">把加密备份存到别的文件夹…</button>
        <button class="btn" id="btnMergeImport">从备份导入并合并…</button>
      </div>
      <div class="svc-row" style="margin-top:10px;gap:10px">
        <input id="dataDirPath" placeholder="新的数据目录，如 …/OneDrive/密码本" style="flex:1">
        <button class="btn" id="btnSetDir">移到该目录</button>
      </div>
      <div class="note" style="margin-top:6px">其他网盘同步方式这期没接。等开了网盘，只要把上面这个数据目录指到网盘的同步文件夹就行。</div>
    </div></div>
    <div class="setrow"><div class="grow"><div>导出表格文件（CSV，明文）</div><div class="desc" style="color:var(--warn)">迁到别的密码管理器时才用，文件里是明文，用完记得删</div></div><button class="btn" id="btnCsvOut">导出</button></div>
    <div class="setrow"><div class="grow"><div>从表格文件（CSV）导入</div><div class="desc">支持浏览器导出的名称、网址、账号、密码列</div></div><button class="btn" id="btnCsvIn">导入</button></div>
    <div class="setrow"><div class="grow"><div>密码体检</div><div class="desc">弱密码、重复使用、一年没换</div></div><button class="btn" id="btnAudit">检查</button></div>
    <div class="setrow"><div class="grow"><div>最近查看记录</div><div class="desc">只记录看了哪一条，不记录看到的密码内容</div></div><button class="btn" id="btnAuditLog">查看</button></div>
    <div class="setrow"><div class="grow"><div>自动填：几种办法和什么时候会停下来等你</div><div class="desc">几种填充方式、遇到验证码怎么办</div></div><button class="btn" id="btnPolicy">查看</button></div>
    <div class="setrow"><div class="grow"><div>网站一键填表</div><div class="desc">把一个小书签存进浏览器，登录页点一下就能填</div></div><button class="btn" id="btnBM">获取</button></div>
    <div class="setrow"><div class="grow"><div>清空整个密码库</div><div class="desc" style="color:var(--danger)">不可恢复，先导出备份</div></div><button class="btn danger" id="btnWipe">清空</button></div>
  `, `<span class="note" style="margin-right:auto">单文件离线 · 数据只存在本机</span><button class="btn" id="setDone">完成</button>`);

  $('#setAuto').onchange = e => { S.settings.autoLock = +e.target.value; save(); };
  $('#setClip').onchange = e => { S.settings.clipClear = +e.target.value; save(); };
  $('#setLen').onchange = e => { S.settings.genLen = +e.target.value; save(); };
  $('#svcPort').onchange = e => { S.settings.svcPort = e.target.value.trim(); save(); paintStatus(); };
  $('#svcToken').onchange = e => { S.settings.svcToken = e.target.value.trim(); save(); paintStatus(); };
  $('#svcSubmit').onchange = e => { S.settings.svcSubmit = e.target.checked; save(); };
  $('#setDone').onclick = closeSheet;
  $('#btnChpw').onclick = changeMasterSheet;
  $('#btnBackupSave').onclick = exportBackup;
  $('#btnMergeImport').onclick = importMerge;
  $('#btnSetDir').onclick = async () => {
    const p = $('#dataDirPath').value.trim(); if (!p) return toast('先填新目录');
    const r = await rpc('set_data_dir', { path: p, copy: true });
    if (r.ok) toast('已换目录，重新输一次主密码打开'); else toast('没换成：' + (r.detail || '未知原因'));
  };
  $('#adoptDisk').onclick = async () => { const r = await rpc('adopt', { keep: 'disk' }); toast(r.ok ? '已改用磁盘那份' : '解不开，需要输主密码'); fetchSync(); };
  $('#adoptMemory').onclick = async () => { const r = await rpc('adopt', { keep: 'memory' }); toast(r.ok ? '已保留当前这份' : '没切过去'); fetchSync(); };
  fetchSync();
  $('#btnCsvOut').onclick = exportCsv;
  $('#btnCsvIn').onclick = importCsv;
  $('#btnAudit').onclick = auditSheet;
  $('#btnAuditLog').onclick = auditLogSheet;
  $('#btnBM').onclick = bookmarkletSheet;
  $('#btnPolicy').onclick = policySheet;
  $('#btnWipe').onclick = () => {
    if (!confirm('真的清空整个密码库？所有条目都会消失。')) return;
    if (!confirm('最后确认：清空，不可恢复。')) return;
    localStorage.removeItem(LS.vault); localStorage.removeItem(LS.bak); location.reload();
  };
}

function changeMasterSheet() {
  sheet('修改主密码', `<div class="stack">
      <div><label class="lab">新主密码</label><input id="np1" type="password" autocomplete="new-password" placeholder="12 位以上最好"></div>
      <div><label class="lab">再输一次</label><input id="np2" type="password" autocomplete="new-password" placeholder="确认"></div>
      <div class="msg" id="npMsg"></div>
      <div class="note">改完要重新导出备份——旧备份只认旧主密码。</div></div>`,
    `<button class="btn" id="npCancel">取消</button><button class="btn primary" id="npOk">确认修改</button>`);
  $('#npCancel').onclick = closeSheet;
  $('#npOk').onclick = async () => {
    const p1 = $('#np1').value, p2 = $('#np2').value;
    if (p1.length < 8) return $('#npMsg').textContent = '至少 8 位。';
    if (p1 !== p2) return $('#npMsg').textContent = '两次输入不一致。';
    $('#npOk').disabled = true; $('#npMsg').textContent = '正在重新加密…';
    const salt = crypto.getRandomValues(new Uint8Array(16));
    const kdf = { ...KDF, salt: b64(salt) };
    const key = await deriveAesKey(p1, salt, KDF);
    const env = await seal({ entries: S.data.entries, settings: S.settings, audit: Array.isArray(S.data.audit) ? S.data.audit : [] }, key, kdf);
    localStorage.setItem(LS.vault, JSON.stringify(env));
    S.key = key; S.kdf = kdf;
    closeSheet(); toast('主密码已更新，记得重新导出备份');
  };
}

async function saveBackup(raw) {
  const d = new Date(), stamp = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`;
  const name = `密码本备份_${stamp}.pvault`;
  const blob = new Blob([raw], { type: 'application/octet-stream' });
  if (window.showSaveFilePicker) {
    try {
      const h = await window.showSaveFilePicker({ suggestedName: name, types: [{ description: '密码本备份', accept: { 'application/octet-stream': ['.pvault'] } }] });
      const w = await h.createWritable(); await w.write(blob); await w.close();
      return true;
    } catch (e) { if (e && e.name === 'AbortError') return false; }
  }
  download(blob, name); return true;
}
function exportBackup() {
  save(true);
  setTimeout(async () => {
    const raw = localStorage.getItem(LS.vault);
    if (!raw) return toast('还没有可导出的内容');
    const ok = await saveBackup(raw);
    if (ok) toast('加密备份已存好');
  }, 400);
}
function download(blob, name) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

function importMerge() {
  const inp = document.createElement('input');
  inp.type = 'file'; inp.accept = '.pvault,.json,application/json';
  inp.style.display = 'none';
  inp.onchange = () => {
    const f = inp.files[0]; if (!f) return;
    const rd = new FileReader();
    rd.onload = () => {
      let env;
      try { env = JSON.parse(rd.result); if (!env || env.app !== 'pwm' || !env.ct) throw new Error('bad'); }
      catch (e) { return toast('这个文件不像是密码本备份'); }
      askMergePassword(env);
    };
    rd.readAsText(f);
    inp.remove();
  };
  document.body.appendChild(inp);
  inp.click();
}
function sameTargetList(a, b) {
  const norm = list => (list || []).map(t => `${t.type}:${normHost(t.value)}`).sort().join('|');
  return norm(a) === norm(b);
}
function mergeEntries(incoming) {
  const existing = S.data.entries;
  let added = 0, updated = 0, skipped = 0;
  for (const inc of incoming) {
    const same = existing.find(x => x.id === inc.id);
    if (same) {
      if (new Date(inc.updatedAt || 0) > new Date(same.updatedAt || 0)) { Object.assign(same, inc); updated++; }
      continue;
    }
    const dup = existing.find(x => (x.title || '') === (inc.title || '') && sameTargetList(x.targets, inc.targets));
    if (dup) { skipped++; continue; }
    existing.push(inc); added++;
  }
  save(true); renderNav(); renderList(); renderDetail();
  closeSheet();
  toast(`新增 ${added} 条、更新 ${updated} 条、跳过 ${skipped} 条（重复）`);
}
async function askMergePassword(env) {
  sheet('导入并合并：先输这个备份的主密码', `
    <div class="note" style="margin-bottom:12px">校验通过后会把备份里的条目合并进来；已有条目一条不删，重复的跳过。</div>
    <div class="stack">
      <div><label class="lab">备份主密码</label><input id="mpPw" type="password" autocomplete="off" placeholder="请输入主密码" spellcheck="false"></div>
      <div class="msg" id="mpMsg"></div>
    </div>`,
    `<button class="btn" id="mpCancel">取消</button><button class="btn primary" id="mpOk">校验并合并</button>`);
  $('#mpCancel').onclick = closeSheet;
  $('#mpPw').addEventListener('keydown', ev => { if (ev.key === 'Enter') $('#mpOk').click(); });
  $('#mpOk').onclick = async () => {
    const pw = $('#mpPw').value;
    if (!pw) return $('#mpMsg').textContent = '请输入主密码';
    $('#mpOk').disabled = true; $('#mpMsg').textContent = '正在校验…';
    try {
      const kdf = env.kdf || KDF;
      const key = await deriveAesKey(pw, ub64(kdf.salt), kdf);
      const data = await unseal(env, key);
      mergeEntries(Array.isArray(data.entries) ? data.entries : []);
    } catch (e) {
      $('#mpOk').disabled = false; $('#mpMsg').textContent = '主密码不对，或这个备份已损坏';
    }
  };
  setTimeout(() => $('#mpPw').focus(), 60);
}

function csvCell(v) { return '"' + String(v ?? '').replace(/"/g, '""') + '"'; }
function exportCsv() {
  if (!confirm('表格文件是明文——任何拿到文件的人都能看到所有密码。确定导出？')) return;
  const rows = [['name', 'url', 'username', 'password', 'totp', 'template', 'targets', 'tags', 'notes']];
  allEntries().filter(e => !e.deletedAt).forEach(e => rows.push([
    e.title, e.url, e.account, e.password, e.totp, e.template,
    (e.targets || []).map(t => `${t.type}:${t.value}`).join(';'),
    (e.tags || []).join(','), e.notes
  ]));
  const csv = '\uFEFF' + rows.map(r => r.map(csvCell).join(',')).join('\r\n');
  download(new Blob([csv], { type: 'text/csv;charset=utf-8' }), '密码本_明文导出.csv');
  toast('表格文件已导出，用完记得删掉');
}
function importCsv() {
  const inp = document.createElement('input');
  inp.type = 'file'; inp.accept = '.csv,text/csv';
  inp.onchange = () => {
    const f = inp.files[0]; if (!f) return;
    const rd = new FileReader();
    rd.onload = () => {
      const lines = String(rd.result).replace(/^\uFEFF/, '').split(/\r?\n/).filter(Boolean);
      if (lines.length < 2) return toast('文件里没有数据');
      const parse = l => {
        const out = []; let cur = '', q = false;
        for (let i = 0; i < l.length; i++) {
          const c = l[i];
          if (q) { if (c === '"' && l[i + 1] === '"') { cur += '"'; i++; } else if (c === '"') q = false; else cur += c; }
          else if (c === '"') q = true; else if (c === ',') { out.push(cur); cur = ''; } else cur += c;
        }
        out.push(cur); return out;
      };
      const head = parse(lines[0]).map(h => h.trim().toLowerCase());
      const idx = (...names) => head.findIndex(h => names.includes(h));
      const iN = idx('name', '名称', 'title'), iU = idx('url', '网址'), iA = idx('username', '账号', '账户', 'login', 'login_username'),
            iP = idx('password', '密码', 'login_password'), iT = idx('totp', 'otp'), iR = idx('note', 'notes', '备注');
      if (iP < 0) return toast('找不到密码这一列，格式不支持');
      let n = 0;
      for (const line of lines.slice(1)) {
        const c = parse(line);
        const url = iU >= 0 ? c[iU] : '';
        const e = {
          id: uid(), title: (iN >= 0 && c[iN]) || normHost(url) || '导入的条目', template: 'login',
          account: iA >= 0 ? c[iA] : '', password: c[iP] || '', totp: iT >= 0 ? c[iT] : '', url,
          targets: normHost(url) && !PUBLIC_SUFFIX.has(normHost(url)) ? [{ type: 'domain', value: normHost(url) }] : [],
          excludes: [], fields: [], tags: ['导入'], notes: iR >= 0 ? c[iR] : '', fav: false,
          createdAt: nowISO(), updatedAt: nowISO(), lastUsedAt: null, deletedAt: null, history: []
        };
        if (!e.password && !e.account) continue;
        S.data.entries.push(e); n++;
      }
      save(true); renderNav(); renderList(); renderDetail();
      toast(`导入 ${n} 条`);
    };
    rd.readAsText(f);
  };
  inp.click();
}

function auditSheet() {
  const es = allEntries().filter(e => !e.deletedAt);
  const byPw = {};
  es.forEach(e => { if (e.password) (byPw[e.password] = byPw[e.password] || []).push(e); });
  const dups = Object.values(byPw).filter(g => g.length > 1);
  const weak = es.filter(e => e.password && entropyOf(e.password) < 56);
  const stale = es.filter(e => e.password && (Date.now() - new Date(e.updatedAt || 0).getTime()) > 365 * 864e5);
  const sec = (t, arr) => `<div style="margin:14px 0 6px;font-size:13px;font-weight:600">${t}（${arr.length}）</div>` +
    (arr.length ? arr.map(e => `<div class="note" style="padding:6px 0;border-bottom:1px solid rgba(255,255,255,.06)">· ${esc(e.title || e.account)}</div>`).join('') : '<div class="note">没有</div>');
  sheet('密码体检', sec('重复使用的密码', dups.map(g => ({ title: g.map(x => x.title || x.account).join(' ／ ') })))
    + sec('太弱的密码', weak) + sec('一年以上没换过', stale)
    + `<div class="note" style="margin-top:16px">重复使用的密码是最大的风险：任意一处泄露，其它地方就一起失守。</div>`);
}

function auditLabel(a) {
  if (a.kind === 'open') {
    if (a.result === 'ok') return '已打开';
    if (a.result === 'denied') return '域名不符，未打开';
    return AUTO_MSG[a.result] || a.result;
  }
  return a.result === 'ok' ? '查看成功' : '主密码不对';
}
function auditLogSheet() {
  const list = (S.data?.audit || []).slice(-20).reverse();
  const rows = list.length ? list.map(a => `<div class="alog">
    <span class="al-t">${fmtTime(a.at)}</span>
    <span class="al-name">${esc(a.target || '未命名')}</span>
    <span class="al-r ${a.result === 'ok' ? 'ok' : 'bad'}">${esc(auditLabel(a))}</span>
  </div>`).join('') : '<div class="note">还没有查看记录。</div>';
  sheet('最近查看记录', `<div class="note" style="margin-bottom:10px">只记录「什么时间看了哪一条」，密码本身不会被记下来。</div>${rows}`,
    `<button class="btn" id="alClose">关闭</button>`);
  $('#alClose').onclick = closeSheet;
}

function policySheet() {
  sheet('自动填：几种办法和什么时候会停下来等你', `
    <div class="note" style="line-height:1.9">
      <b style="color:var(--ink)">几种办法，从快到慢</b><br>
      · <b>直接写入（最快）</b>：把账号密码直接写进输入框，不碰键盘、不产生按键，最快最稳。<br>
      · <b>模拟键盘打字（兼容性最好）</b>：先把光标点进去，再一个字符一个字符敲出来，对付不让粘贴的网站。<br>
      · <b>先点一下再打字</b>：有些输入框要点一下才肯听指挥，这一种会先点一下。<br>
      · <b>只用复制粘贴</b>：前面都不行时，把内容放进剪贴板，你自己粘贴。<br>
      每填完一次都会检查是否写进去了；成功就停，不盲目换办法；不行就等一下再换一种；几种都不成才报错留记录，不会闷头乱填。
    </div>
    <div class="note" style="line-height:1.9;margin-top:16px">
      <b style="color:var(--ink)">遇到验证码怎么办</b><br>
      1. 能保住登录就保住：尽量让登录状态保持住，多数网站可以长期不用重登。<br>
      2. 默认半自动：账号密码填完，把窗口切到前台、光标落到验证码框，然后停下来等你自己过验证码。<br>
      3. 没人盯着时遇到验证码：停下来发个通知，不绕过、不反复试（反复试容易被风控锁号）。<br>
      4. 不做：伪造滑块轨迹、破解点选、把截图发给打码平台。
    </div>
    <div class="note" style="line-height:1.9;margin-top:16px;color:#8b98b5">
      另外：<b style="color:var(--ok)">两步验证码可以全自动算出来</b>（密钥就在本地）；但<b style="color:var(--warn)">网站验证码不能自动过</b>，这两件事别混在一起。
    </div>
  `, `<button class="btn" id="polOk">知道了</button>`);
  $('#polOk').onclick = closeSheet;
}

function bookmarkletSheet() {
  const src =
`(function(){
  if(document.getElementById('__pwmv')){document.getElementById('__pwmv').remove();return;}
  var d=document.createElement('div');d.id='__pwmv';
  d.style.cssText='position:fixed;z-index:2147483647;left:50%;top:16%;transform:translateX(-50%);width:min(430px,92vw);background:#0b1220;color:#e9eefb;border:1px solid #2a3a58;border-radius:16px;padding:16px;font:14px/1.6 system-ui,-apple-system,sans-serif;box-shadow:0 30px 70px rgba(0,0,0,.65)';
  d.innerHTML='<div style="font-weight:700;margin-bottom:6px">密码本 · 一键填表</div><div style="font-size:12px;color:#8b98b5;line-height:1.6;margin-bottom:10px">在密码本里点「复制账号+密码」，粘到下面（一行账号一行密码），会自动拆开填进表单。</div><textarea id="__pwmvta" placeholder="账号&#10;密码" style="width:100%;height:78px;background:#060b14;color:#e9eefb;border:1px solid #2a3a58;border-radius:10px;padding:9px;font:13px/1.6 monospace;box-sizing:border-box"></textarea><div id="__pwmvmsg" style="font-size:12px;color:#7de3ff;margin-top:8px;height:16px"></div><div style="text-align:right;margin-top:6px"><button id="__pwmvx" style="background:transparent;border:1px solid #2a3a58;color:#8b98b5;border-radius:9px;padding:6px 14px;cursor:pointer">关闭</button></div>';
  document.body.appendChild(d);
  var ta=d.querySelector('#__pwmvta'),msg=d.querySelector('#__pwmvmsg');
  ta.focus();
  d.querySelector('#__pwmvx').onclick=function(){d.remove();};
  function setv(el,v){if(!el)return;el.focus();el.value=v;el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));}
  function pick(){
    var list=document.querySelectorAll('input[type=password]'),pw=null;
    for(var i=0;i<list.length;i++){if(list[i].offsetParent!==null){pw=list[i];break;}}
    if(!pw)pw=list[0];
    var u=null;
    if(pw&&pw.form){var all=pw.form.querySelectorAll('input');
      for(var j=0;j<all.length;j++){if(all[j]===pw)break;var t=(all[j].type||'text').toLowerCase();if(t==='text'||t==='email'||t==='tel')u=all[j];}
    }
    return {u:u,pw:pw};
  }
  ta.addEventListener('input',function(){
    var v=ta.value.replace(/\\r/g,'');
    if(v.indexOf('\\n')<0)return;
    var p=v.split('\\n').filter(function(x){return x.length;});
    if(p.length<2)return;
    var f=pick();
    if(!f.pw){msg.textContent='这页没找到密码输入框';return;}
    setv(f.u,p[0]);setv(f.pw,p[1]);
    msg.textContent='已填入，请自己点“登录”';
    ta.value='';ta.blur();
  });
})();`;
  const code = 'javascript:' + encodeURIComponent(src.replace(/\n\s*/g, ''));
  sheet('网站一键填表（书签小工具）', `
    <div class="note" style="margin-bottom:12px">装一次，以后在任何登录页点一下就能填。</div>
    <ol class="note" style="margin:0 0 12px;padding-left:20px;line-height:2">
      <li>点下面「复制书签代码」</li>
      <li>按 <b>Ctrl+Shift+B</b> 显示书签栏 → 右键 → <b>添加网页 / 新书签</b></li>
      <li>名称随便（如「填表」），<b>网址</b>粘贴刚才那串</li>
      <li>登录页点这个书签 → 从密码本复制「账号+密码」→ 粘进小框</li>
    </ol>
    <div class="codebox">${esc(code.slice(0, 160))}…</div>
    <div class="note" style="margin-top:10px">它不会自动提交表单，填完你自己点登录。</div>
  `, `<button class="btn primary" id="bmCopy">复制书签代码</button>`);
  $('#bmCopy').onclick = () => copyText(code, '书签代码', false);
}

function openGenerator() {
  const paint = () => {
    const len = +$('#gLen').value, sym = $('#gSym').checked;
    const pw = genPassword(len, sym);
    const bits = entropyOf(pw), [l] = strengthLabel(bits);
    $('#gOut').textContent = pw; $('#gOut').dataset.pw = pw;
    $('#gInfo').textContent = `${len} 位 · 强度 ${bits} 分 · ${l}`;
  };
  sheet('生成强密码', `<div class="stack">
      <div class="ptxt mono" id="gOut" style="font-size:17px;letter-spacing:.08em;text-align:center;padding:16px"></div>
      <div class="note" id="gInfo" style="text-align:center"></div>
      <div><label class="lab">长度：<span id="gLenV"></span></label><input type="range" id="gLen" min="8" max="32" value="${S.settings.genLen}" style="width:100%"></div>
      <label class="check"><input type="checkbox" id="gSym" ${S.settings.genSym ? 'checked' : ''}><span>包含符号（更安全，个别老系统不吃符号）</span></label>
    </div>`, `<button class="btn" id="gRe">换一个</button><button class="btn primary" id="gCopy">复制</button>`);
  const sync = () => { $('#gLenV').textContent = $('#gLen').value; paint(); };
  $('#gLen').oninput = sync; $('#gSym').onchange = sync; $('#gRe').onclick = sync;
  $('#gCopy').onclick = () => copyText($('#gOut').dataset.pw, '密码', true);
  sync();
}

/* ================= 锁定 / 解锁 / 建库 ================= */
function lock() {
  if (svcConnected()) rpc('lock', {}).catch(() => {});
  S.key = null; S.data = null; S.active = null; S.revealed = false; S.q = ''; S.filter = 'all';
  Object.values(S.revealedMap).forEach(st => { if (st.timer) clearInterval(st.timer); });
  S.revealedMap = {}; S.masterOkAt = 0;
  clearInterval(totpTimer); clearTimeout(clipTimer); clearInterval(clipTick);
  $('#clipBar').classList.remove('show'); closeSheet(); clearClip();
  $('#appView').hidden = true; $('#lockView').hidden = false;
  $('#pwdInput').value = ''; $('#lockMsg').textContent = '';
  $('#detailBox').classList.remove('show');
  paintStatus();
  setTimeout(() => $('#pwdInput').focus(), 60);
}

function enterApp() {
  $('#lockView').hidden = true; $('#appView').hidden = false;
  S.last = Date.now();
  renderNav(); renderList(); renderDetail(); paintStatus();
  if (!allEntries().length) addEntry();
}
const msg = (sel, t) => { const n = $(sel); if (n) n.textContent = t; };

async function doUnlock() {
  const env = readEnv();
  if (!env) { showSetup(); return; }
  const pw = $('#pwdInput').value;
  if (!pw) return msg('#lockMsg', '请输入主密码');
  const btn = $('#btnUnlock');
  btn.disabled = true; btn.textContent = '正在解密…';
  try {
    const kdf = env.kdf || KDF;
    const salt = ub64(kdf.salt);
    const key = await deriveAesKey(pw, salt, kdf);
    const data = await unseal(env, key);
    S.key = key; S.kdf = kdf; S.demo = false;
    S.data = { entries: Array.isArray(data.entries) ? data.entries : [], audit: Array.isArray(data.audit) ? data.audit : [] };
    S.settings = Object.assign(S.settings, data.settings || {});
    S.revealedMap = {}; S.masterOkAt = 0;
    $('#lockMsg').textContent = '';
    enterApp();
    // 本地服务也要解锁，否则「打开」时后端没库可查。主密码只走本机回环，不落盘、不进日志。
    if (svcConnected()) rpc('unlock', { master: pw }).then(r => {
      if (!r || !r.ok) console.warn('本地服务没能解锁');
    });
  } catch (e) {
    msg('#lockMsg', '主密码不对，或这个备份文件已经损坏。');
    $('#pwdInput').select();
  } finally {
    btn.disabled = false; btn.textContent = '解 锁';
  }
}

function showSetup() {
  $('#lockForm').hidden = true;
  $('#setupForm').hidden = false;
  setTimeout(() => $('#pwdNew').focus(), 60);
}

async function doCreate() {
  const p1 = $('#pwdNew').value, p2 = $('#pwdNew2').value;
  if (p1.length < 8) return msg('#setupMsg', '主密码至少 8 位。');
  if (entropyOf(p1) < 45) return msg('#setupMsg', '这个主密码太弱，加点长度或换成几个不相干的词。');
  if (p1 !== p2) return msg('#setupMsg', '两次输入不一致。');
  if (!$('#chkUnderstand').checked) return msg('#setupMsg', '请勾选「我知道主密码无法找回」。');
  const btn = $('#btnCreate'); btn.disabled = true; btn.textContent = '正在加密…';
  try {
    const salt = crypto.getRandomValues(new Uint8Array(16));
    const kdf = { ...KDF, salt: b64(salt) };
    const key = await deriveAesKey(p1, salt, KDF);
    S.key = key; S.kdf = kdf; S.demo = false; S.data = { entries: [] };
    const env = await seal({ entries: [], settings: S.settings, audit: [] }, key, kdf);
    localStorage.setItem(LS.vault, JSON.stringify(env));
    enterApp();
    toast('密码库已创建，先加第一条');
  } catch (e) {
    msg('#setupMsg', '创建失败：' + e.message);
  } finally {
    btn.disabled = false; btn.textContent = '创建密码库';
  }
}

/* ================= 初始化 ================= */
function bind() {
  $('#btnUnlock').onclick = doUnlock;
  $('#pwdInput').addEventListener('keydown', e => { if (e.key === 'Enter') doUnlock(); });
  $('#btnPeekLock').onclick = () => { const i = $('#pwdInput'); i.type = i.type === 'password' ? 'text' : 'password'; i.focus(); };
  $('#btnPeekNew').onclick = () => { const i = $('#pwdNew'); i.type = i.type === 'password' ? 'text' : 'password'; i.focus(); };
  $('#btnCreate').onclick = doCreate;
  $('#btnImportAtSetup').onclick = importMerge;
  $('#pwdNew').addEventListener('input', e => {
    const bits = entropyOf(e.target.value);
    const n = bits < 30 ? 1 : bits < 45 ? 2 : bits < 65 ? 3 : 4;
    const color = bits < 45 ? 'var(--danger)' : bits < 65 ? 'var(--warn)' : 'var(--ok)';
    $$('#meter i').forEach((el, i) => el.style.background = i < n ? color : 'rgba(255,255,255,.10)');
  });

  $('#btnAdd').onclick = () => openTemplatePanel();
  $('#btnLock').onclick = lock;
  $('#btnSettings').onclick = openSettings;
  $('#btnGen').onclick = openGenerator;
  $('#btnMatch').onclick = matchSheet;
  $('#statusPill').onclick = togglePause;
  $('#search').addEventListener('input', e => { S.q = e.target.value; renderList(); });
  $('#search').addEventListener('keydown', e => { if (e.key === 'Escape') { e.target.value = ''; S.q = ''; renderList(); e.target.blur(); } });

  bindDetail();

  document.addEventListener('mousemove', () => S.last = Date.now(), { passive: true });
  document.addEventListener('keydown', e => {
    S.last = Date.now();
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && !$('#appView').hidden) { e.preventDefault(); $('#search').focus(); }
    if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 'x') { e.preventDefault(); togglePause(); }
    if (!$('#appView').hidden && !$('#sheetHost').classList.contains('show') && !/^(INPUT|SELECT|TEXTAREA)$/.test((document.activeElement && document.activeElement.tagName) || '')) {
      if (handleTreeKey(e)) return;
    }
    if (e.key === 'Escape') {
      if ($('#sheetHost').classList.contains('show')) { closeSheet(); return; }
      const d = $('#detailBox');
      if (d && d.classList.contains('show') && !$(document.activeElement)?.closest('#detailBox, .sheet')) {
        S.active = null; d.classList.remove('show'); renderList(); renderDetail();
      }
    }
  });
  setInterval(() => {
    if (S.key && S.settings.autoLock > 0 && Date.now() - S.last > S.settings.autoLock * 1000) lock();
  }, 2000);

  if (readEnv()) { $('#setupForm').hidden = true; setTimeout(() => $('#pwdInput').focus(), 200); }
  else showSetup();
  paintStatus();
}

/* 演示模式：只在内存里造样本，不读也不写真实库 */
function demo() {
  const t = nowISO();
  S.demo = true; S.key = 'demo';
  S.paused = false;
  const mk = (o) => Object.assign({ id: uid(), template: 'login', account: '', password: '', totp: '', url: '', targets: [], excludes: [], fields: [], tags: [], notes: '', fav: false, createdAt: t, updatedAt: t, lastUsedAt: null, deletedAt: null, history: [] }, o);
  S.data = { entries: [
    mk({ title: '微信', account: '138****6688', password: 'Wx@2024#7fLq', template: 'app', targets: [{ type: 'exe', value: 'WeChat.exe' }], tags: ['常用'], fav: true }),
    mk({ title: '招商银行', account: '6225****1234', password: 'CmB!8823kLz', template: 'card', targets: [{ type: 'window', value: '招商银行' }], fields: [{ k: '持卡人', v: '张三', secret: false }, { k: '有效期', v: '09/28', secret: false }, { k: '安全码', v: '123', secret: true }], fav: true }),
    mk({ title: 'GitHub', account: 'dev@example.com', password: 'Gh#9pQm2Vt7xR', url: 'https://github.com/login', targets: [{ type: 'domain', value: 'github.com' }], tags: ['工作'], totp: 'JBSWY3DPEHPK3PXP' }),
    mk({ title: 'QQ 邮箱', account: '12345@qq.com', password: 'qq123456', url: 'https://mail.qq.com', targets: [{ type: 'domain', value: 'qq.com' }] }),
    mk({ title: 'GitHub（公司号）', account: 'work@corp.com', password: 'Wk$3nR7vBq1zY', url: 'https://github.com/login', targets: [{ type: 'domain', value: 'github.com' }], tags: ['工作'] }),
    mk({ title: 'Wi-Fi 家里路由器', template: 'note', notes: '账号 admin / 密码 见抽屉便签\n后台 192.168.1.1' }),
    mk({ title: '备用登录密钥', template: 'note', notes: 'sk-demo-XXXX-0001 备用登录密钥，只写在本地，别发出去。\n恢复码：DEMO-7788-2233', tags: ['备用'], expiresAt: new Date(Date.now() + 3 * 864e5).toISOString().slice(0, 10), fav: true })
  ], audit: [] };
  S.settings = Object.assign(S.settings, { autoLock: 0 });
  enterApp();
  S.active = S.data.entries[2].id; S.filter = 'all'; renderNav(); renderList(); renderDetail();
}

bind();
if (location.hash === '#demo') demo();
})();
