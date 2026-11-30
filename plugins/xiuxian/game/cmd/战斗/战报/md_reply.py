"""战报列表的 Markdown 分支渲染。"""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from launch.config import config
from plugins.xiuxian.game.web.pages import battle_report_url
from message.md_templates import markdown_literal

from plugins.xiuxian.game.features.zhanbao import MyReport, MyReportSections


def _format_time(value: object) -> str:
    try:
        moment = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        moment = moment.astimezone(ZoneInfo(config.project.timezone))
        return f"{moment.year}-{moment:%m-%d %H:%M:%S}"
    except (TypeError, ValueError):
        return markdown_literal(str(value)[:19])


def _entries(reports: tuple[MyReport, ...]) -> list[dict[str, object]]:
    return [
        {
            "结束时间": _format_time(report.finished_at),
            "战报链接": battle_report_url(report.report_id),
            "战报类型": markdown_literal(report.kind),
        }
        for report in reports
    ]


def report_values(sections: MyReportSections, *, section_limit: int) -> dict[str, object]:
    return {
        "每类上限": section_limit,
        "个人战报": {"战报列表": _entries(sections.personal)} if sections.personal else None,
        "组队战报": {"战报列表": _entries(sections.team)} if sections.team else None,
        "宗门组队战报": {"战报列表": _entries(sections.sect)} if sections.sect else None,
        "有战报": bool(sections.personal or sections.team or sections.sect),
    }
