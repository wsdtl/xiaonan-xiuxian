"""周本的场次、档位和结算回包字段。"""
from collections.abc import Mapping
from typing import Any

from launch.paths import public_url
from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.zhouben import WeeklyError, WeeklyEvent, WeeklyPreview
from plugins.xiuxian.game.pages import battle_report_url

from ...branching import branch_values


def overview_values(event: WeeklyEvent) -> dict[str, object]:
    tiers = tuple(event.challenges)
    return {
        "名称": markdown_literal(event.name),
        "说明": markdown_literal(event.description),
        "截止": event.closes.astimezone().strftime("%Y-%m-%d %H:%M"),
        "奖励件数": event.count,
        "奖励": [
            {"名称": markdown_literal(name), "编号": identifier}
            for _, identifier, name, _ in event.drops
        ],
        "多阶": len(tiers) > 1,
        "档位": ">周本 " + "|".join(tiers) if len(tiers) > 1 else f"周本 {tiers[0]}",
    }


def opening_branch_values(event: WeeklyEvent) -> dict[str, object]:
    return branch_values((tier, f"周本 开启 {tier}") for tier in event.challenges)


def preview_values(value: WeeklyPreview) -> dict[str, object]:
    event, challenge = value.event, value.challenge
    picture = event.boss.get("图片")
    return {
        "名称": markdown_literal(event.name),
        "阶级": challenge.tier,
        "首领": markdown_literal(event.boss["名称"]),
        "等级": challenge.level,
        "图片链接": public_url(picture) if picture else "",
        "品级": value.grade_name,
        "器阶": challenge.weapon_stage,
        "武器经验": challenge.experience,
        "参与用户": markdown_literal(", ".join(value.players)),
        "同行道侣": markdown_literal(", ".join(value.companions)),
        "可开启": value.can_start,
        "开启命令": f"周本 开启 {challenge.tier}",
    }


def settlement_values(result: Mapping[str, Any]) -> dict[str, object]:
    return {
        "名称": markdown_literal(result["名称"]),
        "阶级": result["阶级"],
        "战果": result["结束"],
        "战报": battle_report_url(result["战报编号"]),
        "参战者": [
            {**row, "名称": markdown_literal(row["名称"])}
            for row in result["参战者"]
        ],
        "掉落": [
            {**row, "名称": markdown_literal(row["名称"]), "得主": markdown_literal(row["得主"])}
            for row in result["掉落"]
        ],
    }


def failure_values(error: WeeklyError) -> dict[str, object]:
    return {"原因": markdown_literal(error.text())}
