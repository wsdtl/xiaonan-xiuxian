"""判据 数据-116｜功法类型

域：数据
规则来源：功法分轮询与应对；应对只由敌方行动触发，必须带精神消耗与冷却
判什么：阿咸三张轮询、三张应对；应对主动+被动+触发本卡技能；真意只观察自身。
不判什么：不判触发频率与数值平衡。
覆盖：data/战斗/内容/构筑/600001、data/战斗/内容/功法/710001-方向/、data/战斗/内容/真意/710001-方向/。
反例：应对没有消耗/冷却，或真意监听敌方。
"""

from collections.abc import Mapping, Sequence

COVERS = (
    "data/战斗/内容/构筑/600001",
    "data/战斗/内容/功法/710001-方向/",
    "data/战斗/内容/真意/710001-方向/",
)
ALWAYS = False


def _walk(value):
    if isinstance(value, Mapping):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for child in value:
            yield from _walk(child)


def test_axian_technique_modes(data_service) -> None:
    build = data_service.entity("构筑", "600001")
    modes = []
    for content_id in build["功法"]:
        card = data_service.entity("功法", content_id)
        mode = str(card.get("功法类型") or "轮询")
        modes.append(mode)
        abilities = card["能力"]
        active = [node for node in abilities if node.get("能力") == "主动技能"]
        passive = [node for node in abilities if node.get("能力") == "被动技能"]
        if mode == "轮询":
            assert not passive, content_id
            continue
        assert mode == "应对", content_id
        assert len(active) == 1 and passive, content_id
        assert float(active[0].get("精神消耗") or 0) > 0, content_id
        assert int(active[0].get("冷却行动") or 0) > 0, content_id
        triggers = [node for node in _walk(passive) if node.get("能力") == "监听事件"]
        assert triggers, content_id
        for trigger in triggers:
            assert trigger.get("阵营关系") == "任意敌方", content_id
            fired = [node for node in _walk(trigger) if node.get("能力") == "触发技能"]
            assert fired, content_id
            for node in fired:
                selector = node.get("技能") or {}
                assert selector.get("名称") == active[0].get("名称"), content_id
    assert modes.count("轮询") == 3, modes
    assert modes.count("应对") == 3, modes
    for content_id in build["真意"]:
        card = data_service.entity("真意", content_id)
        for node in _walk(card):
            if node.get("能力") == "监听事件":
                assert node.get("阵营关系") == "自身", content_id
