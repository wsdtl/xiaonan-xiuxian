"""宗门炼制失败的本地错误类。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from plugins.xiuxian.game.failure import Failure

if TYPE_CHECKING:
    from .service import SectFacilityFeatureError


class FacilityFailure(Failure):
    pass


class ThreePhasesInvalid(FacilityFailure):
    code = "three_phases_invalid"

    def text(self) -> str:
        return "投入必须依次填写兽宝,灵矿和灵植数量."


class FixedGrade(FacilityFailure):
    code = "fixed_grade"

    def __init__(self, name: str, grades: object) -> None:
        self.name = name
        self.grades = tuple(grades or ())

    def text(self) -> str:
        shown = ", ".join(str(grade) for grade in self.grades)
        prefix = f"{shown}按固定配方炼制." if shown else "当前品级使用固定配方."
        return f"{prefix}只有{self.name}可以追加三相投入."


class ThreePhasesBelow(FacilityFailure):
    code = "three_phases_below"

    def __init__(self, name: str, minimum: object) -> None:
        self.name = name
        self.minimum = tuple(minimum or ())

    def text(self) -> str:
        shown = ", ".join(f"{category} {count}" for category, count in self.minimum)
        return f"{self.name}三相投入不得低于最低消耗:{shown}."


class MissingGrade(FacilityFailure):
    code = "missing_grade"

    def text(self) -> str:
        return "请指定炼阵品级."


class MissingName(FacilityFailure):
    code = "missing_name"

    def text(self) -> str:
        return "请指定炼制编号或名称."


class PageInvalid(FacilityFailure):
    code = "page_invalid"

    def text(self) -> str:
        return "页码必须是正整数."


class PageLimit(FacilityFailure):
    code = "page_limit"

    def __init__(self, limit: int) -> None:
        self.limit = limit

    def text(self) -> str:
        return f"页码超出范围:1 至 {self.limit}."


class NotMember(FacilityFailure):
    code = "not_member"

    def text(self) -> str:
        return "尚未加入宗门."


class ParkOnly(FacilityFailure):
    code = "park_only"

    def text(self) -> str:
        return "只有在本宗园区才能使用炼制."


class LawMissing(FacilityFailure):
    code = "law_missing"

    def __init__(self, name: str) -> None:
        self.name = name

    def text(self) -> str:
        return f"未找到器律[{self.name}],请核对名称或使用编号."


class RecipeMissing(FacilityFailure):
    code = "recipe_missing"

    def __init__(self, name: str) -> None:
        self.name = name

    def text(self) -> str:
        return f"未找到丹药[{self.name}],请核对名称或使用编号."


class FormationMissing(FacilityFailure):
    code = "formation_missing"

    def __init__(self, name: str) -> None:
        self.name = name

    def text(self) -> str:
        return f"未找到唯一的阵法[{self.name}],请核对名称或使用编号."


class FacilityGradeLimited(FacilityFailure):
    code = "facility_grade_limited"

    def text(self) -> str:
        return "该设施不支持此品级或器阶."


class MaterialShort(FacilityFailure):
    code = "material_short"

    def text(self) -> str:
        return "材料不足,请重新查看配方."


class StonesShort(FacilityFailure):
    code = "stones_short"

    def __init__(self, available: int, required: int) -> None:
        self.available = available
        self.required = required

    def text(self) -> str:
        return f"灵石不足:现有 {self.available},需要 {self.required}."


class FacilityRequestConflict(FacilityFailure):
    code = "facility_request_conflict"

    def text(self) -> str:
        return "此请求已经用于其他操作,请重新发送命令."


class FacilityStateChanged(FacilityFailure):
    code = "facility_state_changed"

    def text(self) -> str:
        return "炼制所需状态已变化,请重新发送命令."


class GradeInvalid(FacilityFailure):
    code = "grade_invalid"

    def __init__(self, grades: object) -> None:
        self.grades = tuple(grades or ())

    def text(self) -> str:
        return f"阵法品级必须是 {', '.join(str(grade) for grade in self.grades)}."


class FacilityUnknown(FacilityFailure):
    code = "facility_unknown"

    def text(self) -> str:
        return "当前无法炼制,请稍后重试."


def failure_for(error: SectFacilityFeatureError) -> FacilityFailure:
    reason = error.reason
    if reason == "三相投入无效":
        return ThreePhasesInvalid()
    if reason == "固定品级不能追加":
        return FixedGrade(error.name, error.grades)
    if reason == "三相低于最低消耗":
        return ThreePhasesBelow(error.name, error.minimum)
    if reason == "缺少品级":
        return MissingGrade()
    if reason == "缺少名称":
        return MissingName()
    if reason == "页码无效":
        return PageInvalid()
    if reason == "页码超限":
        return PageLimit(error.limit)
    if reason == "未入宗门":
        return NotMember()
    if reason == "园区限制":
        return ParkOnly()
    if reason == "器律找不到":
        return LawMissing(error.name)
    if reason == "丹药找不到":
        return RecipeMissing(error.name)
    if reason == "阵法找不到":
        return FormationMissing(error.name)
    if reason == "设施品级受限":
        return FacilityGradeLimited()
    if reason == "材料不足":
        return MaterialShort()
    if reason == "灵石不足":
        return StonesShort(error.available, error.required)
    if reason == "请求冲突":
        return FacilityRequestConflict()
    if reason == "状态变化":
        return FacilityStateChanged()
    if reason == "品级无效":
        return GradeInvalid(error.grades)
    return FacilityUnknown()


def failure_for_domain(error: object) -> FacilityFailure:
    reason = getattr(error, "reason", "")
    if reason == "三相投入无效":
        return ThreePhasesInvalid()
    if reason == "固定品级不能追加":
        return FixedGrade(getattr(error, "name", ""), getattr(error, "grades", ()))
    if reason == "三相低于最低消耗":
        return ThreePhasesBelow(getattr(error, "name", ""), getattr(error, "minimum", ()))
    if reason == "缺少品级":
        return MissingGrade()
    if reason == "缺少名称":
        return MissingName()
    if reason == "页码无效":
        return PageInvalid()
    if reason == "页码超限":
        return PageLimit(getattr(error, "limit", 0))
    if reason == "未入宗门":
        return NotMember()
    if reason == "园区限制":
        return ParkOnly()
    if reason == "器律找不到":
        return LawMissing(getattr(error, "name", ""))
    if reason == "丹药找不到":
        return RecipeMissing(getattr(error, "name", ""))
    if reason == "阵法找不到":
        return FormationMissing(getattr(error, "name", ""))
    if reason == "设施品级受限":
        return FacilityGradeLimited()
    if reason == "材料不足":
        return MaterialShort()
    if reason == "灵石不足":
        return StonesShort(getattr(error, "available", 0), getattr(error, "required", 0))
    if reason == "请求冲突":
        return FacilityRequestConflict()
    if reason == "状态变化":
        return FacilityStateChanged()
    if reason == "品级无效":
        return GradeInvalid(getattr(error, "grades", ()))
    return FacilityUnknown()
