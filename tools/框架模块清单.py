"""生成框架层逐文件模块地图；只读源码 AST，不导入运行期模块。"""

from __future__ import annotations

from collections import OrderedDict
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from 清单公共 import first_doc_line, import_roots, module_names

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "文档" / "架构" / "框架模块.md"
ROOTS = (
    ("api", ROOT / "api"),
    ("assist_router", ROOT / "assist_router"),
    ("message", ROOT / "message"),
    ("launch", ROOT / "launch"),
)


def _rows(root: Path) -> list[tuple[str, str, str, str, str]]:
    rows: list[tuple[str, str, str, str, str]] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(ROOT).as_posix()
        names, mode = module_names(path)
        shown = "、".join(names[:6]) if names else "—"
        if len(names) > 6:
            shown += f"…(+{len(names) - 6})"
        kind = "包" if path.name == "__init__.py" else "模块"
        rows.append((rel, kind, first_doc_line(path), f"{shown}（{len(names)}/{mode}）", "、".join(import_roots(path)) or "—"))
    return rows


def render() -> str:
    groups: OrderedDict[str, list[tuple[str, str, str, str, str]]] = OrderedDict()
    for group, root in ROOTS:
        groups[group] = _rows(root)
    lines = [
        "# 框架模块地图",
        "",
        "> 由 tools/框架模块清单.py 从源码 AST 生成；逐文件列出职责、公开面与 import 根。",
        "> 依赖方向与职责归属约定见项目根 [AGENTS.md](../../AGENTS.md)，包级索引见 [包索引](包索引.md)。",
        "",
        "## 边界规则",
        "",
        "- api：只依赖 launch、message 的平台能力；不 import 游戏层或 assist_router。",
        "- assist_router：只做官方 QQ 入站身份映射；不 import 游戏层。",
        "- message：只做协议、模板、渲染与发送；不 import launch、api、assist_router 或游戏层。",
        "- launch：框架组合根；adapter 只暴露协议中立 API，QQ 字段限定 qq_protocol，帧与连接限定 qq_ws。",
        "- 所有 __init__.py 只做公共面转发；业务实现留在具名模块。",
        "",
        "## 模块",
        "",
    ]
    for group, rows in groups.items():
        lines.extend([
            f"### {group}",
            "",
            "| 文件 | 类型 | 职责 | 公开面 | import 根 |",
            "| --- | --- | --- | --- | --- |",
        ])
        lines.extend(
            f"| {path} | {kind} | {purpose} | {names} | {imports} |"
            for path, kind, purpose, names, imports in rows
        )
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    TARGET.write_text(render(), encoding="utf-8")
    print(TARGET)


if __name__ == "__main__":
    main()
