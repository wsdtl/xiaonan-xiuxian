// 九霄补天：每个可补正的对象列出合法丹药，点一枚给出补天命令（命令贴在那一行下面）。
import { byId, el, fill } from "../../lib/dom.js";
import { TEXT, fillText } from "../../lib/text.js";
import { applyUi, commandBox, createDataWatch, createLatest, createScopePicker, createScopeWatch, getJson, publicScopesUrl, renderScopeOptions, status } from "../../lib/tool.js";

export function mount(root, ctx) {
  const $ = (id) => byId(root, id);
  const latest = createLatest();
  const state = { ui: {}, candidates: [], medicine: { id: "", name: "" }, picked: new Map() };
  const picker = createScopePicker($("scope"), { storageKey: "butian.scope", params: ctx.params, onChange: (scope) => load(scope) });
  let revokedScope = null;

  function setScopeAlert(message) {
    const box = $("scope-alert"), text = $("scope-alert-text");
    if (!box || !text) return;
    text.textContent = message || "";
    box.hidden = !message;
  }
  function hideScopeData(name, scopes) {
    latest.next();
    dataWatch.pause();
    state.picked.clear();
    fill($("targets"));
    fill($("hint"));
    setScopeAlert(fillText(TEXT.scopeClosed, { name }));
    status($("status"), TEXT.scopeSelectOther);
    renderScopeOptions($("scope"), scopes, { revoked: revokedScope });
  }

  const scopeWatch = createScopeWatch({
    url: publicScopesUrl(),
    getScope: () => picker.value,
    onChange: (scopes) => {
      if (revokedScope && scopes.some((item) => item.id === revokedScope.id)) {
        const name = revokedScope.name;
        const restored = revokedScope.id;
        revokedScope = null;
        renderScopeOptions($("scope"), scopes, { selected: restored });
        load(restored);
        setScopeAlert(fillText(TEXT.scopeRestored, { name }));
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
      if (revokedScope || !(data.scopes || []).length) return false;
      const active = document.activeElement;
      if (active && active.closest && active.closest("#targets")) return false;
      const scroll = window.scrollY;
      applyData(data, true);
      status($("status"));
      window.scrollTo(0, scroll);
    },
  });

  function applyData(data, soft = false) {
    if (!soft) state.picked.clear();
    state.ui = data.ui || {};
    state.candidates = data.candidates || [];
    state.medicine = { id: data.medicine_id || "", name: data.medicine_name || "" };
    applyUi(root, state.ui);
    picker.render(data.scopes, data.scope);
    if (!(data.scopes || []).length) {
      $("hint").textContent = TEXT.noPublic;
      return;
    }
    $("hint").textContent = state.ui["命令"] || "";
    renderTargets(data.targets || []);
  }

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
    dataWatch.pause();
    state.picked.clear();
    fill($("targets"));
    fill($("hint"));
    status($("status"), TEXT.loading);
    let applied;
    try {
      const data = await getJson(ctx.path + "/data" + (scope ? "?scope=" + encodeURIComponent(scope) : ""));
      if (!latest.is(ticket)) return;
      if (data.error) {
        status($("status"), data.error);
        return;
      }
      applyData(data);
      applied = data;
      status($("status"));
    } catch (error) {
      if (latest.is(ticket)) status($("status"), TEXT.readFailed(error));
    } finally {
      if (latest.is(ticket)) dataWatch.resume(applied);
    }
  }

  function renderTargets(targets) {
    const ui = state.ui;
    for (const kind of state.picked.keys()) {
      if (!targets.some((target) => target.kind === kind && target.correctable)) state.picked.delete(kind);
    }
    if (!targets.length) {
      fill($("targets"), el("section", { class: "xn-panel" }, el("p", { class: "xn-empty", text: ui["没有道侣"] || "" })));
      return;
    }
    fill(
      $("targets"),
      targets.map((target) =>
        el(
          "article",
          { class: "xn-panel" },
          el(
            "div",
            { class: "xn-row" },
            el("h2", { class: "xn-panel-title", text: (target.kind === "道侣" ? (ui["道侣"] || "") + " · " : "") + (target.name || "") }),
            el("span", { class: "xn-note", text: (ui["当前境界"] || "") + "：" + (target.realm || "") }),
            el("span", {
              class: "xn-badge " + (target.correctable ? "is-ok" : "is-gold"),
              text: target.correctable ? ui["可补正"] || "" : ui["不可补正"] || "",
            }),
          ),
          !target.correctable && target.reason ? el("p", { class: "xn-note is-danger", text: target.reason }) : null,
          target.correctable ? renderMeds(target) : null,
        ),
      ),
    );
  }

  function renderMeds(target) {
    const ui = state.ui;
    const medicine = state.medicine;
    const wrap = el(
      "div",
      { class: "xn-list" },
      el("h3", { class: "xn-subtitle", text: ui["候选丹"] || "" }),
      medicine.name || medicine.id
        ? el("p", { class: "xn-note", text: [ui["丹药"] || "", medicine.name, medicine.id].filter(Boolean).join(" ") })
        : null,
    );
    const targetKey = target.kind;
    const commands = new Map((target.legal || []).map((row) => [row.id, row.command]));
    const rows = [];
    for (const med of state.candidates) {
      const command = commands.get(med.id);
      if (!command) continue;
      const button = el(
        "button",
        { class: "xn-item", attrs: { type: "button" } },
        el("span", { class: "xn-item-name", text: med.name }),
        el("span", {
          class: "xn-item-meta",
          text: med.id + " · " + Object.entries(med.permanent || {}).map(([key, value]) => key + "+" + value).join("、"),
        }),
      );
      button.addEventListener("click", () => pick(wrap, button, command, targetKey, med.id));
      wrap.append(button);
      rows.push([button, command, med.id]);
    }
    if (!rows.length) {
      state.picked.delete(targetKey);
      wrap.append(el("p", { class: "xn-empty", text: ui["没有丹"] || "" }));
    } else {
      const chosen = rows.find((row) => row[2] === state.picked.get(targetKey)) || rows[0];
      pick(wrap, chosen[0], chosen[1], targetKey, chosen[2]);
    }
    return wrap;
  }

  function pick(wrap, button, command, targetKey, id) {
    state.picked.set(targetKey, id);
    wrap.querySelectorAll(".xn-cmd").forEach((node) => node.remove());
    wrap.querySelectorAll(".xn-item").forEach((node) => node.classList.toggle("is-on", node === button));
    button.after(commandBox(command, state.ui["命令"] || ""));
  }

  $("refresh").addEventListener("click", () => load(picker.value));
  load(picker.initial);
  scopeWatch.start();
  dataWatch.start();
}
