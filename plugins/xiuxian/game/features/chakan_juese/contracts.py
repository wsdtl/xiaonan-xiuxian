"""查看角色玩法的公共结果。"""

from __future__ import annotations

from dataclasses import dataclass

from plugins.xiuxian.game.core.character import CharacterProfile
from plugins.xiuxian.game.core.injury import InjuryStack
from plugins.xiuxian.game.core.innate_treasure import InnateTreasure


class CharacterOverviewError(RuntimeError):
    """查看角色玩法无法完成。"""


class CharacterOverviewMissingError(CharacterOverviewError):
    """用户尚未创建人物。"""


@dataclass(frozen=True)
class CharacterOverviewResult:
    character: CharacterProfile
    xy: tuple[int, int]
    location_name: str
    region: str
    terrain: str
    altitude: int
    states: tuple[tuple[str, str], ...]
    cultivation_usage: tuple[tuple[str, int, int], ...]
    injuries: tuple[InjuryStack, ...]
    innate_treasure: InnateTreasure | None
    innate_treasure_usage: tuple[int, int]
    bloodlines: tuple[str, ...]
    companion_automatic_medicine: bool | None
    altitude_unit: str
    space_type: str = "地表"
    space_name: str = ""


__all__ = [
    "CharacterOverviewError",
    "CharacterOverviewMissingError",
    "CharacterOverviewResult",
]
