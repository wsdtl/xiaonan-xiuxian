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


from game.core.asset import CultivationAcquisition


from game.core.character.contracts import CharacterCreateCommand


from game.core.database import TransactionCommand


from game.core.location import SpaceChangeCommand


from game.features.zongmen_cangjing import CangjingFeatureError


COVERS = ('game/core/sect_library/', 'game/core/sect/', 'game/core/character/', 'game/core/database/')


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
    from game.core.database import storage
    from game.core.database import StateConflictError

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
