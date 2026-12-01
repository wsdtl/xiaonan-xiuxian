/* 身份管理：用户、群与异常三张表；绑定、改绑、解绑走 CSRF 写接口。 */
(function () {
  "use strict";
  const base = "/assist-router/identity";
  const $ = (selector) => document.querySelector(selector);
  const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  let accounts = [];
  let activeTab = "accounts";
  let pollTimer = 0;
  let pollBusy = false;
  let accountSignature = "";
  let groupSignature = "";
  let conflictSignature = "";

  function node(tag, className, text) {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (text !== undefined && text !== null) item.textContent = String(text);
    return item;
  }
  const code = (value) => node("code", "", value);
  const muted = (text) => node("span", "xn-note", text);
  function cell(...children) {
    const td = document.createElement("td");
    children.forEach((child) => child && td.append(child));
    return td;
  }
  function emptyRow(body, columns, text) {
    const td = cell(muted(text));
    td.colSpan = columns;
    const tr = document.createElement("tr");
    tr.append(td);
    body.replaceChildren(tr);
  }
  function showError(error) {
    $("#error").textContent = error ? (error.message || String(error)) : "";
  }
  function labelCells(tr, table) {
    const heads = [...table.tHead.rows[0].cells].map((th) => th.textContent);
    [...tr.cells].forEach((td, index) => { td.dataset.label = heads[index] || ""; });
  }
  function reconcileRows(body, table, rows, keyOf, cellsOf, emptyCols, emptyText) {
    if (!rows.length) {
      emptyRow(body, emptyCols, emptyText);
      return;
    }
    const old = new Map();
    for (const tr of body.children) {
      if (tr.dataset.key) old.set(tr.dataset.key, tr);
    }
    const next = rows.map((row) => {
      const key = String(keyOf(row));
      const tr = old.get(key) || document.createElement("tr");
      tr.dataset.key = key;
      tr.replaceChildren(...cellsOf(row));
      labelCells(tr, table);
      return tr;
    });
    body.replaceChildren(...next);
  }

  async function api(path, options) {
    const init = Object.assign({ credentials: "same-origin" }, options || {});
    if ((init.method || "GET").toUpperCase() !== "GET") {
      init.headers = Object.assign({}, init.headers || {}, { "X-CSRF-Token": csrf });
    }
    const response = await fetch(path, init);
    if (response.status === 401) {
      location.replace("/login?next=" + encodeURIComponent(location.pathname + location.search));
      throw new Error("登录已失效");
    }
    if (!response.ok) throw new Error(await response.text());
    return response.json();
  }

  function actions(bound, onBind, onUnbind, bindLabel) {
    const bind = node("button", "xn-btn is-small is-soft", bound ? "改绑" : bindLabel);
    bind.type = "button";
    bind.addEventListener("click", onBind);
    const td = cell(bind);
    if (bound) {
      const unbind = node("button", "xn-btn is-small", "解绑");
      unbind.type = "button";
      unbind.addEventListener("click", onUnbind);
      td.append(" ", unbind);
    }
    return td;
  }

  async function loadAccounts() {
    const items = (await api(base + "/accounts")).items || [];
    const signature = JSON.stringify(items);
    if (signature === accountSignature) return;
    accountSignature = signature;
    accounts = items;
    renderAccounts();
  }
  function accountCells(a) {
    return [
      cell(code(a.internal_id)),
      cell(a.qq_uin ? document.createTextNode(a.qq_uin) : muted("未绑定")),
      cell(code(a.openid)),
      cell(document.createTextNode(a.nickname || "")),
      actions(Boolean(a.qq_uin), () => bindQq(a.internal_id), () => unbindQq(a.internal_id), "绑 QQ"),
    ];
  }
  function renderAccounts() {
    const q = ($("#q").value || "").trim().toLowerCase();
    const rows = accounts.filter((a) => !q || [a.internal_id, a.qq_uin, a.openid, a.nickname].some((v) => String(v || "").toLowerCase().includes(q)));
    reconcileRows($("#accounts tbody"), $("#accounts table"), rows, (a) => a.internal_id, accountCells, 5, "暂无数据");
  }
  async function bindQq(internalId) {
    const qq = prompt("绑定到内部 ID " + internalId + " 的 QQ 号（留空=解绑）");
    if (qq === null) return;
    try {
      await api(base + "/bind-qq?internal_id=" + encodeURIComponent(internalId) + "&qq_uin=" + encodeURIComponent(qq.trim()), { method: "POST" });
      await loadAccounts();
    } catch (error) { showError(error); }
  }
  async function unbindQq(internalId) {
    if (!confirm("解绑这个 QQ 号？")) return;
    try {
      await api(base + "/bind-qq?internal_id=" + encodeURIComponent(internalId) + "&qq_uin=", { method: "POST" });
      await loadAccounts();
    } catch (error) { showError(error); }
  }

  function groupCells(g) {
    return [
      cell(code(g.group_id)),
      cell(g.qq_group_id ? document.createTextNode(g.qq_group_id) : muted("未绑定")),
      cell(code(g.group_openid)),
      cell(document.createTextNode(g.name || "")),
      actions(Boolean(g.qq_group_id), () => bindGroup(g.group_id), () => unbindGroup(g.group_id), "绑群号"),
    ];
  }
  async function loadGroups() {
    const items = (await api(base + "/groups")).items || [];
    const signature = JSON.stringify(items);
    if (signature === groupSignature) return;
    groupSignature = signature;
    reconcileRows($("#groups tbody"), $("#groups table"), items, (g) => g.group_id, groupCells, 5, "暂无数据");
  }
  async function bindGroup(groupId) {
    const qq = prompt("绑定到群内部 ID " + groupId + " 的 QQ 群号（留空=解绑）");
    if (qq === null) return;
    try {
      await api(base + "/bind-group?group_id=" + encodeURIComponent(groupId) + "&qq_group_id=" + encodeURIComponent(qq.trim()), { method: "POST" });
      await loadGroups();
    } catch (error) { showError(error); }
  }
  async function unbindGroup(groupId) {
    if (!confirm("解绑这个群号？")) return;
    try {
      await api(base + "/bind-group?group_id=" + encodeURIComponent(groupId) + "&qq_group_id=", { method: "POST" });
      await loadGroups();
    } catch (error) { showError(error); }
  }

  function conflictCells(c) {
    const pair = cell(code(c.existing_internal_id), document.createTextNode(" / "), code(c.incoming_internal_id));
    return [
      cell(document.createTextNode(new Date((c.created_at || 0) * 1000).toLocaleString())),
      cell(document.createTextNode(c.kind || "")),
      cell(code(c.openid)),
      cell(code(c.group_openid)),
      pair,
      cell(document.createTextNode(c.detail || "")),
    ];
  }
  async function loadConflicts() {
    const items = (await api(base + "/conflicts")).items || [];
    const signature = JSON.stringify(items);
    if (signature === conflictSignature) return;
    conflictSignature = signature;
    reconcileRows($("#conflicts tbody"), $("#conflicts table"), items, (c) => [c.created_at, c.kind, c.openid, c.group_openid, c.existing_internal_id, c.incoming_internal_id].join("|"), conflictCells, 6, "暂无异常");
  }

  const loaders = { accounts: loadAccounts, groups: loadGroups, conflicts: loadConflicts };
  document.querySelectorAll("[data-tab]").forEach((tab) => tab.addEventListener("click", async () => {
    activeTab = tab.dataset.tab;
    document.querySelectorAll("[data-tab]").forEach((other) => {
      const on = other === tab;
      other.classList.toggle("is-on", on);
      other.setAttribute("aria-pressed", String(on));
    });
    document.querySelectorAll("[data-panel]").forEach((panel) => { panel.hidden = panel.id !== tab.dataset.tab; });
    showError("");
    try { await loaders[tab.dataset.tab](); } catch (error) { showError(error); }
  }));
  $("#refresh").addEventListener("click", async () => {
    showError("");
    try { await Promise.all([loadAccounts(), loadGroups(), loadConflicts()]); } catch (error) { showError(error); }
  });
  $("#q").addEventListener("input", renderAccounts);

  async function poll() {
    if (document.hidden || pollBusy) return;
    const active = document.activeElement;
    if (active && active.closest && active.closest("table") && active.tagName === "BUTTON") return;
    pollBusy = true;
    try {
      await loaders[activeTab]();
      showError("");
    } catch (error) {
      showError(error);
    } finally {
      pollBusy = false;
    }
  }
  pollTimer = window.setInterval(poll, 8000);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) poll();
  });

  Promise.all([loadAccounts(), loadGroups(), loadConflicts()]).catch(showError);
})();
