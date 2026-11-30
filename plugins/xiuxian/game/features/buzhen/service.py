"""把阵藏实例转换为待战阵法。"""

from __future__ import annotations

from plugins.xiuxian.game.core.formation import (
    FormationArmResult,
    FormationChoiceError,
    FormationError,
    FormationService,
)

from .contracts import FormationArmFeatureError


class FormationArmFeature:
    """编排待战阵法的选择与准备。"""

    def __init__(self, formation: FormationService) -> None:
        self._formation = formation
        self._initialized = False

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("布阵玩法已经初始化")
        if not self._formation.status().initialized:
            raise RuntimeError("阵法核心必须先于布阵玩法启动")
        self._initialized = True

    async def arm(
        self, game_user_id: str, request_id: str, identifier: str
    ) -> FormationArmResult:
        try:
            return await self._formation.arm(game_user_id, request_id, identifier)
        except FormationChoiceError:
            # 「阵藏里有多条」不是错误，是要玩家挑一件：原样放行，让命令层铺选择卡。
            raise
        except FormationError as exc:
            raise FormationArmFeatureError(str(exc)) from exc


__all__ = ["FormationArmFeature"]
