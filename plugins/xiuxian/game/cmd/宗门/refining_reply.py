"""宗门炼制设施共用的命令编排和 Markdown 字段。"""


from launch import logger
from launch.adapter import MessageContext
from message.md_templates import markdown_literal
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.location import LocationMissingError
from plugins.xiuxian.game.features.zongmen_sheshi import (
    SectAlchemyPreview, SectCraftResult, SectFacilityFeatureError, SectFacilityPage,
    SectForgingPreview, SectFormationPreview,
)
from plugins.xiuxian.game.features.zongmen_sheshi import FacilityFailure, FacilityUnknown, FixedGrade, PageInvalid, ThreePhasesInvalid

from ..actions import pagination_actions
from ..message_dispatch import send_player_markdown
from ..presentation import formation_stat_values


def parse_grade(identifier: str, grades: tuple[str, ...]) -> tuple[str, str]:
    parts = identifier.split()
    if parts:
        token = parts[0]
        for name in grades:
            for prefix in (name, name.removesuffix("品")):
                if token.startswith(prefix):
                    rest = token[len(prefix):]
                    return name, " ".join(([rest] if rest else []) + parts[1:])
    return grades[0], identifier


def page_values(value: SectFacilityPage) -> dict[str, object]:
    grouped = value.section == "总览"
    formation = value.facility.facility_type == "炼阵"
    return {
        "设施": value.facility.name,
        "身份": markdown_literal(value.role),
        "个人灵石": value.spirit_stones,
        "分类": markdown_literal(value.section),
        "分类总览": grouped,
        "丹鼎阁": value.facility.facility_type == "炼丹",
        "百炼堂": value.facility.facility_type == "炼器",
        "当前页": value.page,
        "总页数": value.page_count,
        "分页": value.page_count > 1,
        "条目": [
            {
                "名称": markdown_literal(entry.name),
                "命令": f"{value.facility.name} {entry.name}" if grouped else f"查看 {entry.content_id}",
                "数量": entry.quantity,
                "有阵核": bool(entry.core_names),
                "阵核列表": [
                    {"名称": markdown_literal(name), "有前项": index > 0}
                    for index, name in enumerate(entry.core_names)
                ],
                "材料齐备": entry.available,
                "显示审材": not (grouped or formation),
            }
            for entry in value.entries
        ],
    }


def preview_values(value: SectForgingPreview | SectAlchemyPreview | SectFormationPreview) -> dict[str, object]:
    assessment = value.assessment
    details = None
    grade = stage = ""
    if isinstance(value, SectForgingPreview):
        name = assessment.law.name
        stage = assessment.law.stage
        materials = (*assessment.beast_materials, *assessment.mineral_materials)
        missing = [
            {"分类": markdown_literal(row.category), "要求": markdown_literal(row.trait), "数量": row.quantity}
            for row in assessment.missing_materials
        ]
    elif isinstance(value, SectAlchemyPreview):
        name = assessment.recipe.medicine_name
        grade = assessment.medicine_grade_name
        materials = assessment.materials
        missing = [
            {"分类": markdown_literal(row.role), "要求": markdown_literal(row.requirement), "数量": row.quantity}
            for row in assessment.missing_materials
        ]
    else:
        name = assessment.formation.name
        grade = assessment.grade_name
        materials = assessment.materials
        missing = [
            {"分类": markdown_literal(row.category), "要求": "", "数量": row.missing}
            for row in assessment.requirements if row.missing
        ]
        details = {
            **formation_stat_values(assessment),
            "阵核": [{"名称": markdown_literal(name)} for name in assessment.core_names],
        }
    return {
        "设施": value.facility.name,
        "身份": markdown_literal(value.role),
        "名称": markdown_literal(name),
        "品级": markdown_literal(grade),
        "器阶": markdown_literal(stage),
        "阵法": details,
        "材料": [
            {"分类": markdown_literal(item.trait if isinstance(value, SectForgingPreview) else item.category),
             "名称": markdown_literal(item.name), "数量": item.quantity,
             "查看目标": item.item_id}
            for item in materials
        ],
        "缺少材料": missing,
        "灵石消耗": value.spirit_stone_cost,
        "个人灵石": value.spirit_stones,
    }


def completed_values(value: SectCraftResult) -> dict[str, object]:
    activation = value.treasure_activation
    return {
        "设施": value.facility.name,
        "名称": markdown_literal(value.product_name),
        "品级或器阶": markdown_literal(value.grade_or_stage),
        "灵石消耗": value.spirit_stone_cost,
        "个人灵石": value.spirit_stones_after,
        "宗门贡献": value.contribution,
        "灵宝": {
            "名称": markdown_literal(activation.name),
            "贡献变化": activation.contribution_before is not None,
            "原贡献": activation.contribution_before,
            "现贡献": activation.contribution_after,
            "历史说明": markdown_literal(activation.historical_summary),
        } if activation else None,
    }


async def _send_page(value: SectFacilityPage, command: str, section: str) -> None:
    prefix = f"{command} {section}" if section else command
    actions = pagination_actions("sect.craft", prefix, value.page, value.page_count, style="secondary")
    await send_player_markdown(page_values(value), exit_key="宗门炼制-页面", actions=actions, use_exit_fallback=True)


def _page_number(value: str) -> int:
    try:
        return int(value)
    except ValueError as exc:
        raise PageInvalid() from exc


def failure_values(error: SectFacilityFeatureError, *, plain_text: bool = False) -> dict[str, object]:
    return {"原因": error.text() if isinstance(error, FacilityFailure) else FacilityUnknown().text()}


async def _send_error(command: str, error: SectFacilityFeatureError) -> None:
    await send_player_markdown(
        failure_values(error),
        exit_key="宗门炼制-失败",
    )


async def render(kind: str, command: str, game_user_id: str, message: str, context: MessageContext) -> None:
    feature = current_game_services().features.zongmen_sheshi
    parts = str(message or "").split()
    try:
        section = ""
        page = 1
        browsing = not parts
        if parts and kind == "炼阵" and len(parts) == 1 and parts[0].isdecimal() and len(parts[0]) != 6:
            browsing, page = True, _page_number(parts[0])
        elif parts and kind != "炼阵" and len(parts) <= 2:
            groups = feature.alchemy_categories() if kind == "炼丹" else feature.grades(kind)
            if parts[0] in groups:
                browsing, section = True, parts[0]
                page = _page_number(parts[1]) if len(parts) == 2 else 1
        if browsing:
            value = await feature.page(kind, game_user_id, section, page)
            await _send_page(value, command, section)
            return

        identifier, grade, investments = " ".join(parts), "", None
        if kind == "炼丹":
            grade, identifier = parse_grade(identifier, feature.grades(kind))
        elif kind == "炼阵":
            grade, identifier = parse_grade(parts[0], feature.grades(kind))
            tail = parts[1:]
            if tail:
                if len(tail) != 3 or any(not value.isdecimal() for value in tail):
                    raise ThreePhasesInvalid()
                investment_grade = feature.formation_investment_grade()
                if grade != investment_grade:
                    raise FixedGrade(investment_grade, feature.grades(kind))
                try:
                    investments = dict(zip(("兽宝", "灵矿", "灵植"), map(int, tail), strict=True))
                except ValueError as exc:
                    raise ThreePhasesInvalid() from exc

        request = (kind, game_user_id, context.request_id, identifier, grade, investments)
        result = await feature.replay(*request)
        if result is None:
            preview = await feature.preview(kind, game_user_id, identifier, grade, investments)
            assessment = preview.assessment
            available = (
                assessment.can_forge if isinstance(preview, SectForgingPreview)
                else assessment.can_refine if isinstance(preview, SectAlchemyPreview)
                else assessment.can_form
            )
            if not available:
                await send_player_markdown(
                    {**preview_values(preview), "命令": command},
                    exit_key="宗门炼制-预览",
                )
                return
            result = await feature.craft(*request)
        await send_player_markdown(completed_values(result), exit_key="宗门炼制-完成")
    except LocationMissingError:
        await send_player_markdown({}, exit_key="存档-位置缺失")
    except (FacilityFailure, SectFacilityFeatureError) as exc:
        if isinstance(exc, FacilityUnknown):
            logger.exception("宗门炼制失败: 设施 {} 请求 {}", command, context.request_id)
        await _send_error(command, exc)
