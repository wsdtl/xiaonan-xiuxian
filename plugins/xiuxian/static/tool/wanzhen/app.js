// 万珍殿捐入台：挑一件成品和数量，给出捐入命令。
import { byId, el, fill } from "../../lib/dom.js";
import { TEXT, fillText, noticeText } from "../../lib/text.js";
import { applyUi, createDataWatch, createLatest, createScopePicker, createScopeWatch, getJson, publicScopesUrl, renderScopeOptions, showCommand, status } from "../../lib/tool.js";

function effectText(effect) {
  if (!effect) return "";
  const value = effect.value;
  const suffix = value === undefined || value === null ? "" : " " + value + (effect.percent ? "%" : "");
  return String(effect.ability || "") + suffix;
}

export function mount(root, ctx) {
  const $ = (id) => byId(root, id);
  const latest = createLatest();
  const state = { ui: {}, items: [], picked: null };
  const picker = createScopePicker($("scope"), { storageKey: "wanzhen.scope", params: ctx.params, onChange: (scope) => load(scope) });
  let revokedScope = null;

  function setScopeAlert(message) {
    const box = $("scope-alert"), text = $("scope-alert-text");
    if (!box || !text) return;
    text.textContent = message || "";
    box.hidden = !message;
  }
  function hideScopeData(name, scopes) {
    latest.next();
    dataWatch.pause();
    state.items = [];
    state.picked = null;
    ["items", "command", "vault", "notice", "category"].forEach((id) => fill($(id)));
    $("category").disabled = true;
    $("quantity").disabled = true;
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

  function applyData(data, soft = false) {
    if (revokedScope) return false;
    if (soft && !(data.scopes || []).length) return false;
    const active = document.activeElement;
    if (soft && active?.closest("#category,#items,#command")) return false;
    const scroll = window.scrollY;
    state.ui = data.ui || {};
    state.items = data.items || [];
    applyUi(root, state.ui);
    picker.render(data.scopes, data.scope);
    $("vault").textContent = data.page && data.page_count ? "第" + data.page + "/" + data.page_count + "页" : "";
    if (!(data.scopes || []).length) {
      $("notice").textContent = TEXT.noPublic;
      return;
    }
    $("notice").textContent = noticeText(data.notice);
    const previousCategory = $("category").value;
    const previousQuantity = $("quantity").value;
    fill($("category"), (data.categories || []).map((row) => el("option", { text: row.name + "（" + row.count + "）", attrs: { value: row.name } })));
    const categories = [...$("category").options].map((option) => option.value);
    $("category").value = categories.includes(previousCategory) ? previousCategory : (categories[0] || "");
    renderItems();
    if (soft) {
      $("quantity").value = previousQuantity;
      renderCommand();
      status($("status"));
      window.scrollTo(0, scroll);
    }
  }

  const dataWatch = createDataWatch({
    getUrl: () => ctx.path + "/data" + (picker.value ? "?scope=" + encodeURIComponent(picker.value) : ""),
    apply: (data) => applyData(data, true),
  });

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
    state.items = [];
    state.picked = null;
    ["items", "command", "category", "vault", "notice"].forEach((id) => fill($(id)));
    $("quantity").disabled = true;
    $("category").disabled = false;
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

  function renderItems() {
    const category = $("category").value;
    const rows = state.items.filter((item) => item.category === category);
    const previous = state.picked ? state.picked.id + "|" + state.picked.grade : "";
    state.picked = rows.find((item) => item.id + "|" + item.grade === previous) || rows[0] || null;
    if (!rows.length) {
      fill($("items"), $("notice").textContent ? null : el("p", { class: "xn-empty", text: state.ui["没有成品"] || "" }));
      renderCommand();
      return;
    }
    const ui = state.ui;
    const buttons = rows.map((item) =>
      el(
        "button",
        { class: "xn-item", attrs: { type: "button" } },
        el("span", { class: "xn-item-name", text: item.name }),
        el("span", { class: "xn-item-meta", text: item.id + " · 品级 " + (item.grade || "—") + " · 存 " + item.quantity }),
        item.category === "阵法"
          ? el("span", {
              class: "xn-item-body",
              text: item.treasure
                ? (ui["灵宝"] || "") + "：" + (item.treasure_name || item.treasure) + " · " + effectText(item.treasure_effect)
                : ui["无灵宝"] || "",
            })
          : null,
      ),
    );
    buttons.forEach((button, index) =>
      button.addEventListener("click", () => {
        state.picked = rows[index];
        buttons.forEach((other) => other.classList.toggle("is-on", other === button));
        renderCommand();
      }),
    );
    buttons[0].classList.add("is-on");
    fill($("items"), buttons);
    renderCommand();
  }

  function renderCommand() {
    const picked = state.picked;
    const quantity = $("quantity");
    quantity.disabled = !(picked && picked.quantity_required);
    if (!picked) {
      showCommand($("command"), "");
      return;
    }
    quantity.max = String(picked.quantity);
    const requested = Number(quantity.value);
    const count = Number.isInteger(requested) ? Math.min(picked.quantity, Math.max(1, requested)) : 1;
    const line = picked.donation_command + (picked.quantity_required ? " " + count : "");
    showCommand($("command"), line, state.ui["命令"] || "", { sticky: true });
  }

  $("category").addEventListener("change", renderItems);
  $("quantity").addEventListener("input", renderCommand);
  $("refresh").addEventListener("click", () => load(picker.value));
  load(picker.initial);
  scopeWatch.start();
  dataWatch.start();
}
