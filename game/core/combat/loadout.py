"""战斗装载槽：只保存来源引用，不保存算完的属性。

边界：
- 槽是持久事实里的“已装备内容”，不是角色属性。
- 槽激活后才进入战斗快照。
- 功法固定属性加成、血脉固定属性加成进入常驻成长值。
- 功法/真意/器律的百分比只在派生阶段使用。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from collections.abc import Mapping


@dataclass(frozen=True)
class SlotRef:
    """一个已装备槽位。level 只用于武器/器阶等有等级的槽。"""

    kind: str
    content_id: str
    level: int = 1
    grade: str = ""
    label: str = ""
    slot: int = 0


@dataclass(frozen=True)
class CombatLoadout:
    """战斗装载快照；只存引用，不存最终属性。"""

    weapon: SlotRef | None = None
    techniques: tuple[SlotRef, ...] = ()
    intents: tuple[SlotRef, ...] = ()
    laws: tuple[SlotRef, ...] = ()
    bloodline_dna: str = ""
    formation: SlotRef | None = None
    battle_pill: SlotRef | None = None

    def slots(self) -> tuple[SlotRef, ...]:
        """按固定顺序返回全部槽，保证装配顺序稳定。"""

        ordered: list[SlotRef] = []
        if self.weapon is not None:
            ordered.append(self.weapon)
        ordered.extend(self.techniques)
        ordered.extend(self.intents)
        ordered.extend(self.laws)
        if self.formation is not None:
            ordered.append(self.formation)
        if self.battle_pill is not None:
            ordered.append(self.battle_pill)
        return tuple(ordered)

    @classmethod
    def from_equipped(
        cls,
        *,
        weapon: SlotRef | None,
        equipped: tuple[tuple[str, str, int, str], ...] = (),
        laws: tuple[tuple[str, int, str], ...] = (),
        bloodline_dna: str = "",
        formation: SlotRef | None = None,
        battle_pill: SlotRef | None = None,
    ) -> CombatLoadout:
        """从持久事实构造装载；equipped 是 (类别, 编号, 槽位, 品级)。"""

        techniques = tuple(
            SlotRef("功法", content_id, grade=grade, label=f"功法{slot}", slot=slot)
            for category, content_id, slot, grade in equipped
            if category == "功法"
        )
        intents = tuple(
            SlotRef("真意", content_id, grade=grade, label=f"真意{slot}", slot=slot)
            for category, content_id, slot, grade in equipped
            if category == "真意"
        )
        law_refs = tuple(
            SlotRef("器律", content_id, level=slot, grade=grade, slot=slot)
            for content_id, slot, grade in laws
        )
        return cls(
            weapon=weapon,
            techniques=techniques,
            intents=intents,
            laws=law_refs,
            bloodline_dna=str(bloodline_dna or ""),
            formation=formation,
            battle_pill=battle_pill,
        )
