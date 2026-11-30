// 万珍殿捐入台：挑一件成品和数量，给出捐入命令。
import { byId, el, fill } from "../../lib/dom.js";
import { TEXT, noticeText } from "../../lib/text.js";
import { applyUi, createLatest, createScopePicker, getJson, showCommand, status } from "../../lib/tool.js";

function effectText(effect) {
  if (!effect) return "";
  const value = effect.value;
  const suffix = value === undefined || value === null ? "" : " " + value + (effect.percent ? "%" : "");
  return String(effect.ability || "") + suffix;
}

export function mount(root, ctx) {
  const $ = (id) => byId(root, id);
  const latest = createLatest();
  const state = { ui: {}, items: [], picked: null };
  const picker = createScopePicker($("scope"), { storageKey: "wanzhen.scope", params: ctx.params, onChange: (scope) => load(scope) });

  async function load(scope) {
    const ticket = latest.next();
    state.items = [];
    state.picked = null;
    ["items", "command", "category", "vault", "notice"].forEach((id) => fill($(id)));
    $("quantity").disabled = true;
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
    state.ui = data.ui || {};
    state.items = data.items || [];
    applyUi(root, state.ui);
    picker.render(data.scopes, data.scope);
    $("vault").textContent = data.page && data.page_count ? "第" + data.page + "/" + data.page_count + "页" : "";
    status($("status"));
    if (!(data.scopes || []).length) {
      $("notice").textContent = TEXT.noPublic;
      return;
    }
    $("notice").textContent = noticeText(data.notice);
    fill($("category"), (data.categories || []).map((row) => el("option", { text: row.name + "（" + row.count + "）", attrs: { value: row.name } })));
    renderItems();
  }

  function renderItems() {
    const category = $("category").value;
    const rows = state.items.filter((item) => item.category === category);
    state.picked = rows[0] || null;
    if (!rows.length) {
      fill($("items"), $("notice").textContent ? null : el("p", { class: "xn-empty", text: state.ui["没有成品"] || "" }));
      renderCommand();
      return;
    }
    const ui = state.ui;
    const buttons = rows.map((item) =>
      el(
        "button",
        { class: "xn-item", attrs: { type: "button" } },
        el("span", { class: "xn-item-name", text: item.name }),
        el("span", { class: "xn-item-meta", text: item.id + " · 品级 " + (item.grade || "—") + " · 存 " + item.quantity }),
        item.category === "阵法"
          ? el("span", {
              class: "xn-item-body",
              text: item.treasure
                ? (ui["灵宝"] || "") + "：" + (item.treasure_name || item.treasure) + " · " + effectText(item.treasure_effect)
                : ui["无灵宝"] || "",
            })
          : null,
      ),
    );
    buttons.forEach((button, index) =>
      button.addEventListener("click", () => {
        state.picked = rows[index];
        buttons.forEach((other) => other.classList.toggle("is-on", other === button));
        renderCommand();
      }),
    );
    buttons[0].classList.add("is-on");
    fill($("items"), buttons);
    renderCommand();
  }

  function renderCommand() {
    const picked = state.picked;
    const quantity = $("quantity");
    quantity.disabled = !(picked && picked.quantity_required);
    if (!picked) {
      showCommand($("command"), "");
      return;
    }
    quantity.max = String(picked.quantity);
    const requested = Number(quantity.value);
    const count = Number.isInteger(requested) ? Math.min(picked.quantity, Math.max(1, requested)) : 1;
    const line = picked.donation_command + (picked.quantity_required ? " " + count : "");
    showCommand($("command"), line, state.ui["命令"] || "", { sticky: true });
  }

  $("category").addEventListener("change", renderItems);
  $("quantity").addEventListener("input", renderCommand);
  $("refresh").addEventListener("click", () => load(picker.value));
  load(picker.initial);
}
