"""判据 架构-包索引

域：架构
规则来源：工具/边界清单.py、文档/架构/包索引.md。
判什么：包索引必须是当前源码的生成结果，不能手改或放旧。
不判什么：公开面语义、领域职责、函数内部实现。
覆盖：COVERS 声明生成器与索引文档。
"""

from __future__ import annotations

from pathlib import Path

from tools.边界清单 import render

COVERS = (
    "tools/边界清单.py",
    "文档/架构/包索引.md",
)
ALWAYS = True

ROOT = Path(__file__).resolve().parents[3]
INDEX = ROOT / "文档" / "架构" / "包索引.md"


def test_package_index_is_current():
    assert INDEX.read_text(encoding="utf-8") == render()
