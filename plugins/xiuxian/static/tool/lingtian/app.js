const PAGE_PATH = location.pathname.replace(/\/+$/, "");
'use strict';
const $ = (id) => document.getElementById(id);
let UI = {};
let loadVersion = 0;
const REMEMBER = 'lingtian.scope';

function say(text) { $('status').textContent = text || ''; }

function durationText(period) {
  const minutes = Number((period || {})['分钟'] || 0);
  const seconds = Number((period || {})['秒'] || 0);
  if (minutes) return seconds ? minutes + '分' + seconds + '秒' : minutes + '分钟';
  return seconds + '秒';
}

function commandBox(line, withLabel) {
  const box = document.createElement('div');
  box.className = 'cmd';
  if (withLabel) {
    const label = document.createElement('span');
    label.className = 'cmd-label';
    label.textContent = UI['命令'] || '';
    box.append(label);
  }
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
  box.append(text, copy);
  return box;
}

async function load(scope) {
  const version = ++loadVersion;
  for (const id of ['notice', 'state', 'terrain-text', 'hint', 'usual', 'terrains', 'command']) {
    $(id).replaceChildren();
  }
  say('读取中…');
  const url = PAGE_PATH + '/data' + (scope ? '?scope=' + encodeURIComponent(scope) : '');
  let data;
  try {
    data = await (await fetch(url)).json();
  } catch (error) {
    if (version === loadVersion) say('读不到数据：' + error);
    return;
  }
  if (version !== loadVersion) return;
  if (data.error) { say(data.error); return; }
  UI = data.ui || {};
  $('title').textContent = UI['标题'] || '';
  $('intro').textContent = UI['说明'] || '';
  $('label-scope').textContent = UI['挑人'] || '';
  $('label-terrain').textContent = UI['地形'] || '';
  $('label-usual').textContent = UI['常用'] || '';
  $('state').textContent = data.started === undefined ? ''
    : data.started
      ? '第一轮已经开始孕育，' + durationText(data.period) + '后成熟。'
      : '尚未开启,宗主可以引动第一轮灵机.';
  const terrainKind = data.terrain_kind || '';
  const terrainText = data.terrain
    ? String(data.terrain_label || '') + terrainKind
    : '未选,从全部' + terrainKind + '随机';
  $('terrain-text').textContent = data.terrain_kind === undefined ? '' : (UI['当前地形'] || '') + '：' + terrainText;
  $('hint').textContent = '可选地形共 ' + (data.terrains || []).length + ' 处。选定后只产该地形的' + terrainKind + '，品级仍随机。';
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
  for (const line of data.usual || []) $('usual').append(commandBox(line, false));
  if (!scopes.length) { $('notice').textContent = XN_TEXT.noPublic || ''; say(''); return; }
  $('notice').textContent = XN_TEXT.notice(data.notice);
  const terrains = data.terrains || [];
  if (!terrains.length) {
    const empty = document.createElement('p');
    empty.className = 'empty';
    empty.textContent = UI['未选'] || '';
    $('terrains').append(empty);
  }
  for (const name of terrains) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'item';
    const label = document.createElement('span');
    label.className = 'item-name';
    label.textContent = name;
    button.append(label);
    // 选中地形用数据里的「当前地形」这个词，不再写死「（当前）」。
    if (name === data.terrain) {
      const mark = document.createElement('span');
      mark.className = 'item-mark';
      mark.textContent = UI['当前地形'] || '';
      button.append(mark);
    }
    const command = data.terrain_commands?.[name];
    button.disabled = !command;
    if (command) button.onclick = () => show(command);
    $('terrains').append(button);
  }
  const command = data.terrain_commands?.[terrains[0]];
  if (command) show(command);
  say('');
}

function show(line) {
  const host = $('command');
  host.innerHTML = '';
  host.append(commandBox(line, true));
}

$('refresh').onclick = () => load($('scope').value);
const FROM_URL = new URLSearchParams(location.search).get('scope');
load(FROM_URL || localStorage.getItem(REMEMBER) || '');
