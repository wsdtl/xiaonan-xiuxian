// 界面用语：按钮、加载、复制、翻页等与玩法无关的固定说法集中在这里。
// 业务事实、规则说明与玩法文案一律由后台下发，不写在前端。

export const TEXT = Object.freeze({
  loading: "读取中…",
  computing: "计算中…",
  refresh: "刷新",
  copy: "复制",
  copied: "已复制",
  copyManually: "请手动复制",
  close: "关闭",
  readFailed: (error) => "读不到数据：" + (error && error.message ? error.message : String(error)),
  requestFailed: "请求未完成，请重试",
  noPublic: "还没有人打开网页读取开关。先在聊天里发「网页资源公开」。",
  locationMissing: "当前角色的位置记录缺失，无法执行此命令。请联系管理员核对存档。",
});

/** 后台状态码 → 界面提示；未知值原样显示。 */
export function noticeText(value) {
  if (value === "location_missing") return TEXT.locationMissing;
  return value || "";
}

/** 把文案里的 {名字} 换成值。文案来自后台，值来自数据。 */
export function fillText(template, values = {}) {
  return String(template || "").replace(/\{(\w+)\}/g, (all, key) => (key in values ? String(values[key]) : all));
}
