"""采矿玩法绑定：绑定采矿类型和领域错误，实现复用采药。"""

from __future__ import annotations

from plugins.xiuxian.game.core.action_group import ActionGroupService
from plugins.xiuxian.game.core.asset import AssetService
from plugins.xiuxian.game.core.data import JsonDataService
from plugins.xiuxian.game.core.gathering import GatheringService
from plugins.xiuxian.game.features.caiyao import GatheringFeature

from .contracts import OreGatheringFeatureError

KIND = "采矿"



class OreGatheringFeature(GatheringFeature):
    def __init__(
        self,
        data: JsonDataService,
        gathering: GatheringService,
        asset: AssetService,
        action_group: ActionGroupService,
    ) -> None:
        super().__init__(KIND, OreGatheringFeatureError, data, gathering, asset, action_group)


__all__ = ["OreGatheringFeature", "KIND"]
