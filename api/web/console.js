export function mount(root, { signal, csrf: token }) {
  const base = "/admin/console";
  const get = (id) => root.querySelector("#" + id);
  const records = get("records");
  const filter = get("filter");
  const mode = get("mode");
  const contact = get("contact");
  const content = get("content");
  const status = get("result");
  const refreshStatus = get("refresh-status");
  const composer = get("composer");
  const sendButton = composer.querySelector('button[type="submit"]');
  const contactField = get("contact-field");
  let rows = [];
  let lastRendered = "";
  let leaving = false;
  let refreshTimer;
  let refreshVersion = 0;

  function setRefreshStatus(text) {
    if (refreshStatus.textContent !== text) refreshStatus.textContent = text;
  }

  async function request(path, payload) {
    const options = payload
      ? {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": token,
          },
          body: JSON.stringify(payload),
        }
      : {};
    const response = await fetch(base + path, { ...options, signal });
    signal.throwIfAborted();
    if (response.status === 401) {
      leaving = true;
      location.replace("/login?next=" + encodeURIComponent(location.pathname + location.search));
      throw new Error("登录已失效");
    }
    const data = await response.json();
    signal.throwIfAborted();
    if (!response.ok) throw new Error(data.detail || "请求失败");
    return data;
  }

  function useAction(action) {
    if (sendButton.disabled) return;
    mode.value = "local";
    syncMode();
    content.value = action.command;
    closeReview();
    autosize();
    content.focus();
    if (action.behavior === "send") composer.requestSubmit(sendButton);
  }

  function renderRecord(row) {
    const item = document.createElement("li");
    item.className = row.direction;
    item.dataset.flowId = String(row.flow_id);
    const label = document.createElement("small");
    label.textContent = [
      row.adapter === "local" ? "本地" : row.adapter.toUpperCase(),
      row.direction === "incoming" ? "收到" : "发出",
      row.sender_nickname || row.internal_id,
      new Date(row.occurred_at * 1000).toLocaleTimeString(),
    ].filter(Boolean).join(" · ");
    const body = document.createElement("div");
    if (row.content_html) {
      body.className = "message-markdown";
      body.innerHTML = row.content_html;
    } else {
      body.textContent = row.content || (row.image_url ? "" : row.message_type);
    }
    item.append(label, body);
    if (row.image_url) {
      const image = document.createElement("img");
      image.src = row.image_url;
      image.alt = row.content || "消息图片";
      image.loading = "lazy";
      body.append(image);
    }
    const inlineIds = new Set();
    const available = new Map(row.actions.map((action) => [action.id, action]));
    for (const button of body.querySelectorAll("button[data-action-id]")) {
      const action = available.get(button.dataset.actionId);
      if (!action) {
        button.disabled = true;
        continue;
      }
      inlineIds.add(action.id);
      button.addEventListener("click", () => useAction(action));
    }
    const buttonActions = row.actions.filter((action) => !inlineIds.has(action.id));
    if (buttonActions.length) {
      const actions = document.createElement("div");
      actions.className = "message-actions";
      for (const action of buttonActions) {
        if (action.behavior === "link") {
          const link = document.createElement("a");
          link.href = action.href;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          link.textContent = action.label;
          actions.append(link);
          continue;
        }
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = action.label;
        button.addEventListener("click", () => useAction(action));
        actions.append(button);
      }
      item.append(actions);
    }
    if (row.request_id || row.message_id) {
      const diagnostic = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "消息详情";
      const ids = document.createElement("small");
      ids.textContent = [row.transport, row.request_id, row.message_id].filter(Boolean).join(" · ");
      diagnostic.append(summary, ids);
      item.append(diagnostic);
    }
    return item;
  }

  function render() {
    const source = filter.value;
    const visible = rows.filter((row) => !source || row.adapter === source).reverse();
    const key = source + ":" + visible.map((row) => row.flow_id).join(",");
    if (key === lastRendered) return;
    lastRendered = key;
    const follow = records.scrollHeight - records.scrollTop - records.clientHeight < 60;
    const visibleIds = new Set(visible.map((row) => String(row.flow_id)));
    const existing = new Map();
    for (const item of Array.from(records.children)) {
      if (visibleIds.has(item.dataset.flowId)) {
        existing.set(item.dataset.flowId, item);
      } else {
        item.remove();
      }
    }
    let next = records.firstElementChild;
    for (const row of visible) {
      const item = existing.get(String(row.flow_id)) || renderRecord(row);
      if (item === next) {
        next = next.nextElementSibling;
      } else {
        records.insertBefore(item, next);
      }
    }
    if (follow) records.scrollTop = records.scrollHeight;
  }

  function renderContacts(contacts) {
    const selected = contact.value;
    const options = [new Option("选择 QQ 会话", "")];
    for (const item of contacts) {
      options.push(new Option(item.kind + " · " + item.label + " · " + item.id, item.id));
    }
    const changed = options.length !== contact.options.length || options.some(
      (option, index) => option.value !== contact.options[index]?.value
        || option.text !== contact.options[index]?.text
    );
    if (changed) {
      contact.replaceChildren(...options);
      contact.value = options.some((option) => option.value === selected) ? selected : "";
    }
  }

  async function refresh() {
    window.clearTimeout(refreshTimer);
    if (document.hidden || leaving) return;
    const version = ++refreshVersion;
    try {
      const source = filter.value;
      const data = await request("/api/recent?adapter=" + encodeURIComponent(source));
      if (version !== refreshVersion) return;
      setRefreshStatus(data.records.length ? "" : "当前来源暂无消息");
      rows = data.records;
      render();
      renderContacts(data.contacts);
    } catch {
      if (version === refreshVersion && !leaving) {
        setRefreshStatus("消息流水暂时不可用");
      }
    } finally {
      if (version === refreshVersion && !leaving && !document.hidden) {
        refreshTimer = window.setTimeout(refresh, 2000);
      }
    }
  }

  filter.addEventListener("change", () => {
    setRefreshStatus("正在读取消息流水");
    render();
    refresh();
  });
  function syncMode() {
    contactField.hidden = mode.value !== "qq";
    contact.required = mode.value === "qq";
  }
  mode.addEventListener("change", syncMode);
  function autosize() {
    content.style.height = "auto";
    content.style.height = Math.min(content.scrollHeight, 112) + "px";
  }
  content.addEventListener("input", autosize);
  content.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      composer.requestSubmit();
    }
  });
  autosize();
  const review = root.querySelector("#review");
  const reviewSubmit = root.querySelector("#review-submit");
  let draft = null;
  function closeReview() {
    review.hidden = true;
    draft = null;
  }
  for (const field of [mode, contact, content]) {
    field.addEventListener("input", closeReview);
  }
  root.querySelector("#review-cancel").addEventListener("click", () => {
    closeReview();
    content.focus();
  });
  composer.addEventListener("submit", (event) => {
    event.preventDefault();
    if (sendButton.disabled || !content.value.trim()) return;
    const qq = mode.value === "qq";
    if (qq && !contact.value) return;
    draft = { qq, target: contact.value, submitted: content.value };
    root.querySelector("#review-target").textContent = qq
      ? `发送到 ${contact.selectedOptions[0].textContent}`
      : `执行命令 · ${mode.selectedOptions[0].textContent}`;
    root.querySelector("#review-content").textContent = draft.submitted;
    review.hidden = false;
    root.querySelector("#review-cancel").focus();
  });
  reviewSubmit.addEventListener("click", async () => {
    if (!draft || sendButton.disabled) return;
    const { qq, target, submitted } = draft;
    if (qq !== (mode.value === "qq") || (qq && target !== contact.value) || submitted !== content.value) {
      closeReview();
      sendButton.focus();
      return;
    }
    closeReview();
    sendButton.disabled = true;
    content.focus();
    status.textContent = "正在提交…";
    try {
      const data = await request(qq ? "/send" : "/execute", qq
        ? { target, content: submitted }
        : { command: submitted });
      status.textContent = qq ? "已加入 QQ 发送队列 · " + data.request_id
        : (data.matched ? `已派发 ${data.matched_count} 个处理器` : "未匹配命令")
          + " · " + data.event_id;
      if (content.value === submitted) { content.value = ""; autosize(); }
    } catch (error) {
      if (!leaving && !signal.aborted) {
        status.textContent = error instanceof TypeError
          ? "连接中断，提交结果待确认。请先核对消息流水，再决定是否重试。"
          : error.message;
      }
    } finally {
      if (!leaving && !signal.aborted) sendButton.disabled = false;
    }
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      window.clearTimeout(refreshTimer);
      refreshVersion++;
    } else {
      refresh();
    }
  }, { signal });
  refresh();
  return () => {
    leaving = true;
    refreshVersion++;
    window.clearTimeout(refreshTimer);
  };
}
