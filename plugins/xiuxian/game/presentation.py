"""Web 与聊天共用的展示字段格式化。"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .core.formation import FormationAssessment, FormationPreview


def format_duration(seconds: int) -> str:
    """格式化面板上的分钟和余秒。"""
    minutes, remainder = divmod(max(0, seconds), 60)
    if not minutes:
        return f"{remainder}秒"
    if not remainder:
        return f"{minutes}分钟"
    return f"{minutes}分{remainder}秒"


def display_number(value: object) -> str:
    """数值显示：整数浮点去掉 .0，其余原样。"""

    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def formation_stat_values(value: FormationAssessment | FormationPreview) -> dict[str, str | int]:
    return {
        "承载": display_number(value.capacity),
        "冲击": display_number(value.impact),
        "节点": value.nodes,
        "传导": display_number(value.transmission),
    }
