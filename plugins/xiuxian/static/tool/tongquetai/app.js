// 铜雀台：预览夺元结果，挑一种归流方式，给出命令。预览的结构与用词都由后台给。
import { byId, el, fill } from "../../lib/dom.js";
import { TEXT, fillText, noticeText } from "../../lib/text.js";
import { applyUi, createDataWatch, createLatest, createScopePicker, createScopeWatch, fieldList, getJson, publicScopesUrl, renderScopeOptions, showCommand, status } from "../../lib/tool.js";

export function mount(root, ctx) {
  const $ = (id) => byId(root, id);
  const latest = createLatest();
  let ui = {};
  const picker = createScopePicker($("scope"), { storageKey: "tongquetai.scope", params: ctx.params, onChange: (scope) => load(scope) });
  let revokedScope = null;
  let selectedMode = "";

  function setScopeAlert(message) {
    const box = $("scope-alert"), text = $("scope-alert-text");
    if (!box || !text) return;
    text.textContent = message || "";
    box.hidden = !message;
  }
  function hideScopeData(name, scopes) {
    latest.next();
    dataWatch.pause();
    selectedMode = "";
    ["preview", "medicine", "modes", "command", "notice"].forEach((id) => fill($(id)));
    setScopeAlert(fillText(TEXT.scopeClosed, { name }));
    status($("status"), TEXT.scopeSelectOther);
    renderScopeOptions($("scope"), scopes, { revoked: revokedScope });
  }

  const scopeWatch = createScopeWatch({
    url: publicScopesUrl(),
    getScope: () => picker.value,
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
      if (picker.value && picker.value !== "__revoked__" && !scopes.some((item) => item.id === picker.value)) {
        const selected = [...$("scope").options].find((item) => item.value === picker.value);
        const name = (selected ? selected.textContent : picker.value).trim();
        revokedScope = { id: picker.value, name };
        hideScopeData(name, scopes);
      }
    },
  });

  const dataWatch = createDataWatch({
    getUrl: () => ctx.path + "/data" + (picker.value && picker.value !== "__revoked__" ? "?scope=" + encodeURIComponent(picker.value) : ""),
    apply: (data) => {
      if (revokedScope || !(data.scopes || []).length) return false;
      const active = document.activeElement;
      if (active && active.closest && active.closest("#modes,#command")) return false;
      const scroll = window.scrollY;
      applyData(data, true);
      status($("status"));
      window.scrollTo(0, scroll);
    },
  });

  function applyData(data, soft = false) {
    if (!soft) selectedMode = "";
    ui = data.ui || {};
    applyUi(root, ui);
    picker.render(data.scopes, data.scope);
    if (!(data.scopes || []).length) {
      $("notice").textContent = TEXT.noPublic;
      return;
    }
    $("notice").textContent = noticeText(data.notice);
    renderPreview(data.preview || null);
    renderModes(data.modes || []);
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
    const ticket = latest.next();
    dataWatch.pause();
    selectedMode = "";
    ["preview", "medicine", "modes", "command", "notice"].forEach((id) => fill($(id)));
    status($("status"), TEXT.loading);
    let applied;
    try {
      const data = await getJson(ctx.path + "/data" + (scope ? "?scope=" + encodeURIComponent(scope) : ""));
      if (!latest.is(ticket)) return;
      if (data.error) {
        status($("status"), data.error);
        return;
      }
      applyData(data);
      applied = data;
      status($("status"));
    } catch (error) {
      if (latest.is(ticket)) status($("status"), TEXT.readFailed(error));
    } finally {
      if (latest.is(ticket)) dataWatch.resume(applied);
    }
  }

  function renderPreview(preview) {
    if (!preview) return;
    const blocks = [fieldList([
      [ui["地点"] || "", preview.location],
      [ui["道侣"] || "", preview.companion],
      [ui["层级"] || "", preview.companion_level],
      [ui["丹药"] || "", preview.medicine],
    ])];
    for (const [mode, key] of [["护契", "protected"], ["离契", "severed"]]) {
      const outcome = preview[key];
      if (!outcome) continue;
      blocks.push(el("h3", { class: "xn-subtitle", text: ui[mode] || mode }));
      blocks.push(fieldList([
        [ui["给"] || "", outcome.offered],
        [ui["收"] || "", outcome.accepted],
        [ui["弃"] || "", outcome.discarded],
      ]));
    }
    fill($("preview"), blocks);
    const ready = Boolean(preview.has_medicine);
    $("medicine").className = "xn-note " + (ready ? "is-ok" : "is-danger");
    $("medicine").textContent = ready ? ui["丹药齐备"] || "" : ui["丹药缺失"] || "";
  }

  function renderModes(items) {
    const buttons = items.map((action) =>
      el("button", { class: "xn-tab", text: action.name, attrs: { type: "button", "aria-pressed": "false" } }),
    );
    buttons.forEach((button, index) =>
      button.addEventListener("click", () => choose(buttons, index, items[index].command, items[index].name)),
    );
    fill($("modes"), buttons);
    if (!items.length) {
      selectedMode = "";
      showCommand($("command"), "");
      return;
    }
    const chosen = Math.max(0, items.findIndex((item) => item.name === selectedMode));
    choose(buttons, chosen, items[chosen].command, items[chosen].name);
  }

  function choose(buttons, index, line, name) {
    selectedMode = name;
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", String(i === index)));
    showCommand($("command"), line, ui["命令"] || "", { sticky: true });
  }

  $("refresh").addEventListener("click", () => load(picker.value));
  load(picker.initial);
  scopeWatch.start();
  dataWatch.start();
}
