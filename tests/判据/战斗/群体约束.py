"""判据 战斗-170｜群体约束

域：战斗 / 内容
规则来源：多选与全体要显式声明选几个，治疗还有跨目标总量上限（文档/设计/群体伤害.md 五、八）
判什么：除战场环境外，凡选择全部的效果都声明了最多目标；群体恢复另有总量上限；战场环境伤害保持全场。
不判什么：不判衰减取 1.0 的「终极技能」是否合理，也不判数值平衡。
覆盖：data/战斗/内容/、data/物品/内容/
反例：新写一张选择全部却不给最多目标的功法，或把环境伤害改成只打敌方。
"""
import json
from collections.abc import Mapping
from pathlib import Path

COVERS = ("data/战斗/内容/", "data/物品/内容/")
ALWAYS = False
ROOTS = (Path("data/战斗/内容"), Path("data/物品/内容"))
GROUP_ABILITIES = ("造成伤害", "双资源伤害", "添加状态", "恢复资源")


def _walk(node):
    if isinstance(node, Mapping):
        yield node
        for child in node.values():
            yield from _walk(child)
    elif isinstance(node, (list, tuple)):
        for child in node:
            yield from _walk(child)


def _files(skip_environment: bool):
    for root in ROOTS:
        for path in sorted(root.rglob("*.json")):
            if skip_environment and "战场环境" in path.parts:
                continue
            yield path, json.loads(path.read_text(encoding="utf-8"))


def test_group_effects_declare_target_limit() -> None:
    for path, body in _files(skip_environment=True):
        for node in _walk(body):
            if node.get("能力") not in GROUP_ABILITIES:
                continue
            target = node.get("目标")
            if not (isinstance(target, Mapping) and target.get("选择全部")):
                continue
            assert int(node.get("最多目标", 0) or 0) > 0, (path.name, node.get("能力"))


def test_group_recovery_declares_total_cap() -> None:
    for path, body in _files(skip_environment=True):
        for node in _walk(body):
            if node.get("能力") != "恢复资源":
                continue
            target = node.get("目标")
            if not (isinstance(target, Mapping) and target.get("选择全部")):
                continue
            assert float(node.get("总量上限", 0) or 0) > 0, path.name


def test_environment_damage_stays_global() -> None:
    seen = 0
    for path, body in _files(skip_environment=False):
        if "战场环境" not in path.parts:
            continue
        for node in _walk(body):
            if node.get("能力") not in ("造成伤害", "双资源伤害"):
                continue
            seen += 1
            target = node.get("目标")
            assert isinstance(target, Mapping), path.name
            assert str(target.get("范围") or "") == "全体", (path.name, target.get("范围"))
            assert target.get("选择全部") is True, path.name
    assert seen > 0, "没有扫描到战场环境伤害"
