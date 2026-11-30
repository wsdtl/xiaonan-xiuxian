"""装配台只提供整套方案入口、导入和清单公开开关。"""


from launch import logger
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.zhuangpei import AssemblyCodeError, ZhuangpeiFeatureError
from launch.adapter import MessageContext
from plugins.xiuxian.game.web.pages import public_page_url
from message import SendAction

from ...command import GameCommand
from .md_reply import scheme_values
from .site import router
from ...actions import navigation_button_label
from ...message_dispatch import send_player_markdown


@GameCommand.fullmatch(
    cmd="装配台",
    metadata={
        "scope": "通用",
        "guard_rule": "始终可用",
        "help": {
            "category": "查看与工具",
            "usage": ("装配台",),
            "order": 70,
        
            "text": "只读"},
    },
)
async def assembly() -> None:
    await send_player_markdown(
        {"装配台入口": (SendAction("assembly.open", navigation_button_label("装配台"), public_page_url("assembly"), behavior="link"),)},
        exit_key="装配台-页面",
        use_exit_fallback=True,
    )


@GameCommand.fullmatch(
    cmd="我的装配",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "查看与工具",
            "usage": ("我的装配",),
            "order": 71,
        
            "text": "只读"},
    },
)
async def my_assembly(game_user_id: str) -> None:
    feature = current_game_services().features.zhuangpei
    try:
        await send_player_markdown(
            scheme_values(await feature.current(game_user_id)),
            exit_key="我的装配-页面",
        )
    except ZhuangpeiFeatureError as exc:
        if exc.reason != "未创建":
            logger.exception("装配读取失败: 用户 {}", game_user_id)
        from plugins.xiuxian.game.features.zhuangpei.failures import NotCreated, ReadUnknown
        await send_player_markdown(
            {"原因": (NotCreated() if exc.reason == "未创建" else ReadUnknown()).text()},
            exit_key="我的装配-失败",
        )


@GameCommand.command(
    cmd="导入装配",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "查看与工具",
            "usage": ("导入装配 装配码",),
            "order": 72,
        
            "text": "按道藏持有内容和品级替换整套装配,空槽清除原装配,同一请求编号绑定同一份装配码"},
    },
)
async def import_assembly(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.zhuangpei
    try:
        value = await feature.import_from_text(
            game_user_id, message_context.request_id, message
        )
        await send_player_markdown(
            scheme_values(value),
            exit_key="导入装配-成功",
        )
    except ZhuangpeiFeatureError as exc:
        from plugins.xiuxian.game.features.zhuangpei.failures import AssemblyRequestConflict, CodeInvalid, EntryInvalid, ImportFormat, ImportUnknown

        if isinstance(exc, AssemblyCodeError):
            failure = CodeInvalid()
        elif exc.reason == "格式错误":
            failure = ImportFormat()
        elif exc.reason == "请求冲突":
            failure = AssemblyRequestConflict()
        elif exc.reason == "条目无效":
            failure = EntryInvalid()
        else:
            logger.exception("装配导入失败: 用户 {} 请求 {}", game_user_id, message_context.request_id)
            failure = ImportUnknown()
        await send_player_markdown(
            {"原因": failure.text()},
            exit_key="导入装配-失败",
        )


__all__ = ["router"]
