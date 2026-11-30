/* 主题切换：在首屏绘制前同步执行，决定 <html data-theme>。
   用户选择存 localStorage（xn.theme = dark | light，缺省为跟随系统）。
   主题变化时派发 xn:themechange，画布类页面据此重绘。 */
(function () {
  "use strict";
  var KEY = "xn.theme";
  var root = document.documentElement;
  var query = window.matchMedia ? window.matchMedia("(prefers-color-scheme: light)") : null;

  function mode() {
    try {
      var value = window.localStorage.getItem(KEY);
      return value === "dark" || value === "light" ? value : "system";
    } catch (_error) {
      return "system";
    }
  }

  function resolve(value) {
    if (value !== "system") return value;
    return query && query.matches ? "light" : "dark";
  }

  function apply() {
    var current = mode();
    var theme = resolve(current);
    var changed = root.getAttribute("data-theme") !== theme;
    root.setAttribute("data-theme", theme);
    root.setAttribute("data-theme-mode", current);
    if (changed) {
      window.dispatchEvent(new CustomEvent("xn:themechange", { detail: { theme: theme, mode: current } }));
    }
    window.dispatchEvent(new CustomEvent("xn:thememode", { detail: { theme: theme, mode: current } }));
  }

  window.XN_THEME = {
    get theme() { return root.getAttribute("data-theme"); },
    get mode() { return root.getAttribute("data-theme-mode"); },
    set: function (value) {
      try {
        if (value === "dark" || value === "light") window.localStorage.setItem(KEY, value);
        else window.localStorage.removeItem(KEY);
      } catch (_error) {
        /* 隐私模式下无法记忆，仍然切换本页 */
      }
      apply();
    },
  };

  if (query) {
    var onSystem = function () { if (mode() === "system") apply(); };
    if (query.addEventListener) query.addEventListener("change", onSystem);
    else if (query.addListener) query.addListener(onSystem);
  }
  window.addEventListener("storage", function (event) { if (event.key === KEY) apply(); });
  apply();
})();
