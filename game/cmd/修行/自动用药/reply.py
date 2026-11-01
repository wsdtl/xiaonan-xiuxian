"""自动用药命令回复构造。"""

from __future__ import annotations

from ...actions import CommandAction
from ...presentation import error_document

from game.features.fudan import MedicineFeature, AutoMedicineResult

from typing import Sequence

from message import DocumentMessage, M


def setting(feature: MedicineFeature, result: AutoMedicineResult) -> DocumentMessage:
    status = feature.copy("自动用药", "开启" if result.enabled else "关闭")
    title = f"{feature.copy('自动用药', '标题')}：{status}"
    return M.document().section(title, icon="game.seed").build()


def error(
    feature: MedicineFeature, message: str, actions: Sequence[CommandAction] = ()
) -> DocumentMessage:
    """失败回执：标题与状态词都取自展示数据集，动作由玩法层给。"""

    return error_document(
        feature.copy("自动用药", "标题"),
        "game.pin_doc",
        feature.copy("自动用药", "失败"),
        message,
        tone="danger",
        actions=actions,
        hint=feature.copy("错误", "格式"),
    )


__all__ = ["error", "setting"]
