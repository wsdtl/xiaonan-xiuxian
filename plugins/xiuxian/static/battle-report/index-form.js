const form = document.querySelector("[data-battle-form]");
const status = document.querySelector("[data-battle-status]");

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const reportId = String(new FormData(form).get("report_id") || "").trim();
  if (!reportId) {
    status.textContent = "请填写战报编号。";
    return;
  }
  window.location.assign(form.dataset.battleForm + "/" + encodeURIComponent(reportId));
});
