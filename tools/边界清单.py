"""生成全项目包索引；只读源码，不导入运行期模块。"""

from __future__ import annotations

import ast
from collections import OrderedDict
from pathlib import Path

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


def _names(path: Path, *, include_imports: bool) -> tuple[list[str], str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    exported: list[str] = []
    fallback: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not node.name.startswith("_"):
                fallback.append(node.name)
        elif include_imports and isinstance(node, (ast.Import, ast.ImportFrom)):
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
    names = exported or fallback
    return list(dict.fromkeys(names)), "explicit" if exported else "implicit"


def _package_rows(root: Path) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    for path in sorted(root.rglob("__init__.py")):
        if "__pycache__" in path.parts:
            continue
        package = path.parent.relative_to(ROOT).as_posix()
        names, mode = _names(path, include_imports=True)
        service = path.parent / "service.py"
        if service.is_file():
            service_names, _ = _names(service, include_imports=False)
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
        "> 由 tools/边界清单.py 从源码 AST 生成；只列包公开面和数量，不代替领域说明。逐包函数/出口审计见 [包审计](包审计/README.md)。",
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
