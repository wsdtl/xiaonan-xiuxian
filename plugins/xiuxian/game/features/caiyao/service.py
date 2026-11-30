"""采药的玩法入口，复用公共采集编排。"""

from plugins.xiuxian.game.core.action_group import ActionGroupService
from plugins.xiuxian.game.core.asset import AssetService
from plugins.xiuxian.game.core.data import JsonDataService
from plugins.xiuxian.game.core.gathering import GatheringService

from .._gathering import GatheringFeature, HerbGatheringFeatureError

KIND = "采药"


class HerbGatheringFeature(GatheringFeature):
    def __init__(
        self,
        data: JsonDataService,
        gathering: GatheringService,
        asset: AssetService,
        action_group: ActionGroupService,
    ) -> None:
        super().__init__(KIND, HerbGatheringFeatureError, data, gathering, asset, action_group)


__all__ = ["HerbGatheringFeature", "KIND"]
