"""角色创建/查看失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import InvalidCreateCharacterError


class CharacterFailure(InvalidCreateCharacterError, Failure):
    MESSAGE = ""

    def text(self) -> str:
        return self.MESSAGE


class NameOccupied(CharacterFailure):
    MESSAGE = "姓名已被使用."


class CreationRequestConflict(CharacterFailure):
    MESSAGE = "请求编号已经用于不同操作."


class NameBlank(CharacterFailure):
    MESSAGE = "姓名不能带首尾空白."


class NameLength(CharacterFailure):

    def __init__(self, minimum: int, maximum: int) -> None:
        self.minimum = minimum
        self.maximum = maximum

    def text(self) -> str:
        return f"姓名长度必须在 {self.minimum} 到 {self.maximum} 个字符之间."


class NameSeparator(CharacterFailure):
    MESSAGE = "姓名里的[·]最多出现一次,且不能放在首尾."


class NameCharacters(CharacterFailure):
    MESSAGE = "姓名只能使用中文,字母或数字."


class NameLikeCode(CharacterFailure):
    MESSAGE = "姓名不能写成编号或物品指称的样子."


class InvalidGender(CharacterFailure):

    def __init__(self, genders: object) -> None:
        self.genders = tuple(genders or ())

    def text(self) -> str:
        return f"性别可填写{','.join(str(gender) for gender in self.genders)},随机."


class InvalidRace(CharacterFailure):
    MESSAGE = "种族只能填写已登记的种族."


class MissingNickname(CharacterFailure):
    MESSAGE = "无法读取昵称,请填写姓名."


class NoNicknameSuffix(CharacterFailure):
    MESSAGE = "昵称没有可用的重名后缀,请填写姓名."


class CreationUnknown(CharacterFailure):
    MESSAGE = "暂时无法创建人物,请稍后再试."


class ViewUnavailable(CharacterFailure):
    MESSAGE = "人物状态暂时无法读取,请稍后再试."
