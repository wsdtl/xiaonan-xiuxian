"""聊天与灵田页面共用的地形名称和命令。"""

from plugins.xiuxian.game.core.sect_production import SectProductionView


def terrain_name(pool: str) -> str:
    """产出池名还原为地形名。"""

    return str(pool).removeprefix("灵植-").removeprefix("灵矿-")


def terrain_command(view: SectProductionView, pool: str) -> str:
    return f"{view.facility.kind} 选地形 {pool}" if view.started and view.can_collect else ""
