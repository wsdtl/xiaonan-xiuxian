'use strict';
const PAGE_PATH = location.pathname.replace(/\/+$/, "");
const $ = (id) => document.getElementById(id);
let UI = {};
let SCOPE = '';
let FORMATIONS = [];
let requestVersion = 0;
let previewVersion = 0;
let canPreview = false;
const inputs = ['formation', 'grade', 'shoubao', 'lingkuang', 'lingzhi'];
const REMEMBER = 'lianzhen.scope';

function say(text) { $('status').textContent = text || ''; }

function fill(select, rows, label) {
  select.innerHTML = '';
  for (const row of rows) {
    const option = document.createElement('option');
    option.value = row.id;
    option.textContent = label ? label(row) : row.name;
    select.append(option);
  }
}

// 选中阵法的说明来自核心（`SectFacilityEntry.detail`）：页面只照印，不自己写。
function showDetail() {
  const hit = FORMATIONS.find((row) => row.id === $('formation').value);
  $('detail').textContent = hit && Array.isArray(hit.detail) ? hit.detail.join('、') : (hit && hit.detail ? hit.detail : '');
}

function clearPreview() {
  previewVersion++;
  $('result').replaceChildren();
  if ($('result-dialog').open) $('result-dialog').close();
  $('calc').disabled = !canPreview;
}

async function load(scope) {
  const version = ++requestVersion;
  canPreview = false;
  clearPreview();
  FORMATIONS = [];
  $('notice').textContent = '';
  $('detail').textContent = '';
  for (const id of inputs) $(id).disabled = true;
  fill($('formation'), []);
  fill($('grade'), []);
  say('读取中…');
  const url = PAGE_PATH + '/data' + (scope ? '?scope=' + encodeURIComponent(scope) : '');
  let data;
  try { data = await (await fetch(url)).json(); } catch (error) { if (version === requestVersion) say('读不到数据：' + error); return; }
  if (version !== requestVersion) return;
  if (data.error) { say(data.error === 'no_public' ? XN_TEXT.noPublic : data.error); return; }
  UI = data.ui || {};
  $('title').textContent = UI['标题'] || '';
  $('intro').textContent = UI['说明'] || '';
  $('label-scope').textContent = UI['挑人'] || '';
  $('label-formation').textContent = UI['阵法'] || '';
  $('label-grade').textContent = UI['品级'] || '';
  $('label-triple').textContent = UI['三相'] || '';
  $('calc').textContent = UI['算一算'] || '';
  fill($('scope'), data.scopes || []);
  $('scope').disabled = !(data.scopes || []).length;
  SCOPE = data.scope || '';
  if (SCOPE) $('scope').value = SCOPE;
  if (!(data.scopes || []).length) { $('notice').textContent = XN_TEXT.noPublic || ''; say(''); return; }
  FORMATIONS = data.formations || [];
  fill($('formation'), FORMATIONS);
  fill($('grade'), (data.grades || []).map((g) => ({ id: g, name: g })));
  showDetail();
  canPreview = Boolean(data.can_preview && FORMATIONS.length && data.grades?.length);
  for (const id of inputs) $(id).disabled = !canPreview;
  $('calc').disabled = !canPreview;
  $('notice').textContent = XN_TEXT.notice(data.notice);
  say('');
}

async function calc() {
  if ($('calc').disabled) return;
  clearPreview();
  const version = previewVersion;
  $('calc').disabled = true;
  const params = new URLSearchParams({
    scope: SCOPE,
    identifier: $('formation').value,
    grade: $('grade').value,
    shoubao: $('shoubao').value || '0',
    lingkuang: $('lingkuang').value || '0',
    lingzhi: $('lingzhi').value || '0',
  });
  say('算中…');
  try {
    const data = await (await fetch(PAGE_PATH + '/preview?' + params)).json();
    if (version !== previewVersion) return;
    say('');
    render(data);
  } catch (error) {
    if (version === previewVersion) say('读不到数据：' + error);
  } finally {
    if (version === previewVersion) $('calc').disabled = !canPreview;
  }
}

function addText(host, className, text) {
  const line = document.createElement('p');
  line.className = className;
  line.textContent = text;
  host.append(line);
}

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

function renderFields(host, view) {
  const rows = [...(view['字段'] || [])];
  rows.push(
    { '键': UI['节点'] || '', '值': String(view['节点']) + ' 位 ｜ 传导：' + String(view['传导']) },
    { '键': UI['辅材倍数'] || '', '值': (view['辅材'] || []).map((x) => x['名称'] + ' ×' + x['倍率']).join(',') || '无' },
    { '键': UI['身份'] || '', '值': String(view['身份'] || '') },
  );
  const list = document.createElement('dl');
  list.className = 'preview';
  for (const row of rows) {
    const term = document.createElement('dt');
    term.className = 'field-key';
    term.textContent = row['键'];
    const value = document.createElement('dd');
    value.className = 'field-value';
    const raw = row['值'];
    value.textContent = Array.isArray(raw) ? (raw.join(', ') || '-') : String(raw);
    list.append(term, value);
  }
  host.append(list);
}

function renderMaterials(host, view) {
  const rows = view['材料'] || [];
  if (!rows.length) return;
  const title = document.createElement('h3');
  title.className = 'refs-title';
  title.textContent = '材料';
  const list = document.createElement('ul');
  list.className = 'materials';
  for (const row of rows) {
    const item = document.createElement('li');
    item.className = 'material';
    const name = document.createElement('span');
    name.className = 'material-name';
    name.textContent = (row['品级'] || '') + (row['名称'] || '');
    const meta = document.createElement('span');
    meta.className = 'material-meta';
    meta.textContent = [row['类别'], row['编号'], '×' + row['数量']].filter(Boolean).join(' · ');
    item.append(name, meta);
    list.append(item);
  }
  host.append(title, list);
}

function render(data) {
  const host = $('result');
  host.innerHTML = '';
  $('result-title').textContent = UI['结果'] || '';
  if (data.error) {
    addText(host, 'reason', data.error);
  } else {
    if (data.notice) addText(host, 'reason', XN_TEXT.notice(data.notice));
    const view = data.preview;
    if (view) {
      $('result-title').textContent = view['标题'] || UI['结果'] || '';
      renderFields(host, view);
      renderMaterials(host, view);
      if (typeof view['消耗'] === 'number') addText(host, 'cost', (UI['消耗'] || '') + ' ' + view['消耗']);
      addText(host, 'destiny', '成品归入万珍殿，按实付记宗门贡献。');
    }
  }
  if (data.command) host.append(commandBox(data.command));
  openSheet();
}

function openSheet() {
  if (!$('result-dialog').open) $('result-dialog').showModal();
}

for (const id of inputs) {
  $(id).addEventListener('input', () => {
    clearPreview();
    if (id === 'formation') showDetail();
    say('');
  });
}
$('scope').onchange = () => {
  const scope = $('scope').value;
  localStorage.setItem(REMEMBER, scope);
  load(scope);
};
$('calc').onclick = calc;
$('refresh').onclick = () => load($('scope').value);
// 原生 <dialog> 点遮罩不会关：点在 dialog 本身（而不是内容）上才算点到遮罩。
$('result-dialog').addEventListener('click', (event) => {
  if (event.target === $('result-dialog')) $('result-dialog').close();
});
const FROM_URL = new URLSearchParams(location.search).get('scope');
load(FROM_URL || localStorage.getItem(REMEMBER) || '');
