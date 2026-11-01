from __future__ import annotations

from pathlib import Path

from 清单 import classify

OUT = Path(__file__).with_name("入口分类.md")

rows = classify()
lines = ["# 命令入口分类", "", f"共 {len(rows)} 个命令入口。", "", "| 命令 | 文件 | 分类 |", "|---|---|---|"]
lines += [f"| {command} | {path} | {status} |" for command, path, status in rows]
counts: dict[str, int] = {}
for _, _, status in rows:
    counts[status] = counts.get(status, 0) + 1
lines += ["", "## 汇总", "", ""]
lines += [f"- {status}：{count} 个" for status, count in sorted(counts.items())]
OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("WROTE", OUT, counts)
