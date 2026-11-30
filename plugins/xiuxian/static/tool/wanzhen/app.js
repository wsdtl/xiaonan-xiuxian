const PAGE_PATH = location.pathname.replace(/\/+$/, "");
'use strict';
const $ = (id) => document.getElementById(id);
let UI = {};
let ITEMS = [];
let PICKED = null;
const REMEMBER = 'wanzhen.scope';
let loadVersion = 0;

function say(text) { $('status').textContent = text || ''; }

function effectText(effect) {
  if (!effect) return '';
  const value = effect['数值'];
  const suffix = value === undefined || value === null ? '' : ' ' + value + (effect['百分数'] ? '%' : '');
  return String(effect['能力'] || '') + suffix;
}

async function load(scope) {
  const version = ++loadVersion;
  ITEMS = [];
  PICKED = null;
  for (const id of ['items', 'command', 'category']) $(id).innerHTML = '';
  $('quantity').disabled = true;
  $('vault').textContent = '';
  $('notice').textContent = '';
  say('读取中…');
  const url = PAGE_PATH + '/data' + (scope ? '?scope=' + encodeURIComponent(scope) : '');
  let data;
  try { data = await (await fetch(url)).json(); } catch (error) { if (version === loadVersion) say('读不到数据：' + error); return; }
  if (version !== loadVersion) return;
  if (data.error) { say(data.error); return; }
  UI = data.ui || {};
  ITEMS = data.items || [];
  $('title').textContent = UI['标题'] || '';
  $('intro').textContent = UI['说明'] || '';
  $('label-scope').textContent = UI['挑人'] || '';
  $('label-category').textContent = UI['分类'] || '';
  $('label-quantity').textContent = UI['数量'] || '';
  $('label-items').textContent = UI['成品'] || '';
  $('vault').textContent = data.page && data.page_count ? '第' + data.page + '/' + data.page_count + '页' : '';
  $('notice').textContent = XN_TEXT.notice(data.notice);
  const scopes = data.scopes || [];
  const select = $('scope');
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
  if (!scopes.length) { $('notice').textContent = XN_TEXT.noPublic || ''; $('items').innerHTML = ''; say(''); return; }
  const cat = $('category');
  cat.innerHTML = '';
  // 分类带条数：空类直接标 0，不再看着像一个正常分类（后端发的就是名字与条数）。
  for (const row of data.categories || []) {
    const option = document.createElement('option');
    option.value = row.name;
    option.textContent = row.name + '（' + row.count + '）';
    cat.append(option);
  }
  cat.onchange = renderItems;
  $('quantity').oninput = showCommand;
  say('');
  renderItems();
}

function renderItems() {
  const cat = $('category').value;
  const host = $('items');
  host.innerHTML = '';
  PICKED = null;
  const rows = ITEMS.filter((item) => item.category === cat);
  if (!rows.length) {
    const empty = document.createElement('p');
    empty.className = 'empty';
    empty.textContent = UI['没有成品'] || '';
    if (!$('notice').textContent) host.append(empty);
    showCommand();
    return;
  }
  for (const item of rows) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'item';
    const name = document.createElement('span');
    name.className = 'item-name';
    name.textContent = item.name;
    const meta = document.createElement('span');
    meta.className = 'item-meta';
    meta.textContent = item.id + ' · 品级 ' + (item.grade || '—') + ' · 存 ' + item.quantity;
    button.append(name, meta);
    if (item.category === '阵法') {
      const lucky = document.createElement('span');
      lucky.className = 'item-meta';
      // 没有灵宝加成就印后端那句「没有灵宝加成」，别留一行空白让人以为是漏了。
      lucky.textContent = item.treasure
        ? (UI['灵宝'] || '') + '：' + (item.treasure_name || item.treasure) + ' · ' + effectText(item.treasure_effect)
        : (UI['无灵宝'] || '');
      button.append(lucky);
    }
    button.onclick = () => { PICKED = item; showCommand(); };
    host.append(button);
  }
  // 默认选中第一件（有货就先把命令摆出来），想换点别的行就行。
  PICKED = rows[0];
  showCommand();
}

function showCommand() {
  const host = $('command');
  host.innerHTML = '';
  const quantity = $('quantity');
  quantity.disabled = !PICKED?.quantity_required;
  if (!PICKED) return;
  quantity.max = String(PICKED.quantity);
  const requested = Number(quantity.value);
  const count = Number.isInteger(requested) ? Math.min(PICKED.quantity, Math.max(1, requested)) : 1;
  const line = PICKED.donation_command + (PICKED.quantity_required ? ' ' + count : '');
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
  host.append(box);
}

$('refresh').onclick = () => load($('scope').value);
const FROM_URL = new URLSearchParams(location.search).get('scope');
load(FROM_URL || localStorage.getItem(REMEMBER) || '');
