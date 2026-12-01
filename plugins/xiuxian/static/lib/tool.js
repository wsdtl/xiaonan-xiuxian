// 工具页公共能力：取数、只认最新请求、挑人、命令框、翻页。
// 工具页只负责“挑”，挑完给出要发进聊天的命令原文；执行与校验都在聊天命令里。
import { el, fill } from "./dom.js";
import { TEXT } from "./text.js";

/** GET JSON。网络失败抛错；HTTP 失败时返回体里的 error/detail 作为错误信息。 */
export async function getJson(url) {
  const response = await fetch(url, { credentials: "same-origin" });
  let data = {};
  try {
    data = await response.json();
  } catch (_error) {
    data = {};
  }
  if (!response.ok && !data.error) {
    throw new Error(data.detail || data["错误"] || TEXT.requestFailed + "（" + response.status + "）");
  }
  return data;
}

/** POST JSON，带平台 CSRF（有会话时）。 */
export async function postJson(url, payload, csrf = "") {
  const headers = { "Content-Type": "application/json" };
  if (csrf) headers["X-CSRF-Token"] = csrf;
  const response = await fetch(url, { method: "POST", credentials: "same-origin", headers, body: JSON.stringify(payload) });
  let data = {};
  try {
    data = await response.json();
  } catch (_error) {
    data = {};
  }
  if (!response.ok) throw new Error(data.error || data.detail || TEXT.requestFailed);
  return data;
}

/** 由页面模块地址推导插件根路径，再拼出公开范围接口。 */
export function publicScopesUrl() {
  const moduleUrl = new URL(import.meta.url);
  const marker = "/static/";
  const index = moduleUrl.pathname.indexOf(marker);
  return moduleUrl.origin + (index >= 0 ? moduleUrl.pathname.slice(0, index) : "") + "/public-scopes";
}

/** 公开范围下拉：保留失效范围作为禁用项，避免自动切到另一个玩家。 */
export function renderScopeOptions(select, scopes, { selected = "", revoked = null } = {}) {
  const items = (scopes || []).map((item) => {
    const option = document.createElement("option");
    option.value = item.id;
    option.textContent = item.name;
    return option;
  });
  if (revoked && !(scopes || []).some((item) => item.id === revoked.id)) {
    const option = document.createElement("option");
    option.value = "__revoked__";
    option.textContent = revoked.name + (TEXT.zpScopeClosed || "（公开已关闭）");
    option.disabled = true;
    items.unshift(option);
    selected = "__revoked__";
  }
  select.replaceChildren(...items);
  select.disabled = !(scopes || []).length;
  if (selected) select.value = selected;
}

/**
 * 公开范围监听：页面可见时轮询 scopes，交给页面决定如何保留本地状态。
 * 返回的 check/start/stop 可用于手动触发和生命周期清理。
 */
export function createScopeWatch({ url, getScope, onChange, interval = 5000 }) {
  let timer = 0;
  let busy = false;
  async function check() {
    if (busy || document.hidden) return;
    const scope = getScope();
    if (!scope) return;
    busy = true;
    try {
      const data = await getJson(url);
      if (getScope() !== scope || !Array.isArray(data.scopes)) return;
      const scopes = data.scopes;
      await onChange(scopes, scope);
    } catch (_error) {
      /* 网络暂断时保留当前页面，下一轮再试 */
    } finally {
      busy = false;
    }
  }
  function start() {
    if (timer) return;
    timer = window.setInterval(check, interval);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) check();
    });
  }
  function stop() {
    window.clearInterval(timer);
    timer = 0;
  }
  return { check, start, stop };
}

/**
 * 只提交当前查询的响应。apply 返回 false 表示暂缓应用，下轮继续比较。
 * 显式加载或范围撤销时 pause，显式加载结束后 resume。
 */
export function createDataWatch({ getUrl, apply, interval = 10000 }) {
  let timer = 0;
  let busy = false;
  let paused = false;
  let generation = 0;
  let appliedUrl = "";
  let signature = "";

  async function check() {
    if (paused || busy || document.hidden) return;
    const url = getUrl();
    if (!url) return;
    const ticket = generation;
    busy = true;
    try {
      const data = await getJson(url);
      if (ticket !== generation || document.hidden || url !== getUrl() || data?.error) return;
      const next = JSON.stringify(data);
      if (url === appliedUrl && next === signature) return;
      if (await apply(data) === false || ticket !== generation) return;
      appliedUrl = url;
      signature = next;
    } catch (_error) {
      /* 读取或应用失败，保留上次成功签名，下一轮重试。 */
    } finally {
      busy = false;
    }
  }
  function pause() {
    paused = true;
    generation++;
    appliedUrl = "";
    signature = "";
  }
  function resume(data) {
    if (data !== undefined) {
      appliedUrl = getUrl();
      signature = JSON.stringify(data);
    }
    paused = false;
  }
  function onVisibility() {
    if (!document.hidden) check();
  }
  function start() {
    if (timer) return;
    timer = window.setInterval(check, interval);
    document.addEventListener("visibilitychange", onVisibility);
  }
  function stop() {
    window.clearInterval(timer);
    timer = 0;
    generation++;
    document.removeEventListener("visibilitychange", onVisibility);
  }
  return { check, start, stop, pause, resume };
}

/** 只认最新一次请求：const ticket = latest.next(); ... if (!latest.is(ticket)) return; */
export function createLatest() {
  let current = 0;
  return {
    next: () => ++current,
    is: (ticket) => ticket === current,
  };
}

/**
 * 挑人：公开角色下拉框。初始值取 ?scope=，其次取浏览器记住的选择。
 * render(scopes, selected) 刷新选项；onChange(scope) 在用户切换时调用。
 */
export function createScopePicker(select, { storageKey, params, onChange }) {
  const remembered = () => {
    try {
      return localStorage.getItem(storageKey) || "";
    } catch (_error) {
      return "";
    }
  };
  const initial = (params && params.get("scope")) || remembered();
  select.addEventListener("change", () => {
    try {
      localStorage.setItem(storageKey, select.value);
    } catch (_error) {
      /* 隐私模式不记忆 */
    }
    onChange(select.value);
  });
  return {
    initial,
    get value() {
      return select.value;
    },
    render(scopes, selected) {
      fill(select, (scopes || []).map((item) => el("option", { text: item.name, attrs: { value: item.id } })));
      select.disabled = !(scopes || []).length;
      if (selected) select.value = selected;
    },
  };
}

/** 命令框：说明 + 命令原文 + 复制按钮。 */
export function commandBox(line, label = "", { sticky = false } = {}) {
  const copy = el("button", { class: "xn-btn is-small", text: TEXT.copy, attrs: { type: "button" } });
  const live = el("span", { class: "xn-visually-hidden", attrs: { role: "status", "aria-live": "polite" } });
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(line);
      copy.textContent = TEXT.copied;
      live.textContent = TEXT.copied;
    } catch (_error) {
      copy.textContent = TEXT.copyManually;
      live.textContent = TEXT.copyManually;
    }
  });
  return el(
    "div",
    { class: "xn-cmd" + (sticky ? " is-sticky" : "") },
    label ? el("span", { class: "xn-cmd-label", text: label }) : null,
    el("code", { class: "xn-cmd-text", text: line }),
    copy,
    live,
  );
}

/** 在 host 里显示（或清空）一条命令。 */
export function showCommand(host, line, label = "", options = {}) {
  fill(host, line ? commandBox(line, label, options) : null);
}

/** 翻页：按钮文字、页码文字与可用状态。 */
export function renderPager({ prev, next, text }, { page, total, label = "", prevLabel = "", nextLabel = "" }) {
  const has = Boolean(total);
  if (prevLabel) prev.textContent = prevLabel;
  if (nextLabel) next.textContent = nextLabel;
  text.textContent = has ? (label ? label + " " : "") + page + " / " + total : "";
  prev.disabled = !has || page <= 1;
  next.disabled = !has || page >= total;
}

/** 状态行：空字符串时隐藏。 */
export function status(node, message = "") {
  node.textContent = message || "";
}

/** 把后台 ui 文案写进 [data-ui] 节点；缺键时保持原文。 */
export function applyUi(root, ui) {
  root.querySelectorAll("[data-ui]").forEach((node) => {
    const value = ui[node.dataset.ui];
    if (value !== undefined && value !== null && value !== "") node.textContent = String(value);
  });
}

/** 弹层：原生 <dialog>，点遮罩关闭。返回 open/close。 */
export function bindSheet(dialog) {
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
  return {
    open() {
      if (!dialog.open) dialog.showModal();
    },
    close() {
      if (dialog.open) dialog.close();
    },
  };
}

/** 键值列表：rows = [[键, 值], ...]，空值跳过。 */
export function fieldList(rows, { boxed = true } = {}) {
  const list = el("dl", { class: "xn-dl" + (boxed ? " is-boxed" : "") });
  for (const [key, value] of rows) {
    if (value === undefined || value === null || value === "") continue;
    list.append(el("dt", { text: key }), el("dd", { text: value }));
  }
  return list;
}
