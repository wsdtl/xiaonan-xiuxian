"""使用结果中各领域事实的 Markdown 投影。"""

from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.buzhen import FormationArmResult
from plugins.xiuxian.game.features.daolv_peiyang import CompanionLawResult
from plugins.xiuxian.game.features.fudan import MedicineUseResult
from plugins.xiuxian.game.features.renwu_peiyang import CharacterEquipResult, CharacterLawResult
from plugins.xiuxian.game.features.xiantian_lingbao import InnateTreasureEquipResult

from .presentation import innate_treasure_values, recovery_bonus_values


def redirect_label(command: str, *, short_help: bool) -> str:
    subject = command.removeprefix("帮助 ") if short_help else command
    return subject if subject != command else command


def completed_values(result: object) -> dict[str, object]:
    values = dict.fromkeys(("装配", "覆炼", "执掌", "布阵", "服丹", "灵宝介入"))
    if isinstance(result, CharacterEquipResult):
        values["装配"] = {
            "名称": markdown_literal(result.content_name),
            "分类": markdown_literal(result.category),
            "槽位": result.slot,
        }
    elif isinstance(result, (CharacterLawResult, CompanionLawResult)):
        values["覆炼"] = {
            "名称": markdown_literal(result.law_name),
            "孔位": result.slot,
            "道侣": markdown_literal(result.companion_name) if isinstance(result, CompanionLawResult) else "",
        }
    elif isinstance(result, InnateTreasureEquipResult):
        values["执掌"] = innate_treasure_values(result.treasure)
    elif isinstance(result, FormationArmResult):
        prepared = result.prepared
        modifiers = dict(prepared.modifiers)
        values["布阵"] = {
            "品级": markdown_literal(prepared.grade_name),
            "名称": markdown_literal(prepared.name),
            "灵宝": {
                "名称": markdown_literal(prepared.treasure_name),
                "总势增幅": {"百分比": round((float(modifiers["总势倍率"]) - 1) * 100)}
                if "总势倍率" in modifiers else None,
                "材料增幅": {"百分比": round((float(modifiers["材料倍率"]) - 1) * 100)}
                if "材料倍率" in modifiers else None,
            } if prepared.treasure_name else None,
        }
    elif isinstance(result, MedicineUseResult):
        values["服丹"] = {
            "对象": markdown_literal(result.target_name),
            "道侣服丹": result.target == "道侣",
            "品级": markdown_literal(result.grade_name),
            "名称": markdown_literal(result.medicine_name),
            "已寄存": result.effect == "寄存",
            "资源": markdown_literal(result.resource),
            "实际恢复": _number(result.recovered),
            "额外恢复": {
                "资源": markdown_literal(result.secondary_resource),
                "实际恢复": _number(result.secondary_recovered),
            } if result.secondary_recovered > 0 else None,
        }
    else:
        raise RuntimeError(f"使用完成消息缺少结果投影: {type(result).__name__}")

    if isinstance(result, (CharacterEquipResult, MedicineUseResult)):
        activation = result.treasure_activation
        if activation is not None:
            ratio = activation.bonus_ratio if isinstance(result, MedicineUseResult) else None
            historical = activation.historical_summary if isinstance(result, MedicineUseResult) else activation.summary
            values["灵宝介入"] = {
                "名称": markdown_literal(activation.name),
                "恢复增幅": recovery_bonus_values(ratio),
                "历史说明": markdown_literal(historical),
            }
    return values


def _number(value: float) -> int | float:
    return int(value) if value == int(value) else round(value, 4)
