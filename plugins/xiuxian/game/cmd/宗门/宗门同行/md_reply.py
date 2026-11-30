"""宗门同行状态、操作和失败条件的模板字段。"""


from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.zongmen_tongxing import SectFollowPage, SectFollowResult


_STATES = ("可加入", "同行中", "宗主", "宗主未召集", "等待召集")
_OPERATIONS = ("召集", "加入", "离开", "请离", "解散")
def page_values(page: SectFollowPage | None) -> dict[str, object]:
    if page is None:
        return {"页面": None}
    return {"页面": {
        **{state: state == page.page for state in _STATES},
        "成员列表存在": bool(page.members),
        "成员人数": len(page.members),
        "人数上限": page.maximum_members,
        "成员列表": [
            {
                "名称": markdown_literal(member.name),
                "身份": markdown_literal(member.role),
                "查看目标": member.game_user_id,
            }
            for member in page.members
        ],
    }}


def operation_values(result: SectFollowResult) -> dict[str, object]:
    return {
        **page_values(result.page),
        **{action: action == result.action for action in _OPERATIONS},
        "目标名称": markdown_literal(result.target_name),
    }


def failure_values(error: object) -> dict[str, object]:
    from plugins.xiuxian.game.features.zongmen_tongxing import FollowFailure, FollowUnknown

    failure = error if isinstance(error, FollowFailure) else FollowUnknown()
    return {"原因": failure.text()}
