// 演阵台：挑阵法、品级与三相投入，请核心演算一次，给出炼阵命令。
// 切换任一参数立即收起旧结果，只展示当前参数对应的结果与命令。
import { byId, el, fill } from "../../lib/dom.js";
import { TEXT, fillText, noticeText } from "../../lib/text.js";
import { applyUi, bindSheet, commandBox, createDataWatch, createLatest, createScopeWatch, fieldList, getJson, publicScopesUrl, renderScopeOptions, status } from "../../lib/tool.js";

const INPUTS = ["formation", "grade", "shoubao", "lingkuang", "lingzhi"];

export function mount(root, ctx) {
  const $ = (id) => byId(root, id);
  const loads = createLatest();
  const previews = createLatest();
  const sheet = bindSheet($("result-dialog"));
  const state = { ui: {}, scope: "", formations: [], canPreview: false };
  const storageKey = "lianzhen.scope";
  let initial = ctx.params.get("scope") || "";
  try {
    initial = initial || localStorage.getItem(storageKey) || "";
  } catch (_error) {
    /* 隐私模式 */
  }

  const options = (select, rows) => fill(select, rows.map((row) => el("option", { text: row.name, attrs: { value: row.id } })));
  let revokedScope = null;
  let previewPending = false;

  function setScopeAlert(message) {
    const box = $("scope-alert"), text = $("scope-alert-text");
    if (!box || !text) return;
    text.textContent = message || "";
    box.hidden = !message;
  }
  function hideScopeData(name, scopes) {
    loads.next();
    dataWatch.pause();
    state.canPreview = false;
    state.formations = [];
    state.scope = "";
    clearPreview();
    fill($("notice"));
    fill($("detail"));
    options($("formation"), []);
    options($("grade"), []);
    INPUTS.forEach((id) => { $(id).disabled = true; });
    $("calc").disabled = true;
    setScopeAlert(fillText(TEXT.scopeClosed, { name }));
    status($("status"), TEXT.scopeSelectOther);
    renderScopeOptions($("scope"), scopes, { revoked: revokedScope });
  }

  const dataWatch = createDataWatch({
    getUrl: () => ctx.path + "/data" + (state.scope ? "?scope=" + encodeURIComponent(state.scope) : ""),
    apply: (data) => {
      if (revokedScope) return false;
      if (!(data.scopes || []).length) return false;
      if (previewPending || $("result-dialog").open) return false;
      const active = document.activeElement;
      if (active && active.closest && active.closest("#formation,#grade,#shoubao,#lingkuang,#lingzhi,#calc")) return false;
      const scroll = window.scrollY;
      applyData(data, true);
      status($("status"));
      window.scrollTo(0, scroll);
    },
  });

  const scopeWatch = createScopeWatch({
    url: publicScopesUrl(),
    getScope: () => $("scope").value,
    onChange: (scopes) => {
      if (revokedScope && scopes.some((item) => item.id === revokedScope.id)) {
        const name = revokedScope.name;
        const restored = revokedScope.id;
        revokedScope = null;
        renderScopeOptions($("scope"), scopes, { selected: restored });
        load(restored);
        setScopeAlert(fillText(TEXT.scopeRestored, { name }));
        return;
      }
      if ($("scope").value && $("scope").value !== "__revoked__" && !scopes.some((item) => item.id === $("scope").value)) {
        const selected = [...$("scope").options].find((item) => item.value === $("scope").value);
        const name = (selected ? selected.textContent : $("scope").value).trim();
        revokedScope = { id: $("scope").value, name };
        hideScopeData(name, scopes);
      }
    },
  });

  function showDetail() {
    const hit = state.formations.find((row) => row.id === $("formation").value);
    $("detail").textContent = hit ? (Array.isArray(hit.detail) ? hit.detail.join("、") : hit.detail || "") : "";
  }

  function clearPreview() {
    previews.next();
    previewPending = false;
    fill($("result"));
    sheet.close();
    $("calc").disabled = !state.canPreview;
  }

  function applyData(data, soft = false) {
    const previous = {
      formation: $("formation").value,
      grade: $("grade").value,
    };
    state.ui = data.ui || {};
    applyUi(root, state.ui);
    const scopes = data.scopes || [];
    options($("scope"), scopes);
    $("scope").disabled = !scopes.length;
    state.scope = data.scope || "";
    if (state.scope) $("scope").value = state.scope;
    if (!scopes.length) {
      $("notice").textContent = TEXT.noPublic;
      return;
    }
    clearPreview();
    state.formations = data.formations || [];
    options($("formation"), state.formations);
    if (soft && [...$("formation").options].some((item) => item.value === previous.formation)) {
      $("formation").value = previous.formation;
    }
    options($("grade"), (data.grades || []).map((grade) => ({ id: grade, name: grade })));
    if (soft && [...$("grade").options].some((item) => item.value === previous.grade)) {
      $("grade").value = previous.grade;
    }
    showDetail();
    state.canPreview = Boolean(data.can_preview && state.formations.length && (data.grades || []).length);
    INPUTS.forEach((id) => ($(id).disabled = !state.canPreview));
    $("calc").disabled = !state.canPreview;
    $("notice").textContent = noticeText(data.notice);
  }

  async function load(scope) {
    if (scope === "__revoked__") {
      status($("status"), TEXT.scopeSelectOther);
      return;
    }
    if (scope) {
      revokedScope = null;
      setScopeAlert("");
    }
    const ticket = loads.next();
    dataWatch.pause();
    state.scope = scope;
    state.canPreview = false;
    state.formations = [];
    clearPreview();
    fill($("notice"));
    fill($("detail"));
    INPUTS.forEach((id) => ($(id).disabled = true));
    options($("formation"), []);
    options($("grade"), []);
    status($("status"), TEXT.loading);
    let applied;
    try {
      const data = await getJson(ctx.path + "/data" + (scope ? "?scope=" + encodeURIComponent(scope) : ""));
      if (!loads.is(ticket)) return;
      if (data.error) {
        status($("status"), data.error === "no_public" ? TEXT.noPublic : data.error);
        return;
      }
      applyData(data);
      applied = data;
      status($("status"));
    } catch (error) {
      if (loads.is(ticket)) status($("status"), TEXT.readFailed(error));
    } finally {
      if (loads.is(ticket)) dataWatch.resume(applied);
    }
  }

  async function calc() {
    if ($("calc").disabled) return;
    clearPreview();
    const ticket = previews.next();
    previewPending = true;
    $("calc").disabled = true;
    const query = new URLSearchParams({
      scope: state.scope,
      identifier: $("formation").value,
      grade: $("grade").value,
      shoubao: $("shoubao").value || "0",
      lingkuang: $("lingkuang").value || "0",
      lingzhi: $("lingzhi").value || "0",
    });
    status($("status"), TEXT.computing);
    try {
      const data = await getJson(ctx.path + "/preview?" + query);
      if (!previews.is(ticket)) return;
      status($("status"));
      render(data);
    } catch (error) {
      if (previews.is(ticket)) status($("status"), TEXT.readFailed(error));
    } finally {
      if (previews.is(ticket)) {
        previewPending = false;
        $("calc").disabled = !state.canPreview;
      }
    }
  }

  function render(data) {
    const ui = state.ui;
    const parts = [];
    $("result-title").textContent = ui["结果"] || "";
    if (data.error) parts.push(el("p", { class: "xn-note is-danger", text: data.error }));
    else {
      if (data.notice) parts.push(el("p", { class: "xn-note is-danger", text: noticeText(data.notice) }));
      const view = data.preview;
      if (view) {
        $("result-title").textContent = view.title || ui["结果"] || "";
        const rows = (view.fields || []).map((row) => [row.label, Array.isArray(row.value) ? row.value.join(", ") || "-" : String(row.value)]);
        rows.push(
          [ui["节点"] || "", String(view.nodes) + " 位 ｜ 传导：" + String(view.conduction)],
          [ui["辅材倍数"] || "", (view.supplements || []).map((x) => x.name + " ×" + x.multiplier).join("，") || ui["无辅材"] || ""],
          [ui["身份"] || "", String(view.role || "")],
        );
        parts.push(fieldList(rows));
        const materials = view.materials || [];
        if (materials.length) {
          parts.push(el("h3", { class: "xn-subtitle", text: ui["材料"] || "" }));
          parts.push(
            el(
              "div",
              { class: "xn-list" },
              materials.map((row) =>
                el(
                  "div",
                  { class: "xn-item" },
                  el("span", { class: "xn-item-name", text: (row.grade || "") + (row.name || "") }),
                  el("span", { class: "xn-item-meta", text: [row.category, row.id, "×" + row.quantity].filter(Boolean).join(" · ") }),
                ),
              ),
            ),
          );
        }
        if (typeof view.cost === "number") parts.push(el("p", { class: "xn-note is-gold xn-lore", text: (ui["消耗"] || "") + " " + view.cost }));
        parts.push(el("p", { class: "xn-note", text: ui["成品归属"] || "" }));
      }
    }
    if (data.command) parts.push(commandBox(data.command, ui["命令"] || ""));
    fill($("result"), parts);
    sheet.open();
  }

  INPUTS.forEach((id) =>
    $(id).addEventListener("input", () => {
      clearPreview();
      if (id === "formation") showDetail();
      status($("status"));
    }),
  );
  $("scope").addEventListener("change", () => {
    try {
      localStorage.setItem(storageKey, $("scope").value);
    } catch (_error) {
      /* 隐私模式 */
    }
    load($("scope").value);
  });
  $("calc").addEventListener("click", calc);
  $("refresh").addEventListener("click", () => load($("scope").value));
  load(initial);
  scopeWatch.start();
  dataWatch.start();
}
