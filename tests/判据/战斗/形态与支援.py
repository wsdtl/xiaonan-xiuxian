"""判据 战斗-124｜形态与支援边界

域：战斗
规则来源：形态切换是战场内临时形态，不是状态；支援监听必须带支援效果。
判什么：
  1. 切换形态的定义字段、属性名和百分比范围合法；
  2. 监听形态切换后的条目有次数预算；
  3. 监听任意己方的条目所在卡必须带支援效果。
不判什么：不判具体数值强度、不判战斗胜负。
覆盖：data/战斗/内容/。
反例：形态百分比写错属性名，或纯输出卡监听任意己方。
"""

import json
from pathlib import Path

COVERS = ("data/战斗/内容/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]
FORM_KEYS = {"属性变化", "百分比变化", "替换技能", "持续行动", "保留冷却"}
SUPPORT_ABILITIES = {"恢复资源", "添加状态", "切换形态", "抵挡致命伤害", "移除状态"}


def _walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _abilities(root):
    return list(_walk(root))


def test_form_definitions_are_bounded() -> None:
    attributes = json.loads(
        (ROOT / "data/战斗/定义/属性.json").read_text(encoding="utf-8")
    )
    for path in (ROOT / "data/战斗/内容").rglob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        for node in _abilities(data):
            if node.get("能力") != "切换形态":
                continue
            assert str(node.get("形态") or "").strip(), path
            assert "定义" not in node, path
            for field in ("属性变化", "百分比变化"):
                values = node.get(field) or {}
                assert isinstance(values, dict), (path, field)
                for name, amount in values.items():
                    assert name in attributes, (path, field, name)
                    assert isinstance(amount, (int, float)) and not isinstance(amount, bool), (
                        path,
                        field,
                        name,
                    )
                    if field == "百分比变化":
                        assert -100 <= float(amount) <= 100, (path, name, amount)
            duration = node.get("持续行动", 0)
            assert isinstance(duration, int) and duration >= 0, (path, duration)
            switch_limit = node.get("每场战斗最多切换", 0)
            assert isinstance(switch_limit, int) and switch_limit >= 0, (path, switch_limit)
            for skill in node.get("替换技能") or ():
                assert isinstance(skill, dict), (path, skill)
                assert str(skill.get("名称") or "").strip(), (path, skill)
                assert isinstance(skill.get("效果"), list), (path, skill)
                assert int(skill.get("冷却行动", 0)) >= 0, (path, skill)
                assert float(skill.get("精神消耗", 0)) >= 0, (path, skill)


def test_form_listeners_are_budgeted() -> None:
    for path in (ROOT / "data/战斗/内容").rglob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        for node in _abilities(data):
            if node.get("能力") != "监听事件":
                continue
            if node.get("事件") != "形态切换后":
                continue
            assert node.get("每次全场主行动最多触发") or node.get("每场战斗最多触发"), path


def test_ally_listeners_have_support_effect() -> None:
    for path in (ROOT / "data/战斗/内容").rglob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        nodes = _abilities(data)
        ally_listeners = [
            node
            for node in nodes
            if node.get("能力") == "监听事件" and node.get("阵营关系") == "任意己方"
        ]
        if not ally_listeners:
            continue
        assert any(
            isinstance(node.get("能力"), str)
            and node.get("能力") in SUPPORT_ABILITIES
            for node in nodes
        ), path
