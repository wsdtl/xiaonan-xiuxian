"""辅助路由本地绑定页。

只做列表、搜索、绑定/改绑/解绑，不显示消息流和头像。
"""

from __future__ import annotations


def page_html() -> str:
    return """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>辅助路由</title>
  <style>
    body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;margin:24px;background:#f6f7f9;color:#1f2937}
    h1{font-size:22px;margin:0 0 4px}
    .hint{color:#6b7280;font-size:13px;margin-bottom:18px}
    .tabs{display:flex;gap:8px;margin-bottom:12px}
    .tabs button{border:1px solid #d1d5db;background:#fff;padding:6px 14px;border-radius:6px;cursor:pointer}
    .tabs button.active{background:#111827;color:#fff;border-color:#111827}
    .panel{display:none;background:#fff;border:1px solid #e5e7eb;border-radius:8px;padding:12px;overflow:auto}
    .panel.active{display:block}
    input,button{font:inherit}
    input{padding:5px 8px;border:1px solid #d1d5db;border-radius:5px;min-width:160px}
    table{width:100%;border-collapse:collapse;font-size:13px;white-space:nowrap}
    th,td{text-align:left;padding:7px 8px;border-bottom:1px solid #eee;vertical-align:top}
    th{color:#6b7280;font-weight:600;background:#fafafa;position:sticky;top:0}
    code{font-size:12px;background:#f3f4f6;padding:1px 4px;border-radius:4px}
    .bind{background:#2563eb;color:#fff;border:0;border-radius:5px;padding:4px 8px;cursor:pointer}
    .ghost{background:#fff;color:#374151;border:1px solid #d1d5db;border-radius:5px;padding:4px 8px;cursor:pointer}
    .muted{color:#9ca3af}
    .err{color:#b91c1c;margin:8px 0}
  </style>
</head>
<body>
  <nav aria-label="后台导航"><a href="/admin">后台首页</a></nav>
  <h1>辅助路由</h1>
  <div class="hint">内部 ID 是主键；QQ 号做展示；昵称来自平台消息，不存游戏角色名。绑定只改这张表，不手改数据库。</div>
  <div class="tabs">
    <button data-tab="accounts" class="active">用户</button>
    <button data-tab="groups">群</button>
    <button data-tab="conflicts">异常</button>
    <button id="refresh" class="ghost" style="margin-left:auto">刷新</button>
  </div>
  <div id="error" class="err"></div>

  <div id="accounts" class="panel active">
    <div style="margin-bottom:8px"><input id="q" placeholder="搜索 internal_id / QQ / openid / 昵称"> <button id="search" class="ghost">搜索</button></div>
    <table><thead><tr><th>内部 ID</th><th>QQ 号</th><th>openid</th><th>QQ 昵称</th><th>操作</th></tr></thead><tbody></tbody></table>
  </div>

  <div id="groups" class="panel">
    <table><thead><tr><th>群 ID</th><th>QQ 群号</th><th>group_openid</th><th>群名</th><th>操作</th></tr></thead><tbody></tbody></table>
  </div>

  <div id="conflicts" class="panel">
    <table><thead><tr><th>时间</th><th>类型</th><th>openid</th><th>group_openid</th><th>现有 / 来源</th><th>说明</th></tr></thead><tbody></tbody></table>
  </div>

<script>
const $ = s => document.querySelector(s);
const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let accounts = [];
let csrf = "";

function showError(e){ $('#error').textContent = e ? String(e) : ''; }
async function api(path, opts){
  const options = Object.assign({}, opts || {});
  if((options.method || 'GET').toUpperCase() !== 'GET' && csrf){
    options.headers = Object.assign({}, options.headers || {}, {'X-CSRF-Token': csrf});
  }
  const r = await fetch(path, options);
  if(r.status === 401){
    csrf = "";
    location.replace('/login?next=' + encodeURIComponent(location.pathname + location.search));
  }
  if(!r.ok) throw new Error(await r.text());
  return r.json();
}

async function loadAccounts(){
  const data = await api('/assist-router/identity/accounts');
  accounts = data.items || [];
  renderAccounts();
}
function renderAccounts(){
  const q = ($('#q').value || '').trim().toLowerCase();
  const rows = accounts.filter(a => !q || [a.internal_id,a.qq_uin,a.openid,a.nickname].some(v => String(v||'').toLowerCase().includes(q)));
  const body = $('#accounts tbody');
  body.innerHTML = rows.map(a => `<tr>
    <td><code>${esc(a.internal_id)}</code></td>
    <td>${a.qq_uin ? esc(a.qq_uin) : '<span class="muted">未绑定</span>'}</td>
    <td><code>${esc(a.openid)}</code></td>
    <td>${esc(a.nickname)}</td>
    <td><button class="bind" data-qq="${esc(a.internal_id)}">${a.qq_uin ? '改绑' : '绑 QQ'}</button>
    ${a.qq_uin ? `<button class="ghost" data-unqq="${esc(a.internal_id)}">解绑</button>` : ''}</td>
  </tr>`).join('') || '<tr><td colspan="5" class="muted">暂无数据</td></tr>';
  body.querySelectorAll('[data-qq]').forEach(btn => btn.onclick = () => bindQq(btn.dataset.qq));
  body.querySelectorAll('[data-unqq]').forEach(btn => btn.onclick = () => unbindQq(btn.dataset.unqq));
}
async function bindQq(internalId){
  const qq = prompt('绑定到内部 ID ' + internalId + ' 的 QQ 号（留空=解绑）');
  if(qq === null) return;
  try { await api('/assist-router/identity/bind-qq?internal_id=' + encodeURIComponent(internalId) + '&qq_uin=' + encodeURIComponent(qq.trim()), {method:'POST'}); await loadAccounts(); } catch(e){ showError(e); }
}
async function unbindQq(internalId){
  if(!confirm('解绑这个 QQ 号？')) return;
  try { await api('/assist-router/identity/bind-qq?internal_id=' + encodeURIComponent(internalId) + '&qq_uin=', {method:'POST'}); await loadAccounts(); } catch(e){ showError(e); }
}

async function loadGroups(){
  const data = await api('/assist-router/identity/groups');
  const body = $('#groups tbody');
  body.innerHTML = (data.items || []).map(g => `<tr>
    <td><code>${esc(g.group_id)}</code></td>
    <td>${g.qq_group_id ? esc(g.qq_group_id) : '<span class="muted">未绑定</span>'}</td>
    <td><code>${esc(g.group_openid)}</code></td>
    <td>${esc(g.name)}</td>
    <td><button class="bind" data-g="${esc(g.group_id)}">${g.qq_group_id ? '改绑' : '绑群号'}</button>
    ${g.qq_group_id ? `<button class="ghost" data-ug="${esc(g.group_id)}">解绑</button>` : ''}</td>
  </tr>`).join('') || '<tr><td colspan="5" class="muted">暂无数据</td></tr>';
  body.querySelectorAll('[data-g]').forEach(btn => btn.onclick = () => bindGroup(btn.dataset.g));
  body.querySelectorAll('[data-ug]').forEach(btn => btn.onclick = () => unbindGroup(btn.dataset.ug));
}
async function bindGroup(groupId){
  const qq = prompt('绑定到群内部 ID ' + groupId + ' 的 QQ 群号（留空=解绑）');
  if(qq === null) return;
  try { await api('/assist-router/identity/bind-group?group_id=' + encodeURIComponent(groupId) + '&qq_group_id=' + encodeURIComponent(qq.trim()), {method:'POST'}); await loadGroups(); } catch(e){ showError(e); }
}
async function unbindGroup(groupId){
  if(!confirm('解绑这个群号？')) return;
  try { await api('/assist-router/identity/bind-group?group_id=' + encodeURIComponent(groupId) + '&qq_group_id=', {method:'POST'}); await loadGroups(); } catch(e){ showError(e); }
}

async function loadConflicts(){
  const data = await api('/assist-router/identity/conflicts');
  const body = $('#conflicts tbody');
  body.innerHTML = (data.items || []).map(c => `<tr>
    <td>${new Date((c.created_at||0)*1000).toLocaleString()}</td>
    <td>${esc(c.kind)}</td>
    <td><code>${esc(c.openid)}</code></td>
    <td><code>${esc(c.group_openid)}</code></td>
    <td><code>${esc(c.existing_internal_id)}</code> / <code>${esc(c.incoming_internal_id)}</code></td>
    <td>${esc(c.detail)}</td>
  </tr>`).join('') || '<tr><td colspan="6" class="muted">暂无异常</td></tr>';
}

document.querySelectorAll('.tabs button[data-tab]').forEach(btn => btn.onclick = async () => {
  document.querySelectorAll('.tabs button[data-tab]').forEach(b => b.classList.toggle('active', b === btn));
  document.querySelectorAll('.panel').forEach(p => p.classList.toggle('active', p.id === btn.dataset.tab));
  showError('');
  try {
    if(btn.dataset.tab === 'accounts') await loadAccounts();
    if(btn.dataset.tab === 'groups') await loadGroups();
    if(btn.dataset.tab === 'conflicts') await loadConflicts();
  } catch(e){ showError(e); }
});
$('#refresh').onclick = async () => { showError(''); try { await Promise.all([loadAccounts(), loadGroups(), loadConflicts()]); } catch(e){ showError(e); } };
$('#search').onclick = renderAccounts;
$('#q').oninput = renderAccounts;

(async () => {
  try {
    const session = await fetch("/api/session");
    if(!session.ok){ location.href = "/login?next=/assist-router"; return; }
    csrf = (await session.json()).csrf_token || "";
    await Promise.all([loadAccounts(), loadGroups(), loadConflicts()]);
  } catch(e){ showError(e); }
})();
</script>
</body>
</html>"""


__all__ = ["page_html"]
