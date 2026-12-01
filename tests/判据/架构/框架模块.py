"""判据 架构-框架模块

域：架构
规则来源：文档/架构/框架模块.md。
判什么：框架层 api/assist_router/message/launch 的每个 Python 模块都出现在逐文件地图中，且地图与 AST 生成结果一致。
不判什么：领域规则、内部实现质量、运行期行为。
覆盖：COVERS 声明地图、生成器与四个框架根。
"""

from __future__ import annotations

from pathlib import Path

from tools.框架模块清单 import ROOT, TARGET, render

COVERS = (
    "文档/架构/框架模块.md",
    "tools/框架模块清单.py",
    "api/",
    "assist_router/",
    "message/",
    "launch/",
)
ALWAYS = True


def _modules() -> list[str]:
    paths: list[str] = []
    for root in ("api", "assist_router", "message", "launch"):
        for path in (ROOT / root).rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            paths.append(path.relative_to(ROOT).as_posix())
    return sorted(paths)


def test_framework_module_map_is_current() -> None:
    assert TARGET.is_file(), "缺少框架模块地图"
    assert TARGET.read_text(encoding="utf-8") == render(), "框架模块地图与源码不一致"


def test_every_framework_module_is_mapped() -> None:
    text = TARGET.read_text(encoding="utf-8")
    missing = [path for path in _modules() if f"| {path} |" not in text]
    assert missing == [], "框架模块地图缺少：" + ", ".join(missing)
