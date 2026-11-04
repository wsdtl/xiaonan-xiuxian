"""判据 战斗-003｜触发预算术语

域：战斗
规则来源：data/战斗/定义/原子能力.json 与 data/战斗/说明.md
判什么：触发预算字段写成“每次全场主行动最多触发”，说明同步写“按全场主行动/一次主行动就是一个回合/不是按某个修士自己的回合累计”。
不判什么：不判具体预算数值与卡面强度。
覆盖：见 COVERS。
反例：原子能力 schema 或说明里重新出现“每次行动最多触发”。
"""
from __future__ import annotations

import json
from pathlib import Path

COVERS = ("data/战斗/",)
ALWAYS = False

DATA = Path(__file__).resolve().parents[3] / "data"
OLD = "每次行动最多触发"
NEW = "每次全场主行动最多触发"


def test_trigger_budget_schema_and_docs_use_the_same_words() -> None:
    schema = json.loads((DATA / "战斗/定义/原子能力.json").read_text(encoding="utf-8"))
    text = json.dumps(schema, ensure_ascii=False)
    assert NEW in text
    assert OLD not in text
    docs = (DATA / "战斗/说明.md").read_text(encoding="utf-8")
    assert "按全场主行动" in docs
    assert "一次主行动就是一个回合" in docs
    assert "不是按某个修士自己的回合累计" in docs
