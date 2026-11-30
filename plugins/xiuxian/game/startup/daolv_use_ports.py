"""道侣使用端口的组合根适配：只接服丹与道侣培养两个 feature。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from plugins.xiuxian.game.features.daolv_peiyang import (
    CompanionCultivationConflictError, CompanionCultivationFeatureError, CompanionLawRequest,
)
from plugins.xiuxian.game.features.daolv_shiyong import DaolvShiyongError
from plugins.xiuxian.game.features.fudan import MedicineFeatureConflictError, MedicineFeatureError, MedicineUseRequest


@dataclass(frozen=True)
class DaolvUsePorts:
    fudan: Any
    daolv_peiyang: Any

    async def medicine(
        self, game_user_id: str, request_id: str, medicine: str, grade: str
    ) -> object:
        try:
            return await self.fudan.use(
                MedicineUseRequest(game_user_id, request_id, "道侣", medicine, grade)
            )
        except MedicineFeatureError as exc:
            raise DaolvShiyongError(str(exc), code=exc.code) from exc
        except MedicineFeatureConflictError as exc:
            raise DaolvShiyongError(str(exc), code="conflict") from exc

    async def law(
        self, game_user_id: str, request_id: str, law: str, slot: int
    ) -> object:
        try:
            return await self.daolv_peiyang.forge_law(
                CompanionLawRequest(game_user_id, request_id, law, slot)
            )
        except CompanionCultivationFeatureError as exc:
            raise DaolvShiyongError(str(exc), code=exc.code) from exc
        except CompanionCultivationConflictError as exc:
            raise DaolvShiyongError(str(exc), code="conflict") from exc


def build_daolv_use_ports(fudan: Any, daolv_peiyang: Any) -> DaolvUsePorts:
    return DaolvUsePorts(fudan, daolv_peiyang)


__all__ = ["DaolvUsePorts", "build_daolv_use_ports"]
