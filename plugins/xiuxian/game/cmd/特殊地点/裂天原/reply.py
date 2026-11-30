"""补天回执字段。"""

from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.butian import ButianResult

from ...presentation import display_number


def result_values(value: ButianResult) -> dict[str, object]:
    return {
        "人物": markdown_literal(value.target_name),
        "境界": markdown_literal(value.realm_name),
        "属性": markdown_literal(value.attribute),
        "数值": display_number(value.value),
    }
