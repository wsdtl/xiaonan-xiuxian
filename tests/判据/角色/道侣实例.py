"""判据 角色-105｜道侣实例

域：角色
规则来源：道侣实例必须有完整基础属性、武器与 6+6 构筑
判什么：任意道侣定义都能生成培养实例，属性不再来自旧属性覆盖。
不判什么：不判实际战斗胜负。
覆盖：见 COVERS。
反例：实例属性为空，或武器编号丢失。
"""
COVERS = ("game/core/companion/",)
ALWAYS = False


def test_companion_instances_build(services) -> None:
    for index in range(1, 56):
        definition = services.core.companion.definition(f"50{index:04d}")
        instance = services.core.companion._new_instance(definition, None)
        assert instance.weapon_id == definition.weapon_id
        assert float(instance.attributes["力量"]) > 0
        assert float(instance.attributes["气血上限"]) > 0
        assert len(instance.cultivation["功法"]) == 6
        assert len(instance.cultivation["真意"]) == 6
