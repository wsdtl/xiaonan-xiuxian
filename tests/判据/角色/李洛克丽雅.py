"""判据 角色-113｜李洛克与丽雅

域：角色
规则来源：本轮只精修李洛克、丽雅两名道侣，其余 53 名均已设计
判什么：两人的命名、武器、构筑、种族、六功法六真意与实例都能对上真实定义。
不判什么：不判战斗胜负与技能强度。
覆盖：见 COVERS。
反例：丽雅仍显示武器002，或构筑仍是方向002，或两人的武器定义缺失。
"""
from dataclasses import replace

from game.core.companion.service import _instance_value

COVERS = ("data/世界/内容/人物/", "data/战斗/内容/构筑/", "data/物品/内容/武器/")
ALWAYS = False


def test_axian_and_liya_are_prepared(services, data_service) -> None:
    for companion_id in ("500001", "500002"):
        definition = services.core.companion.definition(companion_id)
        companion = data_service.entity("道侣", companion_id)
        build_id = str(companion["构筑"])
        build = data_service.entity("构筑", build_id)
        weapon = data_service.entity("武器", definition.weapon_id)
        assert definition.weapon_name == weapon["名称"], companion_id
        assert not str(build["名称"]).startswith("方向"), companion_id
        assert str(build["武器"]) == definition.weapon_id, companion_id
        assert len(build["功法"]) == 6, companion_id
        assert len(build["真意"]) == 6, companion_id
        assert definition.race in services.core.character.races(), companion_id
        if companion_id == "500002":
            assert definition.weapon_name == "落霞弓", companion_id
            assert build["名称"] == "雨落惊弦", companion_id
            assert definition.race == "精灵族", companion_id
        assert weapon.get("兵势"), companion_id
        instance = services.core.companion._new_instance(definition, None)
        assert instance.weapon_id == definition.weapon_id, companion_id
        assert instance.weapon_stage == definition.weapon_stage, companion_id
        raised = replace(instance, weapon_level=9)
        stored = _instance_value(raised, services.core.forging)
        assert stored["武器"]["器阶"] == definition.weapon_stage, companion_id
        assert len(instance.cultivation["功法"]) == 6, companion_id
        assert len(instance.cultivation["真意"]) == 6, companion_id
