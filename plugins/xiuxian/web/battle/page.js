// 战报入口：按编号打开一场战报。
import { TEXT } from "../lib/text.js";

export function mount(root) {
  const form = root.querySelector("[data-battle-form]");
  const status = root.querySelector("[data-battle-status]");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const raw = String(new FormData(form).get("report_id") || "").trim();
    const match = raw.match(/\/battle\/([0-9A-Za-z_-]+)/);
    const reportId = (match ? match[1] : raw.replace(/\s+/g, "")).trim();
    if (!reportId) {
      status.textContent = TEXT.battleReportIdRequired;
      return;
    }
    window.location.assign(form.dataset.battleForm + "/" + encodeURIComponent(reportId));
  });
}
