"""生成 tests/判据/清单.md，供路由审查。"""
from __future__ import annotations

import 变更选择 as selector


def main() -> int:
    criteria = [
        item
        for item in selector.load_criteria()
        if item.relative.startswith("tests/判据/")
    ]
    lines = [
        "# 判据清单",
        "",
        "自动生成，不改手写；运行 `python tests/运行器/生成清单.py` 刷新。",
        "",
        f"共 {len(criteria)} 个判据。",
        "",
        "| 编号 | 判据 | 文件 | 覆盖 |",
        "| --- | --- | --- | --- |",
    ]
    for item in criteria:
        first = (item.description.splitlines() or [""])[0]
        identifier = first.removeprefix("判据 ").strip()
        if "｜" in identifier:
            identifier, title = identifier.split("｜", 1)
        else:
            title = identifier
        covers = "<br>".join(item.covers) if item.covers else "（无，ALWAYS）"
        lines.append(
            f"| {identifier} | {title} | {item.relative} | {covers} |"
        )
    output = selector.ROOT / "tests" / "判据" / "清单.md"
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(output, len(criteria))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
