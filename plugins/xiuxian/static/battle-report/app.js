// 战报：文本与动画两种看法，共用一份 game.battle_animation 载荷。
// 动画模式为「斗法擂台·电影化」：中央纵深战场 + 左侧星铁式行动条 +
// 顶部固定主行动链头与响应记录 + 底部电影时间轴。
import { TEXT, fillText } from "../lib/text.js";
import * as Fx from "./fx.js";
import { createParticleField } from "./particles.js";
export function mount(host, ctx) {
  const root = host.querySelector("#reportRoot");
  const initialMode = ctx.params.get("mode") === "animation" ? "animation" : "text";
  const state = { mode: initialMode, payload: null, playing: false, speed: 1, t: 0, duration: 1, frame: 0, last: 0, cursor: 0, units: new Map(), formations: new Map(), env: null, floatStacks: new Map(), rayQueue: [], rayTimer: 0, chainHead: null, responseTurn: null, responses: [], actionQueue: [], actionActor: "", hudDirty: false };
  // 胜负、资源与动作的名称都来自载荷 labels（战报.json），页面不写死。
  const labels = () => (state.payload && state.payload.labels) || { results: {}, actions: {}, resources: {} };
  const resultLabel = (side) => labels().results[side] || labels().results.draw || "";

  function el(tag, cls, text) {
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
    const button = el("button", "icon-button");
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
    root.textContent = "";
    const box = el("section", "error-state");
    box.appendChild(el("p", "", TEXT.battleReadFailed + error.message));
    box.appendChild(el("p", "", TEXT.battleRetry));
    root.appendChild(box);
  }

  function mountPayload(payload) {
    if (!payload || payload.schema !== "game.battle_animation" || payload.version !== 1) {
      throw new Error(TEXT.battleVersionMismatch);
    }
    state.payload = payload;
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
    root.textContent = "";
    root.setAttribute("aria-busy", "false");
    const header = el("header", "report-header");
    const title = el("div", "report-title");
    title.appendChild(el("h1", "", state.payload.battle.title || TEXT.battleDefaultTitle));
    const sub = el("p", "report-sub");
    sub.appendChild(el("span", "", TEXT.battleScene));
    sub.lastChild.appendChild(el("b", "", state.payload.battle.scene || TEXT.battleUnknown));
    sub.appendChild(el("span", "", TEXT.battleResult));
    sub.lastChild.appendChild(el("b", "", resultLabel(state.payload.battle.result)));
    sub.appendChild(el("span", "", TEXT.battleActions));
    sub.lastChild.appendChild(el("b", "", String(state.payload.battle.actions || 0)));
    title.appendChild(sub);
    header.appendChild(title);
    const modes = el("div", "mode-switch");
    [[ "text", TEXT.battleText ], [ "animation", TEXT.battleAnimation ]].forEach(function (row) {
      const button = el("button", "", row[1]);
      button.type = "button";
      button.setAttribute("aria-pressed", String(state.mode === row[0]));
      button.addEventListener("click", function () { setMode(row[0]); });
      modes.appendChild(button);
    });
    header.appendChild(modes);
    root.appendChild(header);
    const main = el("main", "report-main");
    main.id = "reportMain";
    root.appendChild(main);
    renderMode();
  }

  function setMode(mode) {
    if (state.mode === mode) return;
    state.mode = mode;
    const buttons = root.querySelectorAll(".mode-switch button");
    buttons.forEach(function (button, index) {
      button.setAttribute("aria-pressed", String((index === 0 ? "text" : "animation") === mode));
    });
    renderMode();
  }

  function renderMode() {
    const main = root.querySelector("#reportMain");
    if (!main) return;
    main.textContent = "";
    root.classList.toggle("is-animation", state.mode === "animation");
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
    const wrap = el("section", "text-report");
    if (!state.payload.events.length) {
      wrap.appendChild(el("p", "text-empty", TEXT.battleEmpty));
      return wrap;
    }
    const events = state.payload.events.filter(function (event) { return event.type !== "status_sync"; });
    const pageSize = 250;
    let cursor = 0;
    let lastTurn = null;
    const more = el("button", "text-more", TEXT.battleLoadMore);
    more.type = "button";
    function appendPage() {
      const end = Math.min(cursor + pageSize, events.length);
      const fragment = document.createDocumentFragment();
      for (; cursor < end; cursor += 1) {
        const event = events[cursor];
        if (event.turn !== lastTurn) {
          lastTurn = event.turn;
          fragment.appendChild(el("h2", "text-turn", event.turn ? fillText(TEXT.battleTurn, { turn: event.turn }) : TEXT.battleOpening));
        }
        const line = el("div", "text-line");
        line.appendChild(el("span", "text-time", sec(event.t)));
        const body = el("div", "text-body type-" + eventStyle(event));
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
      const queue = el("span", "text-queue", " → " + names.join(" → "));
      frag.appendChild(queue);
    }
    // 连锁：reaction 事件附极版标记（挂起/封链），区分四种响应能力。
    if (event.type === "reaction") {
      const marks = [];
      if (event.extreme) marks.push("极");
      if (event.deferred) marks.push("挂起");
      if (event.sealed) marks.push("封链");
      if (marks.length) frag.appendChild(el("span", "text-reaction-mark", " [" + marks.join("/") + "]"));
    }
    return frag;
  }

  function renderAnimation() {
    const wrap = el("section", "animation");

    // 主行动与响应记录分槽；响应记录不等于待结算的链栈。
    const chain = el("div", "chain");
    const chainBar = el("div", "chain-bar");
    const chainHead = el("div", "chain-head");
    chainHead.appendChild(el("span", "chain-title", TEXT.battleLinkChain));
    const chainCount = el("span", "chain-count", "0 条响应");
    chainHead.appendChild(chainCount);
    chainBar.appendChild(chainHead);
    const chainAnchor = el("div", "chain-anchor");
    chainBar.appendChild(chainAnchor);
    const chainList = el("div", "chain-list");
    chainList.tabIndex = 0;
    chainList.setAttribute("aria-label", "响应记录，按战报顺序");
    chainBar.appendChild(chainList);
    chain.appendChild(chainBar);

    // ═══ 中部：左侧行动条 + 中央纵深擂台 ═══
    const arena = el("div", "arena");
    // 左侧星铁式行动条：竖排「接下来谁先动」，队首（下一位行动者）在顶，
    // 每格带头像 + 名字 + 速度进度，行动者高亮上移。
    const track = el("div", "action-track");
    const trackHead = el("div", "action-track-head");
    trackHead.appendChild(el("span", "", TEXT.battleActionOrder));
    track.appendChild(trackHead);
    const trackList = el("div", "action-track-list");
    track.appendChild(trackList);

    // 中央擂台
    const stage = el("div", "battle-stage");
    stage.id = "battleStage";

    const env = el("div", "env-layer");
    env.id = "envLayer";
    const envLine = el("div", "env-line");
    envLine.appendChild(el("span", "env-name", state.payload.environment ? state.payload.environment.name : TEXT.battleNoEnv));
    const envBar = el("div", "env-bar");
    envBar.appendChild(el("i"));
    envLine.appendChild(envBar);
    envLine.appendChild(el("span", "env-stage", state.payload.environment ? state.payload.environment.stage : ""));
    const legend = el("div", "vital-legend");
    [[ "health", TEXT.battleHealthShort ], [ "soul", TEXT.battleSoulShort ], [ "spirit", TEXT.battleSpiritShort ], [ "shield", TEXT.battleShieldShort ]].forEach(function (item) {
      const row = el("span", "vital-legend-item");
      row.appendChild(el("i", "vital-legend-dot " + item[0]));
      row.appendChild(el("span", "", item[1]));
      legend.appendChild(row);
    });
    envLine.appendChild(legend);
    env.appendChild(envLine);
    stage.appendChild(env);

    const grid = el("div", "battle-grid");
    const left = el("div", "side-column left");
    const right = el("div", "side-column right");
    left.appendChild(el("div", "side-title", TEXT.battleLeft));
    right.appendChild(el("div", "side-title", TEXT.battleRight));
    const center = el("div", "center-column");
    center.appendChild(el("div", "turn-badge", "0"));
    center.appendChild(el("div", "center-hint", TEXT.battleAction));
    grid.appendChild(left);
    grid.appendChild(center);
    grid.appendChild(right);
    stage.appendChild(grid);

    const rays = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    rays.setAttribute("class", "ray-layer");
    rays.setAttribute("id", "rayLayer");
    rays.setAttribute("aria-hidden", "true");
    stage.appendChild(rays);
    const fx = el("div", "fx-layer");
    fx.id = "fxLayer";
    stage.appendChild(fx);
    const banners = el("div", "banner-layer");
    banners.id = "bannerLayer";
    stage.appendChild(banners);
    // 浮尘粒子层：营造斗法场空气感（纯 CSS 动画，无需逐帧驱动）
    const motes = el("div", "motes");
    for (let i = 0; i < 36; i += 1) {
      const mote = el("span", "mote");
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
    const controls = el("div", "control-bar");
    const play = iconButton("play", TEXT.battlePlay);
    play.id = "playButton";
    const reset = iconButton("replay", TEXT.battleReplay);
    reset.id = "replayButton";
    const speedGroup = el("div", "speed-group");
    [1, 2, 3, 4, 16].forEach(function (value) {
      const button = el("button", "", value + "x");
      button.type = "button";
      button.setAttribute("aria-pressed", String(state.speed === value));
      button.addEventListener("click", function () {
        state.speed = value;
        speedGroup.querySelectorAll("button").forEach(function (item) { item.setAttribute("aria-pressed", String(item.textContent === value + "x")); });
      });
      speedGroup.appendChild(button);
    });
    const progress = el("div", "progress");
    progress.id = "progress";
    progress.tabIndex = 0;
    progress.setAttribute("role", "slider");
    progress.setAttribute("aria-label", TEXT.battleProgress);
    progress.setAttribute("aria-valuemin", "0");
    progress.setAttribute("aria-valuemax", "100");
    progress.setAttribute("aria-valuenow", "0");
    const fill = el("i");
    progress.appendChild(fill);
    // 关键帧节点：按行动数均匀撒 tick，让时间轴有「节奏」可循（超过 60 行动时抽稀）
    const actionCount = Math.max(0, Number(state.payload.battle.actions) || 0);
    if (actionCount > 0) {
      const step = actionCount <= 60 ? 1 : Math.ceil(actionCount / 60);
      for (let i = step; i < actionCount; i += step) {
        const tick = el("span", "tick");
        tick.style.left = (i / actionCount * 100).toFixed(2) + "%";
        progress.appendChild(tick);
      }
    }
    const clock = el("span", "control-time", "0.0 / " + sec(state.duration));
    controls.appendChild(play);
    controls.appendChild(reset);
    controls.appendChild(el("div", "spacer"));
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
    state.ui.left.querySelectorAll(".unit-card, .formation-card, .unit-grid").forEach(function (n) { n.remove(); });
    state.ui.right.querySelectorAll(".unit-card, .formation-card, .unit-grid").forEach(function (n) { n.remove(); });
    const ownedFormations = new Map();
    state.payload.formations.forEach(function (formation) {
      if (formation.owner_group) ownedFormations.set(formation.owner_group, formation);
    });
    state.payload.formations.forEach(function (formation) {
      if (formation.owner_group) return;
      const card = el("div", "formation-card");
      card.dataset.formation = formation.id;
      const head = el("div", "formation-head");
      head.appendChild(el("span", "formation-name", formation.name));
      head.appendChild(el("span", "", num(formation.start_capacity)));
      card.appendChild(head);
      const bar = el("div", "formation-bar");
      bar.appendChild(el("i"));
      card.appendChild(bar);
      const column = formation.side === "left" ? state.ui.left : state.ui.right;
      column.appendChild(card);
    });
    const grids = { left: el("div", "unit-grid"), right: el("div", "unit-grid") };
    state.ui.left.appendChild(grids.left);
    state.ui.right.appendChild(grids.right);
    const groups = [];
    const groupMap = new Map();
    state.payload.units.forEach(function (unit) {
      const key = unit.qq || unit.id;
      let group = groupMap.get(key);
      if (!group) {
        group = { side: unit.side, units: [] };
        groupMap.set(key, group);
        groups.push(group);
      }
      group.units.push(unit);
    });
    ["left", "right"].forEach(function (side) {
      const sideGroups = groups.filter(function (group) { return group.side === side; });
      const columns = unitColumns(sideGroups.length);
      grids[side].style.setProperty("--unit-columns", String(columns));
      grids[side].classList.add(sideGroups.length <= 4 ? "density-low" : sideGroups.length <= 9 ? "density-mid" : "density-high");
      sideGroups.forEach(function (group) {
        const slot = el("div", "unit-slot " + group.side);
        const pair = el("div", "unit-pair");
        group.units.sort(function (a, b) {
          return (a.kind === "player" ? 0 : 1) - (b.kind === "player" ? 0 : 1);
        });
        if (group.side === "left") group.units.reverse();
        group.units.forEach(function (unit) { pair.appendChild(makeUnitCard(unit)); });
        slot.appendChild(pair);
        const formation = ownedFormations.get(group.units[0].group);
        if (formation) slot.appendChild(makeFormationNode(formation));
        grids[side].appendChild(slot);
      });
    });
  }

  function unitColumns(count) {
    if (count <= 1) return 1;
    if (count <= 2) return 2;
    if (count <= 4) return 2;
    if (count <= 6) return 3;
    if (count <= 9) return 3;
    if (count <= 12) return 3;
    if (count <= 16) return 4;
    if (count <= 20) return 4;
    if (count <= 24) return 4;
    if (count <= 30) return 5;
    if (count <= 36) return 6;
    return 6;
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
    const flag = el("div", "unit-flag");
    flag.dataset.formation = formation.id;
    flag.title = formation.name + TEXT.battleCapacity + num(formation.start_capacity);
    const art = el("div", "flag-art");
    art.innerHTML = flagSvg(formation.side);
    flag.appendChild(art);
    const formationBar = el("div", "formation-bar");
    formationBar.appendChild(el("i"));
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
    const card = el("div", "unit-card " + unit.side);
    card.dataset.unit = unit.id;

    // 头像为主体：外圈阵营光环 + 等级角标
    const avatarKind = unit.avatar_kind || (unit.kind === "player" ? "player" : unit.kind === "companion" ? "companion" : "enemy");
    const avatarMode = unit.avatar_mode || (unit.kind === "player" && unit.qq ? "qq" : "generated");
    const avatarWrap = el("div", "avatar-wrap");
    const avatar = el("div", "avatar " + (unit.kind || "other") + " avatar-" + avatarKind);
    avatar.style.setProperty("--avatar-hue", String(seedHue(unit.avatar_seed || unit.id || unit.name)));
    avatar.appendChild(el("span", "avatar-fallback", unit.avatar_text || "?"));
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
    avatarWrap.appendChild(avatar);
    card.appendChild(avatarWrap);

    // 名字 + 等级
    const nameRow = el("div", "unit-name-row");
    nameRow.appendChild(el("div", "unit-name", unit.name));
    nameRow.appendChild(el("span", "unit-level", "Lv." + (unit.level || 0)));
    card.appendChild(nameRow);

    // 血条（带数值标签）：血/魂/神/盾
    const bars = el("div", "unit-bars");
    ["health", "soul", "spirit", "shield"].forEach(function (resource) {
      if (resource === "shield" && !(unit.max.shield > 0)) return;
      const bar = el("div", "bar " + resource);
      bar.dataset.resource = resource;
      const track = el("div", "bar-track");
      track.appendChild(el("i"));
      bar.appendChild(track);
      bar.appendChild(el("span", "bar-value"));
      bars.appendChild(bar);
    });
    card.appendChild(bars);

    card.appendChild(el("div", "unit-fate", ""));
    card.appendChild(el("div", "unit-cast", ""));
    const statuses = el("div", "unit-statuses");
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
        holder.appendChild(el("span", "status-chip " + status.category, status.name + (status.stacks > 1 ? "×" + status.stacks : "")));
      });
      if (value.statuses.length > 4) holder.appendChild(el("span", "status-chip", "+" + (value.statuses.length - 4)));
    }
  }

  // 星铁式行动条：按前瞻队列（action.queue）竖排，队首（下一位行动者）在顶部。
  // 每个节点用迷你头像 + 名字 + 速度进度条；行动者高亮上移到顶。
  // 队列空时清空轨道。
  function paintActionTrack(motion) {
    const list = state.ui.actionTrack;
    const actorId = state.actionActor;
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
      const node = el("div", "action-node");
      node.dataset.unit = id;
      const side = unit ? unit.side : "left";
      node.classList.add("side-" + side);
      const avatar = el("div", "action-avatar");
      const kind = unit ? (unit.avatar_kind || "other") : "other";
      avatar.classList.add("avatar-" + kind);
      avatar.style.setProperty("--avatar-hue", String(seedHue(unit ? (unit.avatar_seed || unit.id) : id)));
      const fallback = el("span", "avatar-fallback", unit ? (unit.avatar_text || "?") : "?");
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
      const body = el("div", "action-body");
      body.appendChild(el("div", "action-name", unit ? unit.name : id));
      const speedTrack = el("div", "action-speed");
      const speedFill = el("i");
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
    existing.forEach(node => node.remove());
    if (!motion) return;
    // 让仍在队列的单位从上一帧的位置滑到新位次，而不是全员重新入场。
    for (const node of list.children) {
      const previous = before.get(node);
      if (!previous) {
        node.animate([{ opacity: .45, transform: "translateY(7px)" }, { opacity: 1, transform: "none" }], hudTiming());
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

  const LINK_CHAIN_WINDOW = 12;

  function hudTiming() {
    return { duration: Math.max(100, 270 / state.speed), easing: "cubic-bezier(.2,.8,.2,1)" };
  }

  function paintHud(live) {
    if (!state.hudDirty) return;
    state.hudDirty = false;
    const motion = live && state.speed <= 4 && !matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (state.ui.paintedQueue !== state.actionQueue || state.ui.paintedActor !== state.actionActor) {
      paintActionTrack(motion);
      state.ui.paintedQueue = state.actionQueue;
      state.ui.paintedActor = state.actionActor;
    }
    paintLinkChain(motion);
  }

  function paintLinkChain(motion) {
    const { chainList: list, chainAnchor: anchor, chainCount: count } = state.ui;
    const head = state.chainHead;
    if (state.ui.paintedHead !== head) {
      state.ui.paintedHead = head;
      const node = el("div", head ? "link-node is-root" : "chain-placeholder");
      if (head) {
        const unit = state.unitIndex.get(head.actor);
        const avatar = el("span", "link-root-avatar", unit?.avatar_text || "?");
        avatar.style.setProperty("--avatar-hue", String(seedHue(unit?.avatar_seed || head.actor)));
        const body = el("div", "link-root-body");
        const basic = head.kind === "普通攻击前";
        node.classList.toggle("is-basic", basic);
        body.append(el("span", "link-kind", basic ? "链头 · 普攻" : "链头 · 主动"),
          el("span", "link-name", head.skill || "普通攻击"));
        node.append(avatar, body);
      } else {
        node.textContent = "尚无主行动";
      }
      anchor.replaceChildren(node);
      if (motion && head) node.animate([{ opacity: .55 }, { opacity: 1 }], hudTiming());
    }
    const responses = state.responses;
    const first = Math.max(0, responses.length - LINK_CHAIN_WINDOW);
    const nextCount = `${responses.length} 条响应${first ? ` · 显示近 ${LINK_CHAIN_WINDOW} 条` : ""}`;
    if (count.textContent !== nextCount) count.textContent = nextCount;
    const rollover = state.ui.paintedResponses !== responses;
    state.ui.paintedResponses = responses;
    // 同一数组只追加记录，按事件身份保留已有卡；切行动或拖动时才换整批数据。
    if (rollover) list.replaceChildren();
    while (list.firstElementChild && Number(list.firstElementChild.dataset.index) < first) {
      list.firstElementChild.remove();
    }
    const start = list.lastElementChild ? Number(list.lastElementChild.dataset.index) + 1 : first;
    for (let index = start; index < responses.length; index += 1) {
      const event = responses[index];
      const node = el("div", "link-node " + (event.ability_kind === "应对" ? "link-react" : "link-intent"));
      node.dataset.index = String(index);
      node.classList.toggle("is-extreme", !!event.extreme);
      node.classList.toggle("is-deferred", !!event.deferred);
      node.classList.toggle("is-sealed", !!event.sealed);
      node.append(el("span", "link-ordinal", String(event.chain_link || index + 1)),
        el("span", "link-name", event.skill || event.ability_kind), el("span", "link-kind"));
      list.appendChild(node);
      if (motion && index === responses.length - 1) {
        node.animate([{ opacity: .4, transform: "translateX(10px)" }, { opacity: 1, transform: "none" }], hudTiming());
      }
    }
    for (const node of list.children) {
      const event = responses[Number(node.dataset.index)];
      const relation = event.deferred ? "挂起" : event.chain_window === "应对" ?
        (event.chain_link === 1 ? "应对子链首节" : "应对子链") :
        head?.chain_window_id && event.chain_window_id === head.chain_window_id ? "同窗" :
        head?.root_chain != null && event.root_chain === head.root_chain ? "同根" :
        head?.root_chain != null && event.root_chain != null ? "其他根" : "";
      const label = [event.ability_kind, relation, event.chain_window, event.sealed ? "封链" : ""]
        .filter((part, index, parts) => part && parts.indexOf(part) === index).join(" · ");
      const kind = node.querySelector(".link-kind");
      if (kind.textContent !== label) kind.textContent = label;
      node.title = `${event.skill || event.ability_kind}｜${label}`;
    }
    if (start < responses.length || rollover) list.scrollLeft = list.scrollWidth;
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
    const owner = state.payload.units.find(function (unit) { return unit.kind === "player" && unit.group === formation.owner_group; });
    return owner ? state.ui.unitCards.get(owner.id) : null;
  }

  function rayElement(id) {
    if (!id || id === "system") return null;
    if (id === "environment") return state.ui.stage.querySelector(".env-layer");
    if (id.indexOf("formation:") === 0) return state.ui.formationCards.get(id);
    return state.ui.unitCards.get(id);
  }

  function showCast(id, text) {
    if (!state.ui) return;
    state.ui.stage.querySelectorAll(".unit-cast").forEach(function (node) { node.textContent = ""; node.parentElement.classList.remove("casting"); });
    const card = state.ui.unitCards.get(id);
    if (!card) return;
    const label = card.querySelector(".unit-cast");
    if (!label) return;
    label.textContent = text;
    card.classList.add("casting");
    Fx.castPulse(card);
    clearTimeout(card.castTimer);
    card.castTimer = setTimeout(function () { label.textContent = ""; card.classList.remove("casting"); }, 2400);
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
      state.actionActor = "";
      state.hudDirty = true;
    }
    if (event.type === "turn_start") {
      state.actionActor = event.actor;
      state.actionQueue = event.queue;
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
        state.chainHead = event;
        state.hudDirty = true;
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
        // 技能横幅：只要有具体技能名（非普攻占位），就弹一次演出焦点横幅。
        // 之前把 animation 为 attack/other 的动作排除在外，导致宗门战里 57/104 个动作「无声」；
        // 现在只要技能名有意义就弹出，普攻（无技能名/占位）仍保持克制不弹。
        const isSkill = event.skill && event.skill !== TEXT.battleAction && event.skill !== "普通攻击";
        if (isSkill) {
          // 大招（群攻/连击/吸取）用更强的过场；单体技能用标准横幅
          const isBig = event.animation === "aoe" || event.animation === "combo" || event.animation === "drain";
          showBanner(event.skill, isBig ? "ult" : "skill");
          if (isBig) Fx.slowmo(state.ui.stage, 0.4, 0.55);
        }
      }
      if (state.ui.centerBadge) state.ui.centerBadge.textContent = String(event.turn || 0);
      return;
    }
    if (event.type === "reaction") {
      // 应对（功法）与应式（真意）都是监听事件触发的响应能力，但演出层次不同：
      // 应对带精神/冷却代价、是玩家主动构筑的反击手段，弹「应对」分色大字；
      // 应式是插入当前链的灵性触发，用轻量小字提示，不抢主动/应对的镜头。
      const card = state.ui.unitCards.get(event.source);
      // 按实际记录追加，不反转结算过程中已经产生的战报事件。
      state.responses.push(event);
      state.hudDirty = true;
      if (!silent) {
        if (event.ability_kind === "应对") {
          showBanner(event.skill || "应对", "react");
          if (card) Fx.castPulse(card);
        } else if (event.ability_kind === "应式") {
          if (card) floatOn(card, (event.skill || "应式"), "intent");
        }
      }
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
