"""判据 角色-104｜道侣构筑

域：角色
规则来源：55 名道侣各固定 6 功法 + 6 真意 + 武器定义
判什么：每个道侣定义都有合法武器、种族、六槽功法、六槽真意。
不判什么：不判具体卡组强度。
覆盖：见 COVERS。
反例：道侣仍引用旧四类槽位，或没有武器编号。
"""
COVERS = ("game/core/companion/", "data/世界/内容/人物/")
ALWAYS = False


def test_all_companions_have_build(services) -> None:
    definitions = [
        services.core.companion.definition(f"50{index:04d}")
        for index in range(1, 56)
    ]
    assert len(definitions) == 55
    for definition in definitions:
        assert definition.weapon_id
        assert services.core.data.entity("武器", definition.weapon_id)
        assert definition.race in services.core.character.races()
        assert len(definition.fixed_build["功法"]) == 6
        assert len(definition.fixed_build["真意"]) == 6
