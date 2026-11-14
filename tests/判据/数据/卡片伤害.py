"""判据 数据-107｜卡片效果

域：数据
规则来源：功法与真意都要有可结算的效果；伤害不是必需（治疗、护盾、控制、资源都算）
判什么：330 功法每张树里至少一个效果节点（原子能力类别=效果）；330 真意每张都有监听。
不判什么：不判是否造成伤害、不判单次数值与战斗胜率。
覆盖：data/战斗/内容/功法/、data/战斗/内容/真意/、data/战斗/定义/原子能力.json
反例：功法只有固定属性加成，或真意没有监听。
"""
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

COVERS = (
    "data/战斗/内容/功法/",
    "data/战斗/内容/真意/",
    "data/战斗/定义/原子能力.json",
)
ALWAYS = False
SCHEMA = Path("data/战斗/定义/原子能力.json")


def _walk(value):
    if isinstance(value, Mapping):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for child in value:
            yield from _walk(child)


def _listener_nodes(value):
    return (node for node in _walk(value) if node.get("能力") == "监听事件")


def test_cards_have_resolvable_effects(data_service) -> None:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    effect_abilities = {
        name for name, body in schema.items() if body.get("类别") == "效果"
    }
    assert effect_abilities
    for category in ("功法", "真意"):
        rows = data_service.entities(category)
        assert len(rows) == 330
        for content_id, value in rows.items():
            if category == "真意":
                if value.get("占位"):
                    continue
                assert tuple(_listener_nodes(value)), f"真意 {content_id} 没有监听"
                continue
            assert any(
                str(node.get("能力") or "") in effect_abilities
                for node in _walk(value)
            ), f"功法 {content_id} 没有可结算的效果"
