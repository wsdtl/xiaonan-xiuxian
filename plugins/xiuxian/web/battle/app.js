// 战报：文本与动画两种看法，共用一份 game.battle_animation 载荷。
// 动画模式为「斗法擂台·电影化」：中央纵深战场 + 左侧星铁式行动条 +
// 顶部显示当前窗口的链节编号，底部是播放时间轴。
import { TEXT, fillText } from "../lib/text.js";
export function mount(root, ctx) {
  const report = root.querySelector("#reportRoot");
  const viewport = report.parentElement;
  viewport.classList.add("battle-viewport");
  const initialMode = ctx.params.get("mode") === "animation" ? "animation" : "text";
  const state = { mode: initialMode, payload: null, playing: false, speed: 1, t: 0, duration: 1, frame: 0, last: 0, cursor: 0, units: new Map(), formations: new Map(), env: null, responseTurn: null, chainProgress: new Map(), actionQueue: [], actionActor: "", hudDirty: false };
  // 胜负、资源与动作的名称都来自载荷 labels（战报.json），页面不写死。
  const labels = () => (state.payload && state.payload.labels) || { resources: {} };

  const resourceOrder = ["health", "soul", "spirit", "shield"];
  const statusSignatures = new WeakMap();
  const playbackAnimations = new Set();
  const screenAnimations = new WeakSet();
  const settlementTypes = new Set(["damage", "miss", "heal", "shield", "revive", "status_add", "status_remove", "status_stack"]);
  let pendingSettlement = null;
  // 飞行、伤害拖尾、浮字、非伤害拖尾、命中绽放：全部是屏幕毫秒。
  const settlementTimings = new Map([
    [1, [125, 380, 540, 350, 310]],
    [2, [112, 365, 520, 335, 295]],
    [4, [98, 350, 500, 320, 280]],
    [6, [92, 345, 480, 310, 265]],
    [8, [88, 340, 470, 300, 255]],
    [10, [84, 335, 460, 290, 245]],
    [12, [80, 330, 450, 280, 235]],
    [14, [110, 340, 445, 275, 230]],
    [15, [105, 335, 440, 270, 225]],
    [16, [100, 330, 435, 265, 220]],
  ]);
  // 同类演出用单个轮廓，避免为每枚火花创建和滤镜合成独立图层。
  const impactShapes = {
    damage: "M-25 0a25 25 0 1 0 50 0a25 25 0 1 0-50 0 M-9 0 0-9 9 0 0 9Z M-37-13l7 3 M30 10l8 4 M-27 27l6-6 M22-22l6-6 M0-41v9 M0 33v8",
    critical: "M0-38 8-16 28-27 18-8 40 0 18 8 28 27 8 16 0 38-8 16-28 27-18 8-40 0-18-8-28-27-8-16Z M-49-22l9 4 M38 18l12 6 M-38 38l9-9 M29-29l9-9 M0-55v9 M0 45v10 M-14 0 0-12 14 0 0 12Z",
    heal: "M-30 0a30 30 0 1 0 60 0a30 30 0 1 0-60 0 M-8 0h16 M0-8v16",
    shield: "M0-30 25-22v17Q23 15 0 30-23 15-25-5v-17Z",
    status: "M0-26 23 0 0 26-23 0Z M-9 0h18",
    control: "M-24-11-11-24h22l13 13v22L11 24h-22L-24 11Z M-8-8 8 8 M-8 8 8-8",
    formation: "M-47-16H47V16H-47Z M-33-24H33V24H-33Z M-47 0H47 M0-24V24 M-47-16l-8-5 m102 5 8-5 M-47 16l-8 5 m102-5 8 5",
    wave: "M-50 0a50 22 0 1 0 100 0a50 22 0 1 0-100 0 M-38 0a38 15 0 1 0 76 0a38 15 0 1 0-76 0",
    environment: "M-52 0a52 24 0 1 0 104 0a52 24 0 1 0-104 0 M-36 0a36 14 0 1 0 72 0a36 14 0 1 0-72 0",
    charge: "M-55-10q13-10 27 0t27 0t27 0t27 0 M-45 3q11-8 22 0t22 0t22 0t22 0 M-34 15q8-6 17 0t17 0t17 0t17 0",
    medicine: "M-30-16 0-35 30-16 30 16 0 35-30 16Z M-12 0 0-12 12 0 0 12Z M0-45v5 M0 40v5 M-40 0h5 M35 0h5",
    revive: "M-30 9Q-34-32 0-36Q34-32 30 9L0 32Z M-15-4l15-14 15 14 M-10 9 0 0 10 9",
    dispel: "M-32-19l15 10-4-23 M32-19 17-9l4-23 M-32 19l15-10-4 23 M32 19 17 9l4 23",
    fracture: "M-37-13-25-25-3-22-11-3-2 2-17 25-32 14Z M6-24 27-24 36-11 27 16 5 28 13 4 4-1Z",
    cast: "M-28 0Q0-29 28 0Q0 29-28 0 M-16 0Q0-13 16 0Q0 13-16 0",
    rotation: "M-37 4Q-16-29 18-13L10-22 M37-4Q16 29-18 13L-10 22",
    down: "M-28-13-12 4 0-8 13 4 28-13 M-21 11 0 23 21 11",
  };
  const cardTiming = { duration: 150, easing: "cubic-bezier(.18,.78,.24,1)" };
  const chainObserver = new ResizeObserver(entries => {
    for (const { target } of entries) {
      const cards = target.querySelector(".chain-window-cards");
      if (cards) layoutChainCards(target, cards, true);
    }
  });
  const statusObserver = new ResizeObserver(entries => {
    for (const { target } of entries) {
      const holder = target.classList.contains("unit-statuses") ? target : target.parentElement;
      if (!holder) continue;
      const overflowing = holder.firstElementChild.offsetWidth > holder.clientWidth;
      holder.classList.toggle("is-overflowing", overflowing);
      if (overflowing) holder.tabIndex = 0;
      else holder.removeAttribute("tabindex");
    }
  });
  function fitAnimationCanvas() {
    if (state.mode !== "animation") return;
    const top = Math.max(0, viewport.getBoundingClientRect().top + window.scrollY);
    viewport.style.setProperty("--battle-top", `${top}px`);
  }
  const viewportObserver = new ResizeObserver(fitAnimationCanvas);
  viewportObserver.observe(viewport);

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
    state.mainActions = new Map();
    const stepsByWindow = new Map();
    for (const event of payload.events) {
      if (event.type === "action" && event.main_action) state.mainActions.set(event.turn, event);
      if (!isChainStep(event)) continue;
      const id = event.chain_window_id;
      if (!stepsByWindow.has(id)) stepsByWindow.set(id, new Map());
      const steps = stepsByWindow.get(id);
      if (!steps.has(event.chain_link)) steps.set(event.chain_link, event);
    }
    state.chainCards = new Map([...stepsByWindow].map(([id, steps]) =>
      [id, [...steps.values()].sort((a, b) => a.chain_link - b.chain_link)]));
    indexChainPlayback(payload.events, stepsByWindow);
    indexDamageEffects(payload.events);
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
    const headline = make("h1", "", state.payload.battle.title || TEXT.battleDefaultTitle);
    headline.title = headline.textContent;
    const back = make("a", "report-back", "返回战报入口");
    back.href = "/battle";
    title.append(back, headline);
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
    statusObserver.disconnect();
    main.textContent = "";
    report.classList.toggle("is-animation", state.mode === "animation");
    viewport.classList.toggle("is-animation", state.mode === "animation");
    fitAnimationCanvas();
    if (state.mode === "text") {
      pause();
      pendingSettlement = null;
      for (const animation of playbackAnimations) animation.cancel();
      playbackAnimations.clear();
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

    // 同窗只展示实际记录的链节编号。
    const chain = make("div", "chain");
    const chainBar = make("div", "chain-bar");
    const chainHead = make("div", "chain-head");
    const sealedLabel = make("span", "chain-sealed-label", "已封窗");
    sealedLabel.hidden = true;
    const suspendedLabel = make("span", "chain-suspended-label");
    suspendedLabel.hidden = true;
    chainHead.append(make("span", "chain-title", TEXT.battleLinkChain), sealedLabel, suspendedLabel);
    chainBar.appendChild(chainHead);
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
    const lines = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    lines.classList.add("settlement-lines");
    lines.setAttribute("aria-hidden", "true");
    stage.appendChild(lines);
    const fieldCues = make("div", "field-cues");
    const fieldLabels = new Map(["left", "right", "environment"].map(side => {
      const label = make("span", `field-cue cue-${side}`);
      label.hidden = true;
      fieldCues.appendChild(label);
      return [side, label];
    }));
    stage.appendChild(fieldCues);

    const env = make("div", "env-layer");
    env.id = "envLayer";
    const envLine = make("div", "env-line");
    envLine.appendChild(make("span", "env-name", state.payload.environment ? state.payload.environment.name : TEXT.battleNoEnv));
    const envBar = make("div", "env-bar");
    envBar.appendChild(make("i"));
    envLine.appendChild(envBar);
    envLine.appendChild(make("span", "env-stage", state.payload.environment ? state.payload.environment.stage : ""));
    const legend = make("div", "vital-legend");
    resourceOrder.forEach(function (resource) {
      const row = make("span", "vital-legend-item");
      row.appendChild(make("i", "vital-legend-dot " + resource));
      row.appendChild(make("span", "", resourceLabel(resource)));
      legend.appendChild(row);
    });
    envLine.appendChild(legend);
    env.appendChild(envLine);
    stage.appendChild(env);

    const grid = make("div", "battle-grid");
    const left = make("div", "side-column left");
    const right = make("div", "side-column right");
    const center = make("div", "center-column");
    center.appendChild(make("div", "turn-badge", "0"));
    center.appendChild(make("div", "center-hint", TEXT.battleAction));
    grid.appendChild(left);
    grid.appendChild(center);
    grid.appendChild(right);
    stage.appendChild(grid);
    grid.addEventListener("scroll", event => {
      if (event.target.classList.contains("unit-grid")) lines.replaceChildren();
    }, true);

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
    settlementTimings.forEach(function (_, value) {
      const button = make("button", "", value + "×");
      button.type = "button";
      button.setAttribute("aria-pressed", String(state.speed === value));
      button.addEventListener("click", function () {
        state.speed = value;
        // 已出手的特效保留原时序，新结算才采用新档位。
        for (const animation of playbackAnimations) {
          if (!screenAnimations.has(animation)) animation.updatePlaybackRate(value);
        }
        speedGroup.querySelectorAll("button").forEach(item => item.setAttribute("aria-pressed", String(item === button)));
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

    state.ui = { stage: stage, lines: lines, fieldLabels, left: left, right: right, centerBadge: center.querySelector(".turn-badge"), envBar: envBar.querySelector("i"), envStage: envLine.querySelector(".env-stage"), fill: fill, clock: clock, play: play, progress: progress, actionTrack: trackList, chainList: chainList };
    state.ui.sealedLabel = sealedLabel;
    state.ui.suspendedLabel = suspendedLabel;
    chainObserver.disconnect();
    chainObserver.observe(chainList);
    buildUnits();
    state.ui.unitCards = new Map(Array.from(stage.querySelectorAll("[data-unit]"), card => [card.dataset.unit, card]));
    state.ui.formationCards = new Map(Array.from(stage.querySelectorAll("[data-formation]"), card => [card.dataset.formation, card]));
    if (state.t || state.cursor) seek(state.t);
    else {
      resetVisual();
      updateControls();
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

  function formationColumnSizes(count) {
    if (count < 3) return count ? [count] : [];
    const columns = Math.max(2, Math.ceil(count / 4));
    const base = Math.floor(count / columns);
    const extra = count % columns;
    return Array.from({ length: columns }, (_, index) => base + Number(index >= columns - extra));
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
    const largest = formationColumnSizes(count);
    const lineups = [...groups.left.values(), ...groups.right.values()];
    const members = Math.max(1, ...lineups.map(group => group.units.length));
    const density = count <= 4 ? "density-low" : count <= 9 ? "density-mid" : "density-high";
    // 双方按更密的一侧选择同一套规格，不随播放中的状态变化。
    const stage = state.ui.stage;
    stage.style.setProperty("--unit-columns-max", Math.max(1, largest.length));
    stage.style.setProperty("--unit-rows-max", Math.max(1, ...largest));
    stage.style.setProperty("--unit-members", members);
    stage.style.setProperty("--unit-flag-space", lineups.some(group => group.formations.length) ? "clamp(20px, 3.2cqw, 46px)" : "0px");
    stage.style.setProperty("--formation-rail-h", standalone.left.length || standalone.right.length ? "36px" : "0px");
    for (const side of ["left", "right"]) {
      const column = state.ui[side];
      if (standalone.left.length || standalone.right.length) {
        const rail = make("div", "formation-rail");
        for (const formation of standalone[side]) rail.appendChild(makeFormationNode(formation));
        column.appendChild(rail);
      }
      const grid = make("div", "unit-grid " + density);
      const sizes = formationColumnSizes(groups[side].size);
      grid.style.setProperty("--unit-columns", Math.max(1, sizes.length));
      grid.style.setProperty("--unit-rows", Math.max(1, ...sizes));
      const lineup = [...groups[side].values()];
      let cursor = 0;
      for (const size of sizes) {
        const rank = make("div", "unit-rank");
        for (const group of lineup.slice(cursor, cursor + size)) {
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
          rank.appendChild(slot);
        }
        cursor += size;
        // 只镜像列的摆放，不把纵向滚动容器变成 RTL；招式标签溢出时阵容不会横滑。
        if (side === "left") grid.prepend(rank);
        else grid.appendChild(rank);
      }
      column.appendChild(grid);
    }
  }

  let flagCount = 0;
  function flagSvg() {
    // 每面旗的渐变独立；SVG 默认旗杆在左、旗面朝右，左军用样式镜像。
    const id = "battle-flag-cloth-" + (++flagCount);
    return '<svg class="flag-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 34 54" preserveAspectRatio="none" aria-hidden="true">' +
      '<defs><linearGradient id="' + id + '" x1="0" y1="0" x2="1" y2="1">' +
      '<stop class="flag-stop-a" offset="0"/><stop class="flag-stop-b" offset="0.55"/><stop class="flag-stop-c" offset="1"/>' +
      '</linearGradient></defs>' +
      '<path class="flag-gold-stroke" d="M7 3V51" stroke-width="2.4" stroke-linecap="round"/>' +
      '<circle class="flag-gold-fill" cx="7" cy="3" r="2.6"/>' +
      '<g class="flag-cloth"><path class="flag-gold-stroke" d="M7 7 Q19 5 32 11 L26 25 Q16 24 7 29 Z" fill="url(#' + id + ')" stroke-width="1.1"/>' +
      '<path class="flag-ink-stroke" d="M12 13 L24 15 L21 22 L12 25 Z" fill="none" stroke-width="1" opacity="0.6"/>' +
      '<circle class="flag-ink-fill" cx="24" cy="18" r="1.2" opacity="0.8"/></g>' +
      '<path class="flag-tone-fill" d="M7 34 L15 36 L13 43 L7 41 Z" opacity="0.95"/>' +
      '<path class="flag-gold-fill" d="M7 46 l5 -2 v5 l-5 2 z" opacity="0.85"/>' +
      '<path class="flag-tone-stroke" d="M7 3V51" stroke-width="0.8" opacity="0.45"/>' +
      '</svg>';
  }

  function makeFormationNode(formation) {
    const flag = make("div", "unit-flag " + formation.side);
    flag.dataset.formation = formation.id;
    flag.innerHTML = flagSvg();
    return flag;
  }

  function paintFormation(id, silent) {
    const flag = state.ui.formationCards.get(id);
    const value = state.formations.get(id);
    if (!flag || !value) return;
    const fraction = value.start > 0 ? Math.min(1, value.capacity / value.start) : 0;
    flag.classList.toggle("has-motion", !silent && allowsHudMotion());
    flag.classList.toggle("broken", fraction === 0);
    flag.style.setProperty("--flag-brightness", String(fraction));
    flag.title = formationById(id).name + TEXT.battleCapacity + num(value.capacity) + "/" + num(value.start);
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
    avatarWrap.append(avatar, make("div", "unit-fate"), make("div", "unit-cast"));
    card.appendChild(avatarWrap);

    card.appendChild(make("span", "unit-level", "Lv." + (unit.level || 0)));

    // 血条（带数值标签）：血/魂/神/盾
    const bars = make("div", "unit-bars");
    resourceOrder.forEach(function (resource) {
      const bar = make("div", "bar " + resource);
      bar.dataset.resource = resource;
      const track = make("div", "bar-track");
      track.appendChild(make("i"));
      bar.appendChild(track);
      bar.appendChild(make("span", "bar-value"));
      bars.appendChild(bar);
    });
    card.appendChild(bars);

    const statuses = make("div", "unit-statuses");
    const strip = make("div", "status-strip");
    statuses.appendChild(strip);
    statusObserver.observe(statuses);
    statusObserver.observe(strip);
    statuses.setAttribute("aria-label", "状态");
    card.appendChild(statuses);
    return card;
  }

  function resetVisual(paint = true) {
    if (!state.ui) return;
    pendingSettlement = null;
    state.ui.lines.replaceChildren();
    for (const label of state.ui.fieldLabels.values()) label.hidden = true;
    state.responseTurn = null;
    state.chainProgress.clear();
    state.ui.seenChainWindows = new Set();
    state.ui.chainScrollByWindow = new Map();
    state.ui.chainList.replaceChildren();
    state.activeChainWindow = "";
    state.chainDeparture = null;
    state.chainExit = null;
    state.chainFinished = [];
    state.chainOpening = null;
    state.beatLeft = 0;
    for (const animation of playbackAnimations) animation.cancel();
    playbackAnimations.clear();
    state.actionQueue = [];
    state.actionActor = "";
    state.hudDirty = true;
    if (paint) paintHud(false);
    state.ui.activeCard?.classList.remove("active");
    state.ui.activeCard = null;
    state.ui.unitCards.forEach(card => {
      card.castAnimation = null;
      card.querySelectorAll(".settlement-pop").forEach(node => node.remove());
      card.classList.remove("hurt", "casting");
      card.querySelector(".unit-cast").textContent = "";
    });
    state.units.clear();
    state.formations.clear();
    state.payload.units.forEach(function (unit) {
      const start = unit.start || {};
      const dead = (Number(start.health) || 0) <= 0 || (Number(start.soul) || 0) <= 0;
      state.units.set(unit.id, { health: start.health, soul: start.soul, spirit: start.spirit, shield: start.shield, max: Object.assign({}, unit.max), statuses: (unit.statuses || []).slice().reverse(), dead: dead });
    });
    for (const formation of state.payload.formations) {
      const start = formation.start_capacity;
      state.formations.set(formation.id, { capacity: start, start });
      if (paint) paintFormation(formation.id, true);
    }
    if (paint) paintUnits();
    const env = state.payload.environment;
    if (state.ui.envBar) state.ui.envBar.style.width = env ? ratio(env.damage_ratio || 0) + "%" : "0%";
    if (state.ui.envStage) state.ui.envStage.textContent = env ? (env.stage || "") : "";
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
    resourceOrder.forEach(function (resource) {
      const row = card.querySelector(".bar." + resource);
      if (!row) return;
      const maximum = Math.max(0, Number(value.max[resource]) || 0);
      const current = Math.max(0, Number(value[resource]) || 0);
      const fill = row.querySelector(".bar-track i") || row.querySelector("i");
      if (fill) fill.style.width = (maximum > 0 ? Math.min(100, current / maximum * 100) : 0) + "%";
      const valueLabel = row.querySelector(".bar-value");
      if (valueLabel) valueLabel.textContent = maximum > 0 ? num(current) : "";
      row.title = resourceLabel(resource) + " " + num(current) + "/" + num(maximum);
    });
    const holder = card.querySelector(".unit-statuses");
    if (holder) {
      const signature = JSON.stringify(value.statuses);
      if (statusSignatures.get(holder) === signature) return;
      statusSignatures.set(holder, signature);
      const strip = holder.firstElementChild;
      const chips = value.statuses.map(status => {
        const text = status.name + (status.stacks > 1 ? "×" + status.stacks : "");
        const chip = make("span", "status-chip " + status.category, text);
        chip.title = status.duration > 0 ? `${text} · 剩余 ${status.duration} 次行动` : text;
        return chip;
      });
      const changed = strip.childElementCount !== chips.length || chips.some((chip, index) => {
        const previous = strip.children[index];
        return previous.textContent !== chip.textContent || previous.className !== chip.className;
      });
      if (changed) {
        strip.replaceChildren(...chips);
        holder.scrollLeft = 0;
        strip.getAnimations().forEach(animation => { animation.currentTime = 0; });
      } else {
        chips.forEach((chip, index) => { strip.children[index].title = chip.title; });
      }
    }
  }

  // 星铁式行动条：按前瞻队列（action.queue）竖排，队首（下一位行动者）在顶部。
  // 每个节点用迷你头像 + 名字 + 速度进度条；行动者高亮上移到顶。
  // 队列空时清空轨道。
  function paintActionTrack(motion) {
    const list = state.ui.actionTrack;
    const actorId = state.actionActor;
    const existing = new Map(Array.from(list.children).filter(node => !node.dataset.leaving).map(node => [node.dataset.unit, node]));
    const entries = state.actionQueue.filter(entry => entry.id !== actorId);
    if (actorId) entries.unshift({ id: actorId, wait: 0 });
    const previousHead = existing.keys().next().value;
    const swap = motion && actorId && previousHead !== actorId;
    const before = new Map();
    if (swap || !motion) {
      list.querySelectorAll("[data-leaving]").forEach(node => {
        node.getAnimations().forEach(animation => animation.cancel());
        node.remove();
      });
      for (const node of existing.values()) {
        if (swap) before.set(node, node.getBoundingClientRect());
        node.getAnimations().forEach(animation => animation.cancel());
      }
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
      if (!swap) {
        node.getAnimations().forEach(animation => animation.cancel());
        node.remove();
        continue;
      }
      const previous = before.get(node);
      const bounds = list.getBoundingClientRect();
      node.dataset.leaving = "true";
      Object.assign(node.style, { position: "absolute", pointerEvents: "none",
        top: `${previous.top - bounds.top + list.scrollTop}px`,
        left: `${previous.left - bounds.left + list.scrollLeft}px`, width: `${previous.width}px` });
      slideCard(node, false, () => node.remove());
    }
    if (!swap) return;
    // 让仍在队列的单位从上一帧的位置滑到新位次，而不是全员重新入场。
    for (const node of list.children) {
      if (node.dataset.leaving) continue;
      const previous = before.get(node);
      if (!previous) {
        slideCard(node, true);
        continue;
      }
      slideFromPosition(node, previous);
    }
  }

  function slideCard(node, entering, finish, chainExit = false) {
    const resting = { opacity: 1, transform: "translateX(0)" };
    const outside = { opacity: 0, transform: entering ? "translateX(-24px)" : "translateX(24px)" };
    if (!chainExit) return animatePlayback(node, entering ? [outside, resting] : [resting, outside], cardTiming, finish);
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    // 退卡按屏幕时间计，不卡在低速开关里；高速也给每张卡留下独立一拍。
    return animatePlayback(node, reduced ? [{ opacity: 1 }, { opacity: 0 }] : [resting, outside],
      { ...cardTiming, duration: Math.max(54, 150 - (state.speed - 1) * 7) }, finish, true);
  }

  function slideFromPosition(node, previous) {
    const next = node.getBoundingClientRect();
    const x = previous.left - next.left;
    const y = previous.top - next.top;
    if (Math.abs(x) + Math.abs(y) > 1) {
      return animatePlayback(node, [{ transform: `translate(${x}px, ${y}px)` }, { transform: "none" }], cardTiming);
    }
  }

  function allowsHudMotion() {
    return state.speed <= 4 && !matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function animatePlayback(node, frames, duration, finish, screenTime = false) {
    const animation = node.animate(frames, duration);
    if (screenTime) screenAnimations.add(animation);
    else animation.playbackRate = state.speed;
    playbackAnimations.add(animation);
    animation.oncancel = () => playbackAnimations.delete(animation);
    animation.onfinish = () => {
      playbackAnimations.delete(animation);
      finish?.();
    };
    return animation;
  }

  function indexChainPlayback(events, stepsByWindow) {
    const last = new Map();
    const started = new Map();
    const parents = new Map();
    const owner = event => stepsByWindow.get(event.chain_window_id)?.get(event.chain_link);
    for (const [index, event] of events.entries()) {
      const id = event.chain_window_id;
      if (id && event.parent_chain_window_id && !parents.has(id)) {
        const parent = started.get(event.parent_chain_window_id);
        if (parent) parents.set(id, parent);
      }
      const step = owner(event);
      if (step === event) started.set(id, step);
      if (step && started.get(id) === step) last.set(step, index);
      // 派生窗口只延长父卡的演出范围，不把子窗的任何结果算成父卡结果。
      for (let parent = parents.get(id); parent; parent = parents.get(parent.chain_window_id)) {
        last.set(parent, index);
      }
    }
    state.chainParents = parents;
    state.chainEnds = new Map();
    // 先收子窗、再收父窗；子窗一定是后开始的。
    for (const [step, index] of [...last].reverse()) {
      if (!state.chainEnds.has(index)) state.chainEnds.set(index, []);
      state.chainEnds.get(index).push(step);
    }
    const results = new Set(["damage", "miss", "heal", "shield", "revive", "resource",
      "status_add", "status_remove", "status_stack", "resource_limits", "unit_down", "formation_impact"]);
    const lastVisible = new Map();
    for (const [index, event] of events.entries()) {
      const step = owner(event);
      if (step && (event === step || results.has(event.type))) lastVisible.set(step, index);
    }
    state.chainBeats = events.map((event, index) => {
      const step = owner(event);
      if (!step || !(event === step || results.has(event.type))) return 0;
      let dense = stepsByWindow.get(step.chain_window_id).size > 1;
      for (let parent = parents.get(step.chain_window_id); parent && !dense; parent = parents.get(parent.chain_window_id)) {
        dense = stepsByWindow.get(parent.chain_window_id).size > 1;
      }
      const span = event === step ? (sealsWindow(step) ? 300 : 190) : 340;
      // 最后一条可见结果要先播完；其余事件只补足原时间差不足的部分。
      if (lastVisible.get(step) === index && results.has(event.type)) return span;
      return dense ? Math.max(0, span - (events[index + 1]?.t - event.t || 0)) : 0;
    });
  }

  function indexDamageEffects(events) {
    const targetHits = new Map();
    const effects = new Map();
    for (const event of events) {
      if (event.type !== "damage" || !event.damage_effect) continue;
      const effect = event.damage_effect.split(":", 1)[0];
      const key = JSON.stringify([event.damage_effect, event.source, event.target]);
      if (!targetHits.has(key)) targetHits.set(key, []);
      targetHits.get(key).push(event);
      if (!effects.has(effect)) effects.set(effect, []);
      effects.get(effect).push(event);
    }
    state.damageHits = new Map();
    for (const hits of targetHits.values()) {
      if (hits.length !== 2 || hits[0].resource === hits[1].resource) continue;
      state.damageHits.set(hits[0], { first: hits[0], crit: hits.some(event => event.crit) });
      state.damageHits.set(hits[1], { first: hits[0] });
    }
    state.damageWaves = new Map();
    for (const hits of effects.values()) {
      const targets = [...new Set(hits.map(event => event.target))];
      if (targets.length > 1) state.damageWaves.set(hits.at(-1), targets);
    }
  }

  function sealsWindow(event) {
    return event.type === "reaction" && event.extreme && event.sealed && !event.deferred;
  }

  function paintHud(live) {
    if (!state.hudDirty) return;
    state.hudDirty = false;
    const motion = live && allowsHudMotion();
    if (state.ui.paintedQueue !== state.actionQueue || state.ui.paintedActor !== state.actionActor) {
      paintActionTrack(motion);
      if (state.ui.paintedActor !== state.actionActor) {
        const card = state.ui.unitCards.get(state.actionActor);
        if (card) {
          const grid = card.closest(".unit-grid");
          const bounds = grid.getBoundingClientRect();
          const slot = card.closest(".unit-slot").getBoundingClientRect();
          const top = (slot.top - bounds.top) - 24;
          const bottom = (slot.bottom - bounds.bottom) + 4;
          grid.scrollTop += Math.min(0, top) || Math.max(0, bottom);
        }
      }
      state.ui.paintedQueue = state.actionQueue;
      state.ui.paintedActor = state.actionActor;
    }
    paintLinkChain(motion);
  }

  function isChainStep(event) {
    return event.chain_window_id && Number.isInteger(event.chain_link) && event.chain_link > 0 &&
      (event.type === "reaction" ? !event.deferred : event.type === "action" &&
        (event.main_action || event.kind === "使用丹药前"));
  }

  function layoutChainCards(list, cards, follow = false) {
    const count = cards.childElementCount;
    if (!count) return;
    const current = cards.querySelector(".is-current");
    const width = cards.firstElementChild.offsetWidth;
    const available = list.clientWidth - 46;
    // 当前卡后不叠，其余卡只收间距；至少露出编号。
    const openGap = current?.nextElementSibling ? 1 : 0;
    const gaps = count - 1 - openGap;
    const stride = gaps > 0
      ? Math.max(34, Math.min(width + 4, (available - width - openGap * (width + 4)) / gaps))
      : width + 4;
    cards.style.setProperty("--chain-overlap", `${stride - width}px`);
    if (follow && current) {
      // 卡整张可见就保留视口；只滚动遮住当前卡的那一截。
      const start = current.offsetLeft - 6;
      const end = current.offsetLeft + width + 34 - list.clientWidth;
      const position = list.scrollLeft;
      if (position > start) list.scrollLeft = start;
      else if (position < end) list.scrollLeft = end;
    }
  }

  function suspendedParent(id) {
    const step = state.chainParents.get(id);
    const parent = step && state.chainProgress.get(step.chain_window_id);
    return parent && parent.current === step && !parent.resolved.has(step) ? step : null;
  }

  function resumeParent(id) {
    const parent = suspendedParent(id);
    const progress = state.chainProgress.get(id);
    if (!parent || state.activeChainWindow !== id ||
        !state.chainCards.get(id).every(step => progress.resolved.has(step))) return false;
    state.activeChainWindow = parent.chain_window_id;
    state.hudDirty = true;
    return true;
  }

  function paintLinkChain(motion) {
    const list = state.ui.chainList;
    const id = state.activeChainWindow;
    const active = state.chainProgress.get(id);
    const parent = suspendedParent(id);
    const label = state.ui.suspendedLabel;
    label.hidden = !parent;
    label.textContent = parent ? `父链暂挂\n${parent.chain_link} · ${parent.skill}` : "";
    label.title = parent ? `父链暂挂：${parent.chain_link} · ${parent.skill}` : "";
    const step = state.chainDeparture?.chain_window_id === id ? state.chainDeparture : null;
    state.chainDeparture = null;
    const focus = step || active?.current;
    const flash = motion && focus && focus === state.chainOpening && sealsWindow(focus);
    state.chainOpening = null;
    state.ui.sealedLabel.hidden = !active?.sealed;
    list.setAttribute("aria-label", active?.sealed ? "当前连锁窗口（已封窗）" : "当前连锁窗口");
    const pending = (state.chainCards.get(id) || []).filter(event => !active?.resolved.has(event) || step === event);
    const previousWindow = list.firstElementChild?.dataset.window;
    if (previousWindow && previousWindow !== id) state.ui.chainScrollByWindow.set(previousWindow, list.scrollLeft);
    if (!pending.length) {
      list.replaceChildren();
      return;
    }
    const sameWindow = list.firstElementChild?.dataset.window === id;
    const cards = sameWindow ? list.firstElementChild : make("div", "chain-window-cards");
    cards.dataset.window = id;
    const before = new Map();
    const existing = new Map();
    for (const node of cards.children) {
      existing.set(Number(node.dataset.link), node);
      if (motion) before.set(node, node.getBoundingClientRect());
      node.chainMove?.cancel();
    }
    let current;
    for (const [index, event] of pending.entries()) {
      let node = existing.get(event.chain_link);
      if (!node) {
        const kind = event.type === "action"
          ? (event.kind === "普通攻击前" ? "普攻" : "主动")
          : `${event.extreme ? "极" : ""}${event.ability_kind}`;
        node = make("div", "chain-card");
        node.dataset.link = event.chain_link;
        node.dataset.kind = kind;
        node.title = `${event.chain_link} · ${event.skill} · ${kind}`;
        node.append(make("span", "chain-number", String(event.chain_link)),
          make("span", "chain-skill", event.skill), make("span", "chain-kind", kind));
      }
      existing.delete(event.chain_link);
      node.classList.toggle("is-current", focus === event);
      if (focus === event) current = node;
      if (cards.children[index] !== node) cards.insertBefore(node, cards.children[index] || null);
    }
    for (const node of existing.values()) node.remove();
    if (!sameWindow) {
      list.replaceChildren(cards);
      layoutChainCards(list, cards);
      list.scrollLeft = state.ui.chainScrollByWindow.get(id) ?? 0;
    }
    layoutChainCards(list, cards, true);
    if (motion && !state.ui.seenChainWindows.has(id)) slideCard(cards, true);
    state.ui.seenChainWindows.add(id);
    for (const [node, position] of before) {
      if (node.parentElement === cards && !(step && node === current)) node.chainMove = slideFromPosition(node, position);
    }
    if (step && current) {
      state.chainExit = slideCard(current, false, () => {
        state.chainExit = null;
        if (resumeParent(id)) {
          paintHud(state.playing);
          return;
        }
        if (cards.parentElement !== list || current.parentElement !== cards) return;
        if (!motion) {
          current.remove();
          layoutChainCards(list, cards);
          return;
        }
        const remaining = [...cards.children].filter(node => node !== current);
        const positions = remaining.map(node => node.getBoundingClientRect());
        current.remove();
        for (const node of remaining) node.chainMove?.cancel();
        layoutChainCards(list, cards);
        remaining.forEach((node, index) => { node.chainMove = slideFromPosition(node, positions[index]); });
      }, true);
    } else if (flash && current) {
      animatePlayback(current, [
        { boxShadow: "0 0 0 4px var(--control)" },
        { boxShadow: "0 0 0 1px var(--control)" },
      ], 300);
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

  function showCast(id, text, kind = "skill") {
    if (!state.ui) return;
    const card = state.ui.unitCards.get(id);
    if (!card) return;
    const label = card.querySelector(".unit-cast");
    if (!label) return;
    label.textContent = text;
    label.dataset.kind = kind;
    card.classList.add("casting");
    if (card.castAnimation) {
      playbackAnimations.delete(card.castAnimation);
      card.castAnimation.cancel();
    }
    card.castAnimation = animatePlayback(label, [{ opacity: 1 }, { opacity: 1 }], 1050, () => {
      label.textContent = "";
      card.classList.remove("casting");
      card.castAnimation = null;
    });
  }

  function settlementPoint(card, bounds) {
    const rect = card.querySelector(".avatar-wrap").getBoundingClientRect();
    const x = (rect.left + rect.right) / 2;
    const y = (rect.top + rect.bottom) / 2;
    const clip = card.closest(".unit-grid").getBoundingClientRect();
    if (x < clip.left || x > clip.right || y < clip.top || y > clip.bottom) return null;
    return { x: x - bounds.left, y: y - bounds.top };
  }

  function settlementPath(className, d) {
    const layer = state.ui.lines;
    const path = document.createElementNS(layer.namespaceURI, "path");
    path.setAttribute("class", className);
    path.setAttribute("d", d);
    layer.appendChild(path);
    return path;
  }

  function drawSettlementLine(from, to, kind, tone, travel, trace, arrive) {
    const miss = kind === "miss";
    const distance = Math.hypot(to.x - from.x, to.y - from.y);
    const end = miss ? Math.max(0, 1 - 24 / Math.max(distance, 1)) : 1;
    const x = from.x + (to.x - from.x) * end;
    const y = from.y + (to.y - from.y) * end;
    const rise = Math.min(56, distance * .19);
    // 双资源各自取真实端点；神魂走下弧，气血走上弧。
    const d = `M ${from.x} ${from.y} Q ${(from.x + x) / 2} ${(from.y + y) / 2 + (tone ? rise : -rise)} ${x} ${y}`;
    const path = settlementPath(`settlement-line ${kind}${tone}${miss ? "" : " is-lit"}`, d);
    path.setAttribute("pathLength", "1");
    path.style.strokeDasharray = "1 1";
    const opacity = miss ? .72 : 1;
    const flight = animatePlayback(path, [
      { opacity, strokeDashoffset: "1" }, { opacity, strokeDashoffset: "0" },
    ], { duration: travel, fill: "forwards" }, () => {
      flight.cancel();
      if (path.isConnected) {
        path.style.strokeDashoffset = "0";
        animatePlayback(path, [{ opacity }, { opacity, offset: .65 }, { opacity: 0 }],
          trace, () => path.remove(), true);
      }
      arrive();
    }, true);
  }

  function showImpactShape(kind, tone, point, duration, scale = 1) {
    // 只给装饰层设并发预算，不截断轨迹、资源或浮字；上一拍残影可以照常叠加。
    const layer = state.ui.lines;
    if (layer.childElementCount >= 24 && kind !== "environment") return;
    const shape = settlementPath(`settlement-burst fx-${kind}${tone}`, impactShapes[kind]);
    const { x, y } = point;
    const pose = amount => `translate(${x}px, ${y}px) scale(${amount * scale})`;
    const gathering = kind === "heal" || kind === "medicine";
    animatePlayback(shape, [
      { opacity: .64, transform: pose(gathering ? 1.55 : .36) },
      { opacity: 1, transform: pose(gathering ? .87 : 1.08), offset: .19 },
      { opacity: .58, transform: pose(gathering ? .58 : 1.4), offset: .54 },
      { opacity: 0, transform: pose(gathering ? .32 : 1.77) },
    ], { duration, easing: "ease-out" }, () => shape.remove(), true);
  }

  function showDamageWave(targets) {
    const bounds = state.ui.lines.getBoundingClientRect();
    const points = targets.flatMap(id => {
      const card = state.ui.unitCards.get(id);
      const point = card && settlementPoint(card, bounds);
      return point ? [point] : [];
    });
    if (points.length < 2) return;
    const xs = points.map(point => point.x);
    const ys = points.map(point => point.y);
    const x = (Math.min(...xs) + Math.max(...xs)) / 2;
    const y = (Math.min(...ys) + Math.max(...ys)) / 2;
    const scale = Math.min(5, Math.max(1.25, (Math.max(...xs) - x + 25) / 50, (Math.max(...ys) - y + 25) / 22));
    showImpactShape("wave", "", { x, y }, settlementTimings.get(state.speed)[4] + 165, scale);
  }

  function showUnitCue(id, kind, scale = 1) {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const card = state.ui.unitCards.get(id);
    if (!card) return;
    const point = settlementPoint(card, state.ui.lines.getBoundingClientRect());
    if (point) showImpactShape(kind, "", point, settlementTimings.get(state.speed)[4], scale);
  }

  function showFieldLabel(side, text) {
    const label = state.ui.fieldLabels.get(side);
    if (!label || !text) return;
    label.textContent = text;
    if (!label.hidden && label.cueAnimation) {
      label.cueAnimation.currentTime = 0;
      return;
    }
    label.hidden = false;
    label.cueAnimation = animatePlayback(label, [{ opacity: 1 }, { opacity: 1, offset: .76 }, { opacity: 0 }],
      720, () => { label.hidden = true; }, true);
  }

  function fieldFlagPoint(flag, bounds) {
    if (!flag) return null;
    const box = flag.getBoundingClientRect();
    const x = (box.left + box.right) / 2 - bounds.left;
    const y = (box.top + box.bottom) / 2 - bounds.top;
    return x >= 0 && x <= bounds.width && y >= 0 && y <= bounds.height ? { x, y } : null;
  }

  function showFieldImpact(event) {
    const layer = state.ui.lines;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const duration = settlementTimings.get(state.speed)[4];
    const formation = formationById(event.formation || event.source);
    if (formation) {
      const verb = { formation_cast: "展开", formation_turn: "轮转", formation_impact: "冲击", formation_break: "崩解" }[event.type];
      if (!verb && !event.text) return;
      const flag = state.ui.formationCards.get(formation.id);
      if (flag && !reduced) {
        flag.cueAnimation?.cancel();
        flag.cueAnimation = animatePlayback(flag, [{ filter: "brightness(2.15)" }, { filter: "none" }], duration + 140, undefined, true);
      }
      showFieldLabel(formation.side, verb ? `${formation.name} · ${verb}` : event.text);
      if (reduced || !verb) return;
      const bounds = layer.getBoundingClientRect();
      const source = fieldFlagPoint(flag, bounds);
      if (event.type === "formation_impact") {
        const card = state.ui.unitCards.get(event.target);
        const target = event.hit_formation
          ? fieldFlagPoint(state.ui.formationCards.get(event.target), bounds)
          : card ? settlementPoint(card, bounds) : null;
        if (target) showImpactShape("formation", "", target, duration + 140, 1.65);
      } else if (source) {
        const kind = event.type === "formation_break" ? "fracture" : event.type === "formation_turn" ? "rotation" : "formation";
        showImpactShape(kind, "", source, duration + 140, 1.8);
      }
      return;
    }
    const env = state.payload.environment;
    if (!env) return;
    if (event.type === "environment_stage" || event.type === "environment_charge") {
      const stage = event.type === "environment_stage";
      if (!stage && (Number(event.value) <= 0 || layer.querySelector(".fx-charge"))) return;
      if (stage || state.ui.fieldLabels.get("environment").hidden) {
        showFieldLabel("environment", stage ? event.to || env.name : `${env.name} · 场地承伤`);
      }
      if (reduced) return;
      const bounds = layer.getBoundingClientRect();
      const point = { x: bounds.width / 2, y: bounds.height * (stage ? .5 : .68) };
      showImpactShape(stage ? "environment" : "charge", "", point, duration + (stage ? 140 : 65),
        stage ? Math.min(6, bounds.width / 112) : 2.4);
      return;
    }
    if (event.source === "environment" && event.text) {
      const label = state.ui.fieldLabels.get("environment");
      const reason = event.name || event.skill;
      const verb = { damage: "伤害", status_add: "施加状态", heal: "恢复", shield: "护盾" }[event.type];
      if (reason || verb || label.hidden) {
        const title = reason?.startsWith(env.name + "·") ? reason : `${env.name} · ${reason || verb || event.kind}`;
        showFieldLabel("environment", title);
      }
    }
  }

  function pulseResource(card, resource, duration) {
    const bar = card?.querySelector(`.bar[data-resource="${CSS.escape(resource)}"]`);
    if (!bar) return;
    bar.resourcePulse?.cancel();
    bar.resourcePulse = animatePlayback(bar, [
      { outlineColor: "currentColor", outlineOffset: "0px" },
      { outlineColor: "transparent", outlineOffset: "4px" },
    ], duration, undefined, true);
  }

  function stageSettlement(event) {
    const source = state.ui.unitCards.get(event.source);
    const target = state.ui.unitCards.get(event.target);
    if (!target) return null;
    const damage = event.type === "damage";
    const miss = event.type === "miss";
    const attack = damage || miss;
    const tone = damage && event.resource === "soul" ? " is-soul" : "";
    const hit = state.damageHits.get(event);
    const echo = hit && hit.first !== event;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const [flight, hitTrace, popTime, otherTrace, burstTime] = settlementTimings.get(state.speed);
    const bounds = state.ui.lines.getBoundingClientRect();
    const to = settlementPoint(target, bounds);
    const from = !reduced && !echo && source && source !== target ? settlementPoint(source, bounds) : null;
    const travel = from && to ? flight : 0;
    const impact = () => {
      const wave = state.damageWaves.get(event);
      if (!reduced && wave) showDamageWave(wave);
      const current = settlementPoint(target, bounds);
      if (!current) return;
      if (attack) {
        showSettlementImpact(event, target, current, tone, popTime, burstTime, reduced || echo, hit?.crit ?? event.crit);
      } else if (!reduced) {
        const kind = event.type === "status_remove" ? "dispel" : event.type.startsWith("status_")
          ? (event.category === "控制" || event.category === "control" ? "control" : "status") : event.type;
        showImpactShape(kind, "", current, burstTime, kind === "revive" ? 1.4 : 1);
        if (event.type === "heal" || event.type === "revive" || event.type === "shield") {
          pulseResource(target, event.type === "shield" ? "shield" : event.resource || "health", burstTime);
        }
      }
    };
    const beat = { arrived: !travel, impact };
    if (travel) {
      drawSettlementLine(from, to, event.type, tone, travel, attack ? hitTrace : otherTrace, () => {
        beat.arrived = true;
      });
    }
    return beat;
  }

  function showSettlementImpact(event, target, to, tone, popTime, burstTime, reduced, critical) {
    const miss = event.type === "miss";
    if (!miss && !reduced) {
      showImpactShape(critical ? "critical" : "damage", tone, to, burstTime, state.speed >= 12 ? 1.16 : 1);
      // 只震头像内容，头像外框还是固定的连线锚点。
      const strength = critical ? 11 : 7;
      animatePlayback(target.querySelector(".avatar"), [0, -strength, strength * .6, -strength * .3, 0]
        .map(x => ({ transform: `translateX(${x}px)` })), Math.round(burstTime * .55), undefined, true);
    }

    const value = Number(event.value || 0) + Number(event.shield_absorbed || 0);
    const kind = event.type + tone;
    const pop = make("span", "settlement-pop " + kind, miss ? TEXT.battleMiss : "−" + num(value));
    pop.setAttribute("aria-hidden", "true");
    // 同类重叠时交错摆放；还没亮或没播完的数字都不被下一击擦掉。
    const occupied = new Set([...target.querySelectorAll(".settlement-pop")]
      .filter(node => node.dataset.kind === kind).map(node => Number(node.dataset.slot)));
    let slot = 0;
    while (occupied.has(slot)) slot++;
    pop.dataset.kind = kind;
    pop.dataset.slot = String(slot);
    pop.style.marginLeft = `${Math.ceil(slot / 2) * (slot % 2 ? -30 : 30)}px`;
    target.appendChild(pop);
    animatePlayback(pop, [
      { opacity: 1, transform: "translate(-50%, -35%)" },
      { opacity: 1, offset: .72 },
      { opacity: 0, transform: reduced ? "translate(-50%, -35%)" : "translate(-50%, -17px)" },
    ], popTime, () => pop.remove(), true);
  }

  function applyEvent(event, silent) {
    if (event.type !== "battle_end" && event.turn !== state.responseTurn) {
      state.responseTurn = event.turn;
      state.activeChainWindow = "";
      state.actionActor = "";
      state.hudDirty = true;
    }
    const windowId = event.chain_window_id;
    if (state.chainCards.has(windowId) && !event.deferred && state.activeChainWindow !== windowId) {
      state.activeChainWindow = windowId;
      state.hudDirty = true;
    }
    if (isChainStep(event)) {
      if (!state.chainProgress.has(windowId)) state.chainProgress.set(windowId, { resolved: new Set(), sealed: false });
      const window = state.chainProgress.get(windowId);
      window.current = event;
      window.sealed ||= sealsWindow(event);
      if (!silent) state.chainOpening = event;
      state.hudDirty = true;
    }
    if ((event.type === "status_sync" || event.type === "battle_end") && state.activeChainWindow) {
      state.activeChainWindow = "";
      state.hudDirty = true;
    }
    if (event.type === "turn_start") {
      state.actionActor = event.actor;
      state.actionQueue = event.queue;
      const mainAction = state.mainActions.get(event.turn);
      if (!state.activeChainWindow && mainAction?.chain_window_id) state.activeChainWindow = mainAction.chain_window_id;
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
        // 核心按加入顺序保留实例；展示反向读取，不按名字合并同名状态。
        owner.statuses = event.statuses_after.slice().reverse();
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
      if (!silent) {
        showCast(event.actor, event.skill || TEXT.battleAction);
      }
      if (state.ui.centerBadge) state.ui.centerBadge.textContent = String(event.turn || 0);
      return;
    }
    if (event.type === "reaction") {
      if (!silent) showCast(event.source, event.skill || event.ability_kind, event.ability_kind === "应对" ? "react" : "intent");
      return;
    }
    if (event.type === "damage") {
      const target = event.target;
      if (event.shield_absorbed) {
        const unit = state.units.get(target);
        if (unit) {
          const hadShield = unit.shield > 0;
          setResource(target, "shield", unit.shield - Number(event.shield_absorbed), silent);
          if (!silent && hadShield && unit.shield === 0) showUnitCue(target, "fracture", 1.3);
        }
      }
      const unit = state.units.get(target);
      if (!unit) return;
      const after = Number.isFinite(Number(event.after)) ? Number(event.after) : unit[event.resource] - Number(event.value || 0);
      setResource(target, event.resource || "health", after, silent);
      return;
    }
    if (event.type === "miss") {
      return;
    }
    if (event.type === "heal" || event.type === "shield" || event.type === "revive") {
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
        if (!silent) paintUnit(event.target);
      }
      return;
    }
    if (event.type === "unit_down") {
      const unit = state.units.get(event.target);
      if (unit) { unit.dead = true; setResource(event.target, "spirit", 0, silent); }
      return;
    }
    if (event.type === "formation_break") {
      const value = state.formations.get(event.formation);
      if (value) value.capacity = 0;
      if (!silent) paintFormation(event.formation, false);
      return;
    }
    if (event.type === "formation_impact") {
      const value = state.formations.get(event.target);
      if (value) {
        value.capacity = Math.max(0, event.after);
        if (!silent) paintFormation(event.target, false);
      } else if (event.target) {
        const hit = { type: "damage", turn: event.turn, target: event.target, resource: event.resource || "health", value: event.value, before: event.before, after: event.after, shield_absorbed: 0 };
        applyEvent(hit, silent);
        if (Number.isFinite(Number(event.soul_after))) {
          setResource(event.target, "soul", Number(event.soul_after), silent);
        }
        if (!silent) stageSettlement(hit)?.impact();
      }
      return;
    }
    if (event.type === "environment_charge" || event.type === "environment_stage") {
      const env = state.payload.environment;
      if (!env) return;
      if (event.type === "environment_stage") {
        if (state.ui.envStage) state.ui.envStage.textContent = event.to || env.stage;
      }
      const current = event.type === "environment_charge" ? Number(event.ratio) : Number(event.damage_ratio);
      if (state.ui.envBar) state.ui.envBar.style.width = ratio(current) + "%";
      return;
    }
    if (event.type === "notice") {
      return;
    }
  }

  function finishChainStep(event) {
    const window = state.chainProgress.get(event.chain_window_id);
    window.resolved.add(event);
    if (window.current === event) window.current = null;
    state.hudDirty = true;
  }

  function processDue() {
    while (state.playing) {
      // 游标停在同一笔，直到飞行到点；残迹与浮字不占用这个时序节点。
      if (pendingSettlement && !pendingSettlement.arrived) return;
      if (state.chainFinished.length) {
        const event = state.chainFinished.shift();
        finishChainStep(event);
        state.activeChainWindow = event.chain_window_id;
        state.chainDeparture = event;
        return;
      } else {
        const event = state.payload.events[state.cursor];
        if (!event || Number(event.t) > state.t) return;
        if (!pendingSettlement && settlementTypes.has(event.type)) {
          const window = event.chain_window_id;
          if (state.chainProgress.has(window) && !event.deferred && state.activeChainWindow !== window) {
            state.activeChainWindow = window;
            state.hudDirty = true;
          }
          // 高速下也先把出手卡画出来，再读取已经排好的阵容端点。
          paintHud(true);
          pendingSettlement = stageSettlement(event);
          if (pendingSettlement) {
            state.t = Number(event.t);
            if (!pendingSettlement.arrived) return;
          }
        }
        const settlement = pendingSettlement;
        pendingSettlement = null;
        applyEvent(event, false);
        settlement?.impact();
        if (event.source === "environment" || event.source?.startsWith("formation:") ||
            event.type.startsWith("formation_") || event.type.startsWith("environment_")) showFieldImpact(event);
        else if (event.kind === "使用丹药前") showUnitCue(event.actor, "medicine", 1.25);
        else if (event.type === "action") showUnitCue(event.actor, "cast");
        else if (event.type === "reaction") showUnitCue(event.source, event.extreme ? "critical" : "cast");
        else if (event.type === "unit_down") showUnitCue(event.target, "down", 1.2);
        state.chainFinished = [...(state.chainEnds.get(state.cursor) || [])];
        const beat = state.chainBeats[state.cursor++];
        if (state.chainFinished.length || (beat && allowsHudMotion())) {
          state.t = Number(event.t);
          state.beatLeft = beat;
          return;
        }
        if (settlement) return;
      }
    }
  }

  function playLoop() {
    if (!state.ui || state.playing) return;
    state.playing = true;
    for (const animation of playbackAnimations) animation.play();
    setPlayIcon(true);
    state.last = performance.now();
    state.frame = requestAnimationFrame(tick);
  }
  function pause(leaveResiduals = false) {
    state.playing = false;
    if (state.frame) cancelAnimationFrame(state.frame);
    state.frame = 0;
    for (const animation of playbackAnimations) {
      if (!leaveResiduals || !screenAnimations.has(animation)) animation.pause();
    }
    setPlayIcon(false);
  }
  function tick(now) {
    if (!state.playing) return;
    const delta = Math.max(0, now - state.last);
    state.last = now;
    let elapsed = delta * state.speed;
    if (state.chainExit) {
      state.frame = requestAnimationFrame(tick);
      return;
    }
    if (state.beatLeft > 0 && allowsHudMotion()) {
      const held = Math.min(elapsed, state.beatLeft);
      state.beatLeft -= held;
      elapsed -= held;
      if (state.beatLeft > 0) {
        state.frame = requestAnimationFrame(tick);
        return;
      }
    } else state.beatLeft = 0;
    if (!pendingSettlement && !state.chainFinished.length) state.t += elapsed;
    if (state.t >= state.duration) state.t = state.duration;
    processDue();
    paintHud(true);
    updateControls();
    if (!state.playing) return;
    if (state.cursor >= state.payload.events.length && !state.chainFinished.length && !state.chainExit) {
      pause(true);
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
      if (state.activeChainWindow) state.ui.seenChainWindows.add(state.activeChainWindow);
      for (const event of state.chainEnds.get(state.cursor) || []) {
        finishChainStep(event);
        resumeParent(event.chain_window_id);
      }
      state.cursor += 1;
    }
    paintUnits();
    for (const id of state.formations.keys()) paintFormation(id, true);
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
