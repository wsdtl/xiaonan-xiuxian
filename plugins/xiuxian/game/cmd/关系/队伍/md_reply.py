"""队伍 Markdown 的结构化展示字段。"""


from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.duiwu import TeamOperationResult, TeamPage


_OPERATIONS = ("邀请", "接受", "拒绝", "离开", "请离", "移交", "解散")
def page_values(page: TeamPage) -> dict[str, object]:
    invitation = page.invitation
    return {
        "有队伍": bool(page.members),
        "单人队伍": len(page.members) == 1,
        "成员人数": len(page.members),
        "人数上限": page.maximum_players,
        "成员列表": [
            {
                "序号": index,
                "名称": markdown_literal(member.name),
                "查看目标": member.game_user_id,
                "身份": markdown_literal(member.role),
            }
            for index, member in enumerate(page.members, start=1)
        ],
        "待处理邀请": {
            "邀请人": markdown_literal(invitation.inviter_name),
            "查看目标": invitation.inviter_user_id,
            "剩余分钟": invitation.remaining_minutes,
        } if invitation is not None else None,
    }


def operation_values(result: TeamOperationResult) -> dict[str, object]:
    return {
        **page_values(result.page),
        "操作": {
            **{action: action == result.action for action in _OPERATIONS},
            "目标名称": markdown_literal(result.target_name),
        },
    }


def failure_values(error: object) -> dict[str, object]:
    from plugins.xiuxian.game.features.duiwu.failures import TeamFailure, TeamChanged

    failure = error if isinstance(error, TeamFailure) else TeamChanged()
    return {"原因": failure.text()}
