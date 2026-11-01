from __future__ import annotations

from pathlib import Path

from 清单 import commands

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name("入口覆盖.md")
COMPONENTS = (
    "查看", "探险", "切磋", "宗门战", "战报", "闭关", "采药", "采矿",
    "交易", "纳戒", "行路", "种族", "托管", "炼丹", "炼器", "炼阵", "地图",
)

rows = commands()
lines = ["# 命令入口覆盖", "", f"共 {len(rows)} 个命令入口。", "", "| 命令 | 文件 | 状态 |", "|---|---|---|"]
covered = 0
for command, path in rows:
    parent = Path(path).parent.name
    hit = parent if parent in COMPONENTS else (command if command in {"道侣", "宗门", "灵田", "灵脉", "宗门同行", "灵藏", "百炼堂", "藏经阁", "丹鼎阁", "万珍殿", "演阵台", "灵宝谱", "装配台", "先天灵宝", "升阶", "升阶方案", "意境", "血脉", "道侣使用", "道侣突破", "自动用药", "交谈", "邀约", "我的装配", "队伍", "状态", "灵石", "位置", "附近", "角色", "组队", "使用", "赠送", "坐忘", "化形", "易形", "洗根", "夺元", "补天", "求子", "生育", "导入装配"} else "")
    status = f"已有组件样本（{hit}），待核入口" if hit else "待补"
    if hit:
        covered += 1
    lines.append(f"| {command} | {path} | {status} |")
lines += ["", f"已有组件样本覆盖 {covered} 个入口，待补 {len(rows) - covered} 个。"]
OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("WROTE", OUT, len(rows), covered)
