"""道侣使用端口的组合根适配：只接服丹与道侣培养两个 feature。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from game.features.daolv_peiyang import CompanionLawRequest
from game.features.fudan import MedicineUseRequest


@dataclass(frozen=True)
class DaolvUsePorts:
    fudan: Any
    daolv_peiyang: Any

    async def medicine(
        self, game_user_id: str, request_id: str, medicine: str, grade: str
    ) -> object:
        return await self.fudan.use(
            MedicineUseRequest(game_user_id, request_id, "道侣", medicine, grade)
        )

    async def law(
        self, game_user_id: str, request_id: str, law: str, slot: int
    ) -> object:
        return await self.daolv_peiyang.forge_law(
            CompanionLawRequest(game_user_id, request_id, law, slot)
        )


def build_daolv_use_ports(fudan: Any, daolv_peiyang: Any) -> DaolvUsePorts:
    return DaolvUsePorts(fudan, daolv_peiyang)


__all__ = ["DaolvUsePorts", "build_daolv_use_ports"]
