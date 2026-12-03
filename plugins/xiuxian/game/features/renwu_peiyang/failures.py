"""武器操作失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import CharacterCultivationFeatureError


class WeaponFailure(CharacterCultivationFeatureError, Failure):
    def __init__(self) -> None:
        super().__init__("")


class MissingWeapon(WeaponFailure):

    def text(self) -> str:
        return "请指定武器."


class WeaponAmbiguous(WeaponFailure):

    def text(self) -> str:
        return "没有唯一匹配的武器,请使用武器实例编号."


class TargetMissing(WeaponFailure):

    def text(self) -> str:
        return "找不到玩家,请核对姓名."


class GiftSelf(WeaponFailure):

    def text(self) -> str:
        return "不能把武器转给自己."


class KeepWeapon(WeaponFailure):

    def __init__(self, minimum: int) -> None:
        self.minimum = minimum
        CharacterCultivationFeatureError.__init__(
            self, f"转赠后至少须保留{minimum}把武器."
        )

    def text(self) -> str:
        return f"转赠后至少须保留{self.minimum}把武器."


class StateLimited(WeaponFailure):

    def text(self) -> str:
        return "当前人物状态不满足操作条件."


class WeaponStateChanged(WeaponFailure):

    def text(self) -> str:
        return "人物或武器库状态已经变化,请重试."


class WeaponRequestConflict(WeaponFailure):

    def text(self) -> str:
        return "此请求编号已用于其他操作或武器参数."


class WeaponUnknown(WeaponFailure):

    def text(self) -> str:
        return "暂时无法操作武器,请稍后再试."
