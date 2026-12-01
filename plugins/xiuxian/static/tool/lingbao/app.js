// 灵宝谱：看自己的先天灵宝或全谱，点开一件给出执掌命令。
import { byId, el, fill } from "../../lib/dom.js";
import { TEXT, fillText } from "../../lib/text.js";
import { applyUi, bindSheet, commandBox, createDataWatch, createLatest, createScopePicker, createScopeWatch, fieldList, getJson, publicScopesUrl, renderPager, renderScopeOptions, status } from "../../lib/tool.js";

const name = (item) => (item ? String(item.name || "") : "");
const idOf = (item) => (item ? String(item.id || "") : "");
const effectText = (effect) => (effect ? String(effect.node || "") + ":" + String(effect.ability || "") : "");

export function mount(root, ctx) {
  const $ = (id) => byId(root, id);
  const latest = createLatest();
  const sheet = bindSheet($("detail-dialog"));
  const state = { ui: {}, owned: [], mode: ctx.params.get("view") === "all" ? "all" : "owned", page: 1 };
  const picker = createScopePicker($("scope"), {
    storageKey: "lingbao.scope",
    params: ctx.params,
    onChange: (scope) => load(scope, state.mode, 1),
  });
  const pager = () => ({ prev: $("prev"), next: $("next"), text: $("page-text") });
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
    sheet.close();
    state.owned = [];
    state.page = 1;
    ["active", "vault", "notice", "owned", "detail", "detail-title"].forEach((id) => fill($(id)));
    renderPager(pager(), { page: 1, total: 0 });
    $("tabs").querySelectorAll("button").forEach((button) => { button.disabled = true; });
    setScopeAlert(fillText(TEXT.scopeClosed, { name }));
    status($("status"), TEXT.scopeSelectOther);
    renderScopeOptions($("scope"), scopes, { revoked: revokedScope });
  }

  const dataWatch = createDataWatch({
    getUrl: () => {
      const query = new URLSearchParams({ page: String(state.page) });
      if (picker.value && picker.value !== "__revoked__") query.set("scope", picker.value);
      if (state.mode === "all") query.set("view", "all");
      return ctx.path + "/data?" + query;
    },
    apply: applyData,
  });

  function applyData(data) {
    if (revokedScope) return false;
    if (!(data.scopes || []).length) return false;
    if ($("detail-dialog").open) return false;
    const active = document.activeElement;
    if (active && active.closest && active.closest("#owned")) return false;
    const scroll = window.scrollY;
    render(data, true);
    status($("status"));
    window.scrollTo(0, scroll);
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

  async function load(scope, mode = state.mode, page = state.page) {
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
    state.mode = mode;
    state.page = page;
    state.owned = [];
    sheet.close();
    ["active", "vault", "notice", "owned", "detail", "detail-title"].forEach((id) => fill($(id)));
    renderPager(pager(), { page: 1, total: 0 });
    status($("status"), TEXT.loading);
    const query = new URLSearchParams({ page: String(page) });
    if (scope) query.set("scope", scope);
    if (mode === "all") query.set("view", "all");
    let applied;
    try {
      const data = await getJson(ctx.path + "/data?" + query);
      if (!latest.is(ticket)) return;
      if (data.error) {
        status($("status"), data.error);
        return;
      }
      render(data);
      applied = data;
      status($("status"));
    } catch (error) {
      if (latest.is(ticket)) status($("status"), TEXT.readFailed(error));
    } finally {
      if (latest.is(ticket)) dataWatch.resume(applied);
    }
  }

  function render(data, soft = false) {
    const ui = (state.ui = data.ui || {});
    applyUi(root, ui);
    state.owned = data.owned || [];
    state.page = Number(data.page || 1);
    const own = state.mode !== "all";
    $("label-owned").textContent = own ? ui["自备"] || "" : ui["谱标题"] || "";
    $("vault").textContent = !own && data.total !== undefined
      ? fillText(ui["世界共有"], { count: data.total })
      : "";
    $("current").hidden = !own;
    $("active").textContent = data.active
      ? name(data.active) + " · " + (ui["权柄"] || "") + " " + String(data.active.authority || "")
      : ui["没有当前"] || "";
    picker.render(data.scopes, data.scope);
    renderTabs();
    const scopes = data.scopes || [];
    const notice =
      data.notice === "page_out_of_range"
        ? fillText(ui["页码超出范围"], { last: data.page_count })
        : data.notice === "query_failed"
          ? ui["读取失败"] || ""
          : "";
    $("notice").textContent = scopes.length ? notice : TEXT.noPublic;
    renderPager(pager(), { page: state.page, total: Number(data.page_count || 0) });
    renderOwned(scopes.length > 0 && !data.notice);
    if (!soft) {
      const wanted = ctx.params.get("id");
      const hit = wanted && state.owned.find((item) => idOf(item) === wanted);
      if (hit) show(hit);
    }
  }

  function renderTabs() {
    const rows = [
      { mode: "owned", label: state.ui["自备"] || "" },
      { mode: "all", label: state.ui["谱标题"] || "" },
    ];
    fill(
      $("tabs"),
      rows.map((row) =>
        el("button", {
          class: "xn-tab" + (row.mode === state.mode ? " is-on" : ""),
          text: row.label,
          attrs: { type: "button", "aria-pressed": String(row.mode === state.mode) },
          on: { click: () => load(picker.value, row.mode, 1) },
        }),
      ),
    );
  }

  function renderOwned(showEmpty) {
    if (!state.owned.length) {
      fill($("owned"), showEmpty ? el("p", { class: "xn-empty", text: state.ui["没有自备"] || "" }) : null);
      return;
    }
    const ui = state.ui;
    fill(
      $("owned"),
      state.owned.map((item) =>
        el(
          "button",
          { class: "xn-item", attrs: { type: "button" }, on: { click: () => show(item) } },
          el("span", { class: "xn-item-name", text: name(item) }),
          el("span", { class: "xn-item-meta", text: idOf(item) + " · " + (ui["权柄"] || "") + " " + String(item.authority || "") }),
          state.mode === "all" ? el("span", { class: "xn-item-body", text: (ui["谱行加成"] || "") + " " + String(item.bonus || "") }) : null,
        ),
      ),
    );
  }

  function show(item) {
    const ui = state.ui;
    $("detail-title").textContent = name(item);
    fill(
      $("detail"),
      fieldList([
        ["编号", idOf(item)],
        [ui["权柄"] || "", String(item.authority || "")],
        [ui["效果"] || "", effectText(item.effect)],
      ]),
      item.description ? el("p", { class: "xn-lore", text: String(item.description) }) : null,
      item.equip_command ? commandBox(item.equip_command, ui["命令"] || "") : null,
    );
    sheet.open();
  }

  function goPage(page) {
    load(picker.value, state.mode, page).then(() => {
      const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      $("owned").scrollIntoView({ block: "start", behavior: reduce ? "auto" : "smooth" });
    });
  }
  $("refresh").addEventListener("click", () => load(picker.value, state.mode, state.page));
  $("prev").addEventListener("click", () => goPage(Math.max(1, state.page - 1)));
  $("next").addEventListener("click", () => goPage(state.page + 1));
  load(picker.initial, state.mode, 1);
  scopeWatch.start();
  dataWatch.start();
}
