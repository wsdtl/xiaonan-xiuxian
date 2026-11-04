"""触发预算字段的术语契约：行动不是回合，每次行动不是持有者自己的行动。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OLD = "每次行动最多触发"
NEW = "每次全场主行动最多触发"


def _walk(value):
    stack = [value]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            yield node
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)




def test_trigger_budget_schema_and_docs_use_the_same_words() -> None:
    schema = json.loads((DATA / "战斗/定义/原子能力.json").read_text(encoding="utf-8"))
    text = json.dumps(schema, ensure_ascii=False)
    assert NEW in text
    assert OLD not in text
    docs = (DATA / "战斗/说明.md").read_text(encoding="utf-8")
    assert "按全场主行动" in docs
    assert "不是按某个修士自己的行动" in docs
    assert "引擎没有“回合”" in docs
