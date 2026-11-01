from __future__ import annotations

import re
from pathlib import Path

SAMPLES = Path(__file__).with_name("样本")
OUT = Path(__file__).with_name("分支进度.md")

rows: list[tuple[int, str, tuple[str, ...]]] = []
for path in sorted(SAMPLES.glob("*.md")):
    text = path.read_text(encoding="utf-8")
    cases = len(re.findall(r"^## ", text, re.M)) or 1
    commands = tuple(
        dict.fromkeys(
            line.split("命令：", 1)[1].strip()
            for line in text.splitlines()
            if "命令：" in line
        )
    )
    rows.append((cases, path.name, commands))

single = [row for row in rows if row[0] == 1]
lines = [
    "# 回复分支进度",
    "",
    "> 只统计已抓进样本的分支标题数；目标仍是每个命令的每个可区分回复分支至少一案。",
    "",
    f"- 样本文件：{len(rows)}",
    f"- 已抓分支：{sum(row[0] for row in rows)}",
    f"- 单分支样本：{len(single)}",
    "",
    "| 样本 | 分支数 | 命令 |",
    "|---|---:|---|",
]
lines += [f"| {name} | {cases} | {'、'.join(commands)[:80]} |" for cases, name, commands in rows]
OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("WROTE", OUT, "samples", len(rows), "cases", sum(row[0] for row in rows), "single", len(single))
