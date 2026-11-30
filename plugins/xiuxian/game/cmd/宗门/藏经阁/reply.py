"""藏经阁回执的字段与槽位动作。"""


from message import SendAction
from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.zongmen_cangjing import (
    CangjingFeatureError,
    CangjingPage,
    SectBorrowResult,
    SectTechnique,
)


def technique_values(value: SectTechnique) -> dict[str, str]:
    return {
        "编号": value.content_id,
        "名称": markdown_literal(value.name),
        "品级": markdown_literal(value.grade_name),
    }


def page_values(value: CangjingPage) -> dict[str, object]:
    return {
        "首页": value.page == 1,
        "当前页": value.page,
        "总页数": value.page_count,
        "分页": value.page_count > 1,
        "总数": value.total_entries,
        "功法": [technique_values(entry) for entry in value.entries],
    }


def borrow_actions(identifier: str, slots: int) -> tuple[SendAction, ...]:
    return tuple(
        SendAction(
            f"cangjing.borrow.{slot}",
            f"第{slot}槽",
            f"藏经阁 借阅 {identifier} {slot}",
            behavior="callback",
            style="primary",
        )
        for slot in range(1, slots + 1)
    )


def borrowed_values(value: SectBorrowResult) -> dict[str, object]:
    return {**technique_values(value.technique), "槽位": value.slot}


def failure_values(error: CangjingFeatureError) -> dict[str, object]:
    from .failures import failure_for

    return {"原因": failure_for(error).text()}
