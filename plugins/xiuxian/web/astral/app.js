// 观星：按航道核心的只读快照画星球轨道、当前航段与六段时间线。
import { el, fill } from "../lib/dom.js";
import { TEXT, fillText } from "../lib/text.js";

const EFFECTS = ["修炼效率", "采集效率", "灵气浓度"];
const EARTH = "晓楠星";

export function mount(root, ctx) {
  const shell = root.querySelector("#starRoot");
  let sequence = 0;
  let snapshot = null;
  let timer = 0;
  let refreshing = false;
  let comet = null;
  let cometFrame = 0;
  let cometGeometry = null;

  const pageHead = () => {
    const title = el("div", { class: "star-title" },
      el("h1", { text: "观星" }),
      el("p", { class: "star-sub", text: EARTH + " · 航道" }),
    );
    const refresh = el("button", {
      class: "xn-btn is-small",
      type: "button",
      text: TEXT.astralRefresh,
      attrs: { id: "star-refresh" },
    });
    refresh.addEventListener("click", () => load(true));
    const status = el("span", {
      class: "star-status xn-note",
      attrs: { id: "star-status", role: "status", "aria-live": "polite" },
    });
    return el("header", { class: "star-head" },
      el("p", { class: "star-eyebrow", text: "晓楠修仙 / 观星" }),
      el("div", { class: "star-head-row" }, title, el("div", { class: "star-actions" }, refresh, status)),
      el("p", { class: "star-lede", text: "晓楠星沿固定航道穿行。这里看当前航段、整圈路线与全局影响；数据只读，不改存档。" }),
    );
  };

  function renderLoading() {
    fill(shell, pageHead(), el("section", {
      class: "star-loading",
      attrs: { role: "status", "aria-live": "polite", "aria-busy": "true" },
    }, TEXT.astralLoading));
  }

  function renderError(message) {
    const retry = el("button", { class: "xn-btn is-small", type: "button", text: TEXT.astralRetry });
    retry.addEventListener("click", () => load());
    fill(
      shell,
      pageHead(),
      el("section", { class: "star-error", attrs: { role: "alert" } },
        el("p", { text: fillText(TEXT.astralReadFailed, { message }) }),
        retry,
      ),
    );
  }

  async function load(quiet = false) {
    const ticket = ++sequence;
    if (!quiet) {
      clearInterval(timer);
      renderLoading();
    }
    try {
      const response = await fetch(ctx.path + "/data", {
        credentials: "same-origin",
        headers: { Accept: "application/json" },
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.error || "HTTP " + response.status);
      if (ticket !== sequence) return;
      snapshot = body;
      render(body);
      if (quiet) {
        const status = root.querySelector("#star-status");
        if (status) status.textContent = "已刷新 · " + localTime(body.server_now);
      }
    } catch (error) {
      if (ticket !== sequence) return;
      if (quiet && snapshot) {
        const status = root.querySelector("#star-status");
        if (status) status.textContent = "刷新失败，继续显示上次航道";
      } else {
        renderError(error instanceof Error ? error.message : String(error));
      }
    }
  }

  function render(data) {
    clearInterval(timer);
    cancelAnimationFrame(cometFrame);
    comet = null;
    cometGeometry = null;
    const head = pageHead();
    const phase = data.phase;
    const currentIndex = Number(data.phase_index) || 0;
    const nextName = data.next_phase ? data.next_phase.name : "";
    const remaining = el("strong", { class: "star-remaining-value", text: duration(data.remaining_seconds) });
    const phaseBar = el("i", { class: "star-bar-fill" });
    const cycleBar = el("i", { class: "star-bar-fill" });
    phaseBar.style.width = percent(data.phase_progress);
    cycleBar.style.width = percent(data.cycle_progress);

    const nowPanel = el("section", { class: "star-now", attrs: { "aria-labelledby": "star-now-title" } },
      el("p", { class: "star-kicker", text: TEXT.astralCurrent }),
      el("h2", { class: "star-now-title", attrs: { id: "star-now-title" }, text: phase.name }),
      el("p", { class: "star-now-desc", text: phase.description }),
      el("div", { class: "star-effect-grid" }, ...EFFECTS.map((name) => effectCard(name, phase.effects[name]))),
      el("div", { class: "star-progress" },
        el("div", { class: "star-progress-head" },
          el("span", { text: "本段" }),
          el("span", { text: Math.round(Number(data.phase_progress || 0) * 100) + "%" }),
        ),
        el("div", { class: "star-bar" }, phaseBar),
      ),
      el("div", { class: "star-progress" },
        el("div", { class: "star-progress-head" },
          el("span", { text: fillText(TEXT.astralCycle, { index: Number(data.cycle_index || 0) + 1 }) }),
          el("span", { text: Math.round(Number(data.cycle_progress || 0) * 100) + "%" }),
        ),
        el("div", { class: "star-bar" }, cycleBar),
      ),
      el("div", { class: "star-now-foot" },
        el("div", {},
          el("span", { class: "star-label", text: TEXT.astralRemaining }),
          remaining,
        ),
        el("div", {},
          el("span", { class: "star-label", text: TEXT.astralNext }),
          el("strong", { text: nextName }),
          el("span", { class: "star-muted", text: localTime(data.phase_ends_at) }),
        ),
      ),
      el("div", { class: "star-now-link" },
        el("a", { class: "xn-btn is-small", href: "/world-map", text: TEXT.astralViewMap }),
        el("a", { class: "xn-btn is-small", href: "/info", text: TEXT.astralViewInfo }),
      ),
    );

    const orbit = buildOrbit(data, currentIndex);
    const orbitPanel = el("section", { class: "star-orbit-panel", attrs: { "aria-labelledby": "star-orbit-title" } },
      el("div", { class: "star-panel-head" },
        el("div", {},
          el("p", { class: "star-kicker", text: TEXT.astralRoute }),
          el("h2", { class: "star-panel-title", attrs: { id: "star-orbit-title" }, text: "轨道航线" }),
        ),
        el("span", { class: "star-muted", text: TEXT.astralRouteHint }),
      ),
      orbit,
    );

    const timeline = buildTimeline(data, currentIndex);
    fill(
      shell,
      head,
      el("main", { class: "star-main" }, orbitPanel, nowPanel),
      timeline,
      el("p", { class: "star-note", text: TEXT.astralLoadingHint }),
    );

    const status = root.querySelector("#star-status");
    if (status) status.textContent = "";
    timer = setInterval(tick, 1000);
    tick();
  }

  function tick() {
    if (!snapshot) return;
    const end = Date.parse(snapshot.phase_ends_at);
    if (!Number.isFinite(end)) return;
    const seconds = Math.max(0, Math.floor((end - Date.now()) / 1000));
    const value = root.querySelector(".star-remaining-value");
    if (value) value.textContent = duration(seconds);
    const total = Math.max(1, Number(snapshot.phase.duration_seconds || 1));
    const started = Date.parse(snapshot.phase_started_at);
    const elapsed = Number.isFinite(started) ? Math.max(0, (Date.now() - started) / 1000) : 0;
    const ratio = Math.max(0, Math.min(1, elapsed / total));
    const fillBar = root.querySelector(".star-now .star-bar .star-bar-fill");
    if (fillBar) fillBar.style.width = percent(ratio);
    if (seconds <= 0 && !refreshing) {
      refreshing = true;
      load(true).finally(() => { refreshing = false; });
    }
  }

  function buildOrbit(data, currentIndex) {
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 640 440");
    svg.setAttribute("class", "star-orbit");
    svg.setAttribute("role", "group");
    svg.setAttribute("aria-label", "晓楠星航道轨道图");
    const cx = 320;
    const cy = 220;
    const rx = 205;
    const ry = 105;
    const path = document.createElementNS(NS, "path");
    path.setAttribute("id", "star-orbit-track");
    path.setAttribute("d", "M " + (cx - rx) + " " + cy +
      " a " + rx + " " + ry + " 0 1 0 " + (rx * 2) + " 0" +
      " a " + rx + " " + ry + " 0 1 0 " + (-rx * 2) + " 0");
    path.setAttribute("class", "star-orbit-path");
    svg.append(path);
    if (!reduceMotion()) {
      comet = document.createElementNS(NS, "circle");
      comet.setAttribute("r", "4");
      comet.setAttribute("class", "star-comet");
      cometGeometry = { cx, cy, rx, ry };
      svg.append(comet);
    }
    const planet = document.createElementNS(NS, "circle");
    planet.setAttribute("cx", cx);
    planet.setAttribute("cy", cy);
    planet.setAttribute("r", 38);
    planet.setAttribute("class", "star-planet");
    svg.append(planet);
    const planetText = document.createElementNS(NS, "text");
    planetText.setAttribute("x", cx);
    planetText.setAttribute("y", cy + 5);
    planetText.setAttribute("class", "star-planet-text");
    planetText.textContent = EARTH;
    svg.append(planetText);

    data.phases.forEach((phase, index) => {
      const angle = -Math.PI / 2 + (Math.PI * 2 * index) / data.phases.length;
      const x = cx + rx * Math.cos(angle);
      const y = cy + ry * Math.sin(angle);
      const lx = cx + (rx + 46) * Math.cos(angle);
      const ly = cy + (ry + 38) * Math.sin(angle) + 4;
      const group = document.createElementNS(NS, "g");
      group.setAttribute("class", "star-node" + (index === currentIndex ? " is-current" : ""));
      group.setAttribute("tabindex", "0");
      group.setAttribute("role", "button");
      group.setAttribute("aria-label", (index === currentIndex ? "当前航段 " : "") + phase.name);
      if (index === currentIndex) group.setAttribute("aria-current", "step");
      const dot = document.createElementNS(NS, "circle");
      dot.setAttribute("cx", x);
      dot.setAttribute("cy", y);
      dot.setAttribute("r", index === currentIndex ? 11 : 7);
      dot.setAttribute("class", "star-node-dot");
      const halo = document.createElementNS(NS, "circle");
      halo.setAttribute("cx", x);
      halo.setAttribute("cy", y);
      halo.setAttribute("r", index === currentIndex ? 20 : 13);
      halo.setAttribute("class", "star-node-halo");
      if (index === currentIndex && !reduceMotion()) {
        const pulse = document.createElementNS(NS, "circle");
        pulse.setAttribute("cx", x);
        pulse.setAttribute("cy", y);
        pulse.setAttribute("r", "20");
        pulse.setAttribute("class", "star-node-pulse");
        group.append(pulse);
      }
      const label = document.createElementNS(NS, "text");
      label.setAttribute("x", lx);
      label.setAttribute("y", ly);
      label.setAttribute("class", "star-node-label");
      label.textContent = String(index + 1).padStart(2, "0") + " " + phase.name;
      group.append(halo, dot, label);
      group.addEventListener("click", () => focusStep(index));
      group.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          focusStep(index);
        }
      });
      svg.append(group);
    });
    animateComet();
    return svg;
  }

  function animateComet() {
    cancelAnimationFrame(cometFrame);
    if (!comet || !cometGeometry || reduceMotion()) return;
    const { cx, cy, rx, ry } = cometGeometry;
    const started = performance.now();
    const run = (now) => {
      const ratio = ((now - started) % 26000) / 26000;
      const angle = -Math.PI / 2 + Math.PI * 2 * ratio;
      comet.setAttribute("cx", cx + rx * Math.cos(angle));
      comet.setAttribute("cy", cy + ry * Math.sin(angle));
      cometFrame = requestAnimationFrame(run);
    };
    cometFrame = requestAnimationFrame(run);
  }

  function focusStep(index) {
    const target = root.querySelector("#star-phase-" + index);
    if (!target) return;
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: "center", behavior: reduceMotion() ? "auto" : "smooth" });
  }

  function buildTimeline(data, currentIndex) {
    const list = el("ol", { class: "star-timeline-list" });
    const cycleStart = Date.parse(data.cycle_started_at);
    data.phases.forEach((phase, index) => {
      const start = Number.isFinite(cycleStart) ? new Date(cycleStart + Number(phase.start_offset) * 1000) : null;
      const end = Number.isFinite(cycleStart) ? new Date(cycleStart + Number(phase.end_offset) * 1000) : null;
      const current = index === currentIndex;
      const item = el("li", {
        class: "star-step" + (current ? " is-current" : ""),
        attrs: { id: "star-phase-" + index, tabindex: "-1" },
      },
        el("div", { class: "star-step-top" },
          el("span", { class: "star-step-index", text: fillText(TEXT.astralPhase, { index: index + 1 }) }),
          current ? el("span", { class: "star-step-badge", text: TEXT.astralCurrent }) : null,
        ),
        el("h3", { text: phase.name }),
        el("p", { class: "star-step-desc", text: phase.description }),
        el("p", { class: "star-step-time", text: start && end ? localTime(start.toISOString()) + " → " + localTime(end.toISOString()) : "" }),
        el("p", { class: "star-step-effects", text: EFFECTS.map((name) => name + " ×" + number(phase.effects[name])).join(" · ") }),
      );
      list.append(item);
    });
    return el("section", { class: "star-timeline", attrs: { "aria-labelledby": "star-timeline-title" } },
      el("div", { class: "star-panel-head" },
        el("div", {},
          el("p", { class: "star-kicker", text: TEXT.astralRoute }),
          el("h2", { class: "star-panel-title", attrs: { id: "star-timeline-title" }, text: "整圈时间线" }),
        ),
        el("span", { class: "star-muted", text: TEXT.astralLocalTime }),
      ),
      list,
    );
  }

  function effectCard(name, value) {
    const numberValue = Number(value);
    const delta = Math.round((numberValue - 1) * 100);
    return el("div", { class: "star-effect" },
      el("span", { class: "star-effect-name", text: name }),
      el("strong", { class: "star-effect-value", text: "×" + number(numberValue) }),
      el("span", { class: "star-effect-delta " + (delta >= 0 ? "is-up" : "is-down"), text: (delta >= 0 ? "+" : "") + delta + "%" }),
    );
  }

  function percent(value) {
    return Math.max(0, Math.min(100, Number(value || 0) * 100)).toFixed(1) + "%";
  }

  function number(value) {
    return Number(value || 0).toFixed(2);
  }

  function duration(seconds) {
    const total = Math.max(0, Math.floor(Number(seconds) || 0));
    if (total <= 0) return TEXT.astralSoon;
    const days = Math.floor(total / 86400);
    const hours = Math.floor((total % 86400) / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    if (days) return days + "天" + hours + "小时";
    if (hours) return hours + "小时" + minutes + "分";
    return Math.max(1, minutes) + "分";
  }

  function localTime(iso) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleString("zh-CN", {
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  }

  function reduceMotion() {
    return Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  load();
}
