"""性别定义：`data/角色/定义/性别.json` 的显式契约。

`取值` 只声明可用的性别；G6 的奇偶映射与父方/母方角色都必须由数据显式写出，
代码不按 `取值` 的位次推断。DNA 的 G6 只有奇偶两位，所以当前恰好支持两种性别；
数据扩到三种时在这里明确拒绝，而不是把第三项默默当成偶数。
"""

from __future__ import annotations

from dataclasses import dataclass

from plugins.xiuxian.game.core.data import JsonDataError, require_mapping, sequence, strict_text


@dataclass(frozen=True)
class GenderDefinition:
    """性别定义：取值、父方/母方与 G6 奇偶映射。"""

    values: tuple[str, str]
    father: str
    mother: str
    odd: str
    even: str

    def by_parity(self, group_six: int) -> str:
        """G6 的奇偶对应的性别。"""

        return self.odd if group_six % 2 else self.even

    def uses_odd_slot(self, gender: str) -> bool:
        """该性别在 G6 是否取奇数位；定义外的性别明确拒绝。"""

        normalized = str(gender or "").strip()
        if normalized == self.odd:
            return True
        if normalized == self.even:
            return False
        raise ValueError(f"DNA 性别只能是{self.odd}或{self.even}")


def load_gender_definition(block: object) -> GenderDefinition:
    """按显式键装载性别定义；缺键、重复或第三种性别都直接拒绝。"""

    data = require_mapping(block, "角色定义.性别")
    values = tuple(
        strict_text(value, "性别.取值[]")
        for value in sequence(data.get("取值"), "性别.取值")
    )
    if len(values) != 2:
        raise JsonDataError("性别.取值必须恰好两项:DNA 的 G6 只有奇偶两种")
    if values[0] == values[1]:
        raise JsonDataError("性别.取值不能重复")
    father = strict_text(data.get("父方"), "性别.父方")
    mother = strict_text(data.get("母方"), "性别.母方")
    parity = require_mapping(data.get("奇偶"), "性别.奇偶")
    if set(parity) != {"奇数", "偶数"}:
        raise JsonDataError("性别.奇偶必须恰好给出奇数与偶数")
    odd = strict_text(parity["奇数"], "性别.奇偶.奇数")
    even = strict_text(parity["偶数"], "性别.奇偶.偶数")
    for label, value in (
        ("父方", father),
        ("母方", mother),
        ("奇偶.奇数", odd),
        ("奇偶.偶数", even),
    ):
        if value not in values:
            raise JsonDataError(f"性别.{label}必须是性别.取值之一")
    if father == mother:
        raise JsonDataError("性别.父方与母方不能相同")
    if odd == even:
        raise JsonDataError("性别.奇偶.奇数与偶数不能相同")
    return GenderDefinition((values[0], values[1]), father, mother, odd, even)
