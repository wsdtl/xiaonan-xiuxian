from __future__ import annotations

from pathlib import Path

from 清单 import classify

OUT = Path(__file__).with_name("入口覆盖.md")

rows = classify()
lines = ["# 命令入口覆盖", "", f"共 {len(rows)} 个命令入口。", "", "| 命令 | 文件 | 状态 |", "|---|---|---|"]
counts = {"已有样本": 0, "别名/同组件入口": 0, "后台/工具": 0, "待补玩家组件": 0}
for command, path, status in rows:
    counts[status] += 1
    if status == "已有样本":
        label = "已有样本"
    elif status == "别名/同组件入口":
        label = f"已有组件样本（{Path(path).parent.name}），待核入口"
    elif status == "后台/工具":
        label = "后台/工具"
    else:
        label = "待补"
    lines.append(f"| {command} | {path} | {label} |")
lines += [
    "",
    f"直接样本 {counts['已有样本']} 个，同组件别名 {counts['别名/同组件入口']} 个，"
    f"后台/工具 {counts['后台/工具']} 个，待补 {counts['待补玩家组件']} 个。",
]
OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("WROTE", OUT, counts)
