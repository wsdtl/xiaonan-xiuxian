"""将命令注册表投影为帮助页面及导航动作。"""

from collections.abc import Mapping

from launch.paths import public_url
from message import ActionCall
from message.md_templates import markdown_literal
from plugins.xiuxian.game.cmd.help_registry import CommandHelpEntry, help_registry

from ...message_dispatch import send_player_markdown


def _link(label: str, command: str) -> dict[str, str]:
    return {"名称": markdown_literal(label), "命令": command}


def _newcomer_guide() -> list[dict[str, object]]:
    """帮助首页的「新手路线」：固定五步，纯展示，不读玩家状态。"""
    return [
        {"步骤": 1, "说明": markdown_literal("先闭关一轮，恢复状态、增长修为、感悟功法"), "命令": "闭关"},
        {"步骤": 2, "说明": markdown_literal("把感悟到的功法装进构筑（装配台），决定战斗方式"), "命令": "装配台"},
        {"步骤": 3, "说明": markdown_literal("去山野探险，遭遇灵兽与修士，赚灵石、武器经验与战利品"), "命令": "探险"},
        {"步骤": 4, "说明": markdown_literal("每五级可突破，提升境界与等级上限"), "命令": "突破"},
        {"步骤": 5, "说明": markdown_literal("与道侣结交、加入宗门，解锁炼制与宗门循环"), "命令": "道侣"},
    ]


def _detail(entry: CommandHelpEntry, aliases: Mapping[str, str]) -> dict[str, object]:
    examples = []
    for usage in entry.spec.usage:
        if usage == entry.command:
            continue
        head, *args = usage.split()
        shown = " ".join((head, *(aliases.get(arg, arg) for arg in args)))
        examples.append(_link(shown, shown))
    return {
        "说明": entry.spec.text,
        "用法列表": examples,
        "别名列表": [
            {"名称": markdown_literal(alias), "有前项": index > 0}
            for index, alias in enumerate(entry.aliases)
        ],
    }


async def send_help(
    query: str, *, nav: str = "帮助", aliases: Mapping[str, str] | None = None,
) -> None:
    normalized = " ".join(str(query or "").split())
    categories = help_registry.categories()
    values = {
        "首页": None, "分类页": None, "详情": None, "未找到": None, "导航": nav,
        "可介绍": False, "可回首页": False, "可发送": False, "可预填": False, "可返回分类": False,
    }
    calls: dict[str, ActionCall] = {}
    if not normalized:
        values["首页"] = {
            "新手路线": _newcomer_guide(),
            "分类列表": [
                _link(f"{category} {len(help_registry.in_category(category))}", f"{nav} {category}")
                for category in categories
            ],
        }
        values["可介绍"] = True
        calls["help.intro"] = ActionCall(
            "help-info", public_url("info"), behavior="link", style="primary",
        )
    elif normalized in categories:
        entries = help_registry.in_category(normalized)
        values["分类页"] = {
            "分类": markdown_literal(normalized),
            "导航": markdown_literal(nav),
            "命令数": len(entries),
            "命令列表": [
                _link(entry.command, f"{nav} 命令 {entry.command}" if entry.command in categories else f"{nav} {entry.command}")
                for entry in entries
            ],
        }
        values["可回首页"] = True
        calls["help.home"] = ActionCall("help.home", nav, style="secondary")
    elif entry := help_registry.find(normalized.removeprefix("命令 ")):
        values["详情"] = _detail(entry, aliases or {})
        if entry.command in entry.spec.usage:
            values["可发送"] = True
            calls["help.execute"] = ActionCall("help.execute", entry.command, style="primary")
        else:
            values["可预填"] = True
            calls["help.fill"] = ActionCall(
                "help.fill", f"{entry.command} ", behavior="fill", style="secondary",
            )
        values["可返回分类"] = True
        calls["help.category"] = ActionCall(
            "help.category", f"{nav} {entry.spec.category}", style="secondary",
        )
    else:
        values["未找到"] = {
            "查询": markdown_literal(normalized),
            "分类列表": [_link(category, f"{nav} {category}") for category in categories],
        }
        values["可回首页"] = True
        calls["help.home"] = ActionCall("help.home", nav, style="secondary")
    await send_player_markdown(values, exit_key="帮助-页面", calls=calls, use_exit_fallback=True)
