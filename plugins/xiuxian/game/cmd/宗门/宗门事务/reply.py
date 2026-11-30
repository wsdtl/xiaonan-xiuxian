"""宗门名册与事务回执的 Markdown 字段。"""


from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.zongmen import SectChanged, SectFailure, SectOperationResult, SectPage


_OPERATIONS = (
    "创建",
    "邀请",
    "接受",
    "拒绝",
    "退出",
    "逐出",
    "任命长老",
    "罢免长老",
    "转让",
    "解散",
)
def page_values(
    page: SectPage, operation: SectOperationResult | None = None, *, contribution_divisor: int,
) -> dict[str, object]:
    member_groups = []
    for role in ("宗主", "长老", "弟子"):
        members = [
            {
                "名称": markdown_literal(member.name),
                "查看目标": member.game_user_id,
                "有前项": index > 0,
            }
            for index, member in enumerate(member for member in page.members if member.role == role)
        ]
        if members:
            member_groups.append({"身份": role, "人数": len(members), "成员列表": members})
    return {
        "名称": markdown_literal(page.name),
        "操作": {
            **{action: operation.action == action for action in _OPERATIONS},
            "目标名称": markdown_literal(operation.target_name),
        } if operation is not None else None,
        "未加入": page.page == "未加入",
        "待处理邀请": page.page == "待处理邀请",
        "邀请宗门": markdown_literal(page.invitation_name),
        "邀请人": markdown_literal(page.invitation_inviter_name),
        "剩余分钟": page.invitation_minutes,
        "已加入": page.page not in ("未加入", "待处理邀请"),
        "入口": markdown_literal(page.entrance),
        "成员分组": member_groups,
        "等级": page.sect_level,
        "最高等级": page.maximum_sect_level,
        "总贡献": page.total_contribution,
        "炼制贡献除数": contribution_divisor,
        "有下级": page.remaining_contribution is not None,
        "还需贡献": page.remaining_contribution,
        "有倍率": page.production_multiplier != 1 or page.facility_cost_multiplier != 1,
        "生产倍率": format(page.production_multiplier, "g"),
        "炼制倍率": format(page.facility_cost_multiplier, "g"),
    }


def error_values(error: Exception) -> dict[str, object]:
    failure = error if isinstance(error, SectFailure) else SectChanged()
    return {"原因": failure.text()}
