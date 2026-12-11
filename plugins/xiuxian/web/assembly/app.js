// 装配台：编辑临时方案，生成或解析装配码。资格与资产消耗在聊天导入时由服务端决定。
import { byId, el, fill } from '../lib/dom.js';
import { TEXT, fillText } from '../lib/text.js';
import { createScopeWatch, publicScopesUrl } from '../lib/tool.js';

export function mount(root, ctx) {
  const $ = (id) => byId(root, id);
  const help = root.querySelector('.zp-help');
  if (help) {
    const summary = help.querySelector('summary');
    if (summary) summary.textContent = TEXT.zpHelpTitle;
    if (window.matchMedia && window.matchMedia('(max-width: 560px)').matches) help.open = false;
  }
  let sections = [];
  let page = null;
  let allLimits = {};
  let draft = {};
  let target = { section: '', index: 0 };
  let offset = 0;
  let revision = 0;
  let scopeRequest = 0;
  let codeRequest = 0;
  let dictionary = new Map();
  const pageSize = 30;
  const key = (section, entry) => [section, entry.编号, entry.品级].join(':');
  const status = (message, error = false, region = 'status') => {
    $(region).textContent = message;
    $(region).classList.toggle('is-error', error);
  };
  const outputStatus = (message, error = false) => status(message, error, 'output-status');
  let revokedScope = null;

  function setScopeAlert(message) {
    const box = $('scope-alert');
    const text = $('scope-alert-text');
    if (!box || !text) return;
    text.textContent = message || '';
    box.hidden = !message;
  }

  async function handleScopeRevoked(scope) {
    if (!page || page.scope === 'all' || page.scope === '__revoked__') return;
    const selected = [...$('scope').options].find((item) => item.value === scope);
    const name = (selected ? selected.textContent : scope).replace(TEXT.zpScopeClosed, '').trim();
    revokedScope = { id: scope, name };
    setScopeAlert(fillText(TEXT.zpScopeRevoked, { name }));
    await loadScope('all', { preserve: true });
  }

  const scopeWatch = createScopeWatch({
    url: publicScopesUrl(),
    getScope: () => (page ? page.scope : ''),
    onChange: async (scopes) => {
      if (!page) return;
      if (revokedScope && scopes.some((item) => item.id === revokedScope.id)) {
        const name = revokedScope.name;
        revokedScope = null;
        setScopeAlert(fillText(TEXT.zpScopeRestored, { name }));
      }
      if (page.scope !== 'all' && !scopes.some((item) => item.id === page.scope)) {
        await handleScopeRevoked(page.scope);
      }
    },
  });

  function option(value, label) {
    const node = el('option', { text: label });
    node.value = value;
    return node;
  }

  async function request(url, body) {
    const response = await fetch(url, body === undefined ? { cache: 'no-store' } : {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      cache: 'no-store',
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || TEXT.zpRequestFailed);
    return data;
  }

  function invalidate() {
    revision++;
    $('code-output').value = '';
    $('copy-code').disabled = $('copy-command').disabled = true;
  }

  function entryLabel(entry) {
    const grade = entry.grade_name || entry['品级'] || '';
    const name = entry.name || entry['名称'] || '';
    const stage = entry.weapon_stage || entry['器阶'] || '';
    return grade + name + (stage ? ' · ' + stage : '');
  }

  function label(section, item) {
    return dictionary.get(key(section, item))?.label || item.编号 + (item.品级 ? TEXT.zpGradeSuffix + item.品级 : '');
  }

  function renderSlots() {
    fill($('slots'));
    for (const section of sections) {
      const group = el('section', { class: 'zp-group' });
      group.append(el('h3', { text: section + ' ' + draft[section].filter(Boolean).length + '/' + allLimits[section] }));
      const grid = el('div', { class: 'zp-slots' });
      for (let index = 0; index < allLimits[section]; index++) {
        const item = draft[section][index];
        const row = el('div', { class: 'zp-slot-row' });
        const select = el('button', {
          class: 'zp-slot' + (item ? ' is-filled' : ''),
          text: (index + 1) + ' · ' + (item ? label(section, item) : TEXT.zpEmptySlot),
        });
        select.type = 'button';
        const selected = target.section === section && target.index === index;
        select.setAttribute('aria-pressed', String(selected));
        select.addEventListener('click', () => {
          target = { section, index };
          $('section').value = section;
          offset = 0;
          renderSlots();
          renderCandidates();
        });
        const clear = el('button', { class: 'xn-btn is-small', text: TEXT.zpClear });
        clear.type = 'button';
        clear.disabled = !item;
        clear.setAttribute('aria-label', TEXT.zpClear + section + (index + 1));
        clear.addEventListener('click', () => {
          draft[section][index] = null;
          invalidate();
          renderSlots();
          renderCandidates();
        });
        row.append(select, clear);
        grid.append(row);
      }
      group.append(grid);
      $('slots').append(group);
    }
  }

  function renderCandidates() {
    if (!page) return;
    const section = $('section').value;
    const gradeFilter = $('grade');
    gradeFilter.disabled = section === '武器';
    const grade = gradeFilter.disabled ? '' : gradeFilter.value;
    const query = $('search').value.trim().toLowerCase();
    const rows = page.entries.filter((entry) => entry.section === section &&
      (!grade || entry.grade === grade) &&
      (!query || (entryLabel(entry) + ' ' + entry.id + ' ' + entry.description).toLowerCase().includes(query)));
    offset = Math.min(offset, Math.max(0, Math.ceil(rows.length / pageSize) - 1));
    // 重画候选时保住滚动位置：点靠后的「填入」不该被弹回列表开头。
    const container = $('candidates');
    const keepTop = container.scrollTop;
    fill(container);
    const slotPicker = $('target-slot');
    fill(slotPicker, Array.from({ length: allLimits[section] }, (_, index) => {
      const item = draft[section][index];
      return option(index, `${section}第${index + 1}槽 · ${item ? label(section, item) : TEXT.zpEmptySlot}`);
    }));
    slotPicker.value = String(target.index);
    slotPicker.disabled = false;
    const taken = new Map();
    for (const section of sections) draft[section].forEach((item, index) => {
      if (!item) return;
      taken.set(section + ':' + item.编号, index + 1);
    });
    for (const entry of rows.slice(offset * pageSize, (offset + 1) * pageSize)) {
      const card = el('article', { class: 'zp-card' });
      card.append(el('h3', { text: entryLabel(entry) }));
      let info = entry.id;
      if (entry.quantity !== null) info += fillText(TEXT.zpInventory, { count: entry.quantity }) + (entry.equipped.length ? fillText(TEXT.zpEquipped, { slots: entry.equipped.join('、') }) : '');
      card.append(el('p', { class: 'xn-item-meta', text: info }));
      const detail = el('details');
      detail.append(el('summary', { text: TEXT.zpViewDetail }), el('p', { text: entry.description }));
      let loaded = false;
      let loading = false;
      detail.addEventListener('toggle', async () => {
        if (!detail.open || loaded || loading) return;
        loading = true;
        try {
          const value = await request(ctx.path + '/content?section=' + encodeURIComponent(section) + '&content_id=' + entry.id + '&grade=' + encodeURIComponent(entry.grade || ''));
          const head = value.grade_name
            ? fillText(TEXT.zpGradeLine, { grade: value.grade_name, factor: Number(value.grade_multiplier) })
            : section === '武器' ? '' : TEXT.zpGradeBase;
          const lines = head ? [head, ...value.lines] : value.lines;
          if (lines.length) detail.append(el('p', { text: lines.join('\n') }));
          loaded = true;
        } catch (error) {
          if (container.contains(detail)) status(fillText(TEXT.zpDetailFailed, { message: error.message }), true);
        } finally {
          loading = false;
        }
      });
      const slot = taken.get(section + ':' + entry.id);
      if (slot) card.classList.add('is-placed');
      const put = el('button', {
        class: 'xn-btn is-small' + (slot ? '' : ' is-soft'),
        text: slot ? fillText(TEXT.zpPlaced, { index: slot }) : fillText(TEXT.zpFillSlot, { index: target.index + 1 }),
      });
      put.type = 'button';
      put.disabled = Boolean(slot);
      put.title = slot ? TEXT.zpDuplicate : '';
      put.addEventListener('click', () => {
        draft[section][target.index] = section === '武器'
          ? { 编号: entry.id }
          : { 编号: entry.id, 品级: entry.grade };
        invalidate();
        renderSlots();
        renderCandidates();
        status(fillText(TEXT.zpFilled, { label: entryLabel(entry) }), false, 'candidate-status');
        $('target-slot').focus({ preventScroll: true });
      });
      card.append(detail, put);
      container.append(card);
    }
    if (!rows.length) container.append(el('p', { class: 'xn-empty', text: TEXT.zpEmptyRange }));
    container.scrollTop = keepTop;
    $('count').textContent = fillText(TEXT.zpCount, { count: rows.length, page: rows.length ? offset + 1 : 0, pages: Math.ceil(rows.length / pageSize) });
    $('prev').disabled = offset === 0;
    $('next').disabled = (offset + 1) * pageSize >= rows.length;
  }

  function enableFilters(enabled) {
    for (const id of ['section', 'grade', 'search']) $(id).disabled = !enabled;
  }

  async function loadScope(scope = $('scope').value, options = {}) {
    const preserve = options.preserve === true;
    const previous = preserve ? {
      target: { ...target },
      search: $('search').value,
      grade: $('grade').value,
      offset,
      scroll: $('candidates').scrollTop,
    } : null;
    const sequence = ++scopeRequest;
    page = null;
    $('scope').disabled = true;
    $('load-current').disabled = true;
    if (!preserve) {
      fill($('candidates'));
      for (const id of ['scope-info', 'candidate-status', 'count']) $(id).textContent = '';
      $('target-slot').disabled = true;
      $('prev').disabled = $('next').disabled = true;
      enableFilters(false);
    } else {
      $('prev').disabled = $('next').disabled = true;
    }
    status(TEXT.zpLoading);
    try {
      const data = await request(ctx.path + '/data?scope=' + encodeURIComponent(scope));
      if (sequence !== scopeRequest) return false;
      page = data;
      sections = data.sections;
      const baseTarget = preserve ? previous.target : target;
      const selectedSection = sections.includes(baseTarget.section) ? baseTarget.section : sections[0];
      fill($('section'), sections.map((name) => option(name, name)));
      $('section').value = selectedSection;
      if (data.scope === 'all' && !Object.keys(allLimits).length) {
        allLimits = data.limits;
        draft = Object.fromEntries(sections.map((name) => [name, Array(allLimits[name]).fill(null)]));
      }
      const lastSlot = Math.max(0, allLimits[selectedSection] - 1);
      target = {
        section: selectedSection,
        index: baseTarget.section === selectedSection ? Math.min(baseTarget.index, lastSlot) : 0,
      };
      for (const entry of data.entries) dictionary.set(key(entry.section, { 编号: entry.id, 品级: entry.grade }), { ...entry, label: entryLabel(entry) });
      if (data.scope === 'all') {
        const chosen = preserve ? previous.grade : $('grade').value;
        const grades = new Map();
        for (const entry of data.entries) if (entry.grade) grades.set(entry.grade, entry.grade_name);
        fill($('grade'), [option('', TEXT.zpAllGrades), ...Array.from(grades, ([id, name]) => option(id, name))]);
        $('grade').value = [...$('grade').options].some((item) => item.value === chosen) ? chosen : '';
      }
      const optionsList = data.scopes.map((item) => option(item.id, item.name));
      if (revokedScope && !data.scopes.some((item) => item.id === revokedScope.id)) {
        const closed = option('__revoked__', revokedScope.name + TEXT.zpScopeClosed);
        closed.disabled = true;
        optionsList.unshift(closed);
      }
      fill($('scope'), optionsList);
      $('scope').value = data.scope;
      $('load-current').disabled = data.scope === 'all';
      enableFilters(true);
      $('generate').disabled = false;
      $('intro').textContent = data.ui.说明;
      $('public-help').textContent = data.ui.公开说明;
      $('import-help').textContent = data.ui.导入说明;
      $('cost-help').textContent = data.ui.消耗说明;
      $('scope-info').textContent = data.scope === 'all'
        ? data.ui['全池说明']
        : fillText(data.ui['槽位说明'], { slots: sections.map((name) => name + ' ' + data.limits[name]).join(' / ') });
      if (preserve) {
        $('search').value = previous.search;
        $('grade').value = [...$('grade').options].some((item) => item.value === previous.grade) ? previous.grade : '';
        offset = previous.offset;
      } else {
        offset = 0;
      }
      renderSlots();
      renderCandidates();
      if (preserve) $('candidates').scrollTop = previous.scroll;
      status(preserve ? TEXT.zpScopeFallback : TEXT.zpListUpdated);
      return true;
    } catch (error) {
      if (sequence !== scopeRequest) return false;
      page = null;
      fill($('scope'), [option('all', TEXT.zpAllScope)]);
      status(fillText(TEXT.zpRefreshFailed, { message: error.message }), true);
      return false;
    } finally {
      if (sequence === scopeRequest) $('scope').disabled = false;
    }
  }

  async function calculate(body, replace) {
    const sequence = ++codeRequest;
    const before = revision;
    outputStatus(replace ? TEXT.zpParsing : TEXT.zpGenerating);
    try {
      const value = await request(ctx.path + '/scheme', body);
      if (sequence !== codeRequest || before !== revision) return;
      if (replace) {
        draft = Object.fromEntries(sections.map((name) => [name, Array.from({ length: allLimits[name] }, (_, index) => value.build[name][index] || null)]));
        // 编码接口返回的公开标签不依赖当前候选清单。
        for (const entry of value.entries) {
          const section = entry.分类;
          const item = value.build[section][entry.槽位 - 1];
          const id = key(section, item);
          if (!dictionary.has(id)) dictionary.set(id, { label: entryLabel(entry) });
        }
        invalidate();
        renderSlots();
        renderCandidates();
      }
      $('code-output').value = value.code;
      $('copy-code').disabled = $('copy-command').disabled = false;
      outputStatus(replace ? TEXT.zpLoaded : TEXT.zpGenerated);
    } catch (error) {
      if (sequence === codeRequest && before === revision) outputStatus(error.message, true);
    }
  }

  async function copy(command) {
    const code = $('code-output').value.replace(/^导入装配\s+/, '');
    if (!code) return;
    const value = (command ? TEXT.zpImportPrefix : '') + code;
    try {
      await navigator.clipboard.writeText(value);
      outputStatus(fillText(TEXT.zpCopied, { what: command ? TEXT.zpImportCommand : TEXT.zpImportCode }));
    } catch {
      $('code-output').value = value;
      $('code-output').focus();
      $('code-output').select();
      outputStatus(TEXT.zpManualCopy);
    }
  }

  document.addEventListener('keydown', (event) => {
    const target = event.target;
    const editable = target && target.closest && target.closest('input,textarea,select,[contenteditable=true]');
    if (event.key === '/' && !editable) {
      event.preventDefault();
      $('search').focus();
      $('search').select();
    } else if (event.key === 'Escape' && document.activeElement === $('search') && $('search').value) {
      $('search').value = '';
      $('search').dispatchEvent(new Event('input', { bubbles: true }));
    }
  });

  $('scope').addEventListener('change', () => loadScope());
  $('refresh').addEventListener('click', () => loadScope());
  $('section').addEventListener('change', () => {
    target = { section: $('section').value, index: 0 };
    offset = 0;
    renderSlots();
    renderCandidates();
  });
  $('target-slot').addEventListener('change', () => {
    target = { section: $('section').value, index: Number($('target-slot').value) };
    renderSlots();
    renderCandidates();
  });
  $('grade').addEventListener('change', () => {
    offset = 0;
    renderCandidates();
  });
  $('search').addEventListener('input', () => {
    offset = 0;
    renderCandidates();
  });
  $('prev').addEventListener('click', () => {
    offset--;
    renderCandidates();
  });
  $('next').addEventListener('click', () => {
    offset++;
    renderCandidates();
  });
  $('reset').addEventListener('click', () => {
    for (const section of sections) draft[section] = Array(allLimits[section]).fill(null);
    invalidate();
    renderSlots();
    renderCandidates();
    status(TEXT.zpReset);
  });
  $('load-current').addEventListener('click', () => {
    if (!page || page.scope === 'all') return;
    draft = Object.fromEntries(sections.map((name) => [name, Array.from({ length: allLimits[name] }, (_, index) => page.current[name][index] || null)]));
    invalidate();
    renderSlots();
    renderCandidates();
    status(TEXT.zpLoadCurrent);
  });
  $('generate').addEventListener('click', () => calculate({ build: draft }, false));
  $('open-code').addEventListener('click', () => {
    if (!Object.keys(allLimits).length) {
      status(TEXT.zpReadPoolFirst, true);
      return;
    }
    calculate({ code: $('code-input').value.trim().replace(/^导入装配\s+/, '') }, true);
  });
  $('copy-code').addEventListener('click', () => copy(false));
  $('copy-command').addEventListener('click', () => copy(true));

  loadScope('all');
  scopeWatch.start();
}
