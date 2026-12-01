/* 平台框架交互：主题切换、导航展开、登录与退出。 */
(function () {
  "use strict";

  function csrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? String(meta.getAttribute("content") || "") : "";
  }

  function setStatus(node, message) {
    if (node) node.textContent = message || "";
  }

  async function readJson(response) {
    try {
      return await response.json();
    } catch (_error) {
      return {};
    }
  }

  function bindTheme() {
    var buttons = document.querySelectorAll("[data-theme-choice]");
    function sync() {
      var mode = window.XN_THEME ? window.XN_THEME.mode : "system";
      buttons.forEach(function (button) {
        button.setAttribute("aria-pressed", String(button.getAttribute("data-theme-choice") === mode));
      });
    }
    buttons.forEach(function (button) {
      button.addEventListener("click", function () {
        if (window.XN_THEME) window.XN_THEME.set(button.getAttribute("data-theme-choice"));
      });
    });
    window.addEventListener("xn:thememode", sync);
    sync();
  }

  function bindNav() {
    var header = document.querySelector(".xn-header");
    var toggle = document.querySelector(".xn-nav-toggle");
    if (header && toggle) {
      toggle.addEventListener("click", function () {
        var open = header.getAttribute("data-nav-open") !== "true";
        header.setAttribute("data-nav-open", String(open));
        toggle.setAttribute("aria-expanded", String(open));
      });
    }
    var groups = document.querySelectorAll(".xn-nav-group");
    function closeAll(except) {
      groups.forEach(function (group) {
        if (group === except) return;
        group.classList.remove("is-open");
        var trigger = group.querySelector(".xn-nav-trigger");
        if (trigger) trigger.setAttribute("aria-expanded", "false");
      });
    }
    groups.forEach(function (group) {
      var trigger = group.querySelector(".xn-nav-trigger");
      if (!trigger) return;
      trigger.addEventListener("click", function () {
        var open = !group.classList.contains("is-open");
        closeAll(group);
        group.classList.toggle("is-open", open);
        trigger.setAttribute("aria-expanded", String(open));
      });
    });
    document.addEventListener("click", function (event) {
      if (!event.target.closest || !event.target.closest(".xn-nav-group")) closeAll(null);
    });
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      closeAll(null);
      if (header && header.getAttribute("data-nav-open") === "true" && toggle) {
        header.setAttribute("data-nav-open", "false");
        toggle.setAttribute("aria-expanded", "false");
        toggle.focus();
      }
    });
  }

  function bindLogin() {
    document.querySelectorAll("[data-login-form]").forEach(function (form) {
      form.addEventListener("submit", async function (event) {
        event.preventDefault();
        var status = form.querySelector("[data-login-status]");
        var button = form.querySelector('button[type="submit"]');
        var data = new FormData(form);
        var username = String(data.get("username") || "").trim();
        var password = String(data.get("password") || "");
        var next = String(data.get("next") || "");
        if (!username || !password) {
          setStatus(status, "请填写用户名和密码。");
          return;
        }
        setStatus(status, "正在登录…");
        if (button) button.disabled = true;
        try {
          var response = await fetch(form.getAttribute("action") || "/login", {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username: username, password: password, next: next }),
          });
          var payload = await readJson(response);
          if (!response.ok) {
            throw new Error(payload.detail || "登录失败");
          }
          window.location.assign(payload.next || next || "/admin");
        } catch (error) {
          setStatus(status, error && error.message ? error.message : "登录失败");
          if (button) button.disabled = false;
        }
      });
    });
  }

  function bindLogout() {
    document.querySelectorAll("[data-logout]").forEach(function (button) {
      button.addEventListener("click", async function () {
        var token = csrfToken();
        if (!token) {
          window.location.assign("/login");
          return;
        }
        button.disabled = true;
        try {
          var response = await fetch("/logout", {
            method: "POST",
            credentials: "same-origin",
            headers: { "X-CSRF-Token": token },
          });
          if (response.status === 401) {
            window.location.assign("/login");
            return;
          }
          if (response.status === 403) {
            window.location.reload();
            return;
          }
          if (!response.ok) {
            throw new Error("退出失败");
          }
          window.location.assign("/");
        } catch (_error) {
          button.disabled = false;
          button.textContent = "重试退出";
        }
      });
    });
  }

  function bindQuickSearch() {
    document.addEventListener("keydown", function (event) {
      if (event.key !== "/" || event.defaultPrevented) return;
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      if (document.querySelector("dialog[open]")) return;
      var target = event.target;
      if (target && typeof target.closest === "function" && target.closest("input,textarea,select,[contenteditable=true]")) return;
      var inputs = document.querySelectorAll('input[type="search"]');
      for (var index = 0; index < inputs.length; index += 1) {
        var input = inputs[index];
        if (input.offsetParent === null) continue;
        event.preventDefault();
        input.focus();
        input.select();
        return;
      }
    });
  }

  function bindBackToTop() {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "xn-top";
    button.setAttribute("aria-label", "回到顶部");
    button.textContent = "↑";
    document.body.appendChild(button);
    button.addEventListener("click", function () {
      var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      window.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" });
    });
    window.addEventListener("scroll", function () {
      button.classList.toggle("is-on", window.scrollY > 480);
    }, { passive: true });
  }

  function boot() {
    bindTheme();
    bindNav();
    bindLogin();
    bindLogout();
    bindQuickSearch();
    bindBackToTop();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
