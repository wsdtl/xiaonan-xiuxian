// 战报入口：按编号打开一场战报。
export function mount(root) {
  const form = root.querySelector("[data-battle-form]");
  const status = root.querySelector("[data-battle-status]");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const reportId = String(new FormData(form).get("report_id") || "").trim();
    if (!reportId) {
      status.textContent = "请填写战报编号。";
      return;
    }
    window.location.assign(form.dataset.battleForm + "/" + encodeURIComponent(reportId));
  });
}
