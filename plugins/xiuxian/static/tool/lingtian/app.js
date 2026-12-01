// 宗门灵田：挑一处地形，给出切换灵田地形的命令；常用命令原样列出。
import { byId, el, fill } from "../../lib/dom.js";
import { TEXT, fillText, noticeText } from "../../lib/text.js";
import { applyUi, commandBox, createDataWatch, createLatest, createScopePicker, createScopeWatch, getJson, publicScopesUrl, renderScopeOptions, showCommand, status } from "../../lib/tool.js";

function durationText(period) {
  const minutes = Number((period || {})["分钟"] || 0);
  const seconds = Number((period || {})["秒"] || 0);
  if (minutes) return seconds ? minutes + "分" + seconds + "秒" : minutes + "分钟";
  return seconds + "秒";
}

export function mount(root, ctx) {
  const $ = (id) => byId(root, id);
  const latest = createLatest();
  let ui = {};
  const picker = createScopePicker($("scope"), { storageKey: "lingtian.scope", params: ctx.params, onChange: (scope) => load(scope) });
  let revokedScope = null;
  let selectedTerrain = "";

  function setScopeAlert(message) {
    const box = $("scope-alert"), text = $("scope-alert-text");
    if (!box || !text) return;
    text.textContent = message || "";
    box.hidden = !message;
  }
  function hideScopeData(name, scopes) {
    selectedTerrain = "";
    ["notice", "state", "terrain-text", "hint", "usual", "terrains", "command"].forEach((id) => fill($(id)));
    setScopeAlert(fillText(TEXT.scopeClosed, { name }));
    status($("status"), TEXT.scopeSelectOther);
    renderScopeOptions($("scope"), scopes, { revoked: revokedScope });
  }

  const scopeWatch = createScopeWatch({
    url: publicScopesUrl(),
    getScope: () => picker.value,
    onChange: async (scopes) => {
      if (revokedScope && scopes.some((item) => item.id === revokedScope.id)) {
        const name = revokedScope.name;
        const restored = revokedScope.id;
        revokedScope = null;
        setScopeAlert(fillText(TEXT.scopeRestored, { name }));
        renderScopeOptions($("scope"), scopes, { selected: restored });
        return;
      }
      if (picker.value && picker.value !== "__revoked__" && !scopes.some((item) => item.id === picker.value)) {
        const selected = [...$("scope").options].find((item) => item.value === picker.value);
        const name = (selected ? selected.textContent : picker.value).trim();
        revokedScope = { id: picker.value, name };
        hideScopeData(name, scopes);
      }
    },
  });

  const dataWatch = createDataWatch({
    getUrl: () => ctx.path + "/data" + (picker.value && picker.value !== "__revoked__" ? "?scope=" + encodeURIComponent(picker.value) : ""),
    apply: (data) => {
      if (revokedScope || !(data.scopes || []).length) return;
      const active = document.activeElement;
      if (active && active.closest && active.closest("#terrains")) return;
      const scroll = window.scrollY;
      render(data, true);
      window.scrollTo(0, scroll);
    },
  });

  async function load(scope) {
    if (scope === "__revoked__") {
      status($("status"), TEXT.scopeSelectOther);
      return;
    }
    if (scope) {
      revokedScope = null;
      setScopeAlert("");
    }
    const ticket = latest.next();
    selectedTerrain = "";
    ["notice", "state", "terrain-text", "hint", "usual", "terrains", "command"].forEach((id) => fill($(id)));
    status($("status"), TEXT.loading);
    let data;
    try {
      data = await getJson(ctx.path + "/data" + (scope ? "?scope=" + encodeURIComponent(scope) : ""));
    } catch (error) {
      if (latest.is(ticket)) status($("status"), TEXT.readFailed(error));
      return;
    }
    if (!latest.is(ticket)) return;
    if (data.error) {
      status($("status"), data.error);
      return;
    }
    render(data);
    status($("status"));
  }

  function render(data, soft = false) {
    const previous = soft ? selectedTerrain : "";
    ui = data.ui || {};
    applyUi(root, ui);
    picker.render(data.scopes, data.scope);
    $("state").textContent =
      data.started === undefined
        ? ""
        : data.started
          ? fillText(ui["已开启"], { period: durationText(data.period) })
          : ui["未开启"] || "";
    const kind = data.terrain_kind || "";
    const current = data.terrain ? String(data.terrain_label || "") + kind : fillText(ui["随机地形"], { kind });
    $("terrain-text").textContent = data.terrain_kind === undefined ? "" : (ui["当前地形"] || "") + "：" + current;
    const terrains = data.terrains || [];
    $("hint").textContent = fillText(ui["地形说明"], { count: terrains.length, kind });
    fill($("usual"), (data.usual || []).map((line) => commandBox(line)));
    if (!(data.scopes || []).length) {
      $("notice").textContent = TEXT.noPublic;
      return;
    }
    $("notice").textContent = noticeText(data.notice);
    if (!terrains.length) {
      fill($("terrains"), el("p", { class: "xn-empty", text: ui["未选"] || "" }));
      return;
    }
    const commands = data.terrain_commands || {};
    const buttons = terrains.map((name) => {
      const command = commands[name];
      return el(
        "button",
        { class: "xn-item", attrs: { type: "button", disabled: !command } },
        el("span", { class: "xn-item-name", text: name }),
        name === data.terrain ? el("span", { class: "xn-badge", text: ui["当前地形"] || "" }) : null,
      );
    });
    buttons.forEach((button, index) => {
      const command = commands[terrains[index]];
      if (!command) return;
      button.addEventListener("click", () => {
        selectedTerrain = terrains[index];
        buttons.forEach((other) => other.classList.toggle("is-on", other === button));
        showCommand($("command"), command, ui["命令"] || "", { sticky: true });
      });
    });
    fill($("terrains"), buttons);
    const chosenIndex = terrains.findIndex((name) => name === previous && commands[name]);
    const fallbackIndex = terrains.findIndex((name) => commands[name]);
    const index = chosenIndex >= 0 ? chosenIndex : fallbackIndex;
    if (index >= 0) {
      selectedTerrain = terrains[index];
      buttons[index].classList.add("is-on");
      showCommand($("command"), commands[terrains[index]], ui["命令"] || "", { sticky: true });
    }
  }

  $("refresh").addEventListener("click", () => load(picker.value));
  load(picker.initial);
  scopeWatch.start();
  dataWatch.start();
}
