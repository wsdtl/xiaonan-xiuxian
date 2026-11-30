"""芥子空间的稳定公共契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


class JiezhiError(ValueError):
    """空间无法进入或离开，code 是稳定的领域原因。"""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class SpaceDenial:
    reason: Literal["not_surface", "not_own_space", "missing_location", "enter_failed"]
    error: JiezhiError | None = None


@dataclass(frozen=True)
class SpaceBuilding:
    name: str
    command: str


@dataclass(frozen=True)
class SpaceDefinition:
    key: str
    name: str
    enter_commands: tuple[str, ...]
    leave_commands: tuple[str, ...]
    buildings: tuple[SpaceBuilding, ...]
    general_commands: tuple[str, ...]


@dataclass(frozen=True)
class SpaceAction:
    action_id: str
    command: str
    behavior: str
    style: str


@dataclass(frozen=True)
class SpaceView:
    sect_name: str
    space_name: str
    buildings: tuple[SpaceBuilding, ...]
    general_commands: tuple[str, ...]


@dataclass(frozen=True)
class SpaceEntryResult:
    action: str
    sect_name: str
    space_name: str
    place_name: str
    entered: tuple[str, ...] = ()
    left: tuple[str, ...] = ()
    kicked: tuple[str, ...] = ()
    replayed: bool = False


__all__ = [
    "JiezhiError",
    "SpaceAction",
    "SpaceBuilding",
    "SpaceDefinition",
    "SpaceDenial",
    "SpaceEntryResult",
    "SpaceView",
]
