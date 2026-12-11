/* 身份管理：用户、群与异常三张表；绑定、改绑、解绑走 CSRF 写接口。 */
export function mount(root, { signal, csrf }) {
  const base = "/assist-router/identity";
  const $ = (selector) => root.querySelector(selector);
  let accounts = [];
  let activeTab = "accounts";
  let pollBusy = false;
  const requests = { accounts: 0, groups: 0, conflicts: 0 };
  const signatures = { accounts: "", groups: "", conflicts: "" };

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
    if (signal.aborted) return;
    $("#error").textContent = error ? (error.message || String(error)) : "";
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
    let next = body.firstElementChild;
    for (const row of rows) {
      const key = String(keyOf(row));
      const tr = old.get(key) || document.createElement("tr");
      tr.dataset.key = key;
      old.delete(key);
      const cells = [...tr.cells];
      cellsOf(row).forEach((cell, index) => {
        cell.dataset.label = table.tHead.rows[0].cells[index].textContent || "";
        if (!cells[index]) tr.append(cell);
        else if (!cells[index].isEqualNode(cell)) cells[index].replaceWith(cell);
      });
      if (tr === next) next = next.nextElementSibling;
      else body.insertBefore(tr, next);
    }
    for (const tr of old.values()) tr.remove();
    if (next && !next.dataset.key) next.remove();
  }

  async function api(path, options) {
    const init = Object.assign({ credentials: "same-origin" }, options || {});
    if ((init.method || "GET").toUpperCase() !== "GET") {
      init.headers = Object.assign({}, init.headers || {}, { "X-CSRF-Token": csrf });
    }
    const response = await fetch(path, { ...init, signal });
    signal.throwIfAborted();
    if (response.status === 401) {
      location.replace("/login?next=" + encodeURIComponent(location.pathname + location.search));
      throw new Error("登录已失效");
    }
    if (!response.ok) throw new Error(await response.text());
    return response.json();
  }

  function actions(current, onBind, onUnbind, bindLabel) {
    const bind = node("button", "xn-btn is-small is-soft", current ? "改绑" : bindLabel);
    bind.type = "button";
    bind.addEventListener("click", onBind);
    const td = cell(bind);
    td.dataset.currentBinding = String(current || "");
    if (current) {
      const unbind = node("button", "xn-btn is-small", "解绑");
      unbind.type = "button";
      unbind.addEventListener("click", onUnbind);
      td.append(" ", unbind);
    }
    return td;
  }

  function accountCells(a) {
    return [
      cell(code(a.internal_id)),
      cell(a.qq_uin ? document.createTextNode(a.qq_uin) : muted("未绑定")),
      cell(code(a.openid)),
      cell(document.createTextNode(a.nickname || "")),
      actions(a.qq_uin, () => editBinding("accounts", a, false), () => editBinding("accounts", a, true), "绑 QQ"),
    ];
  }
  function renderAccounts() {
    const q = ($("#q").value || "").trim().toLowerCase();
    const rows = accounts.filter((a) => !q || [a.internal_id, a.qq_uin, a.openid, a.nickname].some((v) => String(v || "").toLowerCase().includes(q)));
    reconcileRows($("#accounts tbody"), $("#accounts table"), rows, (a) => a.internal_id, accountCells, 5, "暂无数据");
  }
  const dialog = $("#binding-dialog");
  const form = $("#binding-form");
  const input = $("#binding-value");
  const submit = form.querySelector('[type="submit"]');
  let editing;

  function editBinding(tab, row, unlink) {
    const group = tab === "groups";
    const id = group ? row.group_id : row.internal_id;
    const current = group ? row.qq_group_id : row.qq_uin;
    const label = group ? "QQ 群号" : "QQ 号";
    editing = { tab, group, id, unlink };
    form.reset();
    $("#binding-title").textContent = unlink ? "确认解绑" : current ? "核对改绑" : "核对绑定";
    $("#binding-current").textContent = `对象 ${id} · 当前${label} ${current || "未绑定"}`;
    $("#binding-label").textContent = `新的${label}`;
    $("#binding-field").hidden = unlink;
    input.disabled = unlink;
    input.required = !unlink;
    $("#binding-error").textContent = "";
    dialog.showModal();
    (unlink ? $("#binding-cancel") : input).focus();
  }

  $("#binding-cancel").addEventListener("click", () => { if (!submit.disabled) dialog.close(); });
  dialog.addEventListener("cancel", (event) => { if (submit.disabled) event.preventDefault(); });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!editing || submit.disabled) return;
    const { tab, group, id, unlink } = editing;
    const value = unlink ? "" : input.value.trim();
    const params = new URLSearchParams(group
      ? { group_id: id, qq_group_id: value }
      : { internal_id: id, qq_uin: value });
    submit.disabled = true;
    $("#binding-error").textContent = "";
    try {
      await api(`${base}/${group ? "bind-group" : "bind-qq"}?${params}`, { method: "POST" });
      dialog.close();
    } catch (error) {
      if (!signal.aborted) $("#binding-error").textContent = error.message;
      return;
    } finally {
      submit.disabled = false;
    }
    try { await loadTab(tab); } catch (error) { showError(error); }
  });

  function groupCells(g) {
    return [
      cell(code(g.group_id)),
      cell(g.qq_group_id ? document.createTextNode(g.qq_group_id) : muted("未绑定")),
      cell(code(g.group_openid)),
      cell(document.createTextNode(g.name || "")),
      actions(g.qq_group_id, () => editBinding("groups", g, false), () => editBinding("groups", g, true), "绑群号"),
    ];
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
  function tableHasFocus(tab) {
    return Boolean(document.activeElement?.closest("#" + tab + " table"));
  }

  const renderers = {
    accounts(items) {
      accounts = items;
      renderAccounts();
    },
    groups(items) {
      reconcileRows($("#groups tbody"), $("#groups table"), items, (g) => g.group_id, groupCells, 5, "暂无数据");
    },
    conflicts(items) {
      reconcileRows($("#conflicts tbody"), $("#conflicts table"), items, (c) => c.id, conflictCells, 6, "暂无异常");
    },
  };

  async function loadTab(tab, background = false) {
    const ticket = ++requests[tab];
    const applies = () => !signal.aborted && ticket === requests[tab] && (
      !background || (!document.hidden && activeTab === tab && !tableHasFocus(tab))
    );
    try {
      const items = (await api(base + "/" + tab)).items || [];
      if (!applies()) return;
      const signature = JSON.stringify(items);
      if (signature !== signatures[tab]) {
        renderers[tab](items);
        signatures[tab] = signature;
      }
      if (background) showError("");
    } catch (error) {
      if (applies()) throw error;
    }
  }

  function loadAll() {
    return Promise.all(Object.keys(renderers).map((tab) => loadTab(tab)));
  }

  root.querySelectorAll("[data-tab]").forEach((tab) => tab.addEventListener("click", async () => {
    activeTab = tab.dataset.tab;
    root.querySelectorAll("[data-tab]").forEach((other) => {
      const on = other === tab;
      other.classList.toggle("is-on", on);
      other.setAttribute("aria-pressed", String(on));
    });
    root.querySelectorAll("[data-panel]").forEach((panel) => { panel.hidden = panel.id !== tab.dataset.tab; });
    showError("");
    try { await loadTab(tab.dataset.tab); } catch (error) { showError(error); }
  }));
  $("#refresh").addEventListener("click", async () => {
    showError("");
    try { await loadAll(); } catch (error) { showError(error); }
  });
  $("#q").addEventListener("input", renderAccounts);

  async function poll() {
    if (document.hidden || pollBusy || tableHasFocus(activeTab)) return;
    pollBusy = true;
    try {
      await loadTab(activeTab, true);
    } catch (error) {
      showError(error);
    } finally {
      pollBusy = false;
    }
  }
  const timer = window.setInterval(poll, 8000);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && !signal.aborted) poll();
  }, { signal });

  loadAll().catch(showError);
  return () => window.clearInterval(timer);
}
