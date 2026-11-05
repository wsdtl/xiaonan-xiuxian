"""判据 灵兽-102｜物种攻魂

域：灵兽
规则来源：灵兽保留每级成长与物种攻魂比
判什么：所有灵兽都有攻魂系数，实例快照按物种系数派生攻击/神识。
不判什么：不判具体强度与战斗平衡。
覆盖：见 COVERS。
反例：灵兽攻魂比只写在数据，快照仍用统一系数。
"""
import random
from collections.abc import Mapping

COVERS = ("game/core/enemy/", "data/世界/内容/敌人/")
ALWAYS = False


def test_beast_species_ratio(services, data_service) -> None:
    rows = {
        content_id: value
        for content_id, value in data_service.entities("敌人").items()
        if value.get("角色规则") == "灵兽"
    }
    assert rows
    for content_id, value in rows.items():
        coefficients = value.get("攻魂系数")
        assert isinstance(coefficients, Mapping), content_id
        assert set(coefficients) == {"攻击", "神识"}, content_id
        assert coefficients["攻击"] >= 0 and coefficients["神识"] >= 0, content_id
    for index, (content_id, value) in enumerate(sorted(rows.items())[:10]):
        instance = services.core.enemy._instance(
            content_id, random.Random(index + 1), instance_id=f"beast-ratio-{index}"
        )
        coefficients = value["攻魂系数"]
        assert instance.combatant.attack_ratio == coefficients["攻击"]
        assert instance.combatant.soul_ratio == coefficients["神识"]
        assert len(instance.combatant.dna) == 12
