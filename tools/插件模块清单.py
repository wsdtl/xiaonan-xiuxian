"""生成插件层命令/页面/启动/根模块地图；只读源码 AST，不导入运行期模块。"""

from __future__ import annotations

from collections import OrderedDict
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from 清单公共 import first_doc_line, import_roots, module_names

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "文档" / "架构" / "插件模块.md"
GAME = ROOT / "plugins" / "xiuxian" / "game"


def _row(path: Path) -> tuple[str, str, str, str, str]:
    rel = path.relative_to(ROOT).as_posix()
    names, mode = module_names(path)
    shown = "、".join(names[:6]) if names else "—"
    if len(names) > 6:
        shown += f"…(+{len(names) - 6})"
    kind = "包" if path.name == "__init__.py" else "模块"
    return (
        rel,
        kind,
        first_doc_line(path),
        f"{shown}（{len(names)}/{mode}）",
        "、".join(import_roots(path)) or "—",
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
        "> 由 tools/插件模块清单.py 从源码 AST 生成；依赖方向与职责归属约定见项目根 [AGENTS.md](../../AGENTS.md)。",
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
