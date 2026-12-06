"""判据 架构-包边界

域：架构
规则来源：文档/架构/代码边界地图.md、微服务边界规范.md。
判什么：静态 import 不得越过包/层边界；命令层只能读核心包公开的类型/错误/展示原语。
不判什么：运行期动态导入、函数内部调用、事件/调度出口的语义。
覆盖：COVERS 声明扫描的包。
"""

from __future__ import annotations

import ast
import importlib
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
CORE_IMPL_MODULES = frozenset({
    "engine", "models", "runtime", "schema", "selection", "loading", "files",
    "service", "storage", "repository", "repositories",
})
CORE_SERVICE_NAMES = ("Service", "Engine", "Repository")

# 现行例外：当前为零；新增必须先改文档和规则，不能静默放行。
KNOWN_EXCEPTIONS: set[tuple[str, str]] = set()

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
        "plugins.xiuxian.game.api.",
    )),
    ("plugins.xiuxian.game.features", (
        "plugins.xiuxian.game.cmd.",
        "plugins.xiuxian.game.api.",
    )),
    ("plugins.xiuxian.game.cmd", ("plugins.xiuxian.game.api.",)),
    ("plugins.xiuxian.game.api", ("plugins.xiuxian.game.cmd.",)),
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


def test_known_exceptions_are_empty():
    # 例外不是通行证；新增必须先改文档再改规则。
    assert not KNOWN_EXCEPTIONS


def test_top_level_public_surfaces_are_importable():
    packages = (
        "launch", "api", "assist_router", "message", "plugins.xiuxian", "plugins.status",
    )
    missing: list[str] = []
    for package in packages:
        module = importlib.import_module(package)
        for name in getattr(module, "__all__", ()):
            if not hasattr(module, name):
                missing.append(f"{package}.{name}")
    assert missing == [], "公开面缺少实际对象：" + ", ".join(missing)


def test_cmd_only_imports_core_public_types_and_errors():
    bad: list[str] = []
    for path in (ROOT / "plugins/xiuxian/game/cmd").rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            target = node.module or ""
            if not target.startswith("plugins.xiuxian.game.core"):
                continue
            segments = target.split(".")
            if any(segment in CORE_IMPL_MODULES for segment in segments):
                bad.append(f"{path.relative_to(ROOT)} -> {target}")
                continue
            for alias in node.names:
                if alias.name.endswith(CORE_SERVICE_NAMES):
                    bad.append(f"{path.relative_to(ROOT)} -> {target}.{alias.name}")
    assert bad == [], "cmd 只能读核心公开类型/错误，不得导入服务实现：" + ", ".join(bad)


def test_features_only_import_core_top_level():
    # features 只能读 core 包顶层 `__init__` 公开面（`core.<服务>` 一级），
    # 不得直接导入二级子模块（`core.<服务>.<子模块>`，如 `core.combat.card_text`、
    # `core.asset.service`）——那会绕过顶层公开面，使「谁拥有这段逻辑」失守，
    # 也是 weapon_text.py 式「重复实现」得以藏身的入口。
    bad: list[str] = []
    core_prefix = "plugins.xiuxian.game.core"
    for path in (ROOT / "plugins/xiuxian/game/features").rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            target = node.module or ""
            if not target.startswith(core_prefix):
                continue
            segments = target.split(".")
            # core 本身是 plugins.xiuxian.game.core，其下第一段是服务/模块名。
            # 出现第二段（子模块）即越过顶层公开面。
            if len(segments) - len(core_prefix.split(".")) >= 2:
                bad.append(f"{path.relative_to(ROOT)} -> {target}")
    assert bad == [], "features 只能读 core 顶层公开面，不得导入二级子模块：" + ", ".join(bad)
