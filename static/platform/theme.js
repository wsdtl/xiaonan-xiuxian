/* 主题切换：在首屏绘制前同步执行，决定 <html data-theme>。
   用户选择存 localStorage（xn.theme = dark | light，缺省为跟随系统）。
   主题变化时派发 xn:themechange，画布类页面据此重绘。 */
(() => {
  "use strict";
  const KEY = "xn.theme";
  const root = document.documentElement;
  const query = window.matchMedia ? window.matchMedia("(prefers-color-scheme: light)") : null;

  let currentMode = "system";

  const normalizeMode = (value) => (value === "dark" || value === "light" ? value : "system");

  const syncFromStorage = () => {
    try {
      currentMode = normalizeMode(window.localStorage.getItem(KEY));
    } catch (_error) {
      // Keep this page's selection when storage is unavailable.
    }
    apply();
  };

  const resolve = (value) => {
    if (value !== "system") return value;
    return query && query.matches ? "light" : "dark";
  };

  const apply = () => {
    const current = currentMode;
    const theme = resolve(current);
    const changed = root.getAttribute("data-theme") !== theme;
    root.setAttribute("data-theme", theme);
    root.setAttribute("data-theme-mode", current);
    if (changed) {
      window.dispatchEvent(new CustomEvent("xn:themechange", { detail: { theme, mode: current } }));
    }
    window.dispatchEvent(new CustomEvent("xn:thememode", { detail: { theme, mode: current } }));
  };

  window.XN_THEME = {
    get theme() { return root.getAttribute("data-theme"); },
    get mode() { return root.getAttribute("data-theme-mode"); },
    set(value) {
      currentMode = normalizeMode(value);
      try {
        if (currentMode === "system") window.localStorage.removeItem(KEY);
        else window.localStorage.setItem(KEY, currentMode);
      } catch (_error) {
        /* 隐私模式下无法记忆，仍然切换本页 */
      }
      apply();
    },
  };

  if (query) {
    const onSystem = () => { if (currentMode === "system") apply(); };
    if (query.addEventListener) query.addEventListener("change", onSystem);
    else if (query.addListener) query.addListener(onSystem);
  }
  window.addEventListener("storage", (event) => { if (event.key === KEY) syncFromStorage(); });
  syncFromStorage();
})();
