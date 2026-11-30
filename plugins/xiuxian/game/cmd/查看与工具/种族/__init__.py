"""种族图鉴二级组件命令。"""

from __future__ import annotations

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.web.pages import public_page_url
from message import SendAction
from message.md_templates import markdown_literal

from ...actions import navigation_button_label, pagination_actions
from ...command import GameCommand
from ...message_dispatch import send_player_markdown


@GameCommand.command(
    cmd="种族",
    metadata={
        "scope": "通用",
        "guard_rule": "始终可用",
        "help": {
            "category": "查看与工具",
            "usage": ("种族", "种族 龙族", "种族 页码", "种族 编号", "种族 名字"),
            "order": 23,
        
            "text": "只读查询,不改变人物, 战斗或世界状态"},
    },
)
async def browse_races(message: str) -> None:
    query = " ".join(str(message or "").split())
    feature = current_game_services().features.zhongzu
    if not query or (query.isdecimal() and len(query) <= 2):
        overview = feature.overview()
        index = int(query or "1")
        total = len(overview.pages)
        if query and not 1 <= index <= total:
            await send_player_markdown({"总页数": total}, exit_key="种族-页码错误")
            return

        page = overview.pages[index - 1] if total else None
        rows = []
        if page is not None:
            width = max(len(race.name) for race in page.races)
            for start in range(0, len(page.races), 3):
                rows.append({"种族列表": [
                    {
                        "名称": markdown_literal(race.name),
                        "种族编号": race.number,
                        "有前项": offset > 0,
                        "对齐空格": "　" * (width - len(race.name)),
                    }
                    for offset, race in enumerate(page.races[start:start + 3])
                ]})
        await send_player_markdown(
            {
                "编号区间": {
                    "首编号": page.races[0].number,
                    "末编号": page.races[-1].number if len(page.races) > 1 else "",
                } if page else None,
                "首页": index == 1,
                "分页": total > 1,
                "当前页": index,
                "总页数": total,
                "种族数量": overview.total,
                "种族行": rows,
            },
            exit_key="种族-总览",
            actions=pagination_actions("zhongzu", "种族", index, total, style="secondary"),
            use_exit_fallback=True,
        )
        return

    race = feature.find(query)
    if race is None:
        await send_player_markdown({}, exit_key="种族-未找到")
        return
    url = public_page_url("baike")
    await send_player_markdown(
        {"名称": markdown_literal(race.name), "寿元系数": f"{race.lifespan:g}"},
        exit_key="种族-详情",
        actions=(SendAction("baike.open", navigation_button_label("百科"), f"{url}?q={race.number}", behavior="link"),),
        use_exit_fallback=True,
    )



__all__ = []
