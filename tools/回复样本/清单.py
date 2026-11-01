from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = Path(__file__).with_name("样本")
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


def _command_names(node: ast.Call) -> list[str]:
    names: list[str] = []
    for keyword in node.keywords:
        if keyword.arg != "cmd":
            continue
        value = keyword.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            names.append(value.value)
        elif isinstance(value, (ast.Tuple, ast.List)):
            names.extend(
                item.value
                for item in value.elts
                if isinstance(item, ast.Constant) and isinstance(item.value, str)
            )
    return names


def hidden_commands() -> set[str]:
    result: set[str] = set()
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
                if keyword.arg != "metadata" or not isinstance(keyword.value, ast.Dict):
                    continue
                values = {
                    key.value: value
                    for key, value in zip(keyword.value.keys, keyword.value.values)
                    if isinstance(key, ast.Constant)
                }
                hidden = values.get("hidden")
                if isinstance(hidden, ast.Constant) and hidden.value is True:
                    result.update(_command_names(node))
    return result


def _matched(text: str, names: list[str]) -> str:
    for name in names:
        if text == name or text.startswith(name + " ") or text.startswith(name + "　"):
            return name
    return ""


def sample_commands() -> set[str]:
    names = sorted({name for name, _ in commands()}, key=len, reverse=True)
    found: set[str] = set()
    for path in sorted(SAMPLES.glob("*.md")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if "命令：" not in line:
                continue
            matched = _matched(line.split("命令：", 1)[1].strip(), names)
            if matched:
                found.add(matched)
    return found


def classify() -> list[tuple[str, str, str]]:
    rows = commands()
    exact = sample_commands()
    hidden = hidden_commands()
    paths = {name: path for name, path in rows}
    components = {paths[name] for name in exact if name in paths}
    result: list[tuple[str, str, str]] = []
    for name, path in rows:
        if name in exact:
            status = "已有样本"
        elif name in hidden or "后台入口" in path:
            status = "后台/工具"
        elif path in components:
            status = "别名/同组件入口"
        else:
            status = "待补玩家组件"
        result.append((name, path, status))
    return result


def main() -> None:
    rows = commands()
    lines = ["# 全组件命令清单", "", f"共 {len(rows)} 个命令入口。", "", "| 命令 | 文件 |", "|---|---|"]
    lines += [f"| {command} | {path} |" for command, path in rows]
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("WROTE", OUT, len(rows))


if __name__ == "__main__":
    main()
