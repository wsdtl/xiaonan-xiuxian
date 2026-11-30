/* 平台壳的会话交互：登录与退出。 */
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

  function boot() {
    bindLogin();
    bindLogout();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
