"""生成插件层命令/页面/启动/根模块地图；只读源码 AST，不导入运行期模块。"""

from __future__ import annotations

import ast
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "文档" / "架构" / "插件模块.md"
GAME = ROOT / "plugins" / "xiuxian" / "game"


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


def _row(path: Path) -> tuple[str, str, str, str, str]:
    rel = path.relative_to(ROOT).as_posix()
    names, mode = _names(path)
    shown = "、".join(names[:6]) if names else "—"
    if len(names) > 6:
        shown += f"…(+{len(names) - 6})"
    kind = "包" if path.name == "__init__.py" else "模块"
    return (
        rel,
        kind,
        _purpose(path),
        f"{shown}（{len(names)}/{mode}）",
        "、".join(_import_roots(path)) or "—",
    )


def _files(root: Path, *, recursive: bool) -> list[Path]:
    paths = root.rglob("*.py") if recursive else root.glob("*.py")
    return sorted(path for path in paths if "__pycache__" not in path.parts)


def render() -> str:
    groups: OrderedDict[str, list[Path]] = OrderedDict()
    groups["命令层 cmd"] = _files(GAME / "cmd", recursive=True)
    groups["页面投影 web"] = _files(GAME / "web", recursive=True)
    groups["启动 startup"] = _files(GAME / "startup", recursive=True)
    groups["插件根"] = _files(GAME, recursive=False)
    groups["插件入口"] = [ROOT / "plugins" / "xiuxian" / "__init__.py", ROOT / "plugins" / "status" / "__init__.py"]
    lines = [
        "# 插件模块地图",
        "",
        "> 由 tools/插件模块清单.py 从源码 AST 生成；core/features 的逐包函数审计见 [包审计](包审计/README.md)。",
        "> 本表补命令、页面、启动与插件根模块的文件级边界；不代替领域规则说明。",
        "",
        "## 边界规则",
        "",
        "- cmd：聊天入口与回执；只调用 features/core 公开面，不 import web，不直接写数据库。",
        "- web：页面投影与只读数据接口；只读 features/core/api 公开面，不直接写数据库或改核心状态。",
        "- startup：启动校验与组合根辅助；不反向依赖 cmd/web。",
        "- 插件根：只做装配与清单导出；不 import assist_router，不读游戏存档。",
        "- 所有 __init__.py 只做公共面转发；命令/页面/启动实现留在具名模块。",
        "",
        "## 模块",
        "",
    ]
    for group, paths in groups.items():
        lines.extend([
            f"### {group}",
            "",
            "| 文件 | 类型 | 职责 | 公开面 | import 根 |",
            "| --- | --- | --- | --- | --- |",
        ])
        for path in paths:
            rel, kind, purpose, names, imports = _row(path)
            lines.append(f"| {rel} | {kind} | {purpose} | {names} | {imports} |")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    TARGET.write_text(render(), encoding="utf-8")
    print(TARGET)


if __name__ == "__main__":
    main()
