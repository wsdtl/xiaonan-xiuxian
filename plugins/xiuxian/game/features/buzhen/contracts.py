"""布阵玩法微服务的稳定公共契约。"""

from __future__ import annotations

from plugins.xiuxian.game.core.formation import FormationArmResult


class FormationArmFeatureError(RuntimeError):
    """布阵玩法无法完成请求。"""


__all__ = ["FormationArmFeatureError", "FormationArmResult"]
