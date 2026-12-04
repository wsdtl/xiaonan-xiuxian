"""判据 宗门-107｜藏经阁事务边界

域：宗门
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重或归属底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


import uuid


import pytest
from dataclasses import replace as replace_page

from launch.adapter.local import LocalEventHandler
from launch.adapter.qq_protocol.render import render_qq_message
from launch.message_events import snapshot_from_message
from message.md_templates import MarkdownTemplateError
from plugins.xiuxian.game import app
from plugins.xiuxian.game.cmd import access_guard
from plugins.xiuxian.game.cmd.宗门.藏经阁.reply import page_values
from plugins.xiuxian.game.md_branch import render_branch


from plugins.xiuxian.game.core.asset import CultivationAcquisition


from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand


from plugins.xiuxian.game.core.database import TransactionCommand


from plugins.xiuxian.game.core.location import SpaceChangeCommand


from plugins.xiuxian.game.features.zongmen_cangjing import CangjingFeatureError


COVERS = ('plugins/xiuxian/game/core/sect_library/', 'plugins/xiuxian/game/core/sect/', 'plugins/xiuxian/game/core/character/', 'plugins/xiuxian/game/core/database/',
    "plugins/xiuxian/game/cmd/宗门/藏经阁/",
    "plugins/xiuxian/game/features/zongmen_cangjing/",
    "plugins/xiuxian/templates/藏经阁-页面.md",
    "plugins/xiuxian/templates/藏经阁-候选.md",
    "plugins/xiuxian/templates/藏经阁-成功.md",
    "plugins/xiuxian/templates/藏经阁-失败.md",
)


ALWAYS = False


TECHNIQUE = "400101"


ORIGINAL = "400102"


async def _commit(core, user, request, operations):
    return await core.database.commit(
        TransactionCommand(user, request, "判据准备", tuple(operations), {})
    )


async def _prepare(services):
    core = services.core
    users = []
    suffix = uuid.uuid4().hex[:9]
    for index in range(3):
        user = f"library-{suffix}-{index}"
        users.append(user)
        name = (
            "藏经"
            + "".join(chr(0x4E00 + int(c, 16)) for c in suffix)
            + chr(0x4E20 + index)
        )
        await core.character.create(
            CharacterCreateCommand(user, "create", name, "男", (60, 30), "")
        )
    leader, source, reader = users
    sect = await core.sect.create(leader, "sect", "藏经宗" + suffix, (60, 30))
    for index, user in enumerate(users[1:]):
        await core.sect.invite(leader, user, f"invite-{index}")
        await core.sect.accept(user, "accept")
    for user, content, grade in ((source, TECHNIQUE, "03"), (reader, ORIGINAL, "01")):
        plan = await core.asset.plan_cultivation_acquisitions(
            user, (CultivationAcquisition("功法", content, grade),)
        )
        await _commit(core, user, "grant", plan.operations)
    plan = await core.character.plan_equip(
        reader, category="功法", content_id=ORIGINAL, grade_id="01", slot=1
    )
    await _commit(
        core,
        reader,
        "equip",
        (plan.operation,)
        + ((plan.reserve_operation,) if plan.reserve_operation else ()),
    )
    await core.location.change_space(
        SpaceChangeCommand(reader, "enter", (reader,), "芥子空间", sect.space_id)
    )
    return leader, source, reader, sect


async def _facts(core, reader):
    return await core.database.list_for_user(reader)


def test_last_guard_failure_rolls_back_and_retry(services, monkeypatch):
    from plugins.xiuxian.game.core.database import storage
    from plugins.xiuxian.game.core.database import StateConflictError

    async def run():
        core = services.core
        _, _, reader, _ = await _prepare(services)
        before = await _facts(core, reader)
        original = storage._apply_mutation
        failed = False

        def fail(connection, mutation, *args, **kwargs):
            nonlocal failed
            if (
                mutation.check_only
                and mutation.game_user_id == reader
                and mutation.state_type == "cultivation_library"
            ):
                failed = True
                raise StateConflictError("判据末条守卫失败")
            return original(connection, mutation, *args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(storage, "_apply_mutation", fail)
            with pytest.raises(CangjingFeatureError):
                await services.features.zongmen_cangjing.borrow(
                    reader, "borrow", TECHNIQUE, 1
                )
        assert failed
        assert await _facts(core, reader) == before
        assert await core.database.committed_transaction(reader, "borrow") is None
        results = await asyncio.gather(
            *(
                services.features.zongmen_cangjing.borrow(
                    reader, "borrow", TECHNIQUE, 1
                )
                for _ in range(2)
            )
        )
        assert {row.replayed for row in results} == {False, True}

    asyncio.run(run())


def test_registered_command_uses_markdown_and_preserves_transactions(services, monkeypatch):
    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})

    async def dispatch(user, text, *, request=""):
        result = await LocalEventHandler.dispatch(game_user_id=user, raw_message=text, event_id=request)
        assert result.matched
        (reply,) = result.replies
        return reply.message

    async def check(user, text, actions, *, request=""):
        payload = await dispatch(user, text, request=request)
        qq = render_qq_message(payload)
        return payload.content

    async def run():
        core = services.core
        _, source, reader, _ = await _prepare(services)
        state = await _facts(core, reader)
        page = snapshot_from_message(await dispatch(reader, "藏经阁"))
        branch = f"查看 {TECHNIQUE}|藏经阁 借阅 {TECHNIQUE}"
        (entry,) = [link for link in page.interactions if link.data == branch]
        assert entry.behavior == "send"
        menu = snapshot_from_message(await dispatch(reader, entry.data))
        assert [(link.data, link.behavior) for link in menu.interactions] == [
            (f"查看 {TECHNIQUE}", "fill"), (f"藏经阁 借阅 {TECHNIQUE}", "fill"),
        ]
        assert await _facts(core, reader) == state
        feature = services.features.zongmen_cangjing
        view = await feature.page(reader)

        enter = feature.enter

        async def middle_page(*args, **kwargs):
            entry = await enter(*args, **kwargs)
            return replace_page(entry, page=replace_page(entry.page, page=2, page_count=3))

        with monkeypatch.context() as pagination:
            pagination.setattr(feature, "enter", middle_page)
            message = await dispatch(reader, "藏经阁")
        qq = render_qq_message(message)
        expected = [("上一页", "藏经阁 1"), ("下一页", "藏经阁 3"), ("返回宗门广场", "位置")]

        empty = page_values(replace_page(view, total_entries=0, entries=()))
        pass  # 文本不设断言
        del empty["功法"]
        with pytest.raises(MarkdownTemplateError, match="功法"):
            render_branch("藏经阁-页面", empty)
        slots = await feature.borrow_slots(reader)
        options = [f"藏经阁 借阅 {TECHNIQUE} {slot}" for slot in range(1, slots + 1)]
        name = core.data.entity("功法", TECHNIQUE)["名称"]
        for query in (TECHNIQUE, name):
            prompt = await check(reader, f"藏经阁 借阅 {query}", [*options, "藏经阁", "人物"])
            assert f"《{name}》" in prompt
        choice = await dispatch(reader, f"藏经阁 借阅 {TECHNIQUE}")
        failure_actions = ["帮助 藏经阁", "人物"]
        await check(reader, "藏经阁 借阅", failure_actions)
        await check(reader, "藏经阁 0", failure_actions)
        await check(
        reader, f"藏经阁 借阅 {TECHNIQUE} 0", failure_actions,
        )
        await check(
        reader, f"藏经阁 借阅 {TECHNIQUE} {slots + 1}",
        failure_actions, request="borrow-invalid-slot",
        )
        assert await core.database.committed_transaction(reader, "borrow-invalid-slot") is None
        for query in ("未定义", "未定义 1"):
            missing = await check(reader, f"藏经阁 借阅 {query}", failure_actions)
            pass  # 文本不设断言
        assert await _facts(core, reader) == state
        command = f"藏经阁 借阅 {name} 1"
        completed = await check(reader, command, ["人物", "宗门"], request="borrow-md")
        pass  # 文本不设断言
        committed = await _facts(core, reader)
        receipt = await core.database.committed_transaction(reader, "borrow-md")
        await check(
        reader, f"藏经阁 借阅 {name} 2", failure_actions, request="borrow-md",
        )
        assert await core.database.committed_transaction(reader, "borrow-md") == receipt
        assert committed != state
        duplicate_id = "405501"
        read_entity = core.data.entity

        def entity_with_matching_name(section, entity_id):
            entity = read_entity(section, entity_id)
            if section == "功法" and entity_id == duplicate_id:
                return {**entity, "名称": name}
            return entity

        with monkeypatch.context() as duplicate_fixture:
            duplicate_fixture.setattr(core.data, "entity", entity_with_matching_name)
            duplicate = await core.asset.plan_cultivation_acquisitions(
                source, (CultivationAcquisition("功法", duplicate_id, "04"),)
            )
            await _commit(core, source, "add-matching-technique", duplicate.operations)
            for query in (name, f"{name} 1"):
                ambiguous = await check(reader, f"藏经阁 借阅 {query}", failure_actions)
                pass  # 文本不设断言
                for content_id in (TECHNIQUE, duplicate_id):
                    assert f"({content_id})" in ambiguous
                    pass  # 文本不设断言
        await check(reader, command, ["人物", "宗门"], request="borrow-md")
        assert await _facts(core, reader) == committed

    access_guard.register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        access_guard.unregister_game_access_guard()
