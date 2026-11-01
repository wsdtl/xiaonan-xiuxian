from __future__ import annotations

from pathlib import Path

from 清单 import commands

OUT = Path(__file__).with_name("入口分类.md")
SAMPLE_COMPONENTS = {
    "查看", "探险", "切磋", "宗门战", "战报", "闭关", "采药", "采矿",
    "交易", "纳戒", "行路", "种族", "托管", "炼丹", "炼器", "炼阵", "地图",
}
ALIASES = {
    "help", "帮助", "人物", "角色", "存档", "我的存档", "道侣存档",
    "创建人物", "创建角色", "兑换", "兑换码", "人药", "侣药", "自动用药",
    "道侣自动用药", "附近", "位置", "组队", "队伍", "突破", "人物突破",
    "道侣突破", "道侣使用", "传位", "血脉", "交谈", "暂别", "赠予", "邀约",
    "道侣",
}
ADMIN = {"天道后台", "网页工具", "网页资源公开", "网页资源关闭"}
NAMED_SAMPLES = {"道侣", "宗门", "灵田", "灵脉", "宗门同行", "灵藏", "百炼堂", "藏经阁", "丹鼎阁", "万珍殿", "演阵台", "灵宝谱", "装配台", "先天灵宝", "升阶", "升阶方案", "意境", "血脉", "道侣使用", "道侣突破", "自动用药", "交谈", "邀约", "我的装配", "队伍", "状态", "灵石", "位置", "附近", "角色", "组队", "使用", "赠送", "坐忘", "化形", "易形", "洗根", "夺元", "补天", "求子", "生育", "导入装配"}

rows = []
for command, path in commands():
    parent = Path(path).parent.name
    if parent in SAMPLE_COMPONENTS or command in NAMED_SAMPLES:
        status = "已有样本"
    elif command in ADMIN:
        status = "后台/工具"
    elif command in ALIASES:
        status = "别名/同组件入口"
    else:
        status = "待补玩家组件"
    rows.append((command, path, status))

lines = ["# 命令入口分类", "", f"共 {len(rows)} 个命令入口。", "", "| 命令 | 文件 | 分类 |", "|---|---|---|"]
lines += [f"| {command} | {path} | {status} |" for command, path, status in rows]
counts: dict[str, int] = {}
for _, _, status in rows:
    counts[status] = counts.get(status, 0) + 1
lines += ["", "## 汇总", ""]
lines += [f"- {status}：{count} 个" for status, count in sorted(counts.items())]
OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("WROTE", OUT, counts)
