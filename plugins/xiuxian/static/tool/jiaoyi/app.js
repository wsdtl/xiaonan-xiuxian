// 货架：挑一件商品，给出与聊天一致的购买命令。买不买得起由聊天命令判定。
import { byId, el, fill } from "../../lib/dom.js";
import { TEXT, fillText, noticeText } from "../../lib/text.js";
import { applyUi, createDataWatch, createLatest, createScopePicker, createScopeWatch, getJson, publicScopesUrl, renderPager, renderScopeOptions, showCommand, status } from "../../lib/tool.js";

export function mount(root, ctx) {
  const $ = (id) => byId(root, id);
  const latest = createLatest();
  const state = { ui: {}, category: "", page: 1, pickedId: "" };
  const picker = createScopePicker($("scope"), {
    storageKey: "jiaoyi.scope",
    params: ctx.params,
    onChange: (scope) => {
      state.page = 1;
      clear();
      load(scope, state.category, 1);
    },
  });

  function clear() {
    $("overview").hidden = true;
    fill($("notice"));
    fill($("tabs"));
    fill($("shelf"));
    showCommand($("command"), "");
    renderPager(pager(), { page: 1, total: 0 });
  }

  function pager() {
    return { prev: $("prev"), next: $("next"), text: $("pager") };
  }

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
    $("overview").hidden = true;
    fill($("notice"));
    fill($("shelf"));
    showCommand($("command"), "");
    renderPager(pager(), { page: 1, total: 0 });
    $("tabs").querySelectorAll("button").forEach((button) => { button.disabled = true; });
    state.page = 1;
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

  async function load(scope, category = state.category, page = state.page) {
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
    state.category = category;
    state.page = page;
    state.pickedId = "";
    status($("status"), TEXT.loading);
    fill($("shelf"));
    showCommand($("command"), "");
    const query = new URLSearchParams({ page: String(page) });
    if (category) query.set("category", category);
    if (scope) query.set("scope", scope);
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

  const dataWatch = createDataWatch({
    getUrl: () => {
      const query = new URLSearchParams({ page: String(state.page) });
      if (state.category) query.set("category", state.category);
      if (picker.value && picker.value !== "__revoked__") query.set("scope", picker.value);
      return ctx.path + "/data?" + query;
    },
    apply: (data) => {
      if (revokedScope) return false;
      if (!(data.scopes || []).length) return false;
      const active = document.activeElement;
      if (active && active.closest && active.closest("#shelf,#command")) return false;
      const scroll = window.scrollY;
      render(data, true);
      status($("status"));
      window.scrollTo(0, scroll);
    },
  });

  function render(data, soft = false) {
    const ui = (state.ui = data.ui || {});
    applyUi(root, ui);
    picker.render(data.scopes, data.scope);
    const categories = data.categories || [];
    state.category = data.category || "";
    fill(
      $("tabs"),
      categories.map((name) =>
        el("button", {
          class: "xn-tab" + (name === state.category ? " is-on" : ""),
          text: name,
          attrs: { type: "button", "aria-pressed": String(name === state.category) },
          on: { click: () => load(picker.value, name, 1) },
        }),
      ),
    );
    if (!(data.scopes || []).length) {
      $("notice").textContent = TEXT.noPublic;
      return;
    }
    $("notice").textContent = noticeText(data.notice);
    const overview = data.overview || {};
    const summary = [];
    if (overview.location_name) summary.push(String(overview.location_name));
    if (overview.spirit_stones !== undefined && overview.spirit_stones !== null) {
      summary.push((ui["货币"] || "") + " " + overview.spirit_stones);
    }
    $("overview").textContent = summary.join(" · ");
    $("overview").hidden = !summary.length;
    const sheet = data.page;
    state.page = sheet ? sheet.page : 1;
    renderPager(pager(), {
      page: state.page,
      total: sheet ? sheet.total_pages : 0,
      label: ui["页码"] || "",
      prevLabel: ui["上一页"],
      nextLabel: ui["下一页"],
    });
    renderShelf(sheet ? sheet.products || [] : [], !data.notice, soft);
  }

  function renderShelf(items, showEmpty, soft = false) {
    if (!soft) state.pickedId = "";
    const label = state.ui["命令"] || "";
    if (!items.length) {
      state.pickedId = "";
      showCommand($("command"), "");
      fill($("shelf"), showEmpty ? el("p", { class: "xn-empty", text: state.ui["空"] || "" }) : null);
      return;
    }
    const buttons = items.map((row) =>
      el(
        "button",
        { class: "xn-item", attrs: { type: "button" } },
        el("span", { class: "xn-item-name", text: row.name }),
        el("span", { class: "xn-item-meta", text: [row.content_id, row.grade_name, row.unit_price + " " + (state.ui["货币"] || "")].join(" · ") }),
      ),
    );
    buttons.forEach((button, index) =>
      button.addEventListener("click", () => {
        state.pickedId = items[index].content_id;
        buttons.forEach((other) => other.classList.toggle("is-on", other === button));
        showCommand($("command"), items[index].purchase_command, label, { sticky: true });
      }),
    );
    fill($("shelf"), buttons);
    const selectedIndex = Math.max(0, items.findIndex((item) => item.content_id === state.pickedId));
    const selected = items[selectedIndex];
    if (selected) {
      state.pickedId = selected.content_id;
      buttons[selectedIndex].classList.add("is-on");
      showCommand($("command"), selected.purchase_command, label, { sticky: true });
    }
  }

  function goPage(page) {
    load(picker.value, state.category, page).then(() => {
      const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      $("shelf").scrollIntoView({ block: "start", behavior: reduce ? "auto" : "smooth" });
    });
  }
  $("refresh").addEventListener("click", () => load(picker.value));
  $("prev").addEventListener("click", () => goPage(Math.max(1, state.page - 1)));
  $("next").addEventListener("click", () => goPage(state.page + 1));
  load(picker.initial);
  scopeWatch.start();
  dataWatch.start();
}
