"""判据 数据-161｜空默认键

域：数据
规则来源：状态.属性/百分比属性的空对象是 schema 默认值，不应写进正式数据
判什么：data 下所有 JSON 的状态对象都不带空属性表
不判什么：不判其他空数组、不判占位武器
覆盖：data/
反例：状态只有百分比属性，却多写一个 "属性": {}
"""
from __future__ import annotations

import json
from pathlib import Path

COVERS = ("data/",)
ALWAYS = False


def _walk(value: object, path: str) -> list[str]:
    errors: list[str] = []
    if isinstance(value, dict):
        status = value.get("状态")
        if isinstance(status, dict):
            for key in ("属性", "百分比属性"):
                if status.get(key) in ({}, []):
                    errors.append(f"{path}: 状态.{key} 是空默认值")
        for key, child in value.items():
            errors.extend(_walk(child, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            errors.extend(_walk(child, f"{path}[{index}]"))
    return errors


def test_status_does_not_store_empty_attribute_tables() -> None:
    errors: list[str] = []
    for path in Path("data").rglob("*.json"):
        if path.name == "说明.md":
            continue
        errors.extend(_walk(json.loads(path.read_text(encoding="utf-8")), str(path)))
    assert not errors, "\n".join(errors[:20])
