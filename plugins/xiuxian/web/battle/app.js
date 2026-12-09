// 战报动画回放（基础版）：只做回放，不含粒子特效（特效后续再加）。
// 布局参考电影化三栏（顶部 HUD + 左阵盘/中战场/右敌方 + 底部时间轴）。
// 数据消费现有 game.battle_animation v1 载荷，连锁窗口与速度窗口沿用战报语义。
import { TEXT } from "../lib/text.js";

export function mount(root, ctx) {
  const report = root.matches && root.matches("#reportRoot") ? root : root.querySelector("#reportRoot");

  const state = {
    payload: null,
    units: new Map(),        // id -> unit
    formations: new Map(),   // id -> formation
    unitState: {},           // id -> {max, health, soul, spirit, statuses}
    env: null,
    playing: false,
    speed: 1,
    clock: 0,
    cursor: 0,
    end: 1,
    chain: [],               // 连锁抽屉当前窗口内容
    lastTs: 0,
    raf: null,
  };

  const labels = () => (state.payload && state.payload.labels) || { results: {}, resources: {} };

  function make(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  const num = (v) => {
    const n = Number(v);
    return Number.isFinite(n) ? String(Math.round(n * 100) / 100) : "0";
  };
  const fmtTime = (ms) => {
    const s = Math.max(0, Math.floor(ms / 1000));
    return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
  };

  // 元素缓存
  let ui = {};

  function showError(error) {
    report.textContent = "";
    const box = make("section", "error-state");
    box.appendChild(make("p", "", TEXT.battleReadFailed + error.message));
    box.appendChild(make("p", "", TEXT.battleRetry));
    report.appendChild(box);
  }

  function mountPayload(payload) {
    if (!payload || payload.schema !== "game.battle_animation" || payload.version !== 1) {
      throw new Error(TEXT.battleVersionMismatch);
    }
    state.payload = payload;
    state.units = new Map(payload.units.map((u) => [u.id, u]));
    state.formations = new Map((payload.formations || []).map((f) => [f.id, f]));
    state.env = payload.environment || null;
    state.end = Math.max(1000, Number(payload.battle.duration) || 1000);
    renderShell();
    reset();
    const seekValue = Number(ctx.params.get("seek"));
    if (Number.isFinite(seekValue) && seekValue > 0) seek(seekValue);
    if (ctx.params.get("play") === "1") play();
  }

  async function boot() {
    if (window.__BATTLE_ANIMATION__) {
      try { mountPayload(window.__BATTLE_ANIMATION__); } catch (error) { showError(error); }
      return;
    }
    try {
      const response = await fetch(ctx.path + "/data?view=animation", {
        cache: "no-store",
        headers: { Accept: "application/json" },
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(typeof body?.detail === "string" ? body.detail : "HTTP " + response.status);
      }
      mountPayload(await response.json());
    } catch (error) {
      showError(error);
    }
  }

  // ── 外壳 ──
  function renderShell() {
    report.textContent = "";
    report.setAttribute("aria-busy", "false");
    report.classList.add("is-animation");

    // 顶部 HUD：标题只透传核心 headline；大阵容压成「N 对 N」
    const hud = make("header", "hud");
    const hudLeft = make("div", "hud-left");
    const b = state.payload.battle;
    const leftCount = state.payload.units.filter((u) => u.side === "left").length;
    const rightCount = state.payload.units.filter((u) => u.side === "right").length;
    const titleText = leftCount + rightCount > 4
      ? leftCount + " 对 " + rightCount
      : (b.title || TEXT.battleDefaultTitle);
    const h1 = make("h1", "", titleText);
    const sub = make("span", "sub");
    const resultText = labels().results[b.result] || "";
    if (resultText) sub.appendChild(make("b", "", resultText));
    if (b.actions) {
      if (sub.firstChild) sub.appendChild(document.createTextNode(" · "));
      sub.appendChild(document.createTextNode(b.actions + " 次行动"));
    }
    hudLeft.appendChild(h1);
    hudLeft.appendChild(sub);

    const ctrl = make("div", "ctrl");
    const btnPlay = make("button", "btn primary", TEXT.battlePlay);
    const btnStep = make("button", "btn", TEXT.battleStep);
    const btnReset = make("button", "btn", TEXT.battleReset);
    const speeds = make("div", "speeds");
    [0.5, 1, 2, 4].forEach((s, i) => {
      const sb = make("button", i === 1 ? "on" : "", s + "×");
      sb.dataset.s = String(s);
      speeds.appendChild(sb);
    });
    ctrl.appendChild(btnPlay);
    ctrl.appendChild(btnStep);
    ctrl.appendChild(btnReset);
    ctrl.appendChild(speeds);
    hud.appendChild(hudLeft);
    hud.appendChild(ctrl);
    report.appendChild(hud);

    // 三栏
    const arena = make("main", "arena");
    const teamLeft = make("section", "team-left");
    const center = make("section", "center");
    const teamRight = make("section", "team-right");

    // 中：当前招式 + 连锁抽屉
    const centerTop = make("div", "center-top");
    const skillBlock = make("div", "skill-block");
    skillBlock.appendChild(make("div", "box-label", TEXT.battleCurrentSkill));
    const skillName = make("div", "skill-name dim", "—");
    skillBlock.appendChild(skillName);
    centerTop.appendChild(skillBlock);

    const chainsBox = make("div", "chains-box");
    chainsBox.appendChild(make("div", "box-label", TEXT.battleLinkChain));
    const chains = make("div", "chains");
    chains.appendChild(make("span", "chains-empty", "—"));
    chainsBox.appendChild(chains);
    centerTop.appendChild(chainsBox);
    center.appendChild(centerTop);

    // 速度轴
    const speedAxis = make("div", "speed-axis");
    speedAxis.appendChild(make("div", "box-label", TEXT.battleSpeedAxis));
    const speedTrack = make("div", "speed-track");
    speedAxis.appendChild(speedTrack);
    center.appendChild(speedAxis);

    // 战场中心（回合大数字）
    const battlefield = make("div", "battlefield");
    const turnMark = make("div", "turn-mark", "第 1 回合");
    battlefield.appendChild(turnMark);
    center.appendChild(battlefield);

    // 战报记录
    const logPanel = make("div", "log-panel");
    logPanel.appendChild(make("div", "box-label", TEXT.battleLog));
    const log = make("div", "log");
    logPanel.appendChild(log);
    center.appendChild(logPanel);

    arena.appendChild(teamLeft);
    arena.appendChild(center);
    arena.appendChild(teamRight);
    report.appendChild(arena);

    // 底部时间轴
    const timeline = make("footer", "timeline");
    const tNow = make("span", "tl-time");
    const tEnd = make("span", "tl-time");
    const tlTrack = make("div", "tl-track");
    const seek = document.createElement("input");
    seek.type = "range";
    seek.min = "0";
    seek.max = String(Math.max(1, Math.round(state.end)));
    seek.step = "1";
    seek.value = "0";
    tlTrack.appendChild(seek);
    const tPct = make("span", "tl-time", "0%");
    timeline.appendChild(tNow);
    timeline.appendChild(make("span", "tl-time", "/"));
    timeline.appendChild(tEnd);
    timeline.appendChild(tlTrack);
    timeline.appendChild(tPct);
    report.appendChild(timeline);

    ui = {
      btnPlay, btnStep, btnReset, speeds, skillName, chains, speedTrack,
      turnMark, log, tNow, tEnd, seek, tPct, teamLeft, teamRight,
    };

    buildTeams();

    // 事件绑定
    btnPlay.addEventListener("click", () => (state.playing ? pause() : play()));
    btnStep.addEventListener("click", step);
    btnReset.addEventListener("click", () => reset());
    speeds.addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      state.speed = parseFloat(b.dataset.s);
      speeds.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
    });
    seek.addEventListener("input", (e) => seek(Number(e.target.value)));
  }

  // ── 建阵盘 ──
  function makeUnitEl(u) {
    const el = make("div", "unit");
    el.dataset.id = u.id;
    // 头像占位用名字首字（avatar_text 在玩家侧是 QQ 首字，测试数据为 "0"，观感差）
    const avatar = make("div", "avatar", (u.name || "?").charAt(0));
    const info = make("div", "u-info");
    const name = make("div", "u-name");
    name.appendChild(document.createTextNode(u.name || "?"));
    name.appendChild(make("small", "", "Lv." + (u.level || "?")));
    info.appendChild(name);
    const bars = make("div", "bars");
    const kinds = ["health", "soul", "spirit", "shield"];
    kinds.forEach((k) => {
      const bar = make("div", "bar " + k);
      bar.appendChild(document.createElement("i"));
      bars.appendChild(bar);
    });
    info.appendChild(bars);
    info.appendChild(make("div", "badges"));
    el.appendChild(avatar);
    el.appendChild(info);
    return el;
  }

  function makeBossEl(u) {
    const el = make("div", "boss-card");
    el.dataset.id = u.id;
    el.appendChild(make("div", "boss-avatar", (u.name || "?").charAt(0)));
    el.appendChild(make("div", "boss-name", u.name || "?"));
    el.appendChild(make("div", "boss-lv", "Lv." + (u.level || "?")));
    const bars = make("div", "boss-bars");
    ["health", "soul", "spirit", "shield"].forEach((k) => {
      const bar = make("div", "bar " + k);
      bar.appendChild(document.createElement("i"));
      bars.appendChild(bar);
    });
    el.appendChild(bars);
    el.appendChild(make("div", "boss-badges"));
    return el;
  }

  function buildTeams() {
    ui.teamLeft.textContent = "";
    ui.teamRight.textContent = "";

    const groups = new Map();
    state.payload.units.forEach((u) => {
      if (u.side !== "left") return;
      const g = u.group || "散修";
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g).push(u);
    });

    groups.forEach((units, gname) => {
      const f = state.payload.formations.find((x) => x.owner_group === gname);
      const gEl = make("div", "group");
      gEl.dataset.group = gname;
      const tag = make("div", "group-tag");
      tag.appendChild(make("span", "g-name", f ? f.name : "散修"));
      tag.appendChild(make("span", "g-meta", f ? (f.grade || "") + " · " + (f.nodes || 0) + "节点" : "—"));
      gEl.appendChild(tag);
      const body = make("div", "group-body");
      units.forEach((u) => body.appendChild(makeUnitEl(u)));
      gEl.appendChild(body);
      ui.teamLeft.appendChild(gEl);
    });

    state.payload.units.forEach((u) => {
      if (u.side === "right") ui.teamRight.appendChild(makeBossEl(u));
    });
  }

  // ── 世界状态 ──
  function resetWorld() {
    state.unitState = {};
    state.payload.units.forEach((u) => {
      const st = u.start || u.max || {};
      state.unitState[u.id] = {
        max: Object.assign({}, u.max),
        health: st.health, soul: st.soul, spirit: st.spirit, shield: st.shield,
        statuses: [],
      };
    });
    state.clock = 0;
    state.cursor = 0;
    state.chain = [];
    renderAll();
    renderChains();
    renderSpeed([]);
    setSkill(null);
    ui.turnMark.textContent = "第 1 回合";
    ui.log.textContent = "";
  }

  function reset() {
    pause();
    resetWorld();
    updateSeekUI();
    ui.btnPlay.textContent = TEXT.battlePlay;
  }

  // ── 渲染 ──
  function unitEl(id) {
    return report.querySelector('.unit[data-id="' + CSS.escape(id) + '"]') ||
      report.querySelector('.boss-card[data-id="' + CSS.escape(id) + '"]');
  }

  function renderAll() {
    state.payload.units.forEach((u) => { renderBars(u.id); renderBadges(u.id); });
  }

  function renderBars(id) {
    const u = state.unitState[id];
    const el = unitEl(id);
    if (!u || !el) return;
    ["health", "soul", "spirit", "shield"].forEach((k) => {
      const bar = el.querySelector(".bar." + k);
      if (!bar) return;
      const max = (u.max && u.max[k]) || 1;
      const pct = Math.max(0, Math.min(100, ((u[k] || 0) / max) * 100));
      bar.querySelector("i").style.width = pct + "%";
    });
  }

  function renderBadges(id) {
    const u = state.unitState[id];
    const el = unitEl(id);
    if (!u || !el) return;
    const box = el.querySelector(".badges") || el.querySelector(".boss-badges");
    if (!box) return;
    box.textContent = "";
    u.statuses.forEach((s) => {
      // 状态分类直接透传核心 category（正面/负面/控制），不做前端映射
      const b = make("span", "badge", s.name + (s.stacks > 1 ? "×" + s.stacks : ""));
      if (s.category) b.dataset.category = s.category;
      box.appendChild(b);
    });
  }

  function renderChains() {
    if (!state.chain.length) {
      ui.chains.textContent = "";
      ui.chains.appendChild(make("span", "chains-empty", "—"));
      return;
    }
    ui.chains.textContent = "";
    state.chain.forEach((c) => {
      const item = make("div", "chain-item " + (c.cls || ""));
      if (c.window) item.classList.add("chain-window");
      item.textContent = c.text;
      ui.chains.appendChild(item);
    });
  }

  function renderSpeed(queue) {
    ui.speedTrack.textContent = "";
    if (!queue || !queue.length) {
      ui.speedTrack.appendChild(make("span", "chains-empty", "—"));
      return;
    }
    queue.forEach((q, i) => {
      const name = state.units.get(q.id)?.name || q.id;
      const chip = make("span", "speed-chip" + (i === 0 ? " next" : ""), name);
      ui.speedTrack.appendChild(chip);
    });
  }

  function setSkill(name) {
    if (name) {
      ui.skillName.textContent = name;
      ui.skillName.classList.remove("dim");
    } else {
      ui.skillName.textContent = "—";
      ui.skillName.classList.add("dim");
    }
  }

  function focusUnit(id) {
    const el = unitEl(id);
    if (!el) return;
    el.classList.add("focus");
    setTimeout(() => el.classList.remove("focus"), 800);
  }

  function updateSeekUI() {
    ui.seek.value = String(Math.round(state.clock));
    ui.tNow.textContent = fmtTime(state.clock);
    ui.tEnd.textContent = fmtTime(state.end);
    ui.tPct.textContent = state.end ? Math.round((state.clock / state.end) * 100) + "%" : "0%";
  }

  function log(type, text, tMs, kind) {
    if (!text) return;
    const line = make("div", "log-line " + type);
    line.appendChild(make("span", "log-t", fmtTime(tMs == null ? state.clock : tMs)));
    if (kind) line.appendChild(make("span", "log-tag", kind));
    line.appendChild(make("span", "log-tx", text));
    ui.log.appendChild(line);
    while (ui.log.children.length > 200) ui.log.removeChild(ui.log.firstChild);
    ui.log.scrollTop = ui.log.scrollHeight;
  }

  // ── 事件应用 ──
  function applyEvent(ev) {
    const t = ev.t;
    switch (ev.type) {
      case "battle_start":
        log("sys", ev.text || "开战", t, ev.kind);
        break;
      case "battle_end":
        log("sys", ev.text || "战斗结束", t, ev.kind);
        break;
      case "turn_start":
        log("turn", ev.text || "第 " + ev.turn + " 回合", t, ev.kind);
        if (ev.turn) ui.turnMark.textContent = "第 " + ev.turn + " 回合";
        if (ev.actor) focusUnit(ev.actor);
        state.chain = [];
        renderChains();
        renderSpeed(ev.queue || []);
        break;
      case "action": {
        log("action", ev.text || (ev.skill || "行动"), t, ev.kind);
        setSkill(ev.skill || "—");
        if (ev.actor) focusUnit(ev.actor);
        if (ev.skill) {
          state.chain.push({ text: "主动 · " + ev.skill, cls: "", window: false });
          renderChains();
        }
        break;
      }
      case "reaction": {
        const isEvt = ev.ability_kind === "应式";
        log("reaction", ev.text || (ev.skill || "发动"), t, ev.kind);
        if (ev.source) focusUnit(ev.source);
        if (ev.skill) {
          // 连锁窗口：有父窗口则叠放缩进，否则顶格
          const hasParent = ev.parent_chain_window_id && ev.parent_chain_window_id !== "";
          state.chain.push({
            text: (isEvt ? "应式" : "应对") + " · " + ev.skill,
            cls: isEvt ? "evt" : "react",
            window: hasParent,
          });
          renderChains();
        }
        break;
      }
      case "damage": {
        const u = state.unitState[ev.target];
        if (u && ev.resource in u && typeof ev.after === "number") {
          u[ev.resource] = ev.after;
          renderBars(ev.target);
        }
        log("damage", ev.text || (ev.value + " 点伤害"), t, ev.kind);
        break;
      }
      case "heal":
      case "shield":
      case "revive": {
        const u = state.unitState[ev.target];
        if (u && ev.resource in u && typeof ev.after === "number") {
          u[ev.resource] = ev.after;
          renderBars(ev.target);
        }
        log("status", ev.text, t, ev.kind);
        break;
      }
      case "status_add": {
        const u = state.unitState[ev.target];
        if (u) {
          const exist = u.statuses.find((s) => s.name === ev.name);
          if (exist) {
            exist.stacks = ev.stacks != null ? ev.stacks : exist.stacks + 1;
            exist.duration = ev.duration != null ? ev.duration : exist.duration;
          } else {
            u.statuses.push({ name: ev.name, category: ev.category, stacks: ev.stacks || 1, duration: ev.duration || 0 });
          }
          renderBadges(ev.target);
        }
        log("status", ev.text, t, ev.kind);
        break;
      }
      case "status_remove": {
        const u = state.unitState[ev.target];
        if (u) {
          u.statuses = u.statuses.filter((s) => s.name !== ev.name);
          renderBadges(ev.target);
        }
        log("status", ev.text, t, ev.kind);
        break;
      }
      case "status_sync": {
        const u = state.unitState[ev.target];
        if (u && Array.isArray(ev.statuses_after)) {
          u.statuses = ev.statuses_after.map((s) => ({
            name: s.name, category: s.category, stacks: s.stacks || 1, duration: s.duration || 0,
          }));
          renderBadges(ev.target);
        }
        break;
      }
      case "unit_down": {
        const el = unitEl(ev.target);
        if (el) el.classList.add("down");
        log("status", ev.text, t, ev.kind);
        break;
      }
      case "formation_cast": {
        log("formation_cast", ev.text, t, ev.kind);
        const f = state.formations.get(ev.formation);
        if (f) {
          const gEl = report.querySelector('.group[data-group="' + CSS.escape(f.owner_group) + '"]');
          if (gEl) gEl.classList.add("active");
        }
        break;
      }
      case "formation_turn":
      case "formation_impact":
      case "formation_break":
        log("formation_cast", ev.text, t, ev.kind);
        break;
      case "environment_charge":
      case "environment_stage":
        log("notice", ev.text, t, ev.kind);
        break;
      case "resource_limits":
      case "notice":
      case "resource":
        log("notice", ev.text, t, ev.kind);
        break;
      default:
        if (ev.text) log("notice", ev.text, t, ev.kind);
    }
  }

  function advanceTo(t) {
    const events = state.payload.events;
    while (state.cursor < events.length && events[state.cursor].t <= t) {
      applyEvent(events[state.cursor]);
      state.cursor++;
    }
  }

  // ── 播放控制 ──
  function loop(ts) {
    if (!state.playing) { state.raf = null; return; }
    const dt = state.lastTs ? ts - state.lastTs : 0;
    state.lastTs = ts;
    state.clock += dt * state.speed;
    if (state.clock >= state.end) {
      state.clock = state.end;
      advanceTo(state.end);
      updateSeekUI();
      pause();
      ui.btnPlay.textContent = TEXT.battleReplay;
      return;
    }
    advanceTo(state.clock);
    updateSeekUI();
    state.raf = requestAnimationFrame(loop);
  }

  function play() {
    if (state.clock >= state.end) reset();
    state.playing = true;
    state.lastTs = 0;
    state.raf = requestAnimationFrame(loop);
    ui.btnPlay.textContent = TEXT.battlePause;
  }

  function pause() {
    state.playing = false;
    if (state.raf) cancelAnimationFrame(state.raf);
    state.raf = null;
    if (state.clock < state.end) ui.btnPlay.textContent = TEXT.battlePlay;
  }

  function seek(t) {
    pause();
    resetWorld();
    state.clock = Math.min(Math.max(t, 0), state.end);
    advanceTo(state.clock);
    updateSeekUI();
  }

  function step() {
    pause();
    const events = state.payload.events;
    if (state.cursor >= events.length) return;
    const next = events[state.cursor];
    state.clock = next.t;
    advanceTo(state.clock);
    updateSeekUI();
  }

  boot();
}
