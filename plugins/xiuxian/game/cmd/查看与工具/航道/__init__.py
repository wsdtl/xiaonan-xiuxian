"""观星: 查看晓楠星当前航道与全局环境。"""

from __future__ import annotations

from datetime import datetime, timezone

from plugins.xiuxian.game.app import current_game_services

from ...command import GameCommand
from ...message_dispatch import send_player_markdown

_EFFECT_LABELS = {
    "修炼效率": "修炼效率",
    "采集效率": "采集效率",
    "灵气浓度": "灵气浓度",
}


@GameCommand.command(
    cmd="观星",
    metadata={
        "scope": "通用",
        "guard_rule": "始终可用",
        "help": {
            "category": "查看与工具",
            "usage": ("观星",),
            "order": 13,
            "text": "查看当前航道, 全局影响与下一航段.",
        },
    },
)
async def observe_astral(game_user_id: str, message: str) -> None:
    now = datetime.now(timezone.utc)
    state = current_game_services().features.ditu.astral(now)
    effects = tuple(
        (name, float(state.phase.effects.get(name, 1.0)))
        for name in _EFFECT_LABELS
        if name in state.phase.effects
    )
    lines = tuple(
        f"{_EFFECT_LABELS[name]}: x{value:.2f} ({(value - 1) * 100:+.0f}%)"
        for name, value in effects
    )
    await send_player_markdown(
        {
            "航段名称": state.phase.name,
            "环境说明": state.phase.description,
            "影响行": "\n".join(lines) if lines else "无额外影响.",
            "剩余时间": _duration((state.ends_at - now).total_seconds()),
            "下一航段": state.next_phase.name,
            "下一到达": _duration((state.next_starts_at - now).total_seconds()),
        },
        exit_key="观星",
    )


def _duration(seconds: float) -> str:
    total = max(0, int(seconds))
    days, rest = divmod(total, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, _ = divmod(rest, 60)
    if days:
        return f"{days}天{hours}小时"
    if hours:
        return f"{hours}小时{minutes}分"
    if minutes:
        return f"{minutes}分"
    return "不足1分"


__all__ = []
