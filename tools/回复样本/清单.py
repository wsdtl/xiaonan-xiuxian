from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name("组件清单.md")


def commands() -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    for path in sorted((ROOT / "game" / "cmd").rglob("__init__.py")):
        if "__pycache__" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else ""
            if name not in {"command", "fullmatch"}:
                continue
            for keyword in node.keywords:
                if keyword.arg != "cmd":
                    continue
                value = keyword.value
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    result.append((value.value, str(path.relative_to(ROOT))))
                elif isinstance(value, (ast.Tuple, ast.List)):
                    for item in value.elts:
                        if isinstance(item, ast.Constant) and isinstance(item.value, str):
                            result.append((item.value, str(path.relative_to(ROOT))))
    return sorted(set(result))


def main() -> None:
    rows = commands()
    lines = ["# 全组件命令清单", "", f"共 {len(rows)} 个命令入口。", "", "| 命令 | 文件 |", "|---|---|"]
    lines += [f"| {command} | {path} |" for command, path in rows]
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("WROTE", OUT, len(rows))


if __name__ == "__main__":
    main()
