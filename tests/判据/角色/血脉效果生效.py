"""判据 角色-148｜血脉效果生效

域：角色 / 战斗
规则来源：每条血脉的固定值和百分比都必须真正落到 Fighter
判什么：40 条血脉逐条构造 DNA，固定值和百分比都出现在 Fighter 属性。
不判什么：不判战斗伤害与觉醒数值组合。
覆盖：data/战斗/内容/血脉/、game/core/combat/engine.py。
反例：某条血脉有数据但引擎没有应用。
"""
from game.core.combat.models import RuntimeCombatantSnapshot

COVERS = ("data/战斗/内容/血脉/", "game/core/combat/engine.py")
ALWAYS = False


def test_every_bloodline_effect_reaches_fighter(services) -> None:
    bloodline = services.core.bloodline
    engine = services.core.combat._require_engine()
    levels = {level.name: level for level in bloodline.rules().levels}
    for row in bloodline.rules().bloodlines:
        group, low, high = row.conditions[0]
        center = (low + high) // 2
        values = [99, 99, 99, 99, 99, 0]
        values[group - 1] = center
        dna = "".join(f"{value:02d}" for value in values)
        matched = bloodline.matched(dna)
        assert row.code in {item.code for item in matched}, (row.code, dna)
        targets = set()
        for ability in row.abilities:
            if ability.get("能力") == "固定属性加成":
                targets.update(ability.get("属性") or {})
            elif ability.get("能力") == "百分比加成":
                targets.add(str(ability.get("属性") or ""))
        base = {key: 100 for key in targets}
        for key in ("力量", "气血上限", "神魂上限", "精神上限", "防御", "速度"):
            base.setdefault(key, 100)
        snapshot = RuntimeCombatantSnapshot(
            id=f"bloodline-{row.code}",
            name=row.name,
            attributes=base,
            health=100,
            spirit=100,
            soul=100,
            dna=dna,
            attack_ratio=1.0,
            growth_base={key: 100 for key in base},
        )
        fighter = engine._build_fighter(snapshot)
        # 重新计算该条血脉的固定值和百分比，不依赖能力顺序。
        fixed = {}
        percentages = {}
        for ability in row.abilities:
            if ability.get("能力") == "固定属性加成":
                for key, value in (ability.get("属性") or {}).items():
                    fixed[str(key)] = fixed.get(str(key), 0.0) + float(value)
            elif ability.get("能力") == "百分比加成":
                key = str(ability.get("属性") or "")
                percentages[key] = percentages.get(key, 0.0) + float(
                    ability.get("百分比", 0.0)
                )
        for key in targets:
            expected = 100.0 + fixed.get(key, 0.0)
            if key in percentages:
                if key in {"力量", "气血上限", "神魂上限", "精神上限", "防御", "速度"}:
                    expected += 100.0 * percentages[key] / 100.0
                else:
                    expected += percentages[key]
            assert fighter.attributes[key] == expected, (row.code, key, fighter.attributes[key], expected)
