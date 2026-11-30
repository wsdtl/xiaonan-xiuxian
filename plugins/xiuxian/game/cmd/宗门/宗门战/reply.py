"""宗门战状态、参战名单和战报的 Markdown 字段。"""

from datetime import UTC, datetime

from plugins.xiuxian.game.web.pages import battle_report_url
from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.zongmen_zhan import SectWarAction, SectWarView

from ...presentation import format_duration, span_seconds


def view_values(value: SectWarView) -> dict[str, object]:
    remaining = None
    if value.status == "战斗中" and value.ends_at is not None:
        remaining = format_duration(span_seconds(datetime.now(UTC), value.ends_at))
    return {
        **{status: value.status == status for status in ('待应战', '战斗中', '已结算', '已拒绝', '已撤回', '已过期', '已取消')},
        "发起方": markdown_literal(value.attacker_name),
        "目标方": markdown_literal(value.defender_name),
        "有参战名单": bool(value.attacker_count or value.defender_count),
        "我方人数": value.attacker_count,
        "对方人数": value.defender_count,
        "我方道侣数": value.attacker_companion_count,
        "对方道侣数": value.defender_companion_count,
        "剩余时间": remaining,
        "有胜负": value.status == "已结算" and bool(value.winner),
        "胜方": markdown_literal({"left": value.attacker_name, "right": value.defender_name}.get(value.winner, "")),
        "战报链接": battle_report_url(value.report_id) if value.report_id else "",
    }


def error_values(error: object | None = None, *, usage: bool = False) -> dict[str, object]:
    from plugins.xiuxian.game.features.zongmen_zhan import SectWarFailure, SectWarUnknown

    failure = error if isinstance(error, SectWarFailure) else SectWarUnknown()
    return {"原因": failure.text()}
