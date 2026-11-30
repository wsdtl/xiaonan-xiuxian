// 铜雀台：预览夺元结果，挑一种归流方式，给出命令。预览的结构与用词都由后台给。
import { byId, el, fill } from "../../lib/dom.js";
import { TEXT, noticeText } from "../../lib/text.js";
import { applyUi, createLatest, createScopePicker, fieldList, getJson, showCommand, status } from "../../lib/tool.js";

export function mount(root, ctx) {
  const $ = (id) => byId(root, id);
  const latest = createLatest();
  let ui = {};
  const picker = createScopePicker($("scope"), { storageKey: "tongquetai.scope", params: ctx.params, onChange: (scope) => load(scope) });

  async function load(scope) {
    const ticket = latest.next();
    ["preview", "medicine", "modes", "command", "notice"].forEach((id) => fill($(id)));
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
    ui = data.ui || {};
    applyUi(root, ui);
    picker.render(data.scopes, data.scope);
    status($("status"));
    if (!(data.scopes || []).length) {
      $("notice").textContent = TEXT.noPublic;
      return;
    }
    $("notice").textContent = noticeText(data.notice);
    renderPreview(data.preview || null);
    renderModes(data.modes || []);
  }

  function renderPreview(preview) {
    if (!preview) return;
    const blocks = [fieldList([
      [ui["地点"] || "", preview.location],
      [ui["道侣"] || "", preview.companion],
      [ui["层级"] || "", preview.companion_level],
      [ui["丹药"] || "", preview.medicine],
    ])];
    for (const [mode, key] of [["护契", "protected"], ["离契", "severed"]]) {
      const outcome = preview[key];
      if (!outcome) continue;
      blocks.push(el("h3", { class: "xn-subtitle", text: ui[mode] || mode }));
      blocks.push(fieldList([
        [ui["给"] || "", outcome.offered],
        [ui["收"] || "", outcome.accepted],
        [ui["弃"] || "", outcome.discarded],
      ]));
    }
    fill($("preview"), blocks);
    const ready = Boolean(preview.has_medicine);
    $("medicine").className = "xn-note " + (ready ? "is-ok" : "is-danger");
    $("medicine").textContent = ready
      ? "纳戒中有守真定契丹，可保全好感与同行关系。"
      : "纳戒中没有守真定契丹，只能以七成修为离契夺元。";
  }

  function renderModes(items) {
    const buttons = items.map((action) =>
      el("button", { class: "xn-tab", text: action.name, attrs: { type: "button", "aria-pressed": "false" } }),
    );
    buttons.forEach((button, index) =>
      button.addEventListener("click", () => choose(buttons, index, items[index].command)),
    );
    fill($("modes"), buttons);
    if (items.length) choose(buttons, 0, items[0].command);
  }

  function choose(buttons, index, line) {
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", String(i === index)));
    showCommand($("command"), line, ui["命令"] || "", { sticky: true });
  }

  $("refresh").addEventListener("click", () => load(picker.value));
  load(picker.initial);
}
