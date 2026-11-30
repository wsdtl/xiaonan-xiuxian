"""切磋邀约和战报的 Markdown 字段。"""


from plugins.xiuxian.game.web.pages import battle_report_url
from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.qiecuo import DuelChallenge, DuelResult

from ...presentation import format_deadline


def challenge_values(
    value: DuelChallenge,
    target_name: str,
    target_leader_name: str,
    challenger_name: str,
) -> dict[str, object]:
    return {
        "目标": markdown_literal(target_name),
        "队长": markdown_literal(target_leader_name),
        "发起者": markdown_literal(challenger_name),
        "发起者编号": value.game_user_id,
        "接受者编号": value.target_leader_user_id,
        "我方人数": len(value.user_participants),
        "对方人数": len(value.target_participants),
        "有效时间": format_deadline(value.expires_at),
        "由队长接受": value.target_user_id != value.target_leader_user_id,
    }


def result_values(
    value: DuelResult, challenger_name: str, target_name: str
) -> dict[str, object]:
    winner = {"left": challenger_name, "right": target_name}.get(value.winner, "")
    return {
        "胜方": markdown_literal(winner),
        "发起者": markdown_literal(challenger_name),
        "接受者": markdown_literal(target_name),
        "我方人数": len(value.user_participants),
        "对方人数": len(value.target_participants),
        "行动": value.actions,
        "战斗事件": value.events,
        "战报链接": battle_report_url(value.report_id),
    }
