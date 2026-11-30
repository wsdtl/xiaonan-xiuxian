"""生育与求子的业务字段。"""

from collections.abc import Sequence

from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.hunpei import BirthAsk, BirthRequestView, BirthRespond, BirthResult


def born_values(value: BirthResult) -> dict[str, object]:
    newborn = value.newborn
    return {
        "道侣": markdown_literal(value.companion_name),
        "新生儿": markdown_literal(newborn.code),
        "性别": markdown_literal(newborn.sex),
        "代次": value.generation,
        "胎次": value.births_this_generation,
        "有血脉": bool(newborn.bloodlines),
        "血脉": [{"名称": markdown_literal(name)} for name in newborn.bloodlines],
    }


def asked_values(value: BirthAsk) -> dict[str, object]:
    return {"对方": markdown_literal(value.target_name), "编号": markdown_literal(value.request_id)}


def pending_values(values: Sequence[BirthRequestView]) -> dict[str, object]:
    return {
        "请求": [
            {"求方": markdown_literal(value.asker_name), "编号": markdown_literal(value.request_id)}
            for value in values
        ],
    }


def responded_values(value: BirthRespond) -> dict[str, object]:
    result = value.result
    if value.agreed and result is None:
        raise RuntimeError("求子同意回执缺少生育结果")
    return {
        "求方": markdown_literal(value.asker_name),
        "同意": value.agreed,
        "新生儿": markdown_literal(result.newborn.code) if result else "",
        "性别": markdown_literal(result.newborn.sex) if result else "",
    }
