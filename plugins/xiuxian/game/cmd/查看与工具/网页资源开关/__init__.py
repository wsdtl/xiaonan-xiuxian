"""网页资源开关：公开/关闭网页对玩家数据的读取。"""

from __future__ import annotations

from launch.paths import public_url

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.wangye import VisibilityError
from plugins.xiuxian.game.web.pages import public_page_url

from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from launch.adapter import MessageContext


async def _set_web_public(
    game_user_id: str, request_id: str, enabled: bool
) -> None:
    feature = current_game_services().features.wangye
    try:
        committed = await feature.set_public(game_user_id, request_id, enabled)
    except VisibilityError as exc:
        await send_player_markdown(
            {
                "操作公开": enabled,
                "未建档": exc.reason == "未建档",
                "状态变化": exc.reason == "状态变化",
                "请求冲突": exc.reason == "请求冲突",
            },
            exit_key="网页工具-开关失败",
        )
        return
    await send_player_markdown(
        {"已公开": committed},
        exit_key="网页工具-开关成功",
    )


@GameCommand.fullmatch(
    cmd="网页资源公开",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "查看与工具",
            "usage": ("网页资源公开",),
            "order": 82,
        
            "text": "只改一个开关,不动任何资产"},
    },
    allow_long=True,
)
async def web_public_on(
    game_user_id: str, message_context: MessageContext
) -> None:
    await _set_web_public(
        game_user_id, message_context.request_id, True
    )


@GameCommand.fullmatch(
    cmd="网页资源关闭",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "查看与工具",
            "usage": ("网页资源关闭",),
            "order": 83,
        
            "text": "只改一个开关,不动任何资产"},
    },
    allow_long=True,
)
async def web_public_off(
    game_user_id: str, message_context: MessageContext
) -> None:
    await _set_web_public(
        game_user_id, message_context.request_id, False
    )


@GameCommand.fullmatch(
    cmd="网页工具",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "查看与工具",
            "usage": ("网页工具",),
            "order": 84,
        
            "text": "只读;开关由网页资源公开/关闭修改"},
    },
    allow_long=True,
)
async def web_tools(game_user_id: str) -> None:
    feature = current_game_services().features.wangye
    enabled = await feature.is_public(game_user_id)
    await send_player_markdown(
        {
            "已公开": enabled,
            "百科链接": public_page_url("baike"),
            "说明帮助链接": public_url("static/tool/info/index.html"),
            "装配台链接": public_page_url("assembly"),
            "灵宝谱链接": public_page_url("lingbao"),
            "演阵台链接": public_page_url("lianzhen"),
            "万珍殿链接": public_page_url("wanzhen"),
            "灵田链接": public_page_url("lingtian"),
            "补天链接": public_page_url("butian"),
            "铜雀台链接": public_page_url("tongquetai"),
            "货架链接": public_page_url("jiaoyi"),
        },
        exit_key="网页工具-页面",
    )


__all__ = []
