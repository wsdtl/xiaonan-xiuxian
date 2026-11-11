"""判据 角色-147｜血脉觉醒

域：角色 / 战斗
规则来源：觉醒同步检测气血与神魂，取较低比例；只放大能觉醒血脉的百分比
判什么：气血满、神魂见底仍取高档；两命满取1.0；固定值不参与觉醒。
不判什么：不判具体 DNA 命中概率。
覆盖：game/core/bloodline/service.py、game/core/combat/engine.py。
反例：只看气血，或觉醒倍率放大固定值。
"""
COVERS = ("game/core/bloodline/service.py", "game/core/combat/engine.py")
ALWAYS = False


def _awake_dna(services) -> str:
    rules = services.core.bloodline.rules()
    awake_names = {blood.name for blood in rules.bloodlines if blood.awake}
    base_keys = {"力量", "气血上限", "血气上限", "神魂上限", "精神上限", "防御", "速度"}
    for _ in range(10000):
        dna = services.core.bloodline.random_dna("男")
        percentages = services.core.bloodline.bloodline_percentages(
            dna, awakenable=True
        )
        if not any(key not in base_keys for key in percentages):
            continue
        if any(name in awake_names for name in services.core.bloodline.bloodlines(dna)):
            return dna
    raise AssertionError("找不到能觉醒的血脉 DNA")


def test_awaken_uses_lower_of_health_and_soul(services) -> None:
    dna = _awake_dna(services)
    bloodline = services.core.bloodline
    assert float(bloodline.awaken(dna, 100, 100)) == 1.0
    assert float(bloodline.awaken(dna, 100, 4)) == 2.5
    assert float(bloodline.awaken(dna, 100, 50)) == 1.2


def test_fixed_and_percentage_are_separate(services) -> None:
    dna = _awake_dna(services)
    bloodline = services.core.bloodline
    fixed = bloodline.bloodline_fixed(dna)
    percentages = bloodline.bloodline_percentages(dna)
    assert isinstance(fixed, dict)
    assert isinstance(percentages, dict)
    assert fixed or percentages

def test_combat_fighter_applies_awakened_percentage(services) -> None:
    from game.core.combat.models import RuntimeCombatantSnapshot

    dna = _awake_dna(services)
    bloodline = services.core.bloodline
    all_percentages = bloodline.bloodline_percentages(dna, awakenable=True)
    base_keys = {"力量", "气血上限", "血气上限", "神魂上限", "精神上限", "防御", "速度"}
    percentages = {
        key: value
        for key, value in all_percentages.items()
        if key not in base_keys
    }
    assert percentages
    key = next(iter(percentages))
    base = {
        "力量": 10,
        "气血上限": 100,
        "血气上限": 100,
        "神魂上限": 100,
        "精神上限": 100,
        "防御": 0,
        "速度": 100,
        "命中率": 100,
        "闪避率": 0,
        "暴击率": 0,
        "抗暴率": 0,
        "伤害加成": 0,
        "伤害减免": 0,
        "格挡率": 0,
        "格挡减伤": 0,
        "技能威力": 100,
    }
    snapshot = RuntimeCombatantSnapshot(
        id="bloodline-awaken",
        name="觉醒测试",
        attributes=base,
        health=100,
        spirit=100,
        soul=4,
        dna=dna,
        attack_ratio=1.0,
    )
    fighter = services.core.combat._require_engine()._build_fighter(snapshot)
    assert fighter.bloodline_awaken_percentages == all_percentages
    assert fighter.attributes[key] >= base.get(key, 0) + percentages[key] * 2.5

def _nonawake_dna(services) -> str:
    for _ in range(10000):
        dna = services.core.bloodline.random_dna("男")
        all_pct = services.core.bloodline.bloodline_percentages(dna)
        awake_pct = services.core.bloodline.bloodline_percentages(
            dna, awakenable=True
        )
        if all_pct and not awake_pct:
            return dna
    raise AssertionError("找不到只有非觉醒血脉百分比的 DNA")


def test_nonawake_percentage_is_not_scaled(services) -> None:
    from game.core.combat.models import RuntimeCombatantSnapshot

    dna = _nonawake_dna(services)
    percentages = services.core.bloodline.bloodline_percentages(dna)
    key = next(iter(percentages))
    base = {"气血上限": 100, "神魂上限": 100, "精神上限": 100, key: 100}
    snapshot = RuntimeCombatantSnapshot(
        id="bloodline-static",
        name="非觉醒测试",
        attributes=base,
        health=100,
        spirit=100,
        soul=4,
        dna=dna,
        attack_ratio=1.0,
    )
    fighter = services.core.combat._require_engine()._build_fighter(snapshot)
    assert fighter.attributes[key] == 100 + percentages[key]
    assert float(services.core.bloodline.awaken(dna, 100, 4)) == 1.0

def test_fixed_bloodline_value_is_not_scaled(services) -> None:
    from game.core.combat.models import RuntimeCombatantSnapshot

    dna = _awake_dna(services)
    fixed = services.core.bloodline.bloodline_fixed(dna)
    percentages = services.core.bloodline.bloodline_percentages(dna)
    key = next(key for key in fixed if key not in percentages)
    base = {"气血上限": 100, "神魂上限": 100, "精神上限": 100, key: 100.0 + fixed[key]}
    snapshot = RuntimeCombatantSnapshot(
        id="bloodline-fixed",
        name="固定值测试",
        attributes=base,
        health=100,
        spirit=100,
        soul=4,
        dna=dna,
        attack_ratio=1.0,
    )
    fighter = services.core.combat._require_engine()._build_fighter(snapshot)
    assert fighter.attributes[key] == base[key]
