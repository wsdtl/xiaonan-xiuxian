"""判据 查看-007｜存档面板

域：查看
规则来源：人物/道侣存档的消息面板
判什么：道侣存档的最终属性与资源合并，六项直接列出；不是只列攻击/防御/速度。
不判什么：不判头像、不判其他面板字段。
覆盖：见 COVERS。
反例：存档没有头像，或最终属性被拆成基础值+成长让玩家自己加。
"""
from game.cmd.character_overview import companion
from game.features.weizhi import CompanionView
from message.render import render_local_message

COVERS = (
    "game/cmd/character_overview.py",
    "game/cmd/companion_page.py",
    "static/avatars/companion/",
)
ALWAYS = False


def test_companion_save_panel_has_avatar_and_final_attributes() -> None:
    view = CompanionView(
        companion_id="500002",
        name="丽雅",
        realm_name="炼气",
        level=1,
        experience=0,
        attributes={
            "血气上限": 94,
            "神魂上限": 94,
            "精神上限": 76,
            "攻击": 9,
            "防御": 3,
            "速度": 110,
        },
        resources={"血气": 94, "神魂": 94, "精神": 76},
        weapon_name="雨弦",
        weapon_level=1,
        race="精灵族",
        weapon_attack=20,
    )
    rendered = render_local_message(companion(view, "game.role"))
    content = str(getattr(rendered, "content", ""))
    assert "最终属性" in content
    assert "意境" in content
    assert "**资源**" not in content, "最终属性与资源栏应合并"
    for name in ("血气", "神魂", "精神", "攻击", "防御", "速度"):
        assert name in content
    assert "攻击: 29" in content, "最终攻击没有把武器攻击算进去"
