// 百科：按编号前缀浏览全部实体，支持 ?q= 检索、?prefix= 前缀、?id= 详情深链。
import { fill } from '../lib/dom.js';
import { TEXT, fillText } from '../lib/text.js';

export function mount(root, ctx) {

  const PAGE_SIZE = 100;

  const nodes = {
    prefixes: root.querySelector('#prefixes'),
    entries: root.querySelector('#entries'),
    pager: root.querySelector('#pager'),
    detail: root.querySelector('#detail'),
    overview: root.querySelector('#overview'),
    content: root.querySelector('#content'),
    dialog: root.querySelector('#detail-dialog'),
    status: root.querySelector('#status'),
    crumb: root.querySelector('#crumb'),
    back: root.querySelector('#back-overview'),
    query: root.querySelector('#query'),
  };

  let rows = [];
  let page = 1;
  let label = '';
  let activePrefix = '';
  let activeSubject = '';
  let lastQuery = '';
  // 详情走弹窗；顺着「关联」点下去时压栈，好退回上一个词条。
  let currentId = '';
  let overviewTable = null;
  const detailStack = [];
  let requestSeq = 0;

  async function fetchData(params) {
    const response = await fetch(ctx.path + '/data' + (params || ''));
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || '取数失败：' + response.status);
    return body;
  }

  function show(node, on) {
    node.hidden = !on;
  }

  function setStatus(text, bad) {
    nodes.status.textContent = text;
    nodes.status.classList.toggle('xn-note', Boolean(bad));
    nodes.status.classList.toggle('is-danger', Boolean(bad));
    show(nodes.status, Boolean(text));
  }

  function push(query) {
    history.pushState(null, '', location.pathname + query);
  }

  function setBack(visible) {
    if (nodes.back) nodes.back.hidden = !visible;
  }
  if (nodes.back) nodes.back.textContent = TEXT.baikeBackOverview;
  function showOverview() {
    requestSeq++;
    detailStack.length = 0;
    currentId = '';
    activePrefix = '';
    activeSubject = '';
    markActive('');
    setBack(false);
    if (!nodes.overview) return;
    show(nodes.entries, false);
    show(nodes.pager, false);
    setStatus('', false);
    nodes.crumb.textContent = '';
    if (overviewTable) renderOverview(overviewTable);
    else boot();
    push('');
  }

  function renderPrefixes(table) {
    fill(nodes.prefixes);
    const frag = document.createDocumentFragment();
    let lastGroup = '';
    for (const row of table) {
      const item = document.createElement('li');
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'bk-prefix';
      const group = row.subject;
      if (group && group !== lastGroup) {
        const heading = document.createElement('li');
        heading.className = 'bk-group';
        heading.textContent = group;
        frag.append(heading);
        lastGroup = group;
      }
      const code = document.createElement('span');
      code.className = 'bk-code';
      code.textContent = row.prefix;
      const name = document.createElement('span');
      name.className = 'bk-prefix-name';
      name.textContent = row.category;
      const count = document.createElement('span');
      count.className = 'bk-count';
      count.textContent = row.count;
      button.append(code, name, count);
      button.dataset.prefix = row.prefix;
      if (!Number(row.count)) {
        // 号段先登记、实体还没放进来（精英 / 讨伐首领…）：置灰不可点，别让人点进一片空白。
        button.classList.add('is-empty');
        button.disabled = true;
        button.title = TEXT.baikeNoEntries;
      } else {
        button.addEventListener('click', () => openPrefix(row.prefix, row.category));
      }
      item.append(button);
      frag.append(item);
    }
    nodes.prefixes.append(frag);
  }

  function mark(node, text, word) {
    if (!word) {
      node.textContent = text;
      return;
    }
    const at = text.indexOf(word);
    if (at < 0) {
      node.textContent = text;
      return;
    }
    node.textContent = '';
    node.append(text.slice(0, at));
    const hit = document.createElement('mark');
    hit.className = 'bk-hit';
    hit.textContent = text.slice(at, at + word.length);
    node.append(hit, text.slice(at + word.length));
  }

  function renderRows() {
    fill(nodes.entries);
    const start = (page - 1) * PAGE_SIZE;
    const slice = rows.slice(start, start + PAGE_SIZE);
    const frag = document.createDocumentFragment();
    let lastGroup = '';
    for (const row of slice) {
      const group = row.group || '';
      if (group && group !== lastGroup) {
        const heading = document.createElement('li');
        heading.className = 'bk-entry-group';
        heading.textContent = group;
        frag.append(heading);
        lastGroup = group;
      } else if (!group) {
        lastGroup = '';
      }
      const item = document.createElement('li');
      item.className = '';
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'bk-entry';
      if (row.picture) {
        const thumb = document.createElement('img');
        thumb.className = 'bk-thumb';
        thumb.loading = 'lazy';
        thumb.decoding = 'async';
        thumb.alt = '';
        thumb.src = '/' + row.picture;
        thumb.addEventListener('error', () => thumb.remove());
        button.classList.add('has-thumb');
        button.append(thumb);
      }
      const code = document.createElement('span');
      code.className = 'bk-code';
      code.textContent = row.id;
      const name = document.createElement('span');
      name.className = 'bk-name';
      mark(name, row.name, lastQuery);
      const source = document.createElement('span');
      source.className = 'bk-source';
      source.textContent = row.source;
      button.append(code, name, source);
      button.addEventListener('click', () => openDetail(row.id));
      item.append(button);
      frag.append(item);
    }
    nodes.entries.append(frag);
    renderPager();
  }

  function renderPager() {
    fill(nodes.pager);
    const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
    if (pages <= 1) return;
    const frag = document.createDocumentFragment();
    const make = (text, target, disabled) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'xn-btn';
      button.textContent = text;
      button.disabled = disabled;
      button.addEventListener('click', () => {
        page = target;
        renderRows();
        // 桌面端不滚 window（body 是 overflow:hidden），滚动在 .content 上。
        nodes.content.scrollIntoView({ block: 'start', behavior: 'smooth' });
      });
      return button;
    };
    const marker = document.createElement('span');
    marker.className = 'xn-pager-text';
    marker.textContent = page + ' / ' + pages;
    frag.append(make(TEXT.baikePrev, Math.max(1, page - 1), page <= 1), marker, make(TEXT.baikeNext, Math.min(pages, page + 1), page >= pages));
    nodes.pager.append(frag);
  }

  function renderOverview(table) {
    overviewTable = table;
    setBack(false);
    show(nodes.entries, false);
    show(nodes.pager, false);
    fill(nodes.overview);
    const head = document.createElement('header');
    head.className = 'bk-head';
    const title = document.createElement('h2');
    title.className = '';
    title.textContent = TEXT.baikeAllEntries;
    const meta = document.createElement('p');
    meta.className = 'xn-note';
    meta.textContent = fillText(TEXT.baikeCount, { count: table.total }) + ' · ' + fillText(TEXT.baikePrefixCount, { count: table.prefix_count });
    head.append(title, meta);
    const cards = document.createElement('ul');
    cards.className = 'bk-cards';
    for (const row of table.subjects || []) {
      const item = document.createElement('li');
      item.className = 'bk-card';
      const name = document.createElement('span');
      name.className = 'xn-note';
      name.textContent = row.subject;
      const count = document.createElement('b');
      if (!Number(row.count)) {
        // 号段登记了、实体还没放进来（精英 / 讨伐首领…）：说「未开放」，不摆一个 0 条让人点。
        item.classList.add('is-empty');
        count.textContent = TEXT.baikeUnopened;
      } else {
        count.textContent = fillText(TEXT.baikeCount, { count: row.count });
        item.classList.add('is-clickable');
        item.tabIndex = 0;
        item.setAttribute('role', 'button');
        item.addEventListener('click', () => openSubject(row.subject));
        item.addEventListener('keydown', (event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            openSubject(row.subject);
          }
        });
      }
      const sub = document.createElement('span');
      sub.className = 'xn-item-meta';
      sub.textContent = fillText(TEXT.baikePrefixCount, { count: row.prefix_count });
      item.append(name, count, sub);
      cards.append(item);
    }
    // 只靠十来张卡片，主区下半截会空着；把前缀按条数排个序配上占比条，
    // 空白就变成有用的信息（数据全来自同一份总表，不额外取数）。
    const total = Number(table.total) || 1;
    const ranked = [...(table.prefixes || [])]
      .sort((a, b) => Number(b.count) - Number(a.count))
      .slice(0, 12);
    const rankTitle = document.createElement('h3');
    rankTitle.className = 'xn-subtitle';
    rankTitle.textContent = TEXT.baikeTopPrefixes;
    const rank = document.createElement('ul');
    rank.className = 'bk-rank';
    for (const row of ranked) {
      const item = document.createElement('li');
      const button = document.createElement('button');
      button.type = 'button';
      button.className = '';
      const code = document.createElement('span');
      code.className = 'bk-code';
      code.textContent = row.prefix;
      const name = document.createElement('span');
      name.className = 'bk-prefix-name';
      name.textContent = row.category;
      const bar = document.createElement('span');
      bar.className = 'bk-bar';
      const fillBar = document.createElement('i');
      fillBar.style.width = Math.max(2, Math.round(((Number(row.count) || 0) / total) * 100)) + '%';
      bar.append(fillBar);
      const count = document.createElement('span');
      count.className = 'bk-count';
      count.textContent = fillText(TEXT.baikeCount, { count: row.count });
      button.append(code, name, bar, count);
      button.addEventListener('click', () => openPrefix(row.prefix, row.category));
      item.append(button);
      rank.append(item);
    }
    nodes.overview.append(head, cards, rankTitle, rank);
    show(nodes.overview, true);
  }

  // 字段值可能是对象或数组，直接 JSON.stringify 会甩出一堆引号花括号；
  // 一律展开成「键：值」多行，读起来才像册子。
  function formatValue(value) {
    if (value === null || value === undefined) return '';
    if (typeof value !== 'object') return String(value);
    if (Array.isArray(value)) return value.map(formatValue).join('、');
    return Object.entries(value)
      .map(([key, inner]) => key + '：' + formatValue(inner))
      .join('\n');
  }

  // 嵌套对象（敌人的属性覆盖、掉落、交锋所得…）拍平成一行就读不出结构，拆成「子键 + 值」逐行列。
  function fieldValue(value) {
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      const wrap = document.createElement('ul');
      wrap.className = 'bk-object';
      for (const [key, inner] of Object.entries(value)) {
        const item = document.createElement('li');
        const sub = document.createElement('span');
        sub.className = '';
        sub.textContent = key;
        const text = document.createElement('span');
        text.className = '';
        text.textContent = formatValue(inner);
        item.append(sub, text);
        wrap.append(item);
      }
      return wrap;
    }
    const span = document.createElement('span');
    span.textContent = formatValue(value);
    return span;
  }

  function openSheet() {
    if (nodes.dialog && !nodes.dialog.open) nodes.dialog.showModal();
  }

  function closeSheet() {
    if (nodes.dialog && nodes.dialog.open) nodes.dialog.close();
  }

  // 「图片」在数据里存站内路径（static/…）：详情里画出来，路径本身不再当正文。
  // 取不到图就退回原文，别在页面上留一个破图标。
  function imageField(key, value, name) {
    if (key !== '图片' || typeof value !== 'string') return null;
    const path = value.trim();
    if (!path.startsWith('static/')) return null;
    const img = document.createElement('img');
    img.className = 'bk-image';
    img.decoding = 'async';
    img.alt = (name ? name + ' ' : '') + TEXT.baikePicture;
    img.src = '/' + path;
    img.addEventListener('error', () => {
      const fallback = document.createElement('span');
      fallback.textContent = path;
      img.replaceWith(fallback);
    });
    return img;
  }

  function renderDetail(body) {
    fill(nodes.detail);
    const head = document.createElement('header');
    head.className = 'bk-head';
    const title = document.createElement('h2');
    title.className = '';
    title.textContent = body.name;
    const meta = document.createElement('p');
    meta.className = 'xn-note';
    const kind = body.number_category && body.number_category !== body.source ? ' · ' + body.number_category : '';
    meta.textContent = body.source + ' · ' + body.id + kind;
    const back = document.createElement('button');
    back.type = 'button';
    back.className = 'xn-btn is-small';
    back.textContent = TEXT.baikeBackList;
    back.addEventListener('click', () => showList());
    head.append(title, meta, back);
    if (detailStack.length) {
      const prev = document.createElement('button');
      prev.type = 'button';
      prev.className = 'xn-btn is-small';
      prev.textContent = TEXT.baikeBackEntry;
      prev.addEventListener('click', () => {
        const last = detailStack.pop() || '';
        currentId = '';
        if (last) openDetail(last, true);
      });
      head.append(prev);
    }
    const list = document.createElement('dl');
    list.className = 'bk-fields';
    const pairs = Object.entries(body.fields || {});
    const first = ['编号', '名称', '说明'];
    pairs.sort((a, b) => (first.indexOf(a[0]) + 1 || 99) - (first.indexOf(b[0]) + 1 || 99));
    for (const [key, value] of pairs) {
      const term = document.createElement('dt');
          term.textContent = key;
      const desc = document.createElement('dd');
          const image = imageField(key, value, body.name);
      desc.append(image || fieldValue(value));
      list.append(term, desc);
    }
    nodes.detail.append(head, list);
    const refs = body.references || [];
    if (refs.length) {
      const title = document.createElement('h3');
      title.className = 'xn-subtitle';
      title.textContent = TEXT.baikeRelated;
      const wrap = document.createElement('ul');
      wrap.className = 'bk-refs';
      for (const ref of refs) {
        const item = document.createElement('li');
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'xn-btn is-small';
        chip.textContent = ref.name;
        const where = document.createElement('small');
        where.className = '';
        where.textContent = ref.field;
        chip.append(where);
        chip.addEventListener('click', () => openDetail(ref.id));
        item.append(chip);
        wrap.append(item);
      }
      nodes.detail.append(title, wrap);
    }
    show(nodes.detail, true);
  }

  function showList() {
    requestSeq++;
    closeSheet();
    detailStack.length = 0;
    currentId = '';
    setBack(true);
    show(nodes.overview, false);
    show(nodes.entries, true);
    show(nodes.pager, true);
    setStatus(label, false);
  }

  function markActive(prefix) {
    activePrefix = prefix;
    for (const button of nodes.prefixes.querySelectorAll('.bk-prefix')) {
      button.classList.toggle('is-active', button.dataset.prefix === prefix);
    }
  }

  async function openPrefix(prefix, category) {
    const seq = ++requestSeq;
    activeSubject = '';
    markActive(prefix);
    setBack(true);
    setStatus(TEXT.baikeLoading, false);
    show(nodes.overview, false);
    try {
      const body = await fetchData('?prefix=' + encodeURIComponent(prefix));
      if (seq !== requestSeq) return;
      rows = body.entries || [];
      show(nodes.entries, true);
      show(nodes.pager, true);
      page = 1;
      label = fillText(TEXT.baikePrefixLabel, { prefix, category, count: rows.length });
      lastQuery = '';
      push('?prefix=' + prefix);
      nodes.crumb.textContent = prefix + ' ' + category;
      renderRows();
      setStatus(label, false);
    } catch (error) {
      if (seq === requestSeq) setStatus(String(error.message || error), true);
    }
  }

  async function search(word) {
    const seq = ++requestSeq;
    activeSubject = '';
    markActive('');
    setBack(true);
    setStatus(TEXT.baikeLoading, false);
    show(nodes.overview, false);
    try {
      const body = await fetchData('?q=' + encodeURIComponent(word));
      if (seq !== requestSeq) return;
      rows = body.entries || [];
      show(nodes.entries, true);
      show(nodes.pager, true);
      page = 1;
      label = fillText(TEXT.baikeSearchLabel, { word, count: rows.length });
      lastQuery = word;
      push('?q=' + encodeURIComponent(word));
      nodes.crumb.textContent = fillText(TEXT.baikeSearchCrumb, { word });
      renderRows();
      setStatus(rows.length ? label : TEXT.baikeNoMatch, !rows.length);
    } catch (error) {
      if (seq === requestSeq) setStatus(String(error.message || error), true);
    }
  }

  async function openDetail(id, keepStack) {
    const seq = ++requestSeq;
    markActive('');
    setBack(true);
    setStatus(TEXT.baikeLoading, false);
    try {
      const body = await fetchData('?id=' + encodeURIComponent(id));
      if (seq !== requestSeq) return;
      if (!keepStack && currentId && currentId !== id) detailStack.push(currentId);
      currentId = id;
      show(nodes.entries, false);
      show(nodes.pager, false);
      setStatus('', false);
      renderDetail(body);
      openSheet();
      push('?id=' + id);
    } catch (error) {
      if (seq === requestSeq) setStatus(String(error.message || error), true);
    }
  }

  async function openSubject(subject) {
    const seq = ++requestSeq;
    activeSubject = subject;
    markActive('');
    setBack(true);
    setStatus(TEXT.baikeLoading, false);
    show(nodes.overview, false);
    try {
      const body = await fetchData('?subject=' + encodeURIComponent(subject));
      if (seq !== requestSeq) return;
      rows = body.entries || [];
      show(nodes.entries, true);
      show(nodes.pager, true);
      page = 1;
      label = fillText(TEXT.baikeSubjectLabel, { subject, count: rows.length });
      lastQuery = '';
      push('?subject=' + encodeURIComponent(subject));
      nodes.crumb.textContent = subject;
      renderRows();
      setStatus(label, false);
    } catch (error) {
      if (seq === requestSeq) setStatus(String(error.message || error), true);
    }
  }

  async function boot() {
    const seq = ++requestSeq;
    try {
      const table = await fetchData();
      if (seq !== requestSeq) return;
      renderPrefixes(table.prefixes || []);
      const params = new URLSearchParams(location.search);
      const id = (params.get('id') || '').trim();
      const word = (params.get('q') || '').trim();
      const prefix = (params.get('prefix') || '').trim();
      const subject = (params.get('subject') || '').trim();
      if (id) {
        await openDetail(id);
        return;
      }
      if (word) {
        nodes.query.value = word;
        await search(word);
        return;
      }
      if (prefix) {
        const hit = (table.prefixes || []).find((row) => row.prefix === prefix);
        await openPrefix(prefix, hit ? hit.category : '');
        return;
      }
      if (subject) {
        await openSubject(subject);
        return;
      }
      show(nodes.entries, false);
      show(nodes.pager, false);
      setStatus('', false);
      renderOverview(table);
    } catch (error) {
      setStatus(String(error.message || error), true);
    }
  }

  root.querySelector('#search-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const word = nodes.query.value.trim();
    if (word) search(word);
  });
  if (nodes.back) nodes.back.addEventListener('click', showOverview);
  document.addEventListener('keydown', (event) => {
    if (event.key !== '/' || nodes.dialog.open) return;
    const target = event.target;
    if (target && typeof target.closest === 'function' && target.closest('input,textarea,select,[contenteditable=true]')) return;
    event.preventDefault();
    nodes.query.focus();
    nodes.query.select();
  });

  // 原生 <dialog> 点遮罩不会关：点在 dialog 本身（而不是内容）上才算点到遮罩。
  nodes.dialog.addEventListener('click', (event) => {
    if (event.target === nodes.dialog) closeSheet();
  });

  // 弹窗用原生关闭（✕、Esc、点遮罩）：关掉就把列表视图还回来。
  nodes.dialog.addEventListener('close', () => {
    detailStack.length = 0;
    currentId = '';
    show(nodes.entries, true);
    show(nodes.pager, true);
    setStatus(label, false);
  });

  window.addEventListener('popstate', () => boot());
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !nodes.dialog.open && nodes.overview.hidden) showList();
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
    const buttons = [...nodes.entries.querySelectorAll('.bk-entry')];
    if (!buttons.length) return;
    const at = buttons.indexOf(document.activeElement);
    const next = event.key === 'ArrowDown' ? Math.min(buttons.length - 1, at + 1) : Math.max(0, at - 1);
    event.preventDefault();
    buttons[next].focus();
  });

  boot();

}
