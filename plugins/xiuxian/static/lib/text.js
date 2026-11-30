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
  battleReadFailed: "战报读取失败：",
  battleRetry: "请返回上一页重试。",
  battleVersionMismatch: "战报数据版本不匹配",
  battleDefaultTitle: "战斗记录",
  battleScene: "场景 ",
  battleUnknown: "未知",
  battleResult: "结果 ",
  battleActions: "行动 ",
  battleText: "文本",
  battleAnimation: "动画",
  battleEmpty: "这场战斗没有留下可读事件。",
  battleLoadMore: "加载更多",
  battleLoadMoreProgress: "加载更多 · 已显示 {shown} / {total}",
  battleAllExpanded: "已全部展开",
  battleTurn: "第 {turn} 次行动",
  battleOpening: "开场",
  battleNoEnv: "无环境",
  battleHealthShort: "血",
  battleSoulShort: "魂",
  battleSpiritShort: "神",
  battleShieldShort: "盾",
  battleLeft: "左方",
  battleRight: "右方",
  battlePlay: "播放",
  battlePause: "暂停",
  battleReplay: "重播",
  battleDead: "阵亡",
  battleAction: "行动",
  battleMiss: "闪避",
  battleDispel: "消散",
  battleDown: "倒下",
  battleFormationBreak: "阵破",
  battleFormationTurn: "阵转",
  battleFormationCast: "阵起",
  battleTerrain: "地势 ",
  battleChange: "变化",
  battleCapacity: "｜承载 ",
  battleEnd: "战斗结束 · ",
  battleStatusSnapshotMissing: "状态事件缺少完整状态快照",
  battleReportIdRequired: "请填写战报编号。",
  baikeNoEntries: "这一类还没有词条",
  baikePrev: "上一页",
  baikeNext: "下一页",
  baikeAllEntries: "全部词条",
  baikeCount: "{count} 条",
  baikePrefixCount: "{count} 个前缀",
  baikeUnopened: "未开放",
  baikeTopPrefixes: "条数最多的前缀",
  baikePicture: "图片",
  baikeBackList: "返回列表",
  baikeBackEntry: "← 返回上一词条",
  baikeLoading: "正在载入…",
  baikeNoMatch: "没有匹配的条目",
  baikeRelated: "关联",
  baikePrefixLabel: "{prefix} {category} · 共 {count} 条",
  baikeSearchLabel: "检索「{word}」 · 共 {count} 条",
  baikeSearchCrumb: "检索 {word}",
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
