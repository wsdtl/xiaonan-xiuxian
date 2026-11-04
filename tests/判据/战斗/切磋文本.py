"""判据 迁移-032｜切磋文本

域：战斗
规则来源：当前代码行为与该领域测试
判什么：切磋组件的文本、撤回与战报可见性边界。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：切磋文本规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import asyncio

import pytest

from game.core.location.contracts import LocationMoveCommand
from game.features.chuangjian_renwu.contracts import CreateCharacterRequest
from game.features.qiecuo import DuelError, DuelStartCommand


def _create(services, uid: str, name: str) -> None:
    asyncio.run(
        services.features.chuangjian_renwu.create(
            CreateCharacterRequest(uid, "创建:" + uid, name, "男")
        )
    )


def test_duel_self_target_is_rejected_by_name(services) -> None:
    _create(services, "P:决甲", "决甲")
    with pytest.raises(DuelError, match="不能和自己切磋"):
        asyncio.run(services.features.qiecuo.resolve_target("P:决甲", "决甲"))


def test_duel_challenge_has_accept_and_reject_buttons(services) -> None:
    _create(services, "P:决甲B", "决甲B")
    _create(services, "P:决乙B", "决乙B")
    feature = services.features.qiecuo
    target = asyncio.run(feature.resolve_target("P:决甲B", "决乙B"))
    value = asyncio.run(
        feature.start(
            DuelStartCommand(
                "P:决甲B", target, "决-" + __import__("uuid").uuid4().hex[:8]
            )
        )
    )
    from game.cmd.战斗.切磋.reply import challenge

    message = challenge(feature, value, "决乙B", value.target_leader_user_id, "决甲B")
    assert [action.label for action in message.document.actions] == [
        "接受切磋",
        "拒绝切磋",
        "撤回切磋",
    ]


def test_duel_withdraw_clears_both_sides(services) -> None:
    _create(services, "P:决甲C", "决甲C")
    _create(services, "P:决乙C", "决乙C")
    feature = services.features.qiecuo
    target = asyncio.run(feature.resolve_target("P:决甲C", "决乙C"))
    asyncio.run(
        feature.start(
            DuelStartCommand(
                "P:决甲C", target, "决-" + __import__("uuid").uuid4().hex[:8]
            )
        )
    )
    asyncio.run(feature.withdraw("P:决甲C", "撤回-" + __import__("uuid").uuid4().hex[:8]))
    with pytest.raises(DuelError, match="没有待处理"):
        asyncio.run(feature.accept("P:决乙C", "接受-" + __import__("uuid").uuid4().hex[:8]))


def test_duel_group_target_is_accepted_by_its_leader(services) -> None:
    _create(services, "P:队甲D", "队甲D")
    _create(services, "P:队乙D", "队乙D")
    _create(services, "P:挑战D", "挑战D")
    team = services.core.team
    asyncio.run(team.invite("P:队甲D", "P:队乙D", "队邀请D"))
    asyncio.run(team.accept("P:队乙D", "队接受D"))
    feature = services.features.qiecuo
    target = asyncio.run(feature.resolve_target("P:挑战D", "队乙D"))
    challenge = asyncio.run(
        feature.start(DuelStartCommand("P:挑战D", target, "决-组队D"))
    )
    assert challenge.target_user_id == "P:队乙D"
    assert challenge.target_leader_user_id == "P:队甲D"
    with pytest.raises(DuelError, match="没有待处理|队长"):
        asyncio.run(feature.accept("P:队乙D", "队员接受D"))
    from game.cmd.战斗.切磋.reply import challenge as challenge_reply
    from message.renderers.plain_text import render_plain_text

    rendered = render_plain_text(
        challenge_reply(feature, challenge, "队乙D", "队甲D", "挑战D").document
    )
    assert "接受者" in rendered
    assert "队甲D" in rendered
    assert "请由队甲D接受或拒绝" in rendered
    result = asyncio.run(feature.accept("P:队甲D", "队长接受D"))
    assert result.events > 0
    assert result.replayed is False


def test_duel_any_location_is_allowed(services) -> None:
    _create(services, "P:异地甲", "异地甲")
    _create(services, "P:异地乙", "异地乙")
    location = services.core.location
    origin = asyncio.run(location.current("P:异地乙"))
    asyncio.run(
        location.move(
            LocationMoveCommand("P:异地乙", "移去异地", origin.xy, (51, 35))
        )
    )
    feature = services.features.qiecuo
    target = asyncio.run(feature.resolve_target("P:异地甲", "异地乙"))
    challenge = asyncio.run(
        feature.start(DuelStartCommand("P:异地甲", target, "决-异地"))
    )
    assert challenge.target_user_id == "P:异地乙"
    assert challenge.target_leader_user_id == "P:异地乙"


def test_duel_retries_replay_start_reject_withdraw_and_accept(services) -> None:
    _create(services, "P:重试甲", "重试甲")
    _create(services, "P:重试乙", "重试乙")
    feature = services.features.qiecuo
    target = asyncio.run(feature.resolve_target("P:重试甲", "重试乙"))

    withdrawn = asyncio.run(
        feature.start(DuelStartCommand("P:重试甲", target, "决-重试撤回"))
    )
    first = asyncio.run(feature.withdraw("P:重试甲", "撤回请求"))
    second = asyncio.run(feature.withdraw("P:重试甲", "撤回请求"))
    assert first.challenge_id == withdrawn.challenge_id
    assert second.replayed is True

    asyncio.run(
        feature.start(DuelStartCommand("P:重试甲", target, "决-重试拒绝"))
    )
    asyncio.run(feature.reject("P:重试乙", "拒绝请求"))
    asyncio.run(feature.reject("P:重试乙", "拒绝请求"))

    asyncio.run(
        feature.start(DuelStartCommand("P:重试甲", target, "决-重试接受"))
    )
    first_result = asyncio.run(feature.accept("P:重试乙", "接受请求"))
    second_result = asyncio.run(feature.accept("P:重试乙", "接受请求"))
    assert first_result.replayed is False
    assert second_result.replayed is True
    with pytest.raises(DuelError, match="已经结束"):
        asyncio.run(
            feature.start(
                DuelStartCommand("P:重试甲", target, "决-重试接受")
            )
        )


def test_duel_report_is_visible_to_both_sides(services) -> None:
    _create(services, "P:决甲D", "决甲D")
    _create(services, "P:决乙D", "决乙D")
    feature = services.features.qiecuo
    target = asyncio.run(feature.resolve_target("P:决甲D", "决乙D"))
    asyncio.run(
        feature.start(
            DuelStartCommand(
                "P:决甲D", target, "决-" + __import__("uuid").uuid4().hex[:8]
            )
        )
    )
    value = asyncio.run(
        feature.accept("P:决乙D", "接受-" + __import__("uuid").uuid4().hex[:8])
    )
    assert value.events > 0
    for user_id in ("P:决甲D", "P:决乙D"):
        sections = asyncio.run(services.features.zhanbao.my_report_sections(user_id))
        assert sections.personal or sections.team

COVERS = (
    "game/cmd/",
    "game/core/location/",
    "game/features/chuangjian_renwu/",
    "game/features/qiecuo/",
    "message/",
)
ALWAYS = False
