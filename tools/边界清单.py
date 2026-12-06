"""生成全项目包索引；只读源码，不导入运行期模块。"""

from __future__ import annotations

from collections import OrderedDict
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from 清单公共 import module_names

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "文档" / "架构" / "包索引.md"
ROOTS = (
    ("平台", ROOT / "launch"),
    ("平台", ROOT / "api"),
    ("平台", ROOT / "assist_router"),
    ("平台", ROOT / "message"),
    ("插件", ROOT / "plugins" / "status"),
    ("插件", ROOT / "plugins" / "xiuxian"),
)


def _package_rows(root: Path) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    for path in sorted(root.rglob("__init__.py")):
        if "__pycache__" in path.parts:
            continue
        package = path.parent.relative_to(ROOT).as_posix()
        names, mode = module_names(path, include_imports=True)
        service = path.parent / "service.py"
        if service.is_file():
            service_names, _ = module_names(service, include_imports=False)
            names = list(dict.fromkeys(names + [f"service:{name}" for name in service_names]))
        shown = "、".join(names[:10]) if names else "—"
        if len(names) > 10:
            shown += f"…(+{len(names) - 10})"
        rows.append((package, shown, f"{len(names)} / {mode}"))
    return rows


def render() -> str:
    groups: OrderedDict[str, list[tuple[str, str, str]]] = OrderedDict()
    for group, root in ROOTS:
        rows = _package_rows(root)
        if rows:
            groups.setdefault(group, []).extend(rows)
    lines = [
        "# 包索引",
        "",
        "> 由 tools/边界清单.py 从源码 AST 生成；只列包公开面和数量，不代替领域说明。依赖方向与职责归属约定见项目根 [AGENTS.md](../AGENTS.md)。",
        "",
    ]
    for group, rows in groups.items():
        lines.extend([
            f"## {group}",
            "",
            "| 包 | 公开面（最多 10 个） | 数量 / 来源 |",
            "| --- | --- | --- |",
        ])
        lines.extend(f"| {package} | {names} | {count} |" for package, names, count in rows)
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    TARGET.write_text(render(), encoding="utf-8")
    print(TARGET)


if __name__ == "__main__":
    main()
