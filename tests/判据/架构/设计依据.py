"""判据 架构-203｜设计依据

域：架构 / 设计
规则来源：道侣设计只有一个底层规则——依据只能来自角色背景、参考角色（原作）与项目既有设定
判什么：每名已设计道侣的设计稿都有「设计依据」表，表里出现角色、武器、构筑与「补完」行。
不判什么：不判依据内容是否真实、补完是否合理（人工评审）。
覆盖：文档/设计/道侣/、data/世界/内容/人物/、data/战斗/内容/构筑/
反例：设计稿只有卡表与数值，没有依据表；或补完不声明。
"""

from __future__ import annotations

import json
from pathlib import Path

COVERS = ("文档/设计/道侣/", "tests/判据/架构/设计依据.py")
ALWAYS = False

DATA = Path("data")
DOCS = Path("文档/设计/道侣")


def test_designed_companions_have_basis_table() -> None:
    for index in range(1, 12):
        person_id = f"5000{index:02d}"
        person = json.loads(
            next((DATA / "世界/内容/人物").rglob(person_id + "-*.json")).read_text(
                encoding="utf-8"
            )
        )
        build = json.loads(
            next((DATA / "战斗/内容/构筑").glob(f"6000{index:02d}-*.json")).read_text(
                encoding="utf-8"
            )
        )
        doc = DOCS / f"{person_id}-{person['名称']}.md"
        assert doc.is_file(), doc
        text = doc.read_text(encoding="utf-8")
        assert "## 设计依据" in text, doc.name
        section = text.split("## 设计依据", 1)[1]
        for needle in (
            str(person["名称"]),
            str(person["武器"]["名称"]),
            str(build["名称"]),
        ):
            assert needle in section, (doc.name, needle)
        assert "| 补完 |" in section, doc.name
