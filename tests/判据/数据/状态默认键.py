"""判据 数据-162｜状态默认键

域：数据
规则来源：状态字段的 schema 默认值不写进正式数据
判什么：状态对象里没有与 schema 默认值相同的键
不判什么：不判其他对象、不判非默认显式值
覆盖：data/、data/战斗/定义/原子能力.json
反例：状态里重复写 剩余行动:1、层数:1、持续单位:状态承受者行动
"""
from __future__ import annotations

import json
from pathlib import Path

COVERS = ("data/", "data/战斗/定义/原子能力.json")
ALWAYS = False

DEFAULTS = {
    "类别": "中性",
    "剩余行动": 1,
    "持续单位": "状态承受者行动",
    "属性": {},
    "百分比属性": {},
    "监听": [],
    "层数": 1,
    "层数上限": 1,
    "重复方式": "刷新持续",
    "是否控制": False,
    "叠加范围": "同名共享",
    "控制基础命中率": 100,
    "来源退场时移除": False,
    "行动限制": [],
    "规则": [],
    "记录": {},
    "允许跨构筑": False,
}


def _walk(value: object, path: str) -> list[str]:
    errors: list[str] = []
    if isinstance(value, dict):
        status = value.get("状态")
        if isinstance(status, dict):
            for key, default in DEFAULTS.items():
                if key in status and status[key] == default:
                    errors.append(f"{path}: 状态.{key} 等于默认值")
        for key, child in value.items():
            errors.extend(_walk(child, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            errors.extend(_walk(child, f"{path}[{index}]"))
    return errors


def test_status_does_not_repeat_schema_defaults() -> None:
    errors: list[str] = []
    for path in Path("data").rglob("*.json"):
        errors.extend(_walk(json.loads(path.read_text(encoding="utf-8")), str(path)))
    assert not errors, "\n".join(errors[:20])
