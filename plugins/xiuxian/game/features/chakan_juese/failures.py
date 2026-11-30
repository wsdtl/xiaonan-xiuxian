"""人物查看失败的具体错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure
from plugins.xiuxian.game.features.chakan_juese import CharacterOverviewError


class ViewUnavailable(CharacterOverviewError, Failure):
    def text(self) -> str:
        return "人物状态暂时无法读取,请稍后再试."
