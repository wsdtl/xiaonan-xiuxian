"""判据 架构-包边界

域：架构
规则来源：文档/架构/代码边界地图.md、微服务边界规范.md。
判什么：静态 import 不得越过包/层边界；现行例外单独列出，不静默放进规则。
不判什么：运行期动态导入、函数内部调用、事件/调度出口的语义。
覆盖：COVERS 声明扫描的包。
"""

from __future__ import annotations

import ast
from pathlib import Path

COVERS = (
    "api/",
    "launch/",
    "message/",
    "assist_router/",
    "plugins/status/",
    "plugins/xiuxian/game/core/",
    "plugins/xiuxian/game/features/",
    "plugins/xiuxian/game/cmd/",
    "plugins/xiuxian/game/web/",
)
ALWAYS = True

ROOT = Path(__file__).resolve().parents[3]
SCAN_DIRS = tuple(ROOT / item for item in COVERS)

# 现行例外：目标是公开契约或待收口，不进入禁止规则。
# (source, target) 仅用于文档化，不参与放宽规则。
KNOWN_EXCEPTIONS = {
    ("api", "message"),          # api/monitor.py 直接发 RawText
    ("assist_router", "api"),    # assist_router/web.py 用平台 session/shell
}

# (扫描前缀, 禁止目标前缀)
RULES = (
    ("api", ("plugins.", "game.", "assist_router.")),
    ("launch", ("game.", "plugins.", "api.", "assist_router.")),
    ("message", ("launch.", "api.", "plugins.", "game.", "assist_router.")),
    ("assist_router", ("game.", "plugins.")),
    ("plugins.status", ("plugins.xiuxian.",)),
    ("plugins.xiuxian.game.core", (
        "plugins.xiuxian.game.features.",
        "plugins.xiuxian.game.cmd.",
        "plugins.xiuxian.game.web.",
    )),
    ("plugins.xiuxian.game.features", (
        "plugins.xiuxian.game.cmd.",
        "plugins.xiuxian.game.web.",
    )),
    ("plugins.xiuxian.game.cmd", ("plugins.xiuxian.game.web.",)),
    ("plugins.xiuxian.game.web", ("plugins.xiuxian.game.cmd.",)),
)


def _module_name(path: Path) -> str:
    parts = list(path.relative_to(ROOT).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _targets(module: str, path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    package = module if path.name == "__init__.py" else module.rsplit(".", 1)[0]
    targets: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            targets.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = package.split(".")
                base = parts[: len(parts) - (node.level - 1)]
                target = ".".join(base + ([node.module] if node.module else []))
            else:
                target = node.module or ""
            if target:
                targets.add(target)
    return targets


def _imports(prefix: str):
    for directory in SCAN_DIRS:
        if not str(directory.relative_to(ROOT)).replace("\\", "/").startswith(prefix):
            continue
        for path in directory.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            module = _module_name(path)
            for target in _targets(module, path):
                yield module, target


def test_import_direction_boundaries():
    violations: list[str] = []
    for source_prefix, forbidden in RULES:
        for module, target in _imports(source_prefix):
            for prefix in forbidden:
                if target == prefix.rstrip(".") or target.startswith(prefix):
                    violations.append(f"{module} -> {target}")
    assert sorted(set(violations)) == [], "包边界越界：" + ", ".join(sorted(set(violations)))


def test_known_exceptions_are_exactly_the_documented_ones():
    # 例外不是通行证：只记录当前两对，新增必须先改文档再改规则。
    assert KNOWN_EXCEPTIONS == {
        ("api", "message"),
        ("assist_router", "api"),
    }
