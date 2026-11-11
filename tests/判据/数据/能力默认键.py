"""判据 数据-164｜能力默认键

域：数据
规则来源：原子能力 schema 的默认值不写进正式内容
判什么：任意能力对象的字段都不等于该能力类型的 schema 默认值
不判什么：不判状态默认值、不判非默认显式值
覆盖：data/、data/战斗/定义/原子能力.json
反例：主动技能重复写 精神消耗:0，或造成伤害重复写 攻击系数:0
"""
from __future__ import annotations

import json
from pathlib import Path

COVERS = ("data/", "data/战斗/定义/原子能力.json")
ALWAYS = False

SCHEMA = Path("data/战斗/定义/原子能力.json")


def _defaults() -> dict[str, dict[str, object]]:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    result: dict[str, dict[str, object]] = {}
    for name, spec in schema.items():
        if not isinstance(spec, dict):
            continue
        fields = spec.get("字段")
        if not isinstance(fields, dict):
            continue
        result[str(name)] = {
            str(key): value["默认"]
            for key, value in fields.items()
            if isinstance(value, dict) and "默认" in value
        }
    return result


def _walk(value: object, path: str, defaults: dict[str, dict[str, object]]) -> list[str]:
    errors: list[str] = []
    if isinstance(value, dict):
        ability = value.get("能力")
        if isinstance(ability, str) and ability in defaults:
            for key, default in defaults[ability].items():
                if key in value and value[key] == default:
                    errors.append(f"{path}: {ability}.{key} 等于 schema 默认值")
        for key, child in value.items():
            errors.extend(_walk(child, f"{path}.{key}", defaults))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            errors.extend(_walk(child, f"{path}[{index}]", defaults))
    return errors


def test_ability_does_not_repeat_schema_defaults() -> None:
    defaults = _defaults()
    errors: list[str] = []
    for path in Path("data").rglob("*.json"):
        errors.extend(_walk(json.loads(path.read_text(encoding="utf-8")), str(path), defaults))
    assert not errors, "\n".join(errors[:20])
