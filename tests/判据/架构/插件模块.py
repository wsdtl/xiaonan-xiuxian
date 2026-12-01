"""判据 架构-插件模块

域：架构
规则来源：文档/架构/插件模块.md。
判什么：cmd、web、startup、插件根与插件入口的每个 Python 模块都出现在逐文件地图中，且地图与 AST 生成结果一致。
不判什么：领域规则、内部实现质量、运行期行为。
覆盖：COVERS 声明地图、生成器与相关插件路径。
"""

from __future__ import annotations

from tools.插件模块清单 import GAME, ROOT, TARGET, render

COVERS = (
    "文档/架构/插件模块.md",
    "tools/插件模块清单.py",
    "plugins/xiuxian/game/cmd/",
    "plugins/xiuxian/game/web/",
    "plugins/xiuxian/game/startup/",
)
ALWAYS = True


def _modules() -> list[str]:
    paths: list[str] = []
    for root in (GAME / "cmd", GAME / "web", GAME / "startup"):
        for path in root.rglob("*.py"):
            if "__pycache__" not in path.parts:
                paths.append(path.relative_to(ROOT).as_posix())
    for path in GAME.glob("*.py"):
        paths.append(path.relative_to(ROOT).as_posix())
    for path in (
        ROOT / "plugins" / "xiuxian" / "__init__.py",
        ROOT / "plugins" / "status" / "__init__.py",
    ):
        paths.append(path.relative_to(ROOT).as_posix())
    return sorted(paths)


def test_plugin_module_map_is_current() -> None:
    assert TARGET.is_file(), "缺少插件模块地图"
    assert TARGET.read_text(encoding="utf-8") == render(), "插件模块地图与源码不一致"


def test_every_plugin_module_is_mapped() -> None:
    text = TARGET.read_text(encoding="utf-8")
    missing = [path for path in _modules() if f"| {path} |" not in text]
    assert missing == [], "插件模块地图缺少：" + ", ".join(missing)
