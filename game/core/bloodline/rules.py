"""血脉匹配：五级各用一组 DNA 区间，同级互斥。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from game.core.data import JsonDataError, require_mapping, strict_text

#: DNA 的组数（12 位 = 6 组，每组 0~99）。
GROUPS = 6


@dataclass(frozen=True)
class BloodlineLevel:
    """一级血脉：用哪一组 DNA、总概率多少。"""

    name: str
    group: int
    probability: int


@dataclass(frozen=True)
class Bloodline:
    """一条血脉定义。"""

    code: str
    name: str
    level: str
    slot: int
    strength: str
    awake: bool
    conditions: tuple[tuple[int, int, int], ...]
    abilities: tuple[Mapping[str, object], ...]


@dataclass(frozen=True)
class BloodlineRules:
    """血脉规则全表。"""

    levels: tuple[BloodlineLevel, ...]
    bloodlines: tuple[Bloodline, ...]
    awaken_tiers: tuple[tuple[Decimal, Decimal, Decimal], ...]


def parse_dna(dna: str) -> tuple[int, ...]:
    """12 位数字串 → 6 组整数。"""

    text = str(dna or "").strip()
    if len(text) != GROUPS * 2 or not text.isdigit():
        raise JsonDataError("DNA 必须是 12 位数字")
    return tuple(int(text[i : i + 2]) for i in range(0, GROUPS * 2, 2))


def format_dna(groups: Sequence[int]) -> str:
    """6 组整数 → 12 位数字串。"""

    if len(groups) != GROUPS:
        raise JsonDataError("DNA 必须是 6 组")
    return "".join("%02d" % int(value) for value in groups)


def load_bloodline_rules(dataset: Mapping[str, object]) -> BloodlineRules:
    """装载五级血脉、互斥区间与觉醒档。"""

    levels_raw = dataset.get("等级")
    if not isinstance(levels_raw, Sequence) or isinstance(levels_raw, (str, bytes)):
        raise JsonDataError("血脉规则缺少等级列表")
    levels: list[BloodlineLevel] = []
    for index, raw in enumerate(levels_raw):
        row = require_mapping(raw, "等级[%d]" % index)
        level = BloodlineLevel(
            name=strict_text(row.get("名称"), "等级[%d].名称" % index),
            group=int(row.get("组") or 0),
            probability=int(row.get("概率") or 0),
        )
        if not 1 <= level.group <= 5:
            raise JsonDataError("血脉等级只能用 G1~G5：%s" % level.name)
        if level.probability <= 0 or level.probability % 8:
            raise JsonDataError("血脉等级概率必须能被 8 整除：%s" % level.name)
        if any(old.name == level.name for old in levels):
            raise JsonDataError("血脉等级重复：%s" % level.name)
        levels.append(level)
    if len(levels) != 5:
        raise JsonDataError("血脉必须恰好 5 级")
    if len({level.group for level in levels}) != 5:
        raise JsonDataError("血脉五级必须各用一组 DNA")
    level_order = {level.name: index for index, level in enumerate(levels)}

    rows_raw = dataset.get("血脉")
    if not isinstance(rows_raw, Sequence) or isinstance(rows_raw, (str, bytes)):
        raise JsonDataError("血脉规则缺少血脉列表")
    rows: list[Bloodline] = []
    slots: dict[str, set[int]] = {level.name: set() for level in levels}
    for index, raw in enumerate(rows_raw):
        item = require_mapping(raw, "血脉[%d]" % index)
        level_name = strict_text(item.get("等级"), "血脉[%d].等级" % index)
        if level_name not in level_order:
            raise JsonDataError("未知血脉等级：%s" % level_name)
        slot = int(item.get("槽位") or 0)
        if not 0 <= slot < 8:
            raise JsonDataError("血脉槽位必须在 0~7：%s" % level_name)
        if slot in slots[level_name]:
            raise JsonDataError("同级血脉槽位重复：%s" % level_name)
        slots[level_name].add(slot)
        level = levels[level_order[level_name]]
        width = level.probability // 8
        conditions = ((level.group, slot * width, (slot + 1) * width),)
        awake = bool(item.get("能觉醒"))
        if awake and level_name not in {"道血", "先天祖血"}:
            raise JsonDataError("只有道血、先天祖血能觉醒：%s" % level_name)
        abilities: list[Mapping[str, object]] = []
        for ability in item.get("能力") or ():
            abilities.append(
                require_mapping(ability, "血脉[%d].能力" % index)
            )
        rows.append(
            Bloodline(
                code=strict_text(item.get("编号"), "血脉[%d].编号" % index),
                name=strict_text(item.get("名称"), "血脉[%d].名称" % index),
                level=level_name,
                slot=slot,
                strength=strict_text(
                    item.get("强度") or "极强", "血脉[%d].强度" % index
                ),
                awake=awake,
                conditions=conditions,
                abilities=tuple(abilities),
            )
        )
    for level in levels:
        if slots[level.name] != set(range(8)):
            raise JsonDataError("血脉等级必须恰好 8 条：%s" % level.name)

    tiers: list[tuple[Decimal, Decimal, Decimal]] = []
    for index, raw in enumerate(dataset.get("觉醒档") or ()):
        row = require_mapping(raw, "觉醒档[%d]" % index)
        tiers.append(
            (
                Decimal(str(row.get("下限") or 0)),
                Decimal(str(row.get("上限") or 100)),
                Decimal(strict_text(row.get("倍率"), "觉醒档[%d].倍率" % index)),
            )
        )
    if not tiers:
        raise JsonDataError("血脉规则缺少觉醒档")
    return BloodlineRules(
        levels=tuple(levels),
        bloodlines=tuple(rows),
        awaken_tiers=tuple(tiers),
    )


def matched(rules: BloodlineRules, dna: str) -> tuple[Bloodline, ...]:
    """一个 DNA 命中的血脉；同级区间互斥，所以每级最多一条。"""

    groups = parse_dna(dna)
    hit = [
        blood
        for blood in rules.bloodlines
        if all(lo <= groups[group - 1] < hi for group, lo, hi in blood.conditions)
    ]
    order = {level.name: index for index, level in enumerate(rules.levels)}
    return tuple(
        sorted(hit, key=lambda blood: (order[blood.level], blood.slot, blood.code))
    )


def awaken_multiplier(rules: BloodlineRules, hp_percent: Decimal) -> Decimal:
    """按真实气血百分比取觉醒倍率。"""

    for low, high, factor in rules.awaken_tiers:
        if low <= hp_percent < high:
            return factor
    return Decimal("1.0")
