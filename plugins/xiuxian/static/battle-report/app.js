// 战报：文本与动画两种看法，共用一份 game.battle_animation 载荷。
export function mount() {
  const root = document.getElementById("reportRoot");
  const initialMode = new URLSearchParams(location.search).get("mode") === "animation" ? "animation" : "text";
  const state = { mode: initialMode, payload: null, playing: false, speed: 1, t: 0, duration: 1, frame: 0, last: 0, cursor: 0, units: new Map(), formations: new Map(), env: null, floatStacks: new Map(), rayQueue: [], rayTimer: 0 };
  const RESULT = { left: "左方胜", right: "右方胜", draw: "未分胜负" };
  const RES_LABEL = { health: "血气", soul: "神魂", spirit: "精神", shield: "护盾" };
  const TYPE_LABEL = { attack: "单体", aoe: "群攻", combo: "连击", drain: "吸取", heal: "治疗", shield: "护盾", buff: "增益", debuff: "减益", control: "控制", item: "丹药", other: "其他" };

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function num(value) {
    const n = Number(value);
    if (!Number.isFinite(n)) return "0";
    const rounded = Math.round(n * 10) / 10;
    return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1);
  }
  function sec(value) { return (Number(value || 0) / 1000).toFixed(1) + "s"; }
  function ratio(value) {
    const n = Number(value) || 0;
    return Math.max(0, Math.min(100, n <= 1 ? n * 100 : n));
  }
  function unitById(id) { return state.unitIndex.get(id); }
  function formationById(id) { return state.formationIndex.get(id); }
  function unitName(id) {
    const u = unitById(id);
    return u ? u.name : id;
  }
  function formationName(id) {
    const f = formationById(id);
    return f ? f.name : id;
  }
  function targetName(id) {
    if (id === "environment") return "环境";
    if (id && id.indexOf("formation:") === 0) return formationName(id);
    return unitName(id);
  }
  function resourceLabel(key) { return RES_LABEL[key] || key; }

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
    state.ui.play.setAttribute("aria-label", playing ? "暂停" : "播放");
    state.ui.play.title = playing ? "暂停" : "播放";
  }

  function showLoadError(error) {
    root.textContent = "";
    const box = el("section", "error-state");
    box.appendChild(el("p", "", "战报读取失败：" + error.message));
    box.appendChild(el("p", "", "请返回上一页重试。"));
    root.appendChild(box);
  }

  function mountPayload(payload) {
    if (!payload || payload.schema !== "game.battle_animation" || payload.version !== 1) {
      throw new Error("战报数据版本不匹配");
    }
    state.payload = payload;
    state.unitIndex = new Map(payload.units.map(unit => [unit.id, unit]));
    state.formationIndex = new Map(payload.formations.map(formation => [formation.id, formation]));
    state.duration = Math.max(1000, Number(payload.battle.duration) || 1000);
    renderShell();
    if (new URLSearchParams(location.search).get("play") === "1") {
      setTimeout(function () { if (!state.playing) playLoop(); }, 120);
    }
    const seekValue = Number(new URLSearchParams(location.search).get("seek"));
    if (Number.isFinite(seekValue) && seekValue > 0) {
      setTimeout(function () { seek(seekValue); }, 180);
    }
  }

  async function boot() {
    if (window.__BATTLE_ANIMATION__) {
      try { mountPayload(window.__BATTLE_ANIMATION__); } catch (error) { showLoadError(error); }
      return;
    }
    try {
      const base = location.pathname.replace(/\/+$/, "");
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
    title.appendChild(el("h1", "", state.payload.battle.title || "战斗记录"));
    const sub = el("p", "report-sub");
    sub.appendChild(el("span", "", "场景 "));
    sub.lastChild.appendChild(el("b", "", state.payload.battle.scene || "未知"));
    sub.appendChild(el("span", "", "结果 "));
    sub.lastChild.appendChild(el("b", "", RESULT[state.payload.battle.result] || "未分胜负"));
    sub.appendChild(el("span", "", "行动 "));
    sub.lastChild.appendChild(el("b", "", String(state.payload.battle.actions || 0)));
    title.appendChild(sub);
    header.appendChild(title);
    const modes = el("div", "mode-switch");
    [["text", "文本"], ["animation", "动画"]].forEach(function (row) {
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
    const main = document.getElementById("reportMain");
    if (!main) return;
    main.textContent = "";
    root.classList.toggle("is-animation", state.mode === "animation");
    if (state.mode === "text") {
      pause();
      if (state.rayTimer) clearTimeout(state.rayTimer);
      state.rayTimer = 0;
      state.rayQueue.length = 0;
      state.ui = null;
      main.appendChild(renderText());
    } else {
      main.appendChild(renderAnimation());
    }
  }

  function renderText() {
    const wrap = el("section", "text-report");
    if (!state.payload.events.length) {
      wrap.appendChild(el("p", "text-empty", "这场战斗没有留下可读事件。"));
      return wrap;
    }
    const events = state.payload.events.filter(function (event) { return event.type !== "status_sync"; });
    const pageSize = 250;
    let cursor = 0;
    let lastTurn = null;
    const more = el("button", "text-more", "加载更多");
    more.type = "button";
    function appendPage() {
      const end = Math.min(cursor + pageSize, events.length);
      const fragment = document.createDocumentFragment();
      for (; cursor < end; cursor += 1) {
        const event = events[cursor];
        if (event.turn !== lastTurn) {
          lastTurn = event.turn;
          fragment.appendChild(el("h2", "text-turn", event.turn ? "第 " + event.turn + " 次行动" : "开场"));
        }
        const line = el("div", "text-line");
        line.appendChild(el("span", "text-time", sec(event.t)));
        const body = el("div", "text-body type-" + eventStyle(event));
        body.appendChild(formatText(event));
        line.appendChild(body);
        fragment.appendChild(line);
      }
      wrap.insertBefore(fragment, more);
      more.textContent = cursor < events.length ? "加载更多 · 已显示 " + cursor + " / " + events.length : "已全部展开";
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
    if (event.type === "action") return "action";
    return "system";
  }

  function formatText(event) {
    const frag = document.createDocumentFragment();
    function add(text, cls) {
      const span = el("span", cls || "", text);
      frag.appendChild(span);
    }
    function bold(text) { add(text, "gold"); }
    if (event.text) { add(event.text); return frag; }
    if (event.type === "battle_start") { bold("战斗开始"); return frag; }
    if (event.type === "battle_end") { bold("战斗结束 · " + (RESULT[event.winner] || "未分胜负")); return frag; }
    if (event.type === "action") {
      bold(unitName(event.actor));
      add(" 施放 ");
      bold(event.skill || "普通攻击");
      add("（" + (TYPE_LABEL[event.animation] || "其他") + "）");
      if (event.targets && event.targets.length) add(" → " + event.targets.map(targetName).join("、"), "muted");
      return frag;
    }
    if (event.type === "damage") {
      bold(unitName(event.source));
      add(" 对 ");
      bold(targetName(event.target));
      add(" 造成 ");
      add(num(event.value) + " 点" + resourceLabel(event.resource) + "伤害", event.resource === "soul" ? "soul" : "dmg");
      if (event.shield_absorbed) add("（护盾吸收 " + num(event.shield_absorbed) + "）", "muted");
      if (event.crit) add(" 暴击", "dmg");
      if (event.blocked) add(" 格挡", "muted");
      return frag;
    }
    if (event.type === "heal") {
      bold(targetName(event.target));
      add(" 恢复 " + num(event.value) + " 点" + resourceLabel(event.resource), "heal");
      return frag;
    }
    if (event.type === "shield") {
      bold(targetName(event.target));
      add(" 获得 " + num(event.value) + " 点护盾", "heal");
      return frag;
    }
    if (event.type === "resource") {
      bold(targetName(event.target));
      add(" " + resourceLabel(event.resource) + " 变化 " + num(event.delta), "muted");
      return frag;
    }
    if (event.type === "status_add") {
      bold(targetName(event.target));
      add(" 获得状态 ");
      bold(event.name);
      add(" ×" + event.stacks, "muted");
      return frag;
    }
    if (event.type === "status_remove") {
      bold(targetName(event.target));
      add(" 失去状态 ");
      bold(event.name);
      return frag;
    }
    if (event.type === "status_stack") {
      bold(targetName(event.target));
      add(" 状态 ");
      bold(event.name);
      add(" 变为 " + event.stacks + " 层", "muted");
      return frag;
    }
    if (event.type === "miss") {
      bold(unitName(event.source));
      add(" 的攻击被 ");
      bold(targetName(event.target));
      add(" 闪避", "muted");
      return frag;
    }
    if (event.type === "unit_down") {
      bold(targetName(event.target));
      add(" 倒下", "dmg");
      return frag;
    }
    if (event.type === "revive") {
      bold(targetName(event.target));
      add(" 复苏", "heal");
      return frag;
    }
    if (event.type === "formation_cast") { bold("阵法「" + formationName(event.formation) + "」展开"); return frag; }
    if (event.type === "formation_turn") { bold("阵法「" + formationName(event.formation) + "」轮转"); return frag; }
    if (event.type === "formation_impact") {
      bold("阵法「" + formationName(event.source) + "」冲击 ");
      bold(targetName(event.target));
      add("，承载/伤害 " + num(event.value), "dmg");
      return frag;
    }
    if (event.type === "formation_break") { bold("阵法「" + formationName(event.formation) + "」崩解", "dmg"); return frag; }
    if (event.type === "environment_charge") {
      bold("环境承伤 " + num(event.value));
      add("，累计 " + num(event.accumulated) + "（" + num(ratio(event.ratio)) + "%）", "muted");
      return frag;
    }
    if (event.type === "environment_stage") {
      bold("环境变化 " + (event.from || "?") + " → " + (event.to || "?"));
      add("，承伤 " + num(event.damage_ratio) + "%", "muted");
      return frag;
    }
    add(event.type, "muted");
    return frag;
  }

  function renderAnimation() {
    const wrap = el("section", "animation");
    const stage = el("div", "battle-stage");
    stage.id = "battleStage";
    const env = el("div", "env-layer");
    env.id = "envLayer";
    const envLine = el("div", "env-line");
    envLine.appendChild(el("span", "env-name", state.payload.environment ? state.payload.environment.name : "无环境"));
    const envBar = el("div", "env-bar");
    envBar.appendChild(el("i"));
    envLine.appendChild(envBar);
    envLine.appendChild(el("span", "env-stage", state.payload.environment ? state.payload.environment.stage : ""));
    const legend = el("div", "vital-legend");
    [["health", "血"], ["soul", "魂"], ["spirit", "神"], ["shield", "盾"]].forEach(function (item) {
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
    left.appendChild(el("div", "side-title", "左方"));
    right.appendChild(el("div", "side-title", "右方"));
    const center = el("div", "center-column");
    center.appendChild(el("div", "turn-badge", "0"));
    center.appendChild(el("div", "center-hint", "行动"));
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
    wrap.appendChild(stage);

    const controls = el("div", "control-bar");
    const play = iconButton("play", "播放");
    play.id = "playButton";
    const reset = iconButton("replay", "重播");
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
    const fill = el("i");
    progress.appendChild(fill);
    const clock = el("span", "control-time", "0.0 / " + sec(state.duration));
    controls.appendChild(play);
    controls.appendChild(reset);
    controls.appendChild(el("div", "spacer"));
    controls.appendChild(speedGroup);
    controls.appendChild(progress);
    controls.appendChild(clock);
    wrap.appendChild(controls);

    state.ui = { stage: stage, left: left, right: right, centerBadge: center.querySelector(".turn-badge"), envBar: envBar.querySelector("i"), envStage: envLine.querySelector(".env-stage"), fill: fill, clock: clock, play: play, rayLayer: rays, revision: 0 };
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
    progress.addEventListener("click", function (event) {
      const rect = progress.getBoundingClientRect();
      const ratioValue = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
      seek(ratioValue * state.duration);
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
    if (count <= 4) return 2;
    if (count <= 9) return 3;
    if (count <= 15) return 3;
    if (count <= 24) return 4;
    if (count <= 35) return 5;
    return 6;
  }

  function flagSvg(side) {
    // 旗色取主题阵营色（--side-a 青方 / --side-b 朱方），旗杆与饰件取金色。
    const tone = side !== "right" ? "var(--side-a)" : "var(--side-b)";
    const id = "cloth" + (side !== "right" ? "b" : "r");
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 34 54" aria-hidden="true">' +
      '<defs><linearGradient id="' + id + '" x1="0" y1="0" x2="1" y2="1">' +
      '<stop offset="0" style="stop-color:' + tone + ';stop-opacity:.72"/><stop offset="0.55" style="stop-color:' + tone + '"/><stop offset="1" style="stop-color:' + tone + ';stop-opacity:.82"/>' +
      '</linearGradient></defs>' +
      '<path d="M7 3V51" style="stroke:var(--gold)" stroke-width="2.4" stroke-linecap="round"/>' +
      '<circle cx="7" cy="3" r="2.6" style="fill:var(--gold)"/>' +
      '<path d="M9 7 L30 11 L25 25 L9 29 Z" fill="url(#' + id + ')" style="stroke:var(--gold)" stroke-width="1.1"/>' +
      '<path d="M13 13 L24 15 L21 23 L13 25 Z" fill="none" style="stroke:var(--text)" stroke-width="1" opacity="0.6"/>' +
      '<path d="M7 34 L15 36 L13 43 L7 41 Z" style="fill:' + tone + '" opacity="0.95"/>' +
      '<path d="M7 46 l5 -2 v5 l-5 2 z" style="fill:var(--gold)" opacity="0.85"/>' +
      '<circle cx="24" cy="18" r="1.2" style="fill:var(--text)" opacity="0.8"/>' +
      '<path d="M7 3V51" style="stroke:' + tone + '" stroke-width="0.8" opacity="0.45"/>' +
      '</svg>';
  }

  function makeFormationNode(formation) {
    const flag = el("div", "unit-flag");
    flag.dataset.formation = formation.id;
    flag.title = formation.name + "｜承载 " + num(formation.start_capacity);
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
    return "/static/battle-report/avatars/" + String(asset || "").split("/").map(encodeURIComponent).join("/");
  }

  function makeUnitCard(unit) {
    const card = el("div", "unit-card " + unit.side);
    card.dataset.unit = unit.id;
    const bars = el("div", "unit-bars");
    ["health", "soul", "spirit", "shield"].forEach(function (resource) {
      const bar = el("div", "bar " + resource);
      bar.dataset.resource = resource;
      bar.appendChild(el("i"));
      bars.appendChild(bar);
    });
    card.appendChild(bars);
    const avatarKind = unit.avatar_kind || (unit.kind === "player" ? "player" : unit.kind === "companion" ? "companion" : "enemy");
    const avatarMode = unit.avatar_mode || (unit.kind === "player" && unit.qq ? "qq" : "generated");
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
    if (avatarMode === "qq" && unit.qq) {
      addAssetImage("https://q.qlogo.cn/g?b=qq&nk=" + encodeURIComponent(unit.qq) + "&s=100");
    } else if (avatarMode === "asset" && unit.avatar_asset) {
      addAssetImage(avatarAssetUrl(unit.avatar_asset));
    }
    card.appendChild(avatar);
    card.appendChild(el("div", "unit-name", unit.name));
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
      state.units.set(unit.id, { health: start.health, soul: start.soul, spirit: start.spirit, shield: start.shield, statuses: (unit.statuses || []).map(function (s) { return Object.assign({}, s); }), dead: dead });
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
    if (fate) fate.textContent = value.dead ? "阵亡" : "";
    ["health", "soul", "spirit", "shield"].forEach(function (resource) {
      const row = card.querySelector(".bar." + resource);
      if (!row) return;
      const maximum = Math.max(0, Number(unit.max[resource]) || 0);
      const current = Math.max(0, Number(value[resource]) || 0);
      row.querySelector("i").style.width = (maximum > 0 ? Math.min(100, current / maximum * 100) : 0) + "%";
      row.title = RES_LABEL[resource] + " " + num(current) + "/" + num(maximum);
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
    const stageRect = state.ui.stage.getBoundingClientRect();
    const rect = target.getBoundingClientRect();
    const key = target.dataset.unit || target.dataset.formation || "environment";
    const active = state.floatStacks.get(key) || [];
    const lane = active.length % 8;
    const node = el("div", "float-text " + (kind || ""));
    node.textContent = text;
    node.style.left = (rect.left - stageRect.left + rect.width / 2 + (lane % 2 ? 14 : -14)) + "px";
    node.style.top = (rect.top - stageRect.top + 18 - lane * 19) + "px";
    state.ui.stage.querySelector(".fx-layer").appendChild(node);
    active.push(node);
    state.floatStacks.set(key, active);
    setTimeout(function () {
      node.remove();
      state.floatStacks.set(key, (state.floatStacks.get(key) || []).filter(function (item) { return item !== node; }));
    }, 1500);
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
    const stageRect = state.ui.stage.getBoundingClientRect();
    const a = from.getBoundingClientRect();
    const b = to.getBoundingClientRect();
    state.ui.rayLayer.setAttribute("viewBox", "0 0 " + stageRect.width + " " + stageRect.height);
    const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
    line.setAttribute("x1", String(a.left - stageRect.left + a.width / 2));
    line.setAttribute("y1", String(a.top - stageRect.top + a.height / 2));
    line.setAttribute("x2", String(b.left - stageRect.left + b.width / 2));
    line.setAttribute("y2", String(b.top - stageRect.top + b.height / 2));
    line.setAttribute("pathLength", "1");
    line.setAttribute("class", "ray " + (kind || "damage"));
    state.ui.rayLayer.appendChild(line);
    setTimeout(function () { line.remove(); }, 680);
  }

  function showBanner(text, kind) {
    if (!state.ui) return;
    const layer = state.ui.stage.querySelector(".banner-layer");
    const node = el("div", "banner " + (kind || ""));
    node.textContent = text;
    layer.appendChild(node);
    setTimeout(function () { node.remove(); }, 1400);
  }

  function applyEvent(event, silent) {
    if (["status_add", "status_remove", "status_stack", "status_sync"].includes(event.type) && !Array.isArray(event.statuses_after)) {
      throw new Error("状态事件缺少完整状态快照");
    }
    if (!state.ui) return;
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
      if (!silent) {
        const ui = state.ui;
        const visualRevision = ui.revision;
        (event.targets || []).forEach(function (target, index) {
          setTimeout(function () {
            if (state.ui === ui && ui.revision === visualRevision) flashTarget(target, event.animation);
          }, Math.min(index, 12) * Math.max(10, 90 / Math.max(1, state.speed)));
        });
        showCast(event.actor, event.skill || "行动");
      }
      if (state.ui.centerBadge) state.ui.centerBadge.textContent = String(event.turn || 0);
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
      }
      if (!silent) floatOn(card, "-" + num(event.value), event.crit ? "crit" : (event.resource === "soul" ? "soul" : "dmg"));
      return;
    }
    if (event.type === "miss") {
      if (!silent) {
        drawRay(event.source, event.target, "miss");
        playUnitMotion(event.target, "miss");
        const card = state.ui.unitCards.get(event.target);
        floatOn(card, "闪避", "miss");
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
        floatOn(card, event.name + (event.type === "status_remove" ? " 消散" : ""), "status");
      }
      return;
    }
    if (event.type === "unit_down") {
      const unit = state.units.get(event.target);
      if (unit) { unit.dead = true; setResource(event.target, "spirit", 0, silent); }
      const card = state.ui.unitCards.get(event.target);
      if (!silent) { playUnitMotion(event.target, "down"); floatOn(card, "倒下", "down"); }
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
        const label = event.type === "formation_break" ? "阵破" : (event.type === "formation_turn" ? "阵转" : "阵起");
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
        applyEvent({ type: "damage", target: event.target, resource: event.resource || "health", value: event.value, before: event.before, after: event.after, shield_absorbed: 0 }, silent);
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
        if (!silent) showBanner("地势 " + (event.to || "变化"), "round");
      }
      const current = event.type === "environment_charge" ? Number(event.ratio) : Number(event.damage_ratio);
      if (state.ui.envBar) state.ui.envBar.style.width = ratio(current) + "%";
      return;
    }
    if (event.type === "battle_end") {
      if (!silent) showBanner("战斗结束 · " + (RESULT[event.winner] || "未分胜负"), "end");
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
    updateControls();
  }
  function updateControls() {
    if (!state.ui) return;
    const percent = state.duration > 0 ? state.t / state.duration * 100 : 0;
    state.ui.fill.style.width = Math.max(0, Math.min(100, percent)) + "%";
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
