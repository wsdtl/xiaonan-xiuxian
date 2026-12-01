// 装配台：编辑临时方案，生成或解析装配码。资格与资产消耗在聊天导入时由服务端决定。
import { TEXT, fillText } from "../../lib/text.js";

export function mount(root, ctx) {
  const $ = (id) => root.querySelector("#" + id);
  const help = root.querySelector(".zp-help");
  if (help) {
    const summary = help.querySelector("summary");
    if (summary) summary.textContent = TEXT.zpHelpTitle;
    if (window.matchMedia && window.matchMedia("(max-width: 560px)").matches) help.open = false;
  }
  let sections = [];
  let page = null, allLimits = {}, draft = {};
  let target = {section: "", index: 0}, offset = 0, revision = 0, scopeRequest = 0, codeRequest = 0;
  let dictionary = new Map();
  const pageSize = 30;
  const key = (s, entry) => [s, entry.编号, entry.品级].join(":");
  const status = (message, error = false) => { $("status").textContent = message; $("status").className = "xn-status" + (error ? " is-error" : ""); };
  let revokedScope = null;
  let scopeWatchTimer = 0;
  let scopeWatchBusy = false;
  function setScopeAlert(message) {
    const box = $("scope-alert"), text = $("scope-alert-text");
    if (!box || !text) return;
    text.textContent = message || "";
    box.hidden = !message;
  }
  async function handleScopeRevoked(scope) {
    if (!page || page.scope === "all" || page.scope === "__revoked__") return;
    const selected = [...$("scope").options].find(item => item.value === scope);
    const name = (selected ? selected.textContent : scope).replace(TEXT.zpScopeClosed, "").trim();
    revokedScope = { id: scope, name };
    setScopeAlert(fillText(TEXT.zpScopeRevoked, { name }));
    await loadScope("all", { preserve: true });
  }
  async function checkScopes() {
    if (scopeWatchBusy || document.hidden || !page) return;
    scopeWatchBusy = true;
    try {
      const data = await request(ctx.path + "/scopes");
      if (!page) return;
      const scopes = data.scopes || [];
      if (revokedScope && scopes.some(item => item.id === revokedScope.id)) {
        const name = revokedScope.name;
        revokedScope = null;
        setScopeAlert(fillText(TEXT.zpScopeRestored, { name }));
      }
      if (page.scope !== "all" && !scopes.some(item => item.id === page.scope)) {
        await handleScopeRevoked(page.scope);
      }
    } catch (_error) {
      /* 网络暂断时保留当前页面，下一轮再试 */
    } finally {
      scopeWatchBusy = false;
    }
  }
  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  }
  function option(value, label) { const node = element("option", label); node.value = value; return node; }
  async function request(url, body) {
    const response = await fetch(url, body === undefined ? {cache: "no-store"} : {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body), cache: "no-store"
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || TEXT.zpRequestFailed);
    return data;
  }
  function invalidate() {
    revision++;
    $("code-output").value = "";
    $("copy-code").disabled = $("copy-command").disabled = true;
  }
  function entryLabel(entry) {
    const grade = entry.grade_name || entry['品级'] || '';
    const name = entry.name || entry['名称'] || '';
    const stage = entry.weapon_stage || entry['器阶'] || '';
    return grade + name + (stage ? ' · ' + stage : '');
  }

  function label(section, item) {
    return dictionary.get(key(section, item))?.label || item.编号 + (item.品级 ? TEXT.zpGradeSuffix + item.品级 : "");
  }
  function renderSlots() {
    $("slots").replaceChildren();
    for (const section of sections) {
      const group = element("section", undefined, "zp-group");
      group.append(element("h3", section + " " + draft[section].filter(Boolean).length + "/" + allLimits[section]));
      const grid = element("div", undefined, "zp-slots");
      for (let index = 0; index < allLimits[section]; index++) {
        const item = draft[section][index];
        const row = element("div", undefined, "zp-slot-row");
        const select = element("button", (index + 1) + " · " + (item ? label(section, item) : TEXT.zpEmptySlot), "zp-slot" + (item ? " is-filled" : ""));
        select.type = "button";
        const selected = target.section === section && target.index === index;
        select.setAttribute("aria-pressed", String(selected));
        select.onclick = () => { target = {section, index}; $("section").value = section; offset = 0; renderSlots(); renderCandidates(); };
        const clear = element("button", TEXT.zpClear, "xn-btn is-small");
        clear.type = "button"; clear.disabled = !item;
        clear.setAttribute("aria-label", TEXT.zpClear + section + (index + 1));
        clear.onclick = () => { draft[section][index] = null; invalidate(); renderSlots(); renderCandidates(); };
        row.append(select, clear); grid.append(row);
      }
      group.append(grid); $("slots").append(group);
    }
  }
  function renderCandidates() {
    if (!page) return;
    const section = $("section").value;
    const grade = $("grade").value, query = $("search").value.trim().toLowerCase();
    const rows = page.entries.filter(entry => entry.section === section &&
      (!grade || entry.grade === grade) &&
      (!query || (entryLabel(entry) + " " + entry.id + " " + entry.description).toLowerCase().includes(query)));
    offset = Math.min(offset, Math.max(0, Math.ceil(rows.length / pageSize) - 1));
    // 重画候选时保住滚动位置：点靠后的「填入」不该被弹回列表开头。
    const container = $("candidates");
    const keepTop = container.scrollTop;
    container.replaceChildren();
    $("target-hint").textContent = fillText(TEXT.zpFillHint, { section: target.section, index: target.index + 1 });
    const taken = new Map();
    for (const section of sections) draft[section].forEach((item, index) => {
      if (!item) return;
      taken.set(section + ":" + item.编号, index + 1);
    });
    for (const entry of rows.slice(offset * pageSize, (offset + 1) * pageSize)) {
      const card = element("article", undefined, "zp-card");
      card.append(element("h3", entryLabel(entry)));
      let info = entry.id;
      if (entry.quantity !== null) info += fillText(TEXT.zpInventory, { count: entry.quantity }) + (entry.equipped.length ? fillText(TEXT.zpEquipped, { slots: entry.equipped.join("、") }) : "");
      card.append(element("p", info, "xn-item-meta"));
      const detail = element("details"); detail.append(element("summary", TEXT.zpViewDetail), element("p", entry.description));
      let loaded = false, loading = false;
      detail.ontoggle = async () => {
        if (!detail.open || loaded || loading) return;
        loading = true;
        try {
          const value = await request(ctx.path + "/content?section=" + encodeURIComponent(section) + "&content_id=" + entry.id + "&grade=" + encodeURIComponent(entry.grade || ""));
          const head = value.grade_name
            ? fillText(TEXT.zpGradeLine, { grade: value.grade_name, factor: Number(value.grade_multiplier) })
            : TEXT.zpGradeBase;
          detail.append(element("p", [head, ...value.lines].join("\n")));
          loaded = true;
        } catch (error) {
          if (container.contains(detail)) status(fillText(TEXT.zpDetailFailed, { message: error.message }), true);
        }
        finally { loading = false; }
      };
      const slot = taken.get(section + ":" + entry.id);
      if (slot) card.classList.add("is-placed");
      const put = element("button", slot ? fillText(TEXT.zpPlaced, { index: slot }) : fillText(TEXT.zpFillSlot, { index: target.index + 1 }), "xn-btn is-small" + (slot ? "" : " is-soft"));
      put.type = "button";
      put.disabled = Boolean(slot);
      put.title = slot ? TEXT.zpDuplicate : "";
      put.onclick = () => {
        draft[section][target.index] = {编号: entry.id, 品级: entry.grade};
        invalidate(); renderSlots(); renderCandidates(); status(fillText(TEXT.zpFilled, { label: entry.label }));
      };
      card.append(detail, put); container.append(card);
    }
    if (!rows.length) container.append(element("p", TEXT.zpEmptyRange, "xn-empty"));
    container.scrollTop = keepTop;
    $("count").textContent = fillText(TEXT.zpCount, { count: rows.length, page: rows.length ? offset + 1 : 0, pages: Math.ceil(rows.length / pageSize) });
    $("prev").disabled = offset === 0;
    $("next").disabled = (offset + 1) * pageSize >= rows.length;
  }
  function enableFilters(enabled) {
    for (const id of ["section", "grade", "search"]) $(id).disabled = !enabled;
  }

  async function loadScope(scope = $("scope").value, options = {}) {
    const preserve = options.preserve === true;
    const previous = preserve ? {
      target: { ...target },
      search: $("search").value,
      grade: $("grade").value,
      offset,
      scroll: $("candidates").scrollTop,
    } : null;
    const sequence = ++scopeRequest;
    page = null;
    $("scope").disabled = true;
    $("load-current").disabled = true;
    if (!preserve) {
      $("candidates").replaceChildren();
      for (const id of ["scope-info", "target-hint", "count"]) $(id).textContent = "";
      $("prev").disabled = $("next").disabled = true;
      enableFilters(false);
    } else {
      $("prev").disabled = $("next").disabled = true;
    }
    status(TEXT.zpLoading);
    try {
      const data = await request(ctx.path + "/data?scope=" + encodeURIComponent(scope));
      if (sequence !== scopeRequest) return false;
      page = data;
      sections = data.sections;
      const baseTarget = preserve ? previous.target : target;
      const selectedSection = sections.includes(baseTarget.section) ? baseTarget.section : sections[0];
      $("section").replaceChildren(...sections.map(section => option(section, section)));
      $("section").value = selectedSection;
      if (data.scope === "all" && !Object.keys(allLimits).length) {
        allLimits = data.limits;
        draft = Object.fromEntries(sections.map(section => [section, Array(allLimits[section]).fill(null)]));
      }
      const lastSlot = Math.max(0, allLimits[selectedSection] - 1);
      target = {
        section: selectedSection,
        index: baseTarget.section === selectedSection ? Math.min(baseTarget.index, lastSlot) : 0,
      };
      for (const entry of data.entries) dictionary.set(key(entry.section, {编号: entry.id, 品级: entry.grade}), { ...entry, label: entryLabel(entry) });
      if (data.scope === "all") {
        const chosen = preserve ? previous.grade : $("grade").value, grades = new Map();
        for (const entry of data.entries) if (entry.grade) grades.set(entry.grade, entry.grade_name);
        $("grade").replaceChildren(option("", TEXT.zpAllGrades), ...Array.from(grades, ([id, name]) => option(id, name)));
        $("grade").value = [...$("grade").options].some(item => item.value === chosen) ? chosen : "";
      }
      const optionsList = data.scopes.map(s => option(s.id, s.name));
      if (revokedScope && !data.scopes.some(item => item.id === revokedScope.id)) {
        const closed = option("__revoked__", revokedScope.name + TEXT.zpScopeClosed);
        closed.disabled = true;
        optionsList.unshift(closed);
      }
      $("scope").replaceChildren(...optionsList);
      $("scope").value = data.scope;
      $("load-current").disabled = data.scope === "all";
      enableFilters(true);
      $("generate").disabled = false;
      $("intro").textContent = data.ui.说明;
      $("public-help").textContent = data.ui.公开说明;
      $("import-help").textContent = data.ui.导入说明;
      $("cost-help").textContent = data.ui.消耗说明;
      $("scope-info").textContent = data.scope === "all"
        ? data.ui["全池说明"]
        : fillText(data.ui["槽位说明"], { slots: sections.map(s => s + " " + data.limits[s]).join(" / ") });
      if (preserve) {
        $("search").value = previous.search;
        $("grade").value = [...$("grade").options].some(item => item.value === previous.grade) ? previous.grade : "";
        offset = previous.offset;
      } else {
        offset = 0;
      }
      renderSlots();
      renderCandidates();
      if (preserve) $("candidates").scrollTop = previous.scroll;
      status(preserve ? TEXT.zpScopeFallback : TEXT.zpListUpdated);
      return true;
    } catch (error) {
      if (sequence !== scopeRequest) return false;
      page = null;
      $("scope").replaceChildren(option("all", TEXT.zpAllScope));
      status(fillText(TEXT.zpRefreshFailed, { message: error.message }), true);
      return false;
    } finally {
      if (sequence === scopeRequest) $("scope").disabled = false;
    }
  }
  async function calculate(body, replace) {
    const sequence = ++codeRequest, before = revision;
    status(replace ? TEXT.zpParsing : TEXT.zpGenerating);
    try {
      const value = await request(ctx.path + "/scheme", body);
      if (sequence !== codeRequest || before !== revision) return;
      if (replace) {
        draft = Object.fromEntries(sections.map(s => [s, Array.from({length: allLimits[s]}, (_, i) => value.build[s][i] || null)]));
        // 编码接口返回的公开标签不依赖当前候选清单。
        for (const entry of value.entries) {
          const section = entry.分类;
          const item = value.build[section][entry.槽位 - 1];
          const id = key(section, item);
          if (!dictionary.has(id)) dictionary.set(id, {label: entryLabel(entry)});
        }
        invalidate(); renderSlots(); renderCandidates();
      }
      $("code-output").value = value.code;
      $("copy-code").disabled = $("copy-command").disabled = false;
      status(replace ? TEXT.zpLoaded : TEXT.zpGenerated);
    } catch (error) {
      if (sequence === codeRequest && before === revision) status(error.message, true);
    }
  }
  async function copy(command) {
    const code = $("code-output").value.replace(/^导入装配\s+/, "");
    if (!code) return;
    const value = (command ? TEXT.zpImportPrefix : "") + code;
    try { await navigator.clipboard.writeText(value); status(fillText(TEXT.zpCopied, { what: command ? TEXT.zpImportCommand : TEXT.zpImportCode })); }
    catch {
      $("code-output").value = value; $("code-output").focus(); $("code-output").select();
      status(TEXT.zpManualCopy);
    }
  }
  document.addEventListener("keydown", (event) => {
    const target = event.target;
    const editable = target && target.closest && target.closest("input,textarea,select,[contenteditable=true]");
    if (event.key === "/" && !editable) {
      event.preventDefault();
      $("search").focus();
      $("search").select();
    } else if (event.key === "Escape" && document.activeElement === $("search") && $("search").value) {
      $("search").value = "";
      $("search").dispatchEvent(new Event("input", { bubbles: true }));
    }
  });
  $("scope").onchange = () => loadScope();
  $("refresh").onclick = () => loadScope();
  $("section").onchange = () => { target = {section: $("section").value, index: 0}; offset = 0; renderSlots(); renderCandidates(); };
  $("grade").onchange = $("search").oninput = () => { offset = 0; renderCandidates(); };
  $("prev").onclick = () => { offset--; renderCandidates(); };
  $("next").onclick = () => { offset++; renderCandidates(); };
  $("reset").onclick = () => { for (const s of sections) draft[s] = Array(allLimits[s]).fill(null); invalidate(); renderSlots(); renderCandidates(); status(TEXT.zpReset); };
  $("load-current").onclick = () => {
    if (!page || page.scope === "all") return;
    draft = Object.fromEntries(sections.map(s => [s, Array.from({length: allLimits[s]}, (_, i) => page.current[s][i] || null)]));
    invalidate(); renderSlots(); renderCandidates(); status(TEXT.zpLoadCurrent);
  };
  $("generate").onclick = () => calculate({build: draft}, false);
  $("open-code").onclick = () => {
    if (!Object.keys(allLimits).length) { status(TEXT.zpReadPoolFirst, true); return; }
    calculate({code: $("code-input").value.trim().replace(/^导入装配\s+/, "")}, true);
  };
  $("copy-code").onclick = () => copy(false);
  $("copy-command").onclick = () => copy(true);
  loadScope("all");
  scopeWatchTimer = window.setInterval(checkScopes, 5000);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) checkScopes();
  });

}
