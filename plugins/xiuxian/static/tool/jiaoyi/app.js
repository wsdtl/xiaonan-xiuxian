const PAGE_PATH = location.pathname.replace(/\/+$/, "");
'use strict';
const $ = (id) => document.getElementById(id);
let UI = {};
let CATEGORY = '';
let PAGE = 1;
let loadVersion = 0;
const REMEMBER = 'jiaoyi.scope';

function say(text) { $('status').textContent = text || ''; }

function commandBox(line) {
  const box = document.createElement('div');
  box.className = 'cmd';
  // 这一句是后端下发的说明（「把这条发进聊天即可」）：页面不自己凑。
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

function show(line) {
  const host = $('command');
  host.innerHTML = '';
  if (line) host.append(commandBox(line));
}

function changeScope(scope) {
  localStorage.setItem(REMEMBER, scope);
  PAGE = 1;
  $('overview').textContent = '';
  $('overview').hidden = true;
  $('notice').textContent = '';
  $('tabs').replaceChildren();
  $('pager').textContent = '';
  $('prev').disabled = true;
  $('next').disabled = true;
  return load(scope);
}

async function load(scope, category = CATEGORY, page = PAGE) {
  const version = ++loadVersion;
  say('读取中…');
  $('shelf').replaceChildren();
  show('');
  const params = new URLSearchParams({ page: String(page) });
  if (category) params.set('category', category);
  if (scope) params.set('scope', scope);
  let data;
  try {
    data = await (await fetch(PAGE_PATH + '/data?' + params)).json();
  } catch (error) {
    if (version === loadVersion) say('读不到数据：' + error);
    return;
  }
  if (version !== loadVersion) return;
  if (data.error) { say(data.error); return; }
  renderPage(data);
  say('');
}

function renderPage(data) {
  UI = data.ui || {};
  const categories = data.categories || [];
  CATEGORY = data.category || (categories.includes(CATEGORY) ? CATEGORY : (categories[0] || ''));
  $('title').textContent = UI['标题'] || '';
  $('intro').textContent = UI['说明'] || '';
  $('label-shelf').textContent = UI['货架'] || '';
  $('label-scope').textContent = UI['挑人'] || '';
  $('tabs-label').textContent = UI['类别'] || '';
  const overview = data.overview || {};
  const money = overview.spirit_stones;
  const summary = [];
  if (overview.location_name) summary.push(String(overview.location_name));
  if (money !== undefined && money !== null) summary.push((UI['货币'] || '') + ' ' + money);
  $('overview').textContent = summary.join(' · ');
  $('overview').hidden = !summary.length;
  $('prev').textContent = UI['上一页'] || '';
  $('next').textContent = UI['下一页'] || '';
  const sheet = data.page;
  const totalPages = sheet ? sheet.total_pages : 0;
  PAGE = sheet ? sheet.page : 1;
  $('pager').textContent = sheet ? UI['页码'] + ' ' + PAGE + ' / ' + totalPages : '';
  $('prev').disabled = !sheet || PAGE <= 1;
  $('next').disabled = !sheet || PAGE >= totalPages;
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
  select.onchange = () => changeScope(select.value);
  const tabs = $('tabs');
  tabs.innerHTML = '';
  for (const name of data.categories || []) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'tab' + (name === CATEGORY ? ' on' : '');
    button.textContent = name;
    button.onclick = () => load(select.value, name, 1);
    tabs.append(button);
  }
  if (!scopes.length) {
    $('notice').textContent = XN_TEXT.noPublic || '';
    $('shelf').replaceChildren();
    show('');
    return;
  }
  $('notice').textContent = XN_TEXT.notice(data.notice);
  renderShelf(sheet?.products || [], !data.notice);
}

function renderShelf(items, showEmpty) {
  const host = $('shelf');
  host.innerHTML = '';
  if (!items.length) {
    const empty = document.createElement('p');
    empty.className = 'empty';
    empty.textContent = UI['空'] || '';
    if (showEmpty) host.append(empty);
    show('');
    return;
  }
  for (const row of items) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'item';
    const name = document.createElement('span');
    name.className = 'item-name';
    name.textContent = row.name;
    const meta = document.createElement('span');
    meta.className = 'item-meta';
    meta.textContent = [row.content_id, row.grade_name, row.unit_price + ' ' + UI['货币']].join(' · ');
    button.append(name, meta);
    button.onclick = () => show(row.purchase_command);
    host.append(button);
  }
  show(items[0].purchase_command);
}

$('refresh').onclick = () => load($('scope').value);
$('prev').onclick = () => load($('scope').value, CATEGORY, Math.max(1, PAGE - 1));
$('next').onclick = () => load($('scope').value, CATEGORY, PAGE + 1);
const FROM_URL = new URLSearchParams(location.search).get('scope');
load(FROM_URL || localStorage.getItem(REMEMBER) || '');
