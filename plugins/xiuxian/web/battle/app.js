// 战报：文本与动画两种看法，共用一份 game.battle_animation 载荷。
// 动画模式为「斗法擂台·电影化」：中央纵深战场 + 左侧星铁式行动条 +
// 顶部固定主行动链头与响应记录 + 底部电影时间轴。
import { TEXT, fillText } from "../lib/text.js";
import * as Fx from "./fx.js";
import { createParticleField } from "./particles.js";
export function mount(root, ctx) {
  const report = root.querySelector("#reportRoot");
  const initialMode = ctx.params.get("mode") === "animation" ? "animation" : "text";
  const state = { mode: initialMode, payload: null, playing: false, speed: 1, t: 0, duration: 1, frame: 0, last: 0, cursor: 0, units: new Map(), formations: new Map(), env: null, floatStacks: new Map(), rayQueue: [], rayTimer: 0, chainHead: null, responseTurn: null, responses: [], actionQueue: [], actionActor: "", hudDirty: false };
  // 胜负、资源与动作的名称都来自载荷 labels（战报.json），页面不写死。
  const labels = () => (state.payload && state.payload.labels) || { results: {}, actions: {}, resources: {} };
  const resultLabel = (side) => labels().results[side] || labels().results.draw || "";

  function make(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  const numberFormat = new Intl.NumberFormat("en", {
    useGrouping: false, maximumFractionDigits: 2, roundingMode: "halfExpand",
  });

  function num(value) {
    const n = Number(value);
    return Number.isFinite(n) ? numberFormat.format(n === 0 ? 0 : n) : "0";
  }
  function sec(value) { return (Number(value || 0) / 1000).toFixed(1) + "s"; }
  function ratio(value) {
    const n = Number(value) || 0;
    return Math.max(0, Math.min(100, n * 100));
  }
  function unitById(id) { return state.unitIndex.get(id); }
  function formationById(id) { return state.formationIndex.get(id); }
  function resourceLabel(key) { return labels().resources[key] || key; }

  function icon(name) {
    const paths = {
      play: '<path d="M8 5v14l11-7z"/>',
      pause: '<path d="M6 5h4v14H6zM14 5h4v14h-4z"/>',
      replay: '<path d="M12 5V2L7 6l5 4V7a5 5 0 1 1-4.9 6H5a7 7 0 1 0 7-8z"/>'
    };
    return '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">' + (paths[name] || paths.play) + '</svg>';
  }

  function iconButton(name, label) {
    const button = make("button", "icon-button");
    button.type = "button";
    button.innerHTML = icon(name);
    button.setAttribute("aria-label", label);
    button.title = label;
    return button;
  }

  function setPlayIcon(playing) {
    if (!state.ui || !state.ui.play) return;
    state.ui.play.innerHTML = icon(playing ? "pause" : "play");
    state.ui.play.setAttribute("aria-label", playing ? TEXT.battlePause : TEXT.battlePlay);
    state.ui.play.title = playing ? TEXT.battlePause : TEXT.battlePlay;
  }

  function showLoadError(error) {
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
    state.mainActions = new Map(payload.events.filter(event => event.type === "action" && event.main_action)
      .map(event => [event.turn, event]));
    state.unitIndex = new Map(payload.units.map(unit => [unit.id, unit]));
    state.formationIndex = new Map(payload.formations.map(formation => [formation.id, formation]));
    state.duration = Math.max(1000, Number(payload.battle.duration) || 1000);
    renderShell();
    if (state.mode === "animation") {
      const seekValue = Number(ctx.params.get("seek"));
      if (Number.isFinite(seekValue) && seekValue > 0) seek(seekValue);
      if (ctx.params.get("play") === "1") playLoop();
    }
  }

  async function boot() {
    if (window.__BATTLE_ANIMATION__) {
      try { mountPayload(window.__BATTLE_ANIMATION__); } catch (error) { showLoadError(error); }
      return;
    }
    try {
      const base = ctx.path;
      const response = await fetch(base + "/data?view=animation", { cache: "no-store", headers: { Accept: "application/json" } });
      if (!response.ok) {
        const body = await response.json().catch(function () { return null; });
        const detail = response.status === 400 || response.status === 404 ? body?.detail : null;
        throw new Error(typeof detail === "string" ? detail : "HTTP " + response.status);
      }
      mountPayload(await response.json());
    } catch (error) {
      showLoadError(error);
    }
  }

  function renderShell() {
    report.textContent = "";
    report.setAttribute("aria-busy", "false");
    const header = make("header", "report-header");
    const title = make("div", "report-title");
    title.appendChild(make("h1", "", state.payload.battle.title || TEXT.battleDefaultTitle));
    const sub = make("p", "report-sub");
    sub.appendChild(make("span", "", TEXT.battleScene));
    sub.lastChild.appendChild(make("b", "", state.payload.battle.scene || TEXT.battleUnknown));
    sub.appendChild(make("span", "", TEXT.battleResult));
    sub.lastChild.appendChild(make("b", "", resultLabel(state.payload.battle.result)));
    sub.appendChild(make("span", "", TEXT.battleActions));
    sub.lastChild.appendChild(make("b", "", String(state.payload.battle.actions || 0)));
    title.appendChild(sub);
    header.appendChild(title);
    const modes = make("div", "mode-switch");
    [[ "text", TEXT.battleText ], [ "animation", TEXT.battleAnimation ]].forEach(function (row) {
      const button = make("button", "", row[1]);
      button.type = "button";
      button.setAttribute("aria-pressed", String(state.mode === row[0]));
      button.addEventListener("click", function () { setMode(row[0]); });
      modes.appendChild(button);
    });
    header.appendChild(modes);
    report.appendChild(header);
    const main = make("main", "report-main");
    main.id = "reportMain";
    report.appendChild(main);
    renderMode();
  }

  function setMode(mode) {
    if (state.mode === mode) return;
    state.mode = mode;
    const buttons = report.querySelectorAll(".mode-switch button");
    buttons.forEach(function (button, index) {
      button.setAttribute("aria-pressed", String((index === 0 ? "text" : "animation") === mode));
    });
    renderMode();
  }

  function renderMode() {
    const main = report.querySelector("#reportMain");
    if (!main) return;
    main.textContent = "";
    report.classList.toggle("is-animation", state.mode === "animation");
    if (state.mode === "text") {
      pause();
      if (state.rayTimer) clearTimeout(state.rayTimer);
      state.rayTimer = 0;
      state.rayQueue.length = 0;
      if (state.ui && state.ui.particles) state.ui.particles.stop();
      state.ui = null;
      main.appendChild(renderText());
    } else {
      main.appendChild(renderAnimation());
    }
  }

  function renderText() {
    const wrap = make("section", "text-report");
    if (!state.payload.events.length) {
      wrap.appendChild(make("p", "text-empty", TEXT.battleEmpty));
      return wrap;
    }
    const events = state.payload.events.filter(event => event.type !== "status_sync");
    const pageSize = 250;
    let cursor = 0;
    let lastTurn = null;
    const more = make("button", "text-more", TEXT.battleLoadMore);
    more.type = "button";
    function appendPage() {
      const end = Math.min(cursor + pageSize, events.length);
      const fragment = document.createDocumentFragment();
      for (; cursor < end; cursor += 1) {
        const event = events[cursor];
        if (event.turn !== lastTurn) {
          lastTurn = event.turn;
          fragment.appendChild(make("h2", "text-turn", event.turn ? fillText(TEXT.battleTurn, { turn: event.turn }) : TEXT.battleOpening));
        }
        const line = make("div", "text-line");
        line.appendChild(make("span", "text-time", sec(event.t)));
        const body = make("div", "text-body type-" + eventStyle(event));
        body.appendChild(formatText(event));
        line.appendChild(body);
        fragment.appendChild(line);
      }
      wrap.insertBefore(fragment, more);
      more.textContent = cursor < events.length ? fillText(TEXT.battleLoadMoreProgress, { shown: cursor, total: events.length }) : TEXT.battleAllExpanded;
      more.disabled = cursor >= events.length;
      more.classList.toggle("is-done", cursor >= events.length);
    }
    more.addEventListener("click", appendPage);
    wrap.appendChild(more);
    appendPage();
    return wrap;
  }

  function eventStyle(event) {
    if (event.type === "damage") return event.resource === "soul" ? "soul" : "damage";
    if (event.type === "heal" || event.type === "revive") return "heal";
    if (event.type === "shield") return "shield";
    if (event.type === "status_add" || event.type === "status_remove" || event.type === "status_stack") return event.category === "控制" ? "control" : event.category === "负面" ? "debuff" : event.category === "正面" ? "buff" : "status";
    if (event.type === "miss") return "miss";
    if (event.type === "unit_down") return "down";
    if (event.type === "formation_cast" || event.type === "formation_turn" || event.type === "formation_impact" || event.type === "formation_break") return "formation";
    if (event.type === "environment_charge" || event.type === "environment_stage") return "environment";
    if (event.type === "action" || event.type === "turn_start") return "action";
    return "system";
  }

  function formatText(event) {
    const frag = document.createDocumentFragment();
    frag.append(document.createTextNode(event.text || event.kind || event.type));
    // 前瞻跟随自然行动开始，不挂到追击或响应内施法。
    if (event.type === "turn_start" && event.queue.length) {
      const names = event.queue.slice(0, 4).map(function (entry) {
        const unit = state.unitIndex.get(entry.id);
        return unit ? unit.name : entry.id;
      });
      const queue = make("span", "text-queue", " → " + names.join(" → "));
      frag.appendChild(queue);
    }
    // 连锁：reaction 事件附极版标记（挂起/封链），区分四种响应能力。
    if (event.type === "reaction") {
      const marks = [];
      if (event.extreme) marks.push("极");
      if (event.deferred) marks.push("挂起");
      if (event.sealed) marks.push("封链");
      if (marks.length) frag.appendChild(make("span", "text-reaction-mark", " [" + marks.join("/") + "]"));
    }
    return frag;
  }

  function renderAnimation() {
    const wrap = make("section", "animation");

    // 主行动与响应记录分槽；响应记录不等于待结算的链栈。
    const chain = make("div", "chain");
    const chainBar = make("div", "chain-bar");
    const chainHead = make("div", "chain-head");
    chainHead.appendChild(make("span", "chain-title", TEXT.battleLinkChain));
    const chainCount = make("span", "chain-count", "0 条响应");
    chainHead.appendChild(chainCount);
    chainBar.appendChild(chainHead);
    const chainAnchor = make("div", "chain-anchor");
    chainBar.appendChild(chainAnchor);
    const chainList = make("div", "chain-list");
    chainList.tabIndex = 0;
    chainList.setAttribute("aria-label", "当前连锁窗口");
    chainBar.appendChild(chainList);
    chain.appendChild(chainBar);

    // ═══ 中部：左侧行动条 + 中央纵深擂台 ═══
    const arena = make("div", "arena");
    // 左侧星铁式行动条：竖排「接下来谁先动」，队首（下一位行动者）在顶，
    // 每格带头像 + 名字 + 速度进度，行动者高亮上移。
    const track = make("div", "action-track");
    const trackHead = make("div", "action-track-head");
    trackHead.appendChild(make("span", "", TEXT.battleActionOrder));
    track.appendChild(trackHead);
    const trackList = make("div", "action-track-list");
    track.appendChild(trackList);

    // 中央擂台
    const stage = make("div", "battle-stage");
    stage.id = "battleStage";

    const env = make("div", "env-layer");
    env.id = "envLayer";
    const envLine = make("div", "env-line");
    envLine.appendChild(make("span", "env-name", state.payload.environment ? state.payload.environment.name : TEXT.battleNoEnv));
    const envBar = make("div", "env-bar");
    envBar.appendChild(make("i"));
    envLine.appendChild(envBar);
    envLine.appendChild(make("span", "env-stage", state.payload.environment ? state.payload.environment.stage : ""));
    const legend = make("div", "vital-legend");
    [[ "health", TEXT.battleHealthShort ], [ "soul", TEXT.battleSoulShort ], [ "spirit", TEXT.battleSpiritShort ], [ "shield", TEXT.battleShieldShort ]].forEach(function (item) {
      const row = make("span", "vital-legend-item");
      row.appendChild(make("i", "vital-legend-dot " + item[0]));
      row.appendChild(make("span", "", item[1]));
      legend.appendChild(row);
    });
    envLine.appendChild(legend);
    env.appendChild(envLine);
    stage.appendChild(env);

    const grid = make("div", "battle-grid");
    const left = make("div", "side-column left");
    const right = make("div", "side-column right");
    left.appendChild(make("div", "side-title", TEXT.battleLeft));
    right.appendChild(make("div", "side-title", TEXT.battleRight));
    const center = make("div", "center-column");
    center.appendChild(make("div", "turn-badge", "0"));
    center.appendChild(make("div", "center-hint", TEXT.battleAction));
    grid.appendChild(left);
    grid.appendChild(center);
    grid.appendChild(right);
    stage.appendChild(grid);

    const rays = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    rays.setAttribute("class", "ray-layer");
    rays.setAttribute("id", "rayLayer");
    rays.setAttribute("aria-hidden", "true");
    stage.appendChild(rays);
    const fx = make("div", "fx-layer");
    fx.id = "fxLayer";
    stage.appendChild(fx);
    const banners = make("div", "banner-layer");
    banners.id = "bannerLayer";
    stage.appendChild(banners);
    // 浮尘粒子层：营造斗法场空气感（纯 CSS 动画，无需逐帧驱动）
    const motes = make("div", "motes");
    for (let i = 0; i < 36; i += 1) {
      const mote = make("span", "mote");
      mote.style.left = (Math.random() * 100).toFixed(1) + "%";
      mote.style.animationDuration = (5 + Math.random() * 9).toFixed(1) + "s";
      mote.style.animationDelay = (-Math.random() * 14).toFixed(1) + "s";
      const scale = 0.6 + Math.random() * 1.6;
      mote.style.transform = "scale(" + scale.toFixed(2) + ")";
      motes.appendChild(mote);
    }
    stage.appendChild(motes);

    arena.appendChild(track);
    arena.appendChild(stage);
    wrap.appendChild(chain);
    wrap.appendChild(arena);

    // ═══ 底部：电影时间轴控制条 ═══
    const controls = make("div", "control-bar");
    const play = iconButton("play", TEXT.battlePlay);
    play.id = "playButton";
    const reset = iconButton("replay", TEXT.battleReplay);
    reset.id = "replayButton";
    const speedGroup = make("div", "speed-group");
    [1, 2, 3, 4, 16].forEach(function (value) {
      const button = make("button", "", value + "x");
      button.type = "button";
      button.setAttribute("aria-pressed", String(state.speed === value));
      button.addEventListener("click", function () {
        state.speed = value;
        speedGroup.querySelectorAll("button").forEach(function (item) { item.setAttribute("aria-pressed", String(item.textContent === value + "x")); });
      });
      speedGroup.appendChild(button);
    });
    const progress = make("div", "progress");
    progress.id = "progress";
    progress.tabIndex = 0;
    progress.setAttribute("role", "slider");
    progress.setAttribute("aria-label", TEXT.battleProgress);
    progress.setAttribute("aria-valuemin", "0");
    progress.setAttribute("aria-valuemax", "100");
    progress.setAttribute("aria-valuenow", "0");
    const fill = make("i");
    progress.appendChild(fill);
    const actionStarts = state.payload.events.filter(event => event.type === "turn_start");
    const tickStep = Math.max(1, Math.ceil(actionStarts.length / 60));
    for (let i = 0; i < actionStarts.length; i += tickStep) {
      const tick = make("span", "tick");
      tick.style.left = `${actionStarts[i].t / state.duration * 100}%`;
      progress.appendChild(tick);
    }
    const clock = make("span", "control-time", "0.0 / " + sec(state.duration));
    controls.appendChild(play);
    controls.appendChild(reset);
    controls.appendChild(speedGroup);
    controls.appendChild(progress);
    controls.appendChild(clock);
    wrap.appendChild(controls);

    state.ui = { stage: stage, left: left, right: right, centerBadge: center.querySelector(".turn-badge"), envBar: envBar.querySelector("i"), envStage: envLine.querySelector(".env-stage"), fill: fill, clock: clock, play: play, progress: progress, rayLayer: rays, revision: 0, actionTrack: trackList, chainList: chainList, chainAnchor: chainAnchor, chainCount: chainCount };
    buildUnits();
    state.ui.unitCards = new Map(Array.from(stage.querySelectorAll("[data-unit]"), card => [card.dataset.unit, card]));
    state.ui.formationCards = new Map(Array.from(stage.querySelectorAll("[data-formation]"), card => [card.dataset.formation, card]));
    if (state.t || state.cursor) seek(state.t);
    else {
      resetVisual();
      updateControls();
    }
    if (!window.__BATTLE_NO_FX__) {
      Fx.stageIntro(stage);
      Fx.titleCard(stage, state.payload.battle.title || TEXT.battleDefaultTitle);
      // 斗法场能量粒子：纯氛围演出，随动画模式起停
      if (!state.ui.particles) state.ui.particles = createParticleField(stage);
      state.ui.particles.start();
    }
    play.addEventListener("click", function () { state.playing ? pause() : playLoop(); });
    reset.addEventListener("click", function () { pause(); resetVisual(); state.t = 0; state.cursor = 0; updateControls(); setPlayIcon(false); });
    function seekFromPointer(event) {
      const rect = progress.getBoundingClientRect();
      const ratioValue = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
      seek(ratioValue * state.duration);
    }
    progress.addEventListener("pointerdown", function (event) {
      if (!event.isPrimary || event.button !== 0) return;
      progress.setPointerCapture(event.pointerId);
      seekFromPointer(event);
    });
    progress.addEventListener("pointermove", function (event) {
      if (progress.hasPointerCapture(event.pointerId)) seekFromPointer(event);
    });
    progress.addEventListener("pointerup", function (event) {
      if (progress.hasPointerCapture(event.pointerId)) seekFromPointer(event);
    });
    progress.addEventListener("keydown", function (event) {
      const step = state.duration * 0.05;
      if (event.key === "ArrowLeft") { event.preventDefault(); seek(state.t - step); }
      else if (event.key === "ArrowRight") { event.preventDefault(); seek(state.t + step); }
      else if (event.key === "Home") { event.preventDefault(); seek(0); }
      else if (event.key === "End") { event.preventDefault(); seek(state.duration); }
    });
    return wrap;
  }

  function buildUnits() {
    if (!state.ui) return;
    state.ui.left.querySelectorAll(".formation-rail, .unit-grid").forEach(node => node.remove());
    state.ui.right.querySelectorAll(".formation-rail, .unit-grid").forEach(node => node.remove());
    const groups = { left: new Map(), right: new Map() };
    for (const unit of state.payload.units) {
      const side = groups[unit.side];
      const key = unit.group || unit.id;
      if (!side.has(key)) side.set(key, { units: [], formations: [] });
      side.get(key).units.push(unit);
    }
    const standalone = { left: [], right: [] };
    for (const formation of state.payload.formations) {
      const group = formation.owner_group && groups[formation.side].get(formation.owner_group);
      (group ? group.formations : standalone[formation.side]).push(formation);
    }
    const count = Math.max(groups.left.size, groups.right.size);
    const members = Math.max(1, ...[...groups.left.values(), ...groups.right.values()].map(group => group.units.length));
    const columns = count <= 1 ? 1 : count <= 4 ? 2 : count <= 12 ? 3 : count <= 24 ? 4 : count <= 30 ? 5 : 6;
    const density = count <= 4 ? "density-low" : count <= 9 ? "density-mid" : "density-high";
    for (const side of ["left", "right"]) {
      const column = state.ui[side];
      if (standalone.left.length || standalone.right.length) {
        const rail = make("div", "formation-rail");
        for (const formation of standalone[side]) {
          const card = make("div", "formation-card");
          card.dataset.formation = formation.id;
          const head = make("div", "formation-head");
          head.append(make("span", "formation-name", formation.name), make("span", "", num(formation.start_capacity)));
          const bar = make("div", "formation-bar");
          bar.appendChild(make("i"));
          card.append(head, bar);
          rail.appendChild(card);
        }
        column.appendChild(rail);
      }
      const grid = make("div", "unit-grid " + density);
      grid.style.setProperty("--unit-columns", columns);
      grid.style.setProperty("--unit-groups", Math.max(1, count));
      grid.style.setProperty("--unit-members", members);
      for (const group of groups[side].values()) {
        const slot = make("div", "unit-slot " + side);
        const pair = make("div", "unit-pair");
        group.units.sort((a, b) => Number(b.kind === "player") - Number(a.kind === "player"));
        for (const unit of group.units) pair.appendChild(makeUnitCard(unit));
        if (group.formations.length) {
          const flags = make("div", "formation-flags");
          for (const formation of group.formations) flags.appendChild(makeFormationNode(formation));
          pair.appendChild(flags);
        }
        slot.appendChild(pair);
        grid.appendChild(slot);
      }
      column.appendChild(grid);
    }
  }

  function flagSvg(side) {
    // 旗色由样式表给：.flag-svg.is-left 取 --side-a（左方），.is-right 取 --side-b（右方）；旗杆与饰件取金色。
    // 不写内联 style：CSP 的 style-src 只允许同源样式表。
    const right = side === "right";
    const id = "cloth" + (right ? "r" : "b");
    return '<svg class="flag-svg ' + (right ? "is-right" : "is-left") + '" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 34 54" aria-hidden="true">' +
      '<defs><linearGradient id="' + id + '" x1="0" y1="0" x2="1" y2="1">' +
      '<stop class="flag-stop-a" offset="0"/><stop class="flag-stop-b" offset="0.55"/><stop class="flag-stop-c" offset="1"/>' +
      '</linearGradient></defs>' +
      '<path class="flag-gold-stroke" d="M7 3V51" stroke-width="2.4" stroke-linecap="round"/>' +
      '<circle class="flag-gold-fill" cx="7" cy="3" r="2.6"/>' +
      '<path class="flag-gold-stroke" d="M9 7 L30 11 L25 25 L9 29 Z" fill="url(#' + id + ')" stroke-width="1.1"/>' +
      '<path class="flag-ink-stroke" d="M13 13 L24 15 L21 23 L13 25 Z" fill="none" stroke-width="1" opacity="0.6"/>' +
      '<path class="flag-tone-fill" d="M7 34 L15 36 L13 43 L7 41 Z" opacity="0.95"/>' +
      '<path class="flag-gold-fill" d="M7 46 l5 -2 v5 l-5 2 z" opacity="0.85"/>' +
      '<circle class="flag-ink-fill" cx="24" cy="18" r="1.2" opacity="0.8"/>' +
      '<path class="flag-tone-stroke" d="M7 3V51" stroke-width="0.8" opacity="0.45"/>' +
      '</svg>';
  }

  function makeFormationNode(formation) {
    const flag = make("div", "unit-flag");
    flag.dataset.formation = formation.id;
    flag.title = formation.name + TEXT.battleCapacity + num(formation.start_capacity);
    const art = make("div", "flag-art");
    art.innerHTML = flagSvg(formation.side);
    flag.appendChild(art);
    const formationBar = make("div", "formation-bar");
    formationBar.appendChild(make("i"));
    flag.appendChild(formationBar);
    return flag;
  }

  function setFormationFill(fill, percent) {
    if (!fill) return;
    if (fill.closest(".unit-flag")) fill.style.height = Math.max(0, Math.min(100, percent)) + "%";
    else fill.style.width = Math.max(0, Math.min(100, percent)) + "%";
  }

  function seedHue(seed) {
    let value = 0;
    const text = String(seed || "avatar");
    for (let index = 0; index < text.length; index += 1) value = (value * 31 + text.charCodeAt(index)) >>> 0;
    return value % 360;
  }

  function avatarAssetUrl(asset) {
    return "/g/xiuxian/static/battle-report/avatars/" + String(asset || "").split("/").map(encodeURIComponent).join("/");
  }

  function makeUnitCard(unit) {
    const card = make("div", "unit-card " + unit.side);
    card.dataset.unit = unit.id;

    // 头像为主体：外圈阵营光环 + 等级角标
    const avatarKind = unit.avatar_kind || (unit.kind === "player" ? "player" : unit.kind === "companion" ? "companion" : "enemy");
    const avatarMode = unit.avatar_mode || (unit.kind === "player" && unit.qq ? "qq" : "generated");
    const avatarWrap = make("div", "avatar-wrap");
    const avatar = make("div", "avatar " + (unit.kind || "other") + " avatar-" + avatarKind);
    avatar.style.setProperty("--avatar-hue", String(seedHue(unit.avatar_seed || unit.id || unit.name)));
    avatar.appendChild(make("span", "avatar-fallback", unit.avatar_text || "?"));
    const addAssetImage = function (src) {
      const image = document.createElement("img");
      image.className = "avatar-image";
      image.alt = "";
      image.loading = "lazy";
      image.decoding = "async";
      image.referrerPolicy = "no-referrer";
      image.addEventListener("load", function () { avatar.classList.add("has-image"); });
      image.addEventListener("error", function () {
        image.remove();
        avatar.classList.remove("has-image");
      });
      image.src = src;
      avatar.appendChild(image);
    };
    // 玩家头像只能通过 QQ 号获取（唯一不可变约束），道侣/Boss 用占位。
    if (avatarMode === "qq" && unit.qq) {
      addAssetImage("https://q.qlogo.cn/g?b=qq&nk=" + encodeURIComponent(unit.qq) + "&s=100");
    } else if (avatarMode === "asset" && unit.avatar_asset) {
      addAssetImage(avatarAssetUrl(unit.avatar_asset));
    }
    avatarWrap.append(avatar, make("div", "unit-cast"));
    card.appendChild(avatarWrap);

    // 名字 + 等级
    const nameRow = make("div", "unit-name-row");
    nameRow.appendChild(make("div", "unit-name", unit.name));
    nameRow.appendChild(make("span", "unit-level", "Lv." + (unit.level || 0)));
    card.appendChild(nameRow);

    // 血条（带数值标签）：血/魂/神/盾
    const bars = make("div", "unit-bars");
    ["health", "soul", "spirit", "shield"].forEach(function (resource) {
      if (resource === "shield" && !(unit.max.shield > 0)) return;
      const bar = make("div", "bar " + resource);
      bar.dataset.resource = resource;
      const track = make("div", "bar-track");
      track.appendChild(make("i"));
      bar.appendChild(track);
      bar.appendChild(make("span", "bar-value"));
      bars.appendChild(bar);
    });
    card.appendChild(bars);

    card.appendChild(make("div", "unit-fate", ""));
    const statuses = make("div", "unit-statuses");
    card.appendChild(statuses);
    return card;
  }

  function resetVisual(paint = true) {
    if (!state.ui) return;
    state.ui.revision++;
    state.floatStacks.clear();
    state.chainHead = null;
    state.responseTurn = null;
    state.responses = [];
    state.activeChainWindow = "";
    state.actionQueue = [];
    state.actionActor = "";
    state.hudDirty = true;
    if (paint) paintHud(false);
    // 清理 GSAP 残留：舞台位移/缩放 + 飘字 lane 计数
    if (state.ui.stage.__floatLanes) state.ui.stage.__floatLanes.clear();
    Fx.killStage(state.ui.stage);
    state.ui.activeCard?.classList.remove("active");
    state.ui.activeCard = null;
    state.ui.unitCards.forEach(card => {
      clearTimeout(card.castTimer);
      card.classList.remove("hurt", "casting");
      card.querySelector(".unit-cast").textContent = "";
      card.querySelectorAll(".float-text").forEach(node => node.remove());
    });
    const fx = state.ui.stage.querySelector(".fx-layer");
    if (fx) fx.textContent = "";
    state.ui.stage.querySelector(".banner-layer").replaceChildren();
    state.rayQueue.length = 0;
    if (state.rayTimer) { clearTimeout(state.rayTimer); state.rayTimer = 0; }
    if (state.ui.rayLayer) state.ui.rayLayer.textContent = "";
    state.units.clear();
    state.formations.clear();
    state.payload.units.forEach(function (unit) {
      const start = unit.start || {};
      const dead = (Number(start.health) || 0) <= 0 || (Number(start.soul) || 0) <= 0;
      state.units.set(unit.id, { health: start.health, soul: start.soul, spirit: start.spirit, shield: start.shield, max: Object.assign({}, unit.max), statuses: (unit.statuses || []).map(function (s) { return Object.assign({}, s); }), dead: dead });
    });
    state.payload.formations.forEach(function (formation) {
      state.formations.set(formation.id, { capacity: formation.start_capacity, start: formation.start_capacity, broken: false });
      const card = state.ui.formationCards.get(formation.id);
      if (card) {
        card.classList.remove("broken");
        const fill = card.querySelector(".formation-bar i");
        if (fill) setFormationFill(fill, formation.start_capacity > 0 ? 100 : 0);
        const value = card.querySelector(".formation-head span:last-child");
        if (value) value.textContent = num(formation.start_capacity);
      }
    });
    if (paint) paintUnits();
    const env = state.payload.environment;
    if (state.ui.envBar) state.ui.envBar.style.width = env ? ratio(env.initial_damage_ratio || 0) + "%" : "0%";
    if (state.ui.envStage) state.ui.envStage.textContent = env ? (env.initial_stage || env.stage) : "";
    if (state.ui.centerBadge) state.ui.centerBadge.textContent = "0";
  }

  function paintUnits() {
    for (const id of state.units.keys()) paintUnit(id);
  }

  function paintUnit(id) {
    const unit = unitById(id);
    const value = state.units.get(id);
    const card = state.ui.unitCards.get(id);
    if (!unit || !value || !card) return;
    card.classList.toggle("dead", value.dead);
    const fate = card.querySelector(".unit-fate");
    if (fate) fate.textContent = value.dead ? TEXT.battleDead : "";
    ["health", "soul", "spirit", "shield"].forEach(function (resource) {
      const row = card.querySelector(".bar." + resource);
      if (!row) return;
      const maximum = Math.max(0, Number(value.max[resource]) || 0);
      const current = Math.max(0, Number(value[resource]) || 0);
      const fill = row.querySelector(".bar-track i") || row.querySelector("i");
      if (fill) fill.style.width = (maximum > 0 ? Math.min(100, current / maximum * 100) : 0) + "%";
      const valueLabel = row.querySelector(".bar-value");
      if (valueLabel) valueLabel.textContent = num(current);
      row.title = resourceLabel(resource) + " " + num(current) + "/" + num(maximum);
    });
    const holder = card.querySelector(".unit-statuses");
    if (holder) {
      holder.textContent = "";
      value.statuses.slice(0, 4).forEach(function (status) {
        holder.appendChild(make("span", "status-chip " + status.category, status.name + (status.stacks > 1 ? "×" + status.stacks : "")));
      });
      if (value.statuses.length > 4) holder.appendChild(make("span", "status-chip", "+" + (value.statuses.length - 4)));
    }
  }

  // 星铁式行动条：按前瞻队列（action.queue）竖排，队首（下一位行动者）在顶部。
  // 每个节点用迷你头像 + 名字 + 速度进度条；行动者高亮上移到顶。
  // 队列空时清空轨道。
  function paintActionTrack(motion) {
    const list = state.ui.actionTrack;
    const actorId = state.actionActor;
    list.querySelectorAll("[data-leaving]").forEach(node => node.remove());
    const existing = new Map(Array.from(list.children, node => [node.dataset.unit, node]));
    const entries = state.actionQueue.filter(entry => entry.id !== actorId);
    if (actorId) entries.unshift({ id: actorId, wait: 0 });
    const before = new Map();
    for (const node of existing.values()) {
      if (motion) before.set(node, node.getBoundingClientRect());
      node.getAnimations().forEach(animation => animation.cancel());
    }
    function makeNode(id) {
      const unit = state.unitIndex.get(id);
      const node = make("div", "action-node");
      node.dataset.unit = id;
      const side = unit ? unit.side : "left";
      node.classList.add("side-" + side);
      const avatar = make("div", "action-avatar");
      const kind = unit ? (unit.avatar_kind || "other") : "other";
      avatar.classList.add("avatar-" + kind);
      avatar.style.setProperty("--avatar-hue", String(seedHue(unit ? (unit.avatar_seed || unit.id) : id)));
      const fallback = make("span", "avatar-fallback", unit ? (unit.avatar_text || "?") : "?");
      avatar.appendChild(fallback);
      if (unit && unit.avatar_mode === "qq" && unit.qq) {
        const image = document.createElement("img");
        image.className = "avatar-image";
        image.alt = "";
        image.loading = "lazy";
        image.decoding = "async";
        image.referrerPolicy = "no-referrer";
        image.addEventListener("load", function () { avatar.classList.add("has-image"); });
        image.addEventListener("error", function () { image.remove(); avatar.classList.remove("has-image"); });
        image.src = "https://q.qlogo.cn/g?b=qq&nk=" + encodeURIComponent(unit.qq) + "&s=100";
        avatar.appendChild(image);
      }
      node.appendChild(avatar);
      const body = make("div", "action-body");
      body.appendChild(make("div", "action-name", unit ? unit.name : id));
      const speedTrack = make("div", "action-speed");
      const speedFill = make("i");
      speedTrack.appendChild(speedFill);
      body.appendChild(speedTrack);
      node.appendChild(body);
      return node;
    }
    list.classList.toggle("has-motion", motion);
    entries.forEach(function (entry, index) {
      const node = existing.get(entry.id) || makeNode(entry.id);
      existing.delete(entry.id);
      node.classList.toggle("is-acting", entry.id === actorId);
      const wait = Number(entry.wait);
      const pct = Number.isFinite(wait) ? Math.max(0, Math.min(100, 100 - wait * 10)) : 50;
      node.querySelector(".action-speed i").style.width = pct + "%";
      if (list.children[index] !== node) list.insertBefore(node, list.children[index] || null);
    });
    for (const node of existing.values()) {
      if (!motion) {
        node.remove();
        continue;
      }
      const previous = before.get(node);
      const bounds = list.getBoundingClientRect();
      node.dataset.leaving = "true";
      Object.assign(node.style, { position: "absolute", pointerEvents: "none",
        top: `${previous.top - bounds.top + list.scrollTop}px`,
        left: `${previous.left - bounds.left + list.scrollLeft}px`, width: `${previous.width}px` });
      node.animate([{ opacity: 1 }, { opacity: 0, transform: "translateX(-15px) scale(.92)" }], hudTiming())
        .addEventListener("finish", () => node.remove());
    }
    if (!motion) return;
    // 让仍在队列的单位从上一帧的位置滑到新位次，而不是全员重新入场。
    for (const node of list.children) {
      if (node.dataset.leaving) continue;
      const previous = before.get(node);
      if (!previous) {
        dealCard(node, false);
        continue;
      }
      const next = node.getBoundingClientRect();
      const x = previous.left - next.left;
      const y = previous.top - next.top;
      if (Math.abs(x) + Math.abs(y) > 1) {
        node.animate([{ transform: `translate(${x}px, ${y}px)` }, { transform: "none" }], hudTiming());
      }
    }
  }

  function hudTiming() {
    return { duration: Math.max(85, 360 / state.speed), easing: "cubic-bezier(.18,.78,.24,1)" };
  }

  function dealCard(node, horizontal) {
    node.animate([
      { opacity: 0, transform: horizontal ? "translateX(22px) rotateY(-32deg) scale(.92)" : "translateY(13px) rotateX(-24deg) scale(.94)" },
      { opacity: 1, transform: "none" },
    ], hudTiming());
  }

  function paintHud(live) {
    if (!state.hudDirty) return;
    state.hudDirty = false;
    const motion = live && state.speed <= 4 && !matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (state.ui.paintedQueue !== state.actionQueue || state.ui.paintedActor !== state.actionActor) {
      paintActionTrack(motion);
      if (state.ui.paintedActor !== state.actionActor) {
        const card = state.ui.unitCards.get(state.actionActor);
        if (card) {
          const grid = card.closest(".unit-grid");
          const bounds = grid.getBoundingClientRect();
          const slot = card.closest(".unit-slot").getBoundingClientRect();
          const top = slot.top - 24 - bounds.top;
          const bottom = slot.bottom + 4 - bounds.bottom;
          grid.scrollTop += Math.min(0, top) || Math.max(0, bottom);
        }
      }
      state.ui.paintedQueue = state.actionQueue;
      state.ui.paintedActor = state.actionActor;
    }
    paintLinkChain(motion);
  }

  function paintLinkChain(motion) {
    const { chainList: list, chainAnchor: anchor, chainCount: count } = state.ui;
    const head = state.chainHead;
    const headPhase = head?.phase || "";
    const activeId = state.activeChainWindow || head?.chain_window_id || "";
    const showMain = !activeId || activeId === head?.chain_window_id;
    anchor.hidden = !showMain;
    anchor.classList.toggle("is-current", showMain && !!head);
    if (state.ui.paintedHead !== head) {
      state.ui.paintedHead = head;
      const node = make("div", head ? "link-node is-root" : "chain-placeholder");
      if (head) {
        const unit = state.unitIndex.get(head.actor);
        const avatar = make("span", "link-root-avatar", unit?.avatar_text || "?");
        avatar.style.setProperty("--avatar-hue", String(seedHue(unit?.avatar_seed || head.actor)));
        const body = make("div", "link-root-body");
        const basic = head.kind === "普通攻击前" || head.skill === "普通攻击";
        node.classList.toggle("is-basic", basic);
        body.append(make("span", "link-kind"), make("span", "link-name", head.skill || "普通攻击"));
        node.dataset.abilityKind = basic ? "普攻" : (head.ability_kind || "主动");
        node.append(avatar, body);
      } else {
        node.textContent = "尚无主行动";
      }
      anchor.replaceChildren(node);
      if (motion && head) dealCard(node, true);
    }
    if (head && anchor.firstElementChild.dataset.phase !== headPhase) {
      const node = anchor.firstElementChild;
      node.dataset.phase = headPhase;
      node.querySelector(".link-kind").textContent = [node.dataset.abilityKind, headPhase].filter(Boolean).join(" · ");
    }
    const responses = state.responses;
    count.textContent = `${responses.filter(event => (event.chain_window_id || "") === activeId).length} 条响应`;
    const rollover = state.ui.paintedResponses !== responses;
    state.ui.paintedResponses = responses;
    if (rollover) {
      list.replaceChildren();
      state.ui.chainWindows = new Map();
    }
    const windows = state.ui.chainWindows;
    let focus;
    responses.forEach((event, index) => {
      const id = event.chain_window_id || "";
      if (id !== activeId) return;
      const opens = event.chain_window === "应对" && event.chain_link === 1;
      let window = windows.get(id);
      if (!window) {
        const section = make("section", "chain-window");
        section.dataset.window = id;
        section.classList.add("is-current");
        if (opens) section.classList.add("chain-window-reaction");
        if (event.parent_chain_window_id) section.dataset.parentWindow = event.parent_chain_window_id;
        const cards = make("div", "chain-window-cards");
        section.appendChild(cards);
        window = { section, cards, nodes: new Map() };
        windows.set(id, window);
      }
      const key = event.chain_link || index + 1;
      let node = window.nodes.get(key);
      if (!node) {
        const isReaction = event.ability_kind === "应对";
        node = make("div", "link-node " + (isReaction ? "link-react" : "link-intent"));
        node.tabIndex = 0;
        node.classList.toggle("is-extreme", !!event.extreme);
        node.classList.toggle("is-sealed", !!event.sealed);
        node.classList.toggle("is-deferred", !!event.deferred);
        node.classList.toggle("is-window-head", opens);
        node.append(make("span", "link-ordinal", String(key)),
          make("span", "link-name", event.skill || event.ability_kind), make("span", "link-kind"));
        window.cards.appendChild(node);
        window.nodes.set(key, node);
        if (motion) dealCard(node, true);
      }
      const phase = event.deferred ? "挂起" : "发动";
      if (node.dataset.phase === phase) return;
      node.dataset.phase = phase;
      const label = [event.extreme ? `极${event.ability_kind}` : event.ability_kind, event.deferred ? phase : ""].filter(Boolean).join(" · ");
      node.querySelector(".link-kind").textContent = label;
      node.title = `${event.skill || event.ability_kind}｜${label}`;
      if (id === state.activeChainWindow) focus = node;
    });
    const active = windows.get(activeId);
    const section = active?.section;
    const switched = list.firstElementChild !== (section || null);
    if (switched) {
      list.replaceChildren(...(section ? [section] : []));
      list.scrollLeft = 0;
      if (motion && section) dealCard(section, true);
    }
    const opening = active?.nodes.get(1);
    if (switched) focus ||= opening;
    if (focus && !list.matches(":focus-within")) {
      const bounds = list.getBoundingClientRect();
      const card = focus.getBoundingClientRect();
      if (card.left < bounds.left || card.right > bounds.right) {
        list.scrollTo({ left: list.scrollLeft + card.left - bounds.left - Math.max(0, (bounds.width - card.width) / 2),
          behavior: motion ? "smooth" : "instant" });
      }
    }
  }

  function setResource(id, resource, value, silent) {
    const unit = state.units.get(id);
    if (!unit) return;
    unit[resource] = Math.max(0, Number(value) || 0);
    if (resource === "health" || resource === "soul") {
      unit.dead = unit.health <= 0 || unit.soul <= 0;
    }
    if (!silent) paintUnit(id);
  }

  function floatOn(target, text, kind) {
    if (!state.ui || !target) return;
    Fx.floatText(state.ui.stage, target, text, kind);
  }

  function formationOwnerCard(formationId) {
    if (!state.ui || !state.payload) return null;
    const formation = formationById(formationId);
    if (!formation || !formation.owner_group) return null;
    const owner = state.payload.units.find(unit => unit.kind === "player" && unit.side === formation.side && unit.group === formation.owner_group);
    return owner ? state.ui.unitCards.get(owner.id) : null;
  }

  function rayElement(id) {
    if (!id || id === "system") return null;
    if (id === "environment") return state.ui.stage.querySelector(".env-layer");
    if (id.indexOf("formation:") === 0) return state.ui.formationCards.get(id);
    return state.ui.unitCards.get(id);
  }

  function showCast(id, text, kind = "skill") {
    if (!state.ui) return;
    const card = state.ui.unitCards.get(id);
    if (!card) return;
    const label = card.querySelector(".unit-cast");
    if (!label) return;
    label.textContent = text;
    label.dataset.kind = kind;
    card.classList.add("casting");
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) Fx.castPulse(card);
    clearTimeout(card.castTimer);
    card.castTimer = setTimeout(() => { label.textContent = ""; card.classList.remove("casting"); }, Math.max(450, 1350 / state.speed));
  }

  const MOTION_KINDS = ["attack", "aoe", "combo", "drain", "heal", "shield", "buff", "debuff", "control", "item", "other", "hit", "soul-hit", "status", "miss", "down"];

  function playMotion(node, kind) {
    if (!node) return;
    const normalized = MOTION_KINDS.indexOf(kind) >= 0 ? kind : "other";
    MOTION_KINDS.forEach(function (name) { node.classList.remove("anim-" + name); });
    node.classList.add("anim-" + normalized);
    clearTimeout(node._motionTimer);
    node._motionTimer = setTimeout(function () { node.classList.remove("anim-" + normalized); }, 680);
  }

  function playUnitMotion(id, kind) {
    if (!state.ui) return;
    const card = state.ui.unitCards.get(id);
    if (!card) return;
    const avatar = card.querySelector(".avatar");
    if (avatar) playMotion(avatar, kind);
  }

  function flashTarget(id, kind) {
    const node = rayElement(id);
    if (!node) return;
    const cls = "effect-" + (kind || "other");
    node.classList.remove(cls);
    node.classList.add(cls);
    playUnitMotion(id, kind);
    setTimeout(function () { node.classList.remove(cls); }, 620);
  }

  function drawRay(source, target, kind) {
    if (!state.ui || !state.ui.rayLayer) return;
    // 环境是场地，不是施法者；环境伤害/状态只做目标本地反馈，避免从场地栏顶部拉出“天空射线”。
    if (source === "environment" || target === "environment") return;
    if (state.rayQueue.length >= 16) return;
    state.rayQueue.push({ source: source, target: target, kind: kind || "damage" });
    pumpRays();
  }

  function pumpRays() {
    if (state.rayTimer || !state.rayQueue.length || !state.ui) return;
    const item = state.rayQueue.shift();
    renderRay(item.source, item.target, item.kind);
    state.rayTimer = setTimeout(function () {
      state.rayTimer = 0;
      pumpRays();
    }, Math.max(18, 90 / Math.max(1, state.speed)));
  }

  function renderRay(source, target, kind) {
    const from = rayElement(source);
    const to = rayElement(target);
    if (!from || !to || from === to) return;
    Fx.drawRay(state.ui.stage, state.ui.rayLayer, from, to, kind);
  }

  function showBanner(text, kind) {
    if (!state.ui) return;
    Fx.skillBanner(state.ui.stage, text, kind);
  }

  function applyEvent(event, silent) {
    if (event.type !== "battle_end" && event.turn !== state.responseTurn) {
      state.responseTurn = event.turn;
      state.chainHead = null;
      state.responses = [];
      state.activeChainWindow = "";
      state.actionActor = "";
      state.hudDirty = true;
    }
    const windowId = event.chain_window_id;
    const resumesWindow = windowId && (windowId === state.chainHead?.chain_window_id
      || state.responses.some(response => response.chain_window_id === windowId));
    if (resumesWindow && state.activeChainWindow !== windowId) {
      state.activeChainWindow = windowId;
      state.hudDirty = true;
    }
    if (event.type === "status_sync" && state.activeChainWindow) {
      state.activeChainWindow = "";
      state.hudDirty = true;
    }
    if (event.type === "turn_start") {
      state.actionActor = event.actor;
      state.actionQueue = event.queue;
      const mainAction = state.mainActions.get(event.turn);
      if (mainAction) state.chainHead = { ...mainAction, phase: "预告" };
      state.hudDirty = true;
      if (state.ui.centerBadge) state.ui.centerBadge.textContent = String(event.turn);
      return;
    }
    if (["status_add", "status_remove", "status_stack", "status_sync"].includes(event.type) && !Array.isArray(event.statuses_after)) {
      throw new Error(TEXT.battleStatusSnapshotMissing);
    }
    if (!state.ui) return;
    const unitId = event.target || event.source;
    const owner = state.units.get(unitId);
    if (owner) {
      let limitsChanged = false;
      for (const resource of ["health", "soul", "spirit", "shield"]) {
        const limit = event[resource + "_max"];
        if (Number.isFinite(limit) && owner.max[resource] !== limit) {
          owner.max[resource] = limit;
          limitsChanged = true;
        }
      }
      if (limitsChanged && !silent) paintUnit(unitId);
    }
    if (Array.isArray(event.statuses_after)) {
      const owner = state.units.get(event.target);
      if (owner) {
        owner.statuses = event.statuses_after.map(function (s) { return Object.assign({}, s); });
        if (!silent) paintUnit(event.target);
      }
    }
    if (event.type === "resource") {
      setResource(event.target, event.resource, event.after, silent);
      return;
    }
    if (event.type === "action") {
      const card = state.ui.unitCards.get(event.actor);
      state.ui.activeCard?.classList.remove("active");
      state.ui.activeCard = card;
      card?.classList.add("active");
      // 追击、战丹和响应内施法仍有演出，但不代替后台认定的主行动。
      if (event.main_action) {
        if (state.chainHead?.phase === "预告") {
          state.chainHead.phase = "出招";
          state.hudDirty = true;
        } else if (!state.chainHead) {
          state.chainHead = { ...event, phase: "出招" };
          state.hudDirty = true;
        }
      }
      if (!silent) {
        const ui = state.ui;
        const visualRevision = ui.revision;
        (event.targets || []).forEach(function (target, index) {
          setTimeout(function () {
            if (state.ui === ui && ui.revision === visualRevision) flashTarget(target, event.animation);
          }, Math.min(index, 12) * Math.max(10, 90 / Math.max(1, state.speed)));
        });
        showCast(event.actor, event.skill || TEXT.battleAction);
        // 行动焦点镜头：当前施法者高亮放大、其余单位压暗，让 60 人混战也有视线落点
        Fx.focusUnit(state.ui.stage, card);
        if (["aoe", "combo", "drain"].includes(event.animation)) Fx.slowmo(state.ui.stage, 0.4, 0.55);
      }
      if (state.ui.centerBadge) state.ui.centerBadge.textContent = String(event.turn || 0);
      return;
    }
    if (event.type === "reaction") {
      state.responses.push(event);
      if (windowId && !event.deferred) state.activeChainWindow = windowId;
      state.hudDirty = true;
      if (!silent) showCast(event.source, event.skill || event.ability_kind, event.ability_kind === "应对" ? "react" : "intent");
      return;
    }
    if (event.type === "damage") {
      const target = event.target;
      if (!silent) drawRay(event.source, event.target, event.resource === "soul" ? "soul" : "damage");
      if (!silent) playUnitMotion(event.target, event.resource === "soul" ? "soul-hit" : "hit");
      if (event.shield_absorbed) {
        const unit = state.units.get(target);
        if (unit) setResource(target, "shield", unit.shield - Number(event.shield_absorbed || 0), silent);
      }
      const unit = state.units.get(target);
      if (!unit) return;
      const after = Number.isFinite(Number(event.after)) ? Number(event.after) : unit[event.resource] - Number(event.value || 0);
      setResource(target, event.resource || "health", after, silent);
      const card = state.ui.unitCards.get(target);
      if (card && !silent) {
        card.classList.remove("hurt");
        card.classList.add("hurt");
        // 命中爆点 + 受击反馈 + 暴击震屏，全部走 GSAP 演出层
        Fx.hitBurst(card, !!event.crit);
        if (event.crit) {
          Fx.shakeStage(state.ui.stage, 1.6);
          Fx.slowmo(state.ui.stage, 0.4, 0.6);
        }
      }
      if (!silent) floatOn(card, "-" + num(event.value), event.crit ? "crit" : (event.resource === "soul" ? "soul" : "dmg"));
      return;
    }
    if (event.type === "miss") {
      if (!silent) {
        drawRay(event.source, event.target, "miss");
        playUnitMotion(event.target, "miss");
        const card = state.ui.unitCards.get(event.target);
        floatOn(card, TEXT.battleMiss, "miss");
      }
      return;
    }
    if (event.type === "heal" || event.type === "shield" || event.type === "revive") {
      if (!silent) drawRay(event.source, event.target, event.type === "shield" ? "shield" : "heal");
      if (!silent) playUnitMotion(event.target, event.type === "shield" ? "shield" : "heal");
      const unit = state.units.get(event.target);
      if (!unit) return;
      const resource = event.type === "shield" ? "shield" : (event.resource || "health");
      const after = event.type === "revive" ? Number(event.value || 0) : (Number.isFinite(Number(event.after)) ? Number(event.after) : unit[resource] + Number(event.value || 0));
      setResource(event.target, resource, after, silent);
      if (event.type === "revive") {
        if (Number.isFinite(Number(event.soul))) {
          setResource(event.target, "soul", Number(event.soul), silent);
        }
        if (Number.isFinite(Number(event.spirit))) {
          setResource(event.target, "spirit", Number(event.spirit), silent);
        }
        unit.dead = false;
        // 复活时清掉阵亡退场动画残留的 inline 位移/透明度，否则单位「复活了但看不见」
        Fx.reviveCard(state.ui.unitCards.get(event.target));
        if (!silent) paintUnit(event.target);
      }
      const card = state.ui.unitCards.get(event.target);
      if (!silent) floatOn(card, "+" + num(event.value), resource === "shield" ? "shield" : "heal");
      return;
    }
    if (event.type === "status_add" || event.type === "status_remove" || event.type === "status_stack") {
      if (!silent && event.type === "status_add") {
        drawRay(event.source, event.target, "status");
        playUnitMotion(event.target, event.category === "控制" ? "control" : event.category === "负面" ? "debuff" : event.category === "正面" ? "buff" : "status");
      }
      const unit = state.units.get(event.target);
      if (!unit) return;
      if (!silent) {
        const card = state.ui.unitCards.get(event.target);
        floatOn(card, event.name + (event.type === "status_remove" ? " " + TEXT.battleDispel : ""), "status");
      }
      return;
    }
    if (event.type === "unit_down") {
      const unit = state.units.get(event.target);
      if (unit) { unit.dead = true; setResource(event.target, "spirit", 0, silent); }
      const card = state.ui.unitCards.get(event.target);
      if (!silent) { playUnitMotion(event.target, "down"); Fx.killShot(state.ui.stage, card); Fx.downUnit(card); floatOn(card, TEXT.battleDown, "down"); }
      return;
    }
    if (event.type === "formation_cast" || event.type === "formation_turn" || event.type === "formation_break") {
      const card = state.ui.formationCards.get(event.formation);
      if (event.type === "formation_break") {
        const value = state.formations.get(event.formation);
        if (value) { value.capacity = 0; value.broken = true; }
        if (card) {
          card.classList.add("broken");
          const fill = card.querySelector(".formation-bar i");
          if (fill) setFormationFill(fill, 0);
          const valueNode = card.querySelector(".formation-head span:last-child");
          if (valueNode) valueNode.textContent = "0";
        }
      } else if (event.type === "formation_cast") {
        if (card) card.classList.remove("broken");
      }
      if (!silent) {
        const label = event.type === "formation_break" ? TEXT.battleFormationBreak : (event.type === "formation_turn" ? TEXT.battleFormationTurn : TEXT.battleFormationCast);
        floatOn(formationOwnerCard(event.formation) || card, label, event.type === "formation_break" ? "dmg" : "shield");
      }
      return;
    }
    if (event.type === "formation_impact") {
      if (!silent) { drawRay(event.source, event.target, "formation"); playUnitMotion(event.target, "hit"); }
      const value = state.formations.get(event.target);
      if (value) {
        value.capacity = Math.max(0, Number(event.after) || value.capacity - Number(event.value || 0));
        if (value.capacity <= 0) value.broken = true;
        const card = state.ui.formationCards.get(event.target);
        if (card) {
          const fill = card.querySelector(".formation-bar i");
          if (fill) setFormationFill(fill, Math.max(0, value.capacity) / Math.max(1, Number(value.start) || 1) * 100);
          const valueNode = card.querySelector(".formation-head span:last-child");
          if (valueNode) valueNode.textContent = num(value.capacity);
          if (!silent) floatOn(card, "-" + num(event.value), "dmg");
        }
      } else if (event.target) {
        applyEvent({ type: "damage", turn: event.turn, target: event.target, resource: event.resource || "health", value: event.value, before: event.before, after: event.after, shield_absorbed: 0 }, silent);
        if (Number.isFinite(Number(event.soul_after))) {
          setResource(event.target, "soul", Number(event.soul_after), silent);
        }
      }
      return;
    }
    if (event.type === "environment_charge" || event.type === "environment_stage") {
      const env = state.payload.environment;
      if (!env) return;
      if (event.type === "environment_stage") {
        if (state.ui.envStage) state.ui.envStage.textContent = event.to || env.stage;
        if (!silent) showBanner(TEXT.battleTerrain + (event.to || TEXT.battleChange), "round");
      }
      const current = event.type === "environment_charge" ? Number(event.ratio) : Number(event.damage_ratio);
      if (state.ui.envBar) state.ui.envBar.style.width = ratio(current) + "%";
      return;
    }
    if (event.type === "notice" && !silent && event.text) {
      const card = state.ui.unitCards.get(event.target) || state.ui.unitCards.get(event.source);
      if (card) floatOn(card, event.text, "notice");
      return;
    }
    if (event.type === "battle_end") {
      if (!silent) { showBanner(TEXT.battleEnd + resultLabel(event.winner), "end"); Fx.settle(state.ui.stage); }
      pause();
      return;
    }
  }

  function processDue() {
    while (state.cursor < state.payload.events.length) {
      const event = state.payload.events[state.cursor];
      if (Number(event.t) > state.t) break;
      applyEvent(event, false);
      state.cursor += 1;
    }
  }

  function playLoop() {
    if (!state.ui || state.playing) return;
    state.playing = true;
    setPlayIcon(true);
    state.last = performance.now();
    state.frame = requestAnimationFrame(tick);
  }
  function pause() {
    state.playing = false;
    if (state.frame) cancelAnimationFrame(state.frame);
    state.frame = 0;
    setPlayIcon(false);
  }
  function tick(now) {
    if (!state.playing) return;
    const delta = Math.max(0, now - state.last);
    state.last = now;
    state.t += delta * state.speed;
    if (state.t >= state.duration) state.t = state.duration;
    processDue();
    paintHud(true);
    updateControls();
    if (!state.playing || state.t >= state.duration) {
      pause();
      return;
    }
    state.frame = requestAnimationFrame(tick);
  }
  function seek(t) {
    if (!state.ui) return;
    pause();
    state.t = Math.max(0, Math.min(state.duration, t));
    resetVisual(false);
    state.cursor = 0;
    const target = state.t;
    while (state.cursor < state.payload.events.length && Number(state.payload.events[state.cursor].t) <= target) {
      applyEvent(state.payload.events[state.cursor], true);
      state.cursor += 1;
    }
    paintUnits();
    paintHud(false);
    updateControls();
  }
  function updateControls() {
    if (!state.ui) return;
    const percent = state.duration > 0 ? state.t / state.duration * 100 : 0;
    state.ui.fill.style.width = Math.max(0, Math.min(100, percent)) + "%";
    if (state.ui.progress) state.ui.progress.setAttribute("aria-valuenow", String(Math.round(percent)));
    state.ui.clock.textContent = sec(state.t) + " / " + sec(state.duration);
  }

  document.addEventListener("copy", function (event) { event.preventDefault(); });
  document.addEventListener("cut", function (event) { event.preventDefault(); });

  document.addEventListener("keydown", function (event) {
    if (state.mode !== "animation") return;
    if (event.code !== "Space") return;
    const target = event.target;
    if (target && target.closest && target.closest("button,input,textarea,select,a")) return;
    event.preventDefault();
    state.playing ? pause() : playLoop();
  });

  boot();
}
