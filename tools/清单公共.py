"""三个清单生成工具共用的源码 AST 读取。

`框架模块清单.py`、`插件模块清单.py`、`边界清单.py` 都要从 .py 里取「导出了什么」
「依赖了谁」「这一行是干什么的」，三份实现原来各写一遍。这里收口，只读 AST，
不导入被分析的模块。

用法：

    from tools.清单公共 import module_names, import_roots, first_doc_line

    names, mode = module_names(path)
    roots = import_roots(path)
    purpose = first_doc_line(path)
"""

from __future__ import annotations

import ast
from pathlib import Path


def module_names(path: Path, *, include_imports: bool = True) -> tuple[list[str], str]:
    """取模块对外暴露的名字，以及这份名单的来源。

    优先用 `__all__`（来源记为 `__all__`）；没有时按「顶层公开定义」兜底
    （来源记为 `定义`）。`include_imports` 控制兜底时是否把 import 进来的名字也算上。
    """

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
    if exported:
        return exported, "__all__"
    return fallback, "定义"


def import_roots(path: Path) -> list[str]:
    """取模块直接 import 的顶层包名（相对导入记为 `local`）。"""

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


def first_doc_line(path: Path) -> str:
    """取模块文档串的第一行；没写文档给 `—`，语法坏了给明确提示。"""

    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError:
        return "（语法解析失败）"
    doc = ast.get_docstring(tree) or ""
    return doc.strip().splitlines()[0].strip() if doc.strip() else "—"


__all__ = ["first_doc_line", "import_roots", "module_names"]
