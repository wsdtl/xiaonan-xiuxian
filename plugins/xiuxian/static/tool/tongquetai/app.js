'use strict';
const $ = (id) => document.getElementById(id);
let UI = {};
let PREVIEW = null;
const REMEMBER = 'page.scope';

function say(text) { $('status').textContent = text || ''; }

function commandBox(line) {
  const box = document.createElement('div');
  box.className = 'cmd';
  const label = document.createElement('span');
  label.className = 'cmd-label';
  label.textContent = UI['命令'] || '';
  const text = document.createElement('code');
  text.className = 'cmd-text';
  text.textContent = line;
  const copy = document.createElement('button');
  copy.type = 'button';
  copy.className = 'copy';
  copy.textContent = '复制';
  copy.onclick = async () => {
    try { await navigator.clipboard.writeText(line); copy.textContent = '已复制'; }
    catch (error) { copy.textContent = '请手动复制'; }
  };
  box.append(label, text, copy);
  return box;
}

function cell(name, meta) {
  const box = document.createElement('div');
  box.className = 'cell';
  const head = document.createElement('span');
  head.className = 'cell-name';
  head.textContent = name;
  box.append(head);
  if (meta || meta === 0) {
    const tail = document.createElement('span');
    tail.className = 'cell-meta';
    tail.textContent = String(meta);
    box.append(tail);
  }
  return box;
}

let loadVersion = 0;

async function load(scope) {
  const version = ++loadVersion;
  PREVIEW = null;
  renderPreview();
  renderModes([]);
  $('notice').textContent = '';
  say('读取中…');
  const url = location.pathname + '/data' + (scope ? '?scope=' + encodeURIComponent(scope) : '');
  let data;
  try { data = await (await fetch(url)).json(); } catch (error) { if (version === loadVersion) say('读不到数据：' + error); return; }
  if (version !== loadVersion) return;
  if (data.error) { say(data.error); return; }
  UI = data.ui || {};
  PREVIEW = data.preview || null;
  document.title = (UI['标题'] || document.title) + ' · 晓楠修仙';
  $('title').textContent = UI['标题'] || $('title').textContent;
  $('intro').textContent = UI['说明'] || '';
  $('label-scope').textContent = UI['挑人'] || '';
  $('label-preview').textContent = UI['地点'] || '';
  $('label-modes').textContent = UI['模式'] || '';
  const select = $('scope');
  const scopes = data.scopes || [];
  select.innerHTML = '';
  for (const item of scopes) {
    const option = document.createElement('option');
    option.value = item.id;
    option.textContent = item.name;
    select.append(option);
  }
  select.disabled = !scopes.length;
  if (data.scope) select.value = data.scope;
  select.onchange = () => { localStorage.setItem(REMEMBER, select.value); load(select.value); };
  if (!scopes.length) { $('notice').textContent = XN_TEXT.noPublic || ''; $('preview').innerHTML = ''; $('modes').innerHTML = ''; $('command').innerHTML = ''; $('medicine').textContent = ''; say(''); return; }
  $('notice').textContent = XN_TEXT.notice(data.notice);
  renderPreview();
  renderModes(data.modes);
  say('');
}

// 预览的形状由后端给（地点／道侣／层级／丹药／修为／护契／离契）：这里只按数据里的词排出来。
function renderPreview() {
  const host = $('preview');
  host.innerHTML = '';
  $('medicine').textContent = '';
  // 核心没给预览时什么都不印：理由由上面的提示说，不替核心猜。
  if (!PREVIEW) return;
  host.append(cell(UI['地点'] || '', PREVIEW['地点']));
  host.append(cell(UI['道侣'] || '', PREVIEW['道侣']));
  host.append(cell(UI['层级'] || '', PREVIEW['层级']));
  host.append(cell(UI['丹药'] || '', PREVIEW['丹药']));
  $('medicine').textContent = PREVIEW['丹药齐备']
    ? '纳戒中有守真定契丹,可保全好感与同行关系.'
    : '纳戒中没有守真定契丹,只能以七成修为离契夺元.';
  $('medicine').classList.toggle('medicine-missing', !PREVIEW['丹药齐备']);
  for (const mode of ['护契', '离契']) {
    const outcome = PREVIEW[mode];
    if (!outcome) continue;
    const title = document.createElement('p');
    title.className = 'blocks-title';
    title.textContent = UI[mode] || mode;
    host.append(title);
    host.append(cell(UI['给'] || '', outcome['给']));
    host.append(cell(UI['收'] || '', outcome['收']));
    host.append(cell(UI['弃'] || '', outcome['弃']));
  }
}

function renderModes(items) {
  const host = $('modes');
  host.innerHTML = '';
  for (const action of items) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'mode';
    button.textContent = action['名称'];
    button.onclick = () => show(action['命令']);
    host.append(button);
  }
  $('command').innerHTML = '';
  if (items.length) show(items[0]['命令']);
}

function show(line) {
  const host = $('command');
  host.innerHTML = '';
  host.append(commandBox(line));
}

$('refresh').onclick = () => load($('scope').value);
const FROM_URL = new URLSearchParams(location.search).get('scope');
load(FROM_URL || localStorage.getItem(REMEMBER) || '');
