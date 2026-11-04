"""判据 数据契约-009｜突破丹灵植对应

域：数据契约
规则来源：game/core/data 的正式 JSON 契约与 data/ 的实际形状
判什么：108 颗突破丹与 108 株灵植一一对应，前六境五轴。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：突破丹灵植对应规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.数据契约 import *

COVERS = (
    "data/",
    "game/core/data/",
    "game/core/combat/",
)
ALWAYS = False


def test_breakthrough_pills_align_with_plants(data_service: JsonDataService) -> None:
    """突破丹 108 颗与 108 株灵植一一对应：前六境五轴，后十三境六轴。"""

    base = {"血气上限", "神魂上限", "精神上限", "攻击", "防御", "速度"}
    early = {"510002", "510003", "510004", "510005", "510006", "510007"}
    by_realm: dict[str, list[set[str]]] = {}
    plants: list[str] = []
    for value in data_service.entities("丹药").values():
        effect = value.get("使用效果") or {}
        if effect.get("类型") != "境界突破":
            continue
        realm = str(effect.get("目标境界") or "")
        herbs = [
            material.get("编号")
            for material in value.get("材料") or ()
            if material.get("类别") == "灵植"
        ]
        assert len(herbs) == 1, (value.get("编号"), herbs)
        plants.append(str(herbs[0]))
        by_realm.setdefault(realm, []).append(
            set(effect.get("永久属性") or {})
        )
    assert len(by_realm) == 19
    assert sum(len(entries) for entries in by_realm.values()) == 108
    assert len(plants) == len(set(plants)) == 108
    assert set(plants) == set(data_service.number_category_members("灵植"))
    assert {realm for realm, entries in by_realm.items() if len(entries) == 5} == early
    for realm, entries in by_realm.items():
        wanted = base - ({"速度"} if realm in early else set())
        assert len(entries) == len(wanted), (realm, len(entries), wanted)
        covered = set().union(*entries)
        assert covered == wanted, (realm, wanted - covered, covered - wanted)
