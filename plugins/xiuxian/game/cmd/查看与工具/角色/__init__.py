"""角色二级组件命令。"""

from __future__ import annotations

from launch import logger
from message.md_templates import markdown_literal
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.location import LocationMissingError
from plugins.xiuxian.game.features.chakan_juese import CharacterOverviewError
from plugins.xiuxian.game.features.chuangjian_renwu import (
    CharacterExistsError,
    CreateCharacterFormatError,
    InvalidCreateCharacterError,
)
from plugins.xiuxian.game.features.daolv_peiyang import CompanionCultivationFeatureError

from ...command import GameCommand
from ...companion_page import send_companion_page
from ...character_overview import overview_values
from .md_reply import created_values
from ...message_dispatch import send_player_markdown
from launch.adapter import MessageContext


@GameCommand.command(
    cmd=("创建人物", "创建角色"),
    metadata={
        "scope": "通用",
        "guard_rule": "仅未创建",
        "help": {
            "category": "查看与工具",
            "usage": (
                "创建人物 男",
                "创建人物 女 人族",
                "创建人物 云中鹤 男",
                "创建人物 云中鹤 男 人族",
                "创建人物 随机",
            ),
            "order": 10,

            "text": "每个账号只能创建一个人物;姓名须 2-12 个汉字, 字母或数字,种族可省略(默认人族)"},
    },
)
async def create_character(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    try:
        result = (
            await current_game_services().features.chuangjian_renwu.create_from_text(
                game_user_id,
                message_context.request_id,
                message,
                default_name=message_context.sender_nickname,
            )
        )
    except CreateCharacterFormatError:
        await send_player_markdown({}, exit_key="创建人物-格式错误")
        return
    except InvalidCreateCharacterError as exc:
        from plugins.xiuxian.game.features.chuangjian_renwu import CharacterFailure, CreationUnknown

        failure = exc if isinstance(exc, CharacterFailure) else CreationUnknown()
        if isinstance(failure, CreationUnknown):
            logger.exception("创建人物失败: 用户 {} 请求 {}", game_user_id, message_context.request_id)
        await send_player_markdown(
            {"原因": failure.text()},
            exit_key="创建人物-失败",
        )
        return
    except CharacterExistsError:
        await send_player_markdown({}, exit_key="创建人物-已存在")
        return
    await send_player_markdown(
        created_values(result),
        # 创建成功页只保留 Header 和返回内容，不重复展示命令标题。
        exit_key="创建人物-成功",
    )


@GameCommand.fullmatch(
    cmd=("人物", "角色", "我的存档", "存档"),
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "查看与工具",
            "usage": ("人物", "角色", "我的存档", "存档"),
            "order": 20,

            "text": "只查看,不会改变人物状态"},
    },
)
async def show_character(game_user_id: str) -> None:
    features = current_game_services().features
    try:
        result = await features.chakan_juese.inspect(game_user_id)
    except LocationMissingError:
        await send_player_markdown({}, exit_key="存档-位置缺失")
        return
    except CharacterOverviewError:
        from .failures import ViewUnavailable
        await send_player_markdown(
            {"原因": ViewUnavailable().text()},
            exit_key="人物-失败",
        )
        return
    race = features.zhongzu.find(result.character.race)
    await send_player_markdown(
        overview_values(result, features.weizhi.character_panel(), race_number=race.number if race else ""),
        exit_key="人物",
    )


@GameCommand.fullmatch(
    cmd="道侣存档",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "查看与工具",
            "usage": ("道侣存档",),
            "order": 22,

            "text": "只查看,不会改变人物或道侣状态"},
    },
)
async def show_companion_archive(game_user_id: str) -> None:
    feature = current_game_services().features.daolv_peiyang
    try:
        view = await feature.inspect(game_user_id)
    except CompanionCultivationFeatureError:
        await send_player_markdown({}, exit_key="道侣存档-未同行")
        return
    if not await send_companion_page(
        game_user_id,
        view.definition.companion_id,
        archive=view,
    ):
        await send_player_markdown({}, exit_key="道侣存档-未同行")


__all__ = []
