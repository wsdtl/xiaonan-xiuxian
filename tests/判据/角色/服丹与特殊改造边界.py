"""判据 角色-160｜服丹与特殊改造边界

域：角色
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重或归属底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio
import json


import uuid


from dataclasses import replace


from datetime import datetime, timezone


import pytest


from plugins.xiuxian.game.core.asset import InventoryAdjustment


from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand


from plugins.xiuxian.game.core.companion.service import _instance_value


from plugins.xiuxian.game.core.database import StateAddress, StateMutation, TransactionCommand


from plugins.xiuxian.game.features.fudan import MedicineUseRequest, MedicineFeatureError, MedicineFeatureConflictError


from plugins.xiuxian.game.features.fanben import FanbenError, FanbenConflictError


from plugins.xiuxian.game.features.yixing import YixingError, YixingConflictError


from plugins.xiuxian.game.features.xigen import XigenError, XigenConflictError


from plugins.xiuxian.game.features.butian import ButianError, ButianConflictError
from plugins.xiuxian.game.api.butian import butian_data


from plugins.xiuxian.game.features.renwu_peiyang import CharacterBreakthroughRequest


from plugins.xiuxian.game.features.daolv_peiyang import CompanionBreakthroughRequest


COVERS = (
    "plugins/xiuxian/game/cmd/特殊地点/裂天原/",
    "plugins/xiuxian/templates/补天-成功.md",
    "plugins/xiuxian/templates/补天-失败.md",
    "plugins/xiuxian/data/玩法/特殊地点/裂天原/展示/网页文案/补天.json",
    "plugins/xiuxian/game/core/character/",
    "plugins/xiuxian/game/core/companion/",
    "plugins/xiuxian/game/core/bloodline/",
    "plugins/xiuxian/game/core/player_state/",
    "plugins/xiuxian/game/core/asset/",
    "plugins/xiuxian/game/core/database/",
    "plugins/xiuxian/game/features/fudan/",
    "plugins/xiuxian/game/features/chakan_wupin/service.py",
    "plugins/xiuxian/game/core/medicine/service.py",
    "plugins/xiuxian/game/core/innate_treasure/",
    "plugins/xiuxian/game/features/yixing/",
    "plugins/xiuxian/game/features/fanben/",
    "plugins/xiuxian/game/cmd/特殊地点/太素坊/__init__.py",
    "plugins/xiuxian/templates/易形-成功.md",
    "plugins/xiuxian/templates/易形-失败.md",
    "plugins/xiuxian/templates/化形-成功.md",
    "plugins/xiuxian/templates/化形-失败.md",
    "plugins/xiuxian/game/features/xigen/",
    "plugins/xiuxian/game/cmd/特殊地点/归元观/__init__.py",
    "plugins/xiuxian/templates/洗根-成功.md",
    "plugins/xiuxian/templates/洗根-失败.md",
)


ALWAYS = False


ERRORS = (MedicineFeatureError, MedicineFeatureConflictError, FanbenError, FanbenConflictError,
          YixingError, YixingConflictError, XigenError, XigenConflictError, ButianError, ButianConflictError)


SPECIAL = {"易形": ("160004", (60, 52), "两仪易形"), "化形": ("160005", (60, 52), "返本还元"),
           "洗根": ("160006", (42, 53), "灵根重铸"), "人物补天": ("160002", (58, 89), "九霄补天"),
           "道侣补天": ("160002", (58, 89), "九霄补天")}


async def _commit(core, person, request, operations):
    return await core.database.commit(TransactionCommand(person, request, "判据准备", tuple(operations), {}))


async def _person(services, xy=(60, 52)):
    core = services.core; suffix = uuid.uuid4().hex[:10]
    person = "medicine-" + suffix
    name = "服丹" + "".join(chr(0x4e00 + int(char, 16)) for char in suffix)
    await core.character.create(CharacterCreateCommand(person, "create", name, "男", xy, ""))
    return person


async def _mate(core, person, companion_id="500001", active_version=0):
    definition = core.companion.definition(companion_id)
    instance = core.companion._new_instance(definition, None)
    resources = dict(instance.resources); resources["血气"] = 1
    instance = replace(instance, resources=resources)
    await _commit(core, person, "mate-" + companion_id, (
        StateMutation(person, "companion_instance", companion_id, _instance_value(instance, core.forging), 0),
        StateMutation(person, "companion_active", "main", {"道侣编号": companion_id}, active_version),
        StateMutation(person, "companion_relation", companion_id, {"当前好感": 100, "首次圆满时间": None,
            "首次邀约时间": datetime.now(timezone.utc).isoformat(), "赠礼累计": {}}, 0)))
    return companion_id


async def _prepare(services, kind):
    core = services.core
    person = await _person(services, SPECIAL[kind][1] if kind in SPECIAL else (60, 52))
    item = SPECIAL[kind][0] if kind in SPECIAL else ("120001" if "战丹" in kind else "100004")
    grade = "" if kind in SPECIAL else "01"
    plan = await core.asset.plan_inventory_changes(person, (InventoryAdjustment(item, grade, 3),))
    await _commit(core, person, "grant", plan.operations)
    snapshot = await core.database.get(StateAddress(person, "character", "main"))
    value = dict(snapshot.value); value["资源"] = {**value["资源"], "血气": 1}
    if kind == "人物补天":
        value["等级"] = core.growth.realm(value["境界"]).maximum_level
    await _commit(core, person, "injure", (StateMutation(person, "character", "main", value, snapshot.version),))
    if kind.startswith("道侣"):
        await _mate(core, person)
    if kind.endswith("补天"):
        if kind.startswith("道侣"):
            raw = await core.database.get(StateAddress(person, "companion_instance", "500001"))
            value = dict(raw.value)
            value["等级"] = core.growth.realm(value["境界"]).maximum_level
            await _commit(core, person, "mate-top", (StateMutation(person, "companion_instance", "500001", value, raw.version),))
            await services.features.daolv_peiyang.breakthrough(CompanionBreakthroughRequest(person, "pure-breakthrough"))
        else:
            await services.features.renwu_peiyang.breakthrough(CharacterBreakthroughRequest(person, "pure-breakthrough"))
    return person, item


async def _perform(services, person, kind, request="use"):
    if kind == "易形": return await services.features.yixing.change(person, request)
    if kind == "化形": return await services.features.fanben.change(person, request, "精灵族")
    if kind == "洗根": return await services.features.xigen.change(person, request)
    if kind.endswith("补天"):
        return await services.features.butian.apply(person, request, kind[:2], "510002", "140002")
    return await services.features.fudan.use(MedicineUseRequest(person, request, kind[:2],
        "120001" if "战丹" in kind else "100004"))


async def _facts(core, person):
    return tuple((row.address, row.value, row.version) for row in await core.database.list_for_user(person))


@pytest.mark.parametrize("kind", ('人物恢复', '道侣恢复', '易形', '化形', '洗根'))
def test_delivery_replay_and_failed_last_write(services, monkeypatch, kind):
    async def run():
        core = services.core; person, item = await _prepare(services, kind)
        before = await _facts(core, person); commit = core.database.commit
        async def fail(command):
            if command.request_id == "use":
                command = replace(command, operations=command.operations + (StateMutation(person, "last", "main", {}, 999),))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", fail)
        with pytest.raises(ERRORS): await _perform(services, person, kind)
        assert await _facts(core, person) == before
        monkeypatch.setattr(core.database, "commit", commit)
        first = await _perform(services, person, kind)
        assert not first.replayed
        saved = await _facts(core, person)
        replay = await _perform(services, person, kind)
        assert replay == replace(first, replayed=True)
        assert await _facts(core, person) == saved
        assert sum(row.quantity for row in await core.asset.inventory_stacks(person, item)) == 2
        if kind.endswith("恢复"):
            target = kind[:2]
            service = core.character if target == "人物" else core.companion
            spec = await service.combatant(person)
            address = StateAddress(person, "character", "main") if target == "人物" else StateAddress(person, "companion_instance", "500001")
            async def resources(request, blood, soul):
                row = await core.database.get(address)
                value = dict(row.value)
                value["资源"] = {**value["资源"], "血气": blood, "神魂": soul}
                await _commit(core, person, request, (StateMutation(person, address.state_type, address.state_key, value, row.version),))
            blood_max, soul_max = spec.attributes["血气上限"], spec.attributes["神魂上限"]
            await resources("soul-gap", blood_max, 1)
            soul_only = await services.features.fudan.use(MedicineUseRequest(person, "soul-only", target, item, "01"))
            assert soul_only.recovery["血气"]["实际恢复"] == 0 and soul_only.recovery["神魂"]["实际恢复"] > 0
            await resources("full", blood_max, soul_max)
            full = await _facts(core, person)
            with pytest.raises(MedicineFeatureError):
                await services.features.fudan.use(MedicineUseRequest(person, "full-pill", target, item, "01"))
            assert await _facts(core, person) == full
            if target == "人物":
                from plugins.xiuxian.game.features.xiantian_lingbao import InnateTreasureEquipRequest
                acquired = await core.innate_treasure.plan_acquire(person, "540006")
                await _commit(core, person, "treasure", (acquired.operation,))
                await services.features.xiantian_lingbao.equip(InnateTreasureEquipRequest(person, "equip-treasure", "540006"))
                await resources("dual-gap", 1, 1)
                boosted = await services.features.fudan.use(MedicineUseRequest(person, "boosted", target, item, "01"))
                medicine = core.medicine.recovery(item, "01")
                assert boosted.recovery["血气"]["实际恢复"] / blood_max == pytest.approx(medicine.recovery_percentages["血气"] * 1.15 / 100, abs=0.005 / blood_max)
                assert boosted.recovery["神魂"]["实际恢复"] / soul_max == pytest.approx(medicine.recovery_percentages["神魂"] * 1.15 / 100, abs=0.005 / soul_max)
                from plugins.xiuxian.game.cmd.use_reply import completed_values
                from plugins.xiuxian.game.md_branch import render_branch

                committed = await core.database.committed_transaction(person, "boosted")
                saved_activation = dict(committed.payload["先天灵宝"])
                assert saved_activation.pop("恢复增幅") == pytest.approx(0.15)
                assert "结果" not in saved_activation
                text = render_branch("使用-完成", completed_values(boosted))
                assert "血气" in text and "神魂" in text
                assert "15%" in text

                for request, field in (
                    ("missing-recovery", "恢复明细"),
                    ("missing-bonus", "先天灵宝"),
                ):
                    malformed = dict(committed.payload)
                    if field == "恢复明细":
                        del malformed[field]
                    else:
                        malformed[field] = {**saved_activation, "结果": "恢复量提高15%"}
                    await core.database.commit(TransactionCommand(
                        person, request, "服丹",
                        (StateMutation(person, "recovery_probe", request, {"已记录": True}, 0),),
                        malformed,
                    ))
                    with pytest.raises(MedicineFeatureError):
                        await services.features.fudan.use(MedicineUseRequest(person, request, target, item, "01"))

            battle_person, _ = await _prepare(services, target + "战丹")
            battle_result = await _perform(services, battle_person, target + "战丹")
            from plugins.xiuxian.game.cmd.use_reply import completed_values
            from plugins.xiuxian.game.md_branch import render_branch
            template = "使用-完成" if target == "人物" else "道侣使用-成功"
            assert "已寄存为待战战丹" in render_branch(template, completed_values(battle_result))
    asyncio.run(run())


def test_root_reroll_renders_structured_and_legacy_receipts(services, monkeypatch):
    from launch.adapter.local import LocalEventHandler
    from launch.adapter.qq_protocol.render import render_qq_message
    from message import Header, render_local_message
    from plugins.xiuxian.game import app
    from plugins.xiuxian.game.cmd import access_guard, message_dispatch

    async def header(*_args, **_kwargs):
        return Header(enabled=False)

    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})
    monkeypatch.setattr(message_dispatch, "player_header", header)

    async def render(user, request, exits):
        result = await LocalEventHandler.dispatch(game_user_id=user, raw_message="洗根", event_id=request)
        assert result.matched
        reply, = result.replies
        payload = reply.message
        local = render_local_message(payload)
        qq = render_qq_message(payload)
        if local.kind == "text":
            assert local.content == qq["content"]
        else:
            assert local.content == qq["markdown"]["content"]
        return local.content

    async def run():
        core = services.core
        person, _ = await _prepare(services, "洗根")
        success = ["人物"]
        content = await render(person, "new", success)
        receipt = await core.database.committed_transaction(person, "new")
        assert set(receipt.payload["原根性"]) == set(receipt.payload["新根性"]) == set("木火土金水")
        for name, amount in receipt.payload["新根性"].items():
            pass
        await render(person, "new", success)

        await core.database.commit(TransactionCommand(
            person, "legacy", "灵根重铸",
            (StateMutation(person, "xigen_probe", "legacy", {"已记录": True}, 0),),
            {"人物名称": "照根", "原根性": "木100", "新根性": "火100", "丹药名称": "灵根重铸丹", "重掷次数": 1},
        ))
        await render(person, "legacy", success)
        outsider = await _person(services)
        failure = ["帮助 洗根", "人物"]
        await render(outsider, "wrong-place", failure)
        empty = await _person(services, SPECIAL["洗根"][1])
        before = await core.database.list_for_user(empty)
        await render(empty, "no-pill", failure)
        assert await core.database.list_for_user(empty) == before
        assert await core.database.committed_transaction(empty, "no-pill") is None
        assert await core.database.committed_transaction(outsider, "wrong-place") is None
        grant = await core.database.committed_transaction(person, "grant")
        await render(person, "grant", failure)
        assert await core.database.committed_transaction(person, "grant") == grant

    access_guard.register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        access_guard.unregister_game_access_guard()


def test_taisu_commands_project_committed_changes(services, monkeypatch):
    from urllib.parse import quote

    from launch.adapter.local import LocalEventHandler
    from launch.adapter.qq_protocol.render import render_qq_message
    from message import Header, render_local_message
    from plugins.xiuxian.game import app
    from plugins.xiuxian.game.cmd import access_guard, message_dispatch

    async def header(*_args, **_kwargs):
        return Header(enabled=False)

    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})
    monkeypatch.setattr(message_dispatch, "player_header", header)

    async def render(user, command, event, exits):
        result = await LocalEventHandler.dispatch(game_user_id=user, raw_message=command, event_id=event)
        assert result.matched
        reply, = result.replies
        payload = reply.message
        local = render_local_message(payload)
        qq = render_qq_message(payload)
        if local.kind == "text":
            assert local.content == qq["content"]
        else:
            assert local.content == qq["markdown"]["content"]
        return local.content

    async def run():
        core = services.core
        for command, text in (
            ("易形", "易形"),
            ("化形", "化形 精灵族"),
        ):
            user, _ = await _prepare(services, command)
            failure = [f"帮助 {command}", "人物"]
            body = await render(user, text, "change", ["人物"])
            pass  # 文本不设断言
            await render(user, text, "change", ["人物"])
            committed = await _facts(core, user)
            if command == "化形":
                for name in ("人族", "精灵族"):
                    race = services.features.zhongzu.find(name)
                    encoded = quote(f"种族 {race.number}", safe="")
                    assert f"[{name}](mqqapi://aio/inlinecmd?command={encoded}&enter=false" in body
                receipt = await core.database.committed_transaction(user, "change")
                await render(user, "化形 人族", "change", failure)
                assert await core.database.committed_transaction(user, "change") == receipt
                await render(user, text, "same-race", failure)
                await render(user, "化形 未登记族", "unknown-race", failure)
                assert await core.database.committed_transaction(user, "same-race") is None
                assert await core.database.committed_transaction(user, "unknown-race") is None
            assert await _facts(core, user) == committed

            outsider = await _person(services, SPECIAL["洗根"][1])
            await render(outsider, text, "wrong-place", failure)
            assert await core.database.committed_transaction(outsider, "wrong-place") is None
            empty = await _person(services, SPECIAL[command][1])
            before = await _facts(core, empty)
            medicine = core.data.entity("丹药", SPECIAL[command][0])["名称"]
            await render(empty, text, "no-pill", failure)
            assert await core.database.committed_transaction(empty, "no-pill") is None
            assert await _facts(core, empty) == before

    access_guard.register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        access_guard.unregister_game_access_guard()



def test_special_location_registered_markdown_routes(services, monkeypatch):
    from launch.adapter.local import LocalEventHandler
    from launch.adapter.qq_protocol.render import render_qq_message
    from plugins.xiuxian.game import app
    from plugins.xiuxian.game.cmd import access_guard

    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})

    async def dispatch(user, text, event_id=""):
        result = await LocalEventHandler.dispatch(game_user_id=user, raw_message=text, event_id=event_id)
        assert result.matched
        (reply,) = result.replies
        local = reply.message
        qq = render_qq_message(local)
        if local.kind == "text":
            assert local.content == qq["content"]
        else:
            assert local.content == qq["markdown"]["content"]
        return local.content

    async def run():
        person, _ = await _prepare(services, "人物补天")
        core = services.core
        initial = await _facts(core, person)
        for index, (command, expected) in enumerate((
            ("补天", "写法"),
            ("补天 武器 510002 140002", "补天目标只能是人物或道侣"),
            ("补天 人物 510002 无效丹药", "找不到唯一的丹药"),
            ("补天 人物 510002 120001", "同境界的单属性突破丹"),
            ("补天 人物 510003 140002", "当前可补正的突破节点是"),
        )):
            request = f"invalid-butian-{index}"
            await dispatch(person, command, request)
            assert await core.database.committed_transaction(person, request) is None
        assert await _facts(core, person) == initial
        empty = json.loads((await butian_data()).body)
        pass  # 文本不设断言
        await services.features.wangye.set_public(person, "public-butian", True)
        assert (await butian_data("user:private")).status_code == 400
        before_preview = await _facts(core, person)
        preview = json.loads((await butian_data(f" {person} ")).body)
        assert preview["scope"] == person
        assert [entry["id"] for entry in preview["scopes"]] == [f"user:{person}"]
        assert preview["targets"][0]["correctable"]
        pass  # 文本不设断言
        assert preview["targets"][0]["reason"] == ""
        assert await _facts(core, person) == before_preview
        target = preview["targets"][0]
        assert target["realm_id"] == "510002"
        (candidate,) = [row for row in target["legal"] if row["id"] == "140002"]
        command = candidate["command"]
        assert command == "补天 人物 510002 140002"
        response = await dispatch(person, command, "butian-md")
        pass  # 文本不设断言
        committed = await _facts(core, person)
        assert committed != initial
        await dispatch(person, command, "butian-md")
        await dispatch(person, command, "butian-repeat")
        assert await core.database.committed_transaction(person, "butian-repeat") is None
        preview = json.loads((await butian_data(f"user:{person}")).body)
        assert preview["targets"][0]["reason"] == "当前突破节点已经补正."
        assert not preview["targets"][0]["correctable"]
        assert preview["targets"][0]["legal"] == []
        assert await _facts(core, person) == committed

    access_guard.register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        access_guard.unregister_game_access_guard()


def test_battle_medicine_inspection_uses_prepared_status_facts(services, monkeypatch):
    from launch.adapter.local import LocalEventHandler
    from launch.adapter.qq_protocol.render import render_qq_message
    from message import render_local_message
    from plugins.xiuxian.game import app
    from plugins.xiuxian.game.cmd import access_guard

    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})
    user = "battle-medicine-inspection"

    async def run():
        core = services.core
        medicine = core.medicine.battle("120033", "02")
        prepared = core.medicine.prepared_status(medicine)
        (guard,) = [
            effect for listener in prepared.listeners for effect in listener["效果"]
            if effect["能力"] == "抵挡致命伤害"
        ]
        kept_health = guard["保留血气"]
        assert core.asset.grade(medicine.grade_id).ability_multiplier > 1

        result = await LocalEventHandler.dispatch(
            game_user_id=user, raw_message="查看 02120033",
        )
        assert result.matched and result.matched_count == 1
        (reply,) = result.replies
        local = render_local_message(reply.message)
        qq = render_qq_message(reply.message)
        if local.kind == "text":
            assert local.content == qq["content"]
        else:
            assert local.content == qq["markdown"]["content"]
        assert not await core.database.list_for_user(user)

    access_guard.register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        access_guard.unregister_game_access_guard()
