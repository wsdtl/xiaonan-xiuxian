"""生成框架层逐文件模块地图；只读源码 AST，不导入运行期模块。"""

from __future__ import annotations

import ast
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "文档" / "架构" / "框架模块.md"
ROOTS = (
    ("api", ROOT / "api"),
    ("assist_router", ROOT / "assist_router"),
    ("message", ROOT / "message"),
    ("launch", ROOT / "launch"),
)


def _names(path: Path) -> tuple[list[str], str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    exported: list[str] = []
    fallback: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not node.name.startswith("_"):
                fallback.append(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.ImportFrom) and node.module == "__future__":
                continue
            for alias in node.names:
                name = alias.asname or alias.name.split(".")[0]
                if not name.startswith("_"):
                    fallback.append(name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and not target.id.startswith("_"):
                    fallback.append(target.id)
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and not node.target.id.startswith("_"):
                fallback.append(node.target.id)
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__all__"
            for target in node.targets
        ):
            if isinstance(node.value, (ast.List, ast.Tuple)):
                exported = [
                    item.value
                    for item in node.value.elts
                    if isinstance(item, ast.Constant) and isinstance(item.value, str)
                ]
    return list(dict.fromkeys(exported or fallback)), "explicit" if exported else "implicit"


def _import_roots(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    roots: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module == "__future__":
                continue
            roots.add((node.module or ".").split(".")[0] or "local")
    return sorted(roots)


def _purpose(path: Path) -> str:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError:
        return "（语法解析失败）"
    doc = ast.get_docstring(tree) or ""
    return doc.strip().splitlines()[0].strip() if doc.strip() else "—"


def _rows(root: Path) -> list[tuple[str, str, str, str, str]]:
    rows: list[tuple[str, str, str, str, str]] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(ROOT).as_posix()
        names, mode = _names(path)
        shown = "、".join(names[:6]) if names else "—"
        if len(names) > 6:
            shown += f"…(+{len(names) - 6})"
        kind = "包" if path.name == "__init__.py" else "模块"
        rows.append((rel, kind, _purpose(path), f"{shown}（{len(names)}/{mode}）", "、".join(_import_roots(path)) or "—"))
    return rows


def render() -> str:
    groups: OrderedDict[str, list[tuple[str, str, str, str, str]]] = OrderedDict()
    for group, root in ROOTS:
        groups[group] = _rows(root)
    lines = [
        "# 框架模块地图",
        "",
        "> 由 tools/框架模块清单.py 从源码 AST 生成；逐文件列出职责、公开面与 import 根。",
        "> 逐包公开面审计见 [包审计](包审计/README.md)，包级索引见 [包索引](包索引.md)。",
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
