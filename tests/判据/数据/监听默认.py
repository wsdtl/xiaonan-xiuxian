"""判据 数据-163｜监听阵营默认

域：数据
规则来源：监听事件.阵营关系 的 schema 默认值是 自身
判什么：监听事件不再重复写 阵营关系:自身
不判什么：不判其他监听字段、不判非默认关系
覆盖：data/、data/战斗/定义/原子能力.json
反例：监听事件写了 阵营关系:自身，代码校验却按缺省值拒绝
"""
from __future__ import annotations

import json
from pathlib import Path

COVERS = ("data/", "data/战斗/定义/原子能力.json")
ALWAYS = False


def _walk(value: object, path: str) -> list[str]:
    errors: list[str] = []
    if isinstance(value, dict):
        if value.get("能力") == "监听事件" and value.get("阵营关系") == "自身":
            errors.append(f"{path}: 监听事件.阵营关系 等于默认值")
        for key, child in value.items():
            errors.extend(_walk(child, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            errors.extend(_walk(child, f"{path}[{index}]"))
    return errors


def test_listener_does_not_repeat_default_relation() -> None:
    errors: list[str] = []
    for path in Path("data").rglob("*.json"):
        errors.extend(_walk(json.loads(path.read_text(encoding="utf-8")), str(path)))
    assert not errors, "\n".join(errors[:20])
