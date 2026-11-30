from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WangyeScope:
    game_user_id: str
    name: str



__all__ = ["WangyeScope"]
