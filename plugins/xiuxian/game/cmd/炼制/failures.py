"""个人炼制失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.cmd.failure import Failure


class CraftFailure(Failure):
    def __init__(self, kind: str) -> None:
        self.kind = kind


class ItemSyntax(CraftFailure):
    code = "item_syntax"

    def text(self) -> str:
        return "物品写法有误,请核对名称,品级或编号."


class DirectorySyntax(CraftFailure):
    code = "directory_syntax"

    def text(self) -> str:
        if self.kind == "炼丹":
            return "写法:炼丹目录 [类别] [页码]."
        return "写法:炼阵目录 [页码]."


class FormationSyntax(CraftFailure):
    code = "formation_syntax"

    def text(self) -> str:
        return "写法:炼阵 品级阵法名 [兽宝 灵矿 灵植]."


class RecipeMissing(CraftFailure):
    code = "recipe_missing"

    def __init__(self, kind: str, name: str) -> None:
        super().__init__(kind)
        self.name = name

    def text(self) -> str:
        label = "丹药" if self.kind == "炼丹" else "器律"
        shown = f"[{self.name}]" if self.name else ""
        return f"没有找到{label}{shown},请核对名称或编号."


class FormationMissing(CraftFailure):
    code = "formation_missing"

    def __init__(self, kind: str, name: str) -> None:
        super().__init__(kind)
        self.name = name

    def text(self) -> str:
        shown = f"[{self.name}]" if self.name else ""
        return f"没有找到唯一的阵法{shown},请核对名称或编号."


class QuantityInvalid(CraftFailure):
    code = "quantity_invalid"

    def text(self) -> str:
        return "炼制数量必须是正整数."


class PageInvalid(CraftFailure):
    code = "page_invalid"

    def text(self) -> str:
        return "页码必须是正整数."


class PageLimit(CraftFailure):
    code = "page_limit"

    def text(self) -> str:
        return "页码超出范围:1 至 " + str(getattr(self, "limit", 0)) + "."


class CategoryInvalid(CraftFailure):
    code = "category_invalid"

    def text(self) -> str:
        return "不支持该丹药类别."


class GradeTierInvalid(CraftFailure):
    code = "grade_tier_invalid"

    def text(self) -> str:
        return "不支持该器律器阶."


class GradeInvalid(CraftFailure):
    code = "grade_invalid"

    def __init__(self, kind: str, grades: object) -> None:
        super().__init__(kind)
        self.grades = tuple(grades or ())

    def text(self) -> str:
        return f"阵法品级必须是 {', '.join(str(grade) for grade in self.grades)}."


class TownGradeLimit(CraftFailure):
    code = "town_grade_limit"

    def __init__(self, kind: str, name: str) -> None:
        super().__init__(kind)
        self.name = name

    def text(self) -> str:
        return f"城镇炼阵最高支持{self.name}."


class FixedGrade(CraftFailure):
    code = "fixed_grade"

    def __init__(self, kind: str, name: str, grades: object) -> None:
        super().__init__(kind)
        self.name = name
        self.grades = tuple(grades or ())

    def text(self) -> str:
        shown = ", ".join(str(grade) for grade in self.grades)
        prefix = f"{shown}按固定配方炼制." if shown else "当前品级使用固定配方."
        return f"{prefix}只有{self.name}可以追加三相投入."


class ThreePhasesCategory(CraftFailure):
    code = "three_phases_category"

    def text(self) -> str:
        return "三相投入只接受兽宝,灵矿,灵植."


class ThreePhasesNegative(CraftFailure):
    code = "three_phases_negative"

    def text(self) -> str:
        return "三相投入必须是非负整数."


class ThreePhasesPositive(CraftFailure):
    code = "three_phases_positive"

    def text(self) -> str:
        return "三相投入必须是正整数."


class ThreePhasesBelow(CraftFailure):
    code = "three_phases_below"

    def __init__(self, kind: str, name: str, minimum: object) -> None:
        super().__init__(kind)
        self.name = name
        self.minimum = tuple(minimum or ())

    def text(self) -> str:
        shown = ", ".join(f"{category} {count}" for category, count in self.minimum)
        return f"{self.name}三相投入不得低于最低消耗:{shown}."


class CraftRequestConflict(CraftFailure):
    code = "craft_request_conflict"

    def text(self) -> str:
        return "此请求编号已用于其他操作,请重新发起炼制."


class CraftStateChanged(CraftFailure):
    code = "craft_state_changed"

    def text(self) -> str:
        return "资产或位置已经变化,请重新验药." if self.kind == "炼丹" else "资产或位置已经变化,请重新审材."


class CraftUnknown(CraftFailure):
    code = "craft_unknown"

    def text(self) -> str:
        return "暂时无法完成该操作,请稍后再试."


def failure_for(
    kind: str, reason: str, *, name: str = "", limit: int = 0,
    grades: object = (), minimum: object = (),
) -> CraftFailure:
    if reason == "物品格式":
        return ItemSyntax(kind)
    if reason == "目录格式":
        return DirectorySyntax(kind)
    if reason == "炼阵格式":
        return FormationSyntax(kind)
    if reason == "丹药找不到":
        return RecipeMissing(kind, name)
    if reason == "器律找不到":
        return RecipeMissing(kind, name)
    if reason == "阵法找不到":
        return FormationMissing(kind, name)
    if reason == "数量无效":
        return QuantityInvalid(kind)
    if reason == "页码无效":
        return PageInvalid(kind)
    if reason == "页码超限":
        failure = PageLimit(kind)
        failure.limit = limit
        return failure
    if reason == "类别无效":
        return CategoryInvalid(kind)
    if reason == "器阶无效":
        return GradeTierInvalid(kind)
    if reason == "品级无效":
        return GradeInvalid(kind, grades)
    if reason == "城镇品级限制":
        return TownGradeLimit(kind, name)
    if reason == "固定品级不能追加":
        return FixedGrade(kind, name, grades)
    if reason == "三相类别无效":
        return ThreePhasesCategory(kind)
    if reason == "三相投入无效":
        return ThreePhasesNegative(kind)
    if reason == "三相要求正整数":
        return ThreePhasesPositive(kind)
    if reason == "三相低于最低消耗":
        return ThreePhasesBelow(kind, name, minimum)
    if reason == "请求冲突":
        return CraftRequestConflict(kind)
    if reason == "状态变化":
        return CraftStateChanged(kind)
    return CraftUnknown(kind)
