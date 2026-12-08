/* 平台框架交互：主题切换、导航展开、登录与退出。 */
(() => {
  "use strict";

  const csrfToken = () => {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? String(meta.getAttribute("content") || "") : "";
  };

  const setStatus = (node, message) => {
    if (node) node.textContent = message || "";
  };

  const readJson = async (response) => {
    try {
      return await response.json();
    } catch (_error) {
      return {};
    }
  };

  const bindTheme = () => {
    const buttons = document.querySelectorAll("[data-theme-choice]");
    const sync = () => {
      const mode = window.XN_THEME ? window.XN_THEME.mode : "system";
      buttons.forEach((button) => {
        button.setAttribute("aria-pressed", String(button.getAttribute("data-theme-choice") === mode));
      });
    };
    buttons.forEach((button) => {
      button.addEventListener("click", () => {
        if (window.XN_THEME) window.XN_THEME.set(button.getAttribute("data-theme-choice"));
      });
    });
    window.addEventListener("xn:thememode", sync);
    sync();
  };

  const bindNav = () => {
    const header = document.querySelector(".xn-header");
    const toggle = document.querySelector(".xn-nav-toggle");
    if (header && toggle) {
      toggle.addEventListener("click", () => {
        const open = header.getAttribute("data-nav-open") !== "true";
        header.setAttribute("data-nav-open", String(open));
        toggle.setAttribute("aria-expanded", String(open));
      });
    }
    const groups = document.querySelectorAll(".xn-nav-group");
    const closeAll = (except) => {
      groups.forEach((group) => {
        if (group === except) return;
        group.classList.remove("is-open");
        const trigger = group.querySelector(".xn-nav-trigger");
        if (trigger) trigger.setAttribute("aria-expanded", "false");
      });
    };
    groups.forEach((group) => {
      const trigger = group.querySelector(".xn-nav-trigger");
      if (!trigger) return;
      trigger.addEventListener("click", () => {
        const open = !group.classList.contains("is-open");
        closeAll(group);
        group.classList.toggle("is-open", open);
        trigger.setAttribute("aria-expanded", String(open));
      });
    });
    document.addEventListener("click", (event) => {
      if (!event.target.closest || !event.target.closest(".xn-nav-group")) closeAll(null);
    });
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      closeAll(null);
      if (header && header.getAttribute("data-nav-open") === "true" && toggle) {
        header.setAttribute("data-nav-open", "false");
        toggle.setAttribute("aria-expanded", "false");
        toggle.focus();
      }
    });
  };

  const bindLogin = () => {
    document.querySelectorAll("[data-login-form]").forEach((form) => {
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const status = form.querySelector("[data-login-status]");
        const button = form.querySelector('button[type="submit"]');
        const data = new FormData(form);
        const username = String(data.get("username") || "").trim();
        const password = String(data.get("password") || "");
        const next = String(data.get("next") || "");
        if (!username || !password) {
          setStatus(status, "请填写用户名和密码。");
          return;
        }
        setStatus(status, "正在登录…");
        if (button) button.disabled = true;
        try {
          const response = await fetch(form.getAttribute("action") || "/login", {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username, password, next }),
          });
          const payload = await readJson(response);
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
  };

  const bindLogout = () => {
    document.querySelectorAll("[data-logout]").forEach((button) => {
      button.addEventListener("click", async () => {
        const token = csrfToken();
        if (!token) {
          window.location.assign("/login");
          return;
        }
        button.disabled = true;
        try {
          const response = await fetch("/logout", {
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
  };

  const bindQuickSearch = () => {
    document.addEventListener("keydown", (event) => {
      if (event.key !== "/" || event.defaultPrevented) return;
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      if (document.querySelector("dialog[open]")) return;
      const target = event.target;
      if (target && typeof target.closest === "function" && target.closest("input,textarea,select,[contenteditable=true]")) return;
      const inputs = document.querySelectorAll('input[type="search"]');
      for (const input of inputs) {
        if (input.offsetParent === null) continue;
        event.preventDefault();
        input.focus();
        input.select();
        return;
      }
    });
  };

  const bindBackToTop = () => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "xn-top";
    button.setAttribute("aria-label", "回到顶部");
    button.textContent = "↑";
    document.body.appendChild(button);
    button.addEventListener("click", () => {
      const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      window.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" });
    });
    window.addEventListener("scroll", () => {
      button.classList.toggle("is-on", window.scrollY > 480);
    }, { passive: true });
  };

  const boot = () => {
    bindTheme();
    bindNav();
    bindLogin();
    bindLogout();
    bindQuickSearch();
    bindBackToTop();
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
