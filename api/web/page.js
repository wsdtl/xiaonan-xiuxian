/* 公开页与后台共用模块挂载约定；后台保留框架，按当前 URL 换页。 */
const main = document.getElementById("main");
const admin = main?.dataset.admin === "true";
const outlet = admin ? main.querySelector("[data-admin-content]") : main;
const status = main?.querySelector("[data-navigation-status]");
const contentType = "application/vnd.xiaonan.page+json";
let mounted;
let navigation;
let version = 0;
let committedURL = location.href;

function context(root, signal, pathParams) {
  return {
    root, signal, pathParams,
    path: location.pathname.replace(/\/+$/, "") || "/",
    params: new URLSearchParams(location.search),
    csrf: document.querySelector('meta[name="csrf-token"]')?.content || "",
    theme: () => document.documentElement.dataset.theme,
    onTheme(handler) {
      const listener = (event) => handler(event.detail.theme);
      window.addEventListener("xn:themechange", listener, { signal });
      return () => window.removeEventListener("xn:themechange", listener);
    },
  };
}

function dispose() {
  const previous = mounted;
  mounted = undefined;
  if (!previous) return;
  previous.controller.abort();
  try { previous.cleanup?.(); } catch (error) { console.error(error); }
}

async function mount(module, pathParams) {
  if (!module) return;
  if (typeof module.mount !== "function") throw new Error("页面模块没有导出 mount");
  const page = { controller: new AbortController() };
  mounted = page;
  try {
    const cleanup = await module.mount(outlet, context(outlet, page.controller.signal, pathParams));
    if (typeof cleanup === "function") {
      if (page.controller.signal.aborted) cleanup();
      else page.cleanup = cleanup;
    }
  } catch (error) {
    if (page.controller.signal.aborted) return;
    dispose();
    throw error;
  }
}

function showError(error) {
  console.error(error);
  const box = status || document.createElement("p");
  box.className = "xn-note is-danger xn-load-error";
  box.setAttribute("role", "alert");
  box.textContent = error.message || String(error);
  box.hidden = false;
  if (!status) outlet.prepend(box);
}

function localAsset(path) {
  if (typeof path !== "string" || !path.startsWith("/") || path.startsWith("//")) {
    throw new Error("页面资源地址无效");
  }
  const url = new URL(path, location.origin);
  if (url.origin !== location.origin) throw new Error("页面资源必须同源");
  return url.href;
}

function prepareStyle(path, signal, staged) {
  const link = document.createElement("link");
  link.rel = "stylesheet";
  link.media = "not all";
  link.href = localAsset(path);
  staged.push(link);
  return new Promise((resolve, reject) => {
    const abort = () => reject(signal.reason);
    signal.addEventListener("abort", abort, { once: true });
    link.onload = () => { signal.removeEventListener("abort", abort); resolve(); };
    link.onerror = () => { signal.removeEventListener("abort", abort); reject(new Error("页面样式加载失败")); };
    document.head.append(link);
  });
}

async function navigate(url, push) {
  const ticket = ++version;
  navigation?.abort();
  const controller = new AbortController();
  navigation = controller;
  const { signal } = controller;
  const staged = [];
  status.hidden = false;
  status.className = "xn-note";
  status.setAttribute("role", "status");
  status.textContent = "正在加载页面…";
  try {
    const response = await fetch(url, { headers: { Accept: contentType }, signal });
    if (ticket !== version) return;
    if (response.status === 401) {
      location.assign("/login?next=" + encodeURIComponent(url.pathname + url.search));
      return;
    }
    if (!response.ok) throw new Error(response.status === 404 ? "页面不存在" : "页面加载失败");
    if (!response.headers.get("Content-Type")?.startsWith(contentType)) {
      location.assign(url);
      return;
    }
    const page = await response.json();
    signal.throwIfAborted();
    const [module] = await Promise.all([
      page.module ? import(localAsset(page.module)) : null,
      ...page.stylesheets.map((path) => prepareStyle(path, signal, staged)),
    ]);
    if (ticket !== version) return;
    if (module && typeof module.mount !== "function") throw new Error("页面模块没有导出 mount");
    dispose();
    if (push && location.href !== url.href) history.pushState(null, "", url);
    committedURL = location.href;
    for (const link of document.querySelectorAll("link[data-page-style]")) link.remove();
    for (const link of staged.splice(0)) {
      link.dataset.pageStyle = "";
      link.media = "all";
    }
    document.body.dataset.page = page.key;
    main.dataset.layout = page.layout;
    document.title = page.title;
    for (const link of main.querySelectorAll("[data-menu-key]")) {
      if (link.dataset.menuKey === page.active_menu) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    main.dataset.module = page.module;
    main.dataset.pathParams = JSON.stringify(page.path_params);
    outlet.innerHTML = ["page", "wide"].includes(page.layout)
      ? `<div class="xn-page${page.layout === "wide" ? " is-wide" : ""}">${page.body}</div>` : page.body;
    status.hidden = true;
    main.focus({ preventScroll: true });
    window.scrollTo(0, 0);
    await mount(module, page.path_params);
  } catch (error) {
    if (signal.aborted || ticket !== version) return;
    if (!push && location.href !== committedURL) {
      dispose();
      outlet.replaceChildren();
    }
    showError(error);
  } finally {
    controller.abort();
    for (const link of staged) link.remove();
  }
}

function boot() {
  const ticket = version;
  if (!main?.dataset.module) return;
  import(localAsset(main.dataset.module)).then((module) => {
    if (ticket === version) return mount(module, JSON.parse(main.dataset.pathParams || "{}"));
  }).catch((error) => { if (ticket === version) showError(error); });
}

if (admin) {
  main.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-admin-link]");
    if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const url = new URL(link.href);
    if (url.origin !== location.origin) return;
    event.preventDefault();
    navigate(url, true);
  });
  window.addEventListener("popstate", () => navigate(new URL(location.href), false));
}
window.addEventListener("pagehide", () => {
  version++;
  navigation?.abort();
  dispose();
});
window.addEventListener("pageshow", (event) => {
  if (!event.persisted) return;
  if (admin) navigate(new URL(location.href), false);
  else boot();
});
boot();
