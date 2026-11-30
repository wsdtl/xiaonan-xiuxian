/* 页面加载器：按契约挂载插件页面模块。

   服务端在 <main id="main" data-module="..."> 上写明模块地址；模块导出
   mount(root, ctx)，可返回清理函数。ctx 提供当前路径、查询参数、主题与 CSRF。 */
const main = document.getElementById("main");
const source = main ? main.dataset.module : "";

function context(root) {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return {
    root,
    path: location.pathname.replace(/\/+$/, "") || "/",
    params: new URLSearchParams(location.search),
    csrf: meta ? meta.content : "",
    theme: () => document.documentElement.dataset.theme,
    onTheme(handler) {
      const listener = (event) => handler(event.detail.theme);
      window.addEventListener("xn:themechange", listener);
      return () => window.removeEventListener("xn:themechange", listener);
    },
  };
}

function fail(error) {
  console.error(error);
  main.dataset.state = "error";
  const box = document.createElement("p");
  box.className = "xn-note is-danger xn-load-error";
  box.setAttribute("role", "alert");
  box.textContent = "页面脚本加载失败：" + (error && error.message ? error.message : String(error));
  main.prepend(box);
}

if (main && source) {
  import(source)
    .then(async (module) => {
      if (typeof module.mount !== "function") throw new Error("页面模块没有导出 mount");
      const cleanup = await module.mount(main, context(main));
      main.dataset.state = "ready";
      if (typeof cleanup === "function") window.addEventListener("pagehide", cleanup, { once: true });
    })
    .catch(fail);
}
