"""判据 数据-107｜卡片效果

域：数据
规则来源：功法主动技能必须有伤害；真意可以是不直接造成伤害的法则
判什么：330 功法每张树里都有造成伤害节点且系数不全为零；330 真意每张都有监听。
不判什么：不判真意是否直接伤害、不判单次伤害数值与战斗胜率。
覆盖：见 COVERS。
反例：功法只有记录战斗事实，或真意没有监听。
"""

from collections.abc import Mapping, Sequence

COVERS = ("data/战斗/内容/功法/", "data/战斗/内容/真意/")
ALWAYS = False


def _damage_nodes(value):
    if isinstance(value, Mapping):
        if value.get("能力") == "造成伤害":
            yield value
        for child in value.values():
            yield from _damage_nodes(child)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for child in value:
            yield from _damage_nodes(child)


def _listener_nodes(value):
    if isinstance(value, Mapping):
        if value.get("能力") == "监听事件":
            yield value
        for child in value.values():
            yield from _listener_nodes(child)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for child in value:
            yield from _listener_nodes(child)


def test_cards_deal_damage(data_service) -> None:
    for category in ("功法", "真意"):
        rows = data_service.entities(category)
        assert len(rows) == 330
        for content_id, value in rows.items():
            if category == "真意":
                if value.get("占位"):
                    continue
                assert tuple(_listener_nodes(value)), f"真意 {content_id} 没有监听"
                continue
            nodes = tuple(_damage_nodes(value))
            assert nodes, f"功法 {content_id} 没有伤害节点"
            assert any(
                float(node.get("攻击系数") or 0) + float(node.get("神识系数") or 0) > 0
                for node in nodes
            ), content_id
