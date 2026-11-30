// 战报入口：按编号打开一场战报。
import { TEXT } from "../lib/text.js";

export function mount(root) {
  const form = root.querySelector("[data-battle-form]");
  const status = root.querySelector("[data-battle-status]");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const reportId = String(new FormData(form).get("report_id") || "").trim();
    if (!reportId) {
      status.textContent = TEXT.battleReportIdRequired;
      return;
    }
    window.location.assign(form.dataset.battleForm + "/" + encodeURIComponent(reportId));
  });
}
