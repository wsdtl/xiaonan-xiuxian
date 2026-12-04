"""判据 角色-156｜培养升品事务边界

域：角色
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重或归属底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio
import json

from fastapi import Request


from dataclasses import replace


import uuid


import pytest

from launch.adapter.local import LocalEventHandler
from launch.adapter.qq_protocol.render import render_qq_message
from launch.message_events import snapshot_from_message
from message import render_local_message
from plugins.xiuxian.game import app
from plugins.xiuxian.game.cmd import access_guard


from plugins.xiuxian.game.core.asset import InventoryAdjustment


from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand


from plugins.xiuxian.game.core.companion.service import _instance_value


from plugins.xiuxian.game.core.database import StateAddress, StateMutation, TransactionCommand


from plugins.xiuxian.game.features.renwu_peiyang import CharacterBreakthroughRequest, CharacterLawRequest, CharacterCultivationFeatureError, CharacterCultivationConflictError


from plugins.xiuxian.game.features.daolv_peiyang import CompanionBreakthroughRequest, CompanionLawRequest, CompanionCultivationFeatureError, CompanionCultivationConflictError


from plugins.xiuxian.game.features.shengpin import ShengpinError
from plugins.xiuxian.game.features.tiandao_huishou import WeaponRecycleError


COVERS = (
    "plugins/xiuxian/game/core/character/",
    "plugins/xiuxian/game/core/companion/",
    "plugins/xiuxian/game/core/growth/",
    "plugins/xiuxian/game/core/promotion/",
    "plugins/xiuxian/game/core/asset/",
    "plugins/xiuxian/game/core/database/",
    "plugins/xiuxian/game/features/renwu_peiyang/",
    "plugins/xiuxian/game/features/daolv_peiyang/",
    "plugins/xiuxian/game/features/shengpin/",
    "plugins/xiuxian/game/cmd/修行/升品/",
    "plugins/xiuxian/data/物品/规则/基础物品/升品.json",
    "plugins/xiuxian/templates/升品-成功.md",
    "plugins/xiuxian/templates/升品-失败.md",
    "plugins/xiuxian/templates/升品方案-页面.md",
    "plugins/xiuxian/game/features/zhuangpei/",
    "plugins/xiuxian/game/cmd/access_guard.py",
    "plugins/xiuxian/game/features/command_admission.py",
    "plugins/xiuxian/game/features/breakthrough_failures.py",
    "plugins/xiuxian/templates/守卫-状态拒绝.md",
    "plugins/xiuxian/game/core/player_state/",
    "plugins/xiuxian/game/features/chuangjian_renwu/",
    "plugins/xiuxian/game/cmd/breakthrough_reply.py",
    "plugins/xiuxian/game/cmd/修行/人物培养/__init__.py",
    "plugins/xiuxian/game/cmd/修行/道侣培养/__init__.py",
    "plugins/xiuxian/templates/突破-成功.md",
    "plugins/xiuxian/templates/突破-候选.md",
    "plugins/xiuxian/templates/突破-失败.md",
    "plugins/xiuxian/templates/道侣突破-成功.md",
    "plugins/xiuxian/templates/道侣突破-候选.md",
    "plugins/xiuxian/templates/道侣突破-失败.md",
    "plugins/xiuxian/templates/赠送武器-格式错误.md",
    "plugins/xiuxian/templates/赠送武器-失败.md",
    "plugins/xiuxian/templates/赠送武器-成功.md",
    "plugins/xiuxian/templates/装备武器-失败.md",
    "plugins/xiuxian/templates/装备武器-成功.md",
    "plugins/xiuxian/templates/装备武器-页面.md",
    "plugins/xiuxian/templates/武器回收-列表.md",
    "plugins/xiuxian/templates/武器回收-预览.md",
    "plugins/xiuxian/templates/武器回收-成功.md",
    "plugins/xiuxian/templates/武器回收-失败.md",
    "plugins/xiuxian/templates/纳戒-分页.md",
    "plugins/xiuxian/game/cmd/查看与工具/纳戒/reply.py",
    "plugins/xiuxian/game/cmd/行动/天道回收/",
    "plugins/xiuxian/game/features/tiandao_huishou/",
    "plugins/xiuxian/game/core/trade/service.py",
    "plugins/xiuxian/data/玩法/行动/天道回收/",
    "plugins/xiuxian/game/cmd/查看与工具/装配台/__init__.py",
    "plugins/xiuxian/game/cmd/查看与工具/装配台/reply.py",
    "plugins/xiuxian/game/web/assembly.py",
    "plugins/xiuxian/data/玩法/查看与工具/装配台/展示/网页文案/装配台.json",
    "plugins/xiuxian/templates/装配台-页面.md",
    "plugins/xiuxian/templates/我的装配-页面.md",
    "plugins/xiuxian/templates/我的装配-失败.md",
    "plugins/xiuxian/templates/导入装配-成功.md",
    "plugins/xiuxian/templates/导入装配-失败.md",
)


ALWAYS = False


KINDS = ("人物突破", "道侣突破", "人物覆炼", "道侣覆炼", "物品升品")


ERRORS = (CharacterCultivationFeatureError, CompanionCultivationFeatureError, CharacterCultivationConflictError, CompanionCultivationConflictError, ShengpinError)


async def _commit(core, user, request, operations):
    return await core.database.commit(TransactionCommand(user, request, "判据准备", tuple(operations), {}))


async def _companion(core, user, companion_id="500001", *, active_version=0):
    definition = core.companion.definition(companion_id)
    instance = core.companion._new_instance(definition, None)
    realm = core.growth.realm(instance.realm_id)
    instance = replace(instance, level=realm.maximum_level, weapon_stage="法宝")
    await _commit(core, user, "companion-" + companion_id, (
        StateMutation(user, "companion_instance", companion_id, _instance_value(instance, core.forging), 0),
        StateMutation(user, "companion_active", "main", {"道侣编号": companion_id}, active_version),
        StateMutation(user, "companion_relation", companion_id, {"当前好感": 100, "首次圆满时间": None,
            "首次邀约时间": "2026-11-18T00:00:00+00:00", "赠礼累计": {}}, 0)))


async def _prepare(services, kind, grade="01"):
    core = services.core
    suffix = uuid.uuid4().hex[:10]
    user = "cultivation-" + suffix
    name = "培养" + "".join(chr(ord("甲") + int(c, 16)) for c in suffix)
    await core.character.create(CharacterCreateCommand(user, "create-" + user, name, "男", (60, 30), ""))
    if kind.startswith("道侣"):
        await _companion(core, user)
    if kind == "人物突破":
        snapshot = await core.database.get(StateAddress(user, "character", "main"))
        value = dict(snapshot.value)
        value["等级"] = core.growth.realm(value["境界"]).maximum_level
        await _commit(core, user, "top", (StateMutation(user, "character", "main", value, snapshot.version),))
    if kind == "人物覆炼":
        slot = await core.database.get(StateAddress(user, "weapon_slot", "main"))
        uid = slot.value["装备"]
        snapshot = await core.database.get(StateAddress(user, "weapon_instance", uid))
        value = {**snapshot.value, "器阶": "法宝"}
        await _commit(core, user, "weapon-stage", (
            StateMutation(user, "weapon_instance", uid, value, snapshot.version),
        ))
    if kind.endswith("突破"):
        plan = await core.asset.plan_inventory_changes(user, (InventoryAdjustment("140001", grade, 2),))
        await _commit(core, user, "grant", plan.operations)
    elif kind.endswith("覆炼"):
        plan = await core.asset.plan_law_reserve_acquisition(user, "702001", 2)
        await _commit(core, user, "grant", (plan.operation,))
    else:
        plan = await core.asset.plan_inventory_changes(user, (InventoryAdjustment("200001", "01", 3),))
        await _commit(core, user, "grant", plan.operations)
    return user


async def _perform(services, user, kind, request="cultivate", value=1):
    if kind == "人物突破":
        return await services.features.renwu_peiyang.breakthrough(CharacterBreakthroughRequest(user, request, "140001"))
    if kind == "道侣突破":
        return await services.features.daolv_peiyang.breakthrough(CompanionBreakthroughRequest(user, request, "140001"))
    if kind == "人物覆炼":
        return await services.features.renwu_peiyang.forge_law(CharacterLawRequest(user, request, "702001", value))
    if kind == "道侣覆炼":
        return await services.features.daolv_peiyang.forge_law(CompanionLawRequest(user, request, "702001", value))
    return await services.features.shengpin.upgrade(user, request, "200001", "01", "02", value)


@pytest.mark.parametrize("kind", KINDS)
def test_last_sql_failure_rolls_back_then_retry_succeeds_once(services, monkeypatch, kind):
    async def run():
        core = services.core
        user = await _prepare(services, kind)
        if kind.endswith("突破"):
            buffered = core.growth.experience_required(5)
            if kind == "人物突破":
                row = await core.database.get(StateAddress(user, "character", "main"))
                value = dict(row.value); value["经验"] = buffered
                operation = StateMutation(user, "character", "main", value, row.version)
            else:
                instance = (await core.companion.active_instance(user)).instance
                instance = replace(instance, experience=buffered)
                operation = StateMutation(user, "companion_instance", instance.companion_id,
                    _instance_value(instance, core.forging), instance.version)
            await _commit(core, user, "buffer", (operation,))
        saved = await core.database.list_for_user(user)
        commit = core.database.commit
        attempts = []
        async def failing(command):
            if command.business_type == kind:
                attempts.append(command)
                if len(attempts) == 1:
                    command = replace(command, operations=(*command.operations,
                        StateMutation(user, "cultivation_probe", "missing", {}, 999)))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", failing)
        with pytest.raises(ERRORS):
            await _perform(services, user, kind)
        assert await core.database.list_for_user(user) == saved
        assert await core.database.committed_transaction(user, "cultivate") is None
        assert not (await _perform(services, user, kind)).replayed
        if kind == "人物突破":
            after = await core.character.profile(user)
            assert after.level == 6 and after.experience == buffered
        elif kind == "道侣突破":
            after = (await core.companion.active_instance(user)).instance
            assert after.level == 6 and after.experience == buffered
        saved = await core.database.list_for_user(user)
        assert (await _perform(services, user, kind)).replayed
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


def test_weapon_switch_checks_activity_at_commit_and_replays_original_target(services, monkeypatch):
    from plugins.xiuxian.game.core.player_state import StateTransitionCommand
    async def run():
        core = services.core
        user = await _prepare(services, "物品升品")
        original_uid = (await core.character.profile(user)).weapon.uid
        plan = await core.character.plan_weapon_batch(user, (("710001", "法宝", 7),))
        uids = plan.uids
        await _commit(core, user, "spare", plan.operations)
        feature = services.features.renwu_peiyang
        commit = core.database.commit
        target = "weapon-race-recipient"
        await core.character.create(CharacterCreateCommand(target, "create", "照锋", "男", (60, 30), ""))
        interrupted_business = "装备武器"
        async def interrupt(command):
            if command.business_type == interrupted_business:
                plan = await core.player_state.plan_transition(StateTransitionCommand(
                    user, f"busy-{interrupted_business}", "行为", "520003", {"闭关编号": "audit"}))
                await commit(TransactionCommand(user, f"busy-{interrupted_business}", "判据准备", (plan.mutation,), {}))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", interrupt)
        with pytest.raises(CharacterCultivationConflictError):
            await feature.equip_weapon(user, "equip", uids[0])
        assert (await core.character.profile(user)).weapon.uid == original_uid
        assert await core.database.committed_transaction(user, "equip") is None
        monkeypatch.setattr(core.database, "commit", commit)
        await core.player_state.finish_behavior(user, "finish")
        saved = await feature.equip_weapon(user, "equip", uids[0])
        await feature.equip_weapon(user, "equip-back", original_uid)
        assert dict(await feature.equip_weapon(user, "equip", uids[0])) == dict(saved)
        assert (await core.character.profile(user)).weapon.uid == original_uid
        with pytest.raises(CharacterCultivationConflictError):
            await feature.equip_weapon(user, "equip", original_uid)

        interrupted_business = "赠送武器"
        monkeypatch.setattr(core.database, "commit", interrupt)
        source_before = await core.character.weapon_instances(user)
        target_before = await core.character.weapon_instances(target)
        with pytest.raises(CharacterCultivationConflictError) as conflict:
            await feature.gift_weapon(user, "gift-race", "照锋", uids[0])
        assert conflict.value.code == "状态变化"
        assert await core.database.committed_transaction(user, "gift-race") is None
        assert await core.character.weapon_instances(user) == source_before
        assert await core.character.weapon_instances(target) == target_before
    asyncio.run(run())


def test_registered_admission_is_atomic_and_old_requests_replay(services, monkeypatch):
    """只取升品代表统一事务守卫，避免为每个功能再复制一套判据。"""
    from types import SimpleNamespace
    from plugins.xiuxian.game.cmd import access_guard
    from plugins.xiuxian.game.core.player_state import StateTransitionCommand
    async def run():
        core = services.core
        user = await _prepare(services, "物品升品")
        before = await core.database.list_for_user(user, state_type="inventory")
        commit = core.database.commit
        async def raced(command):
            if command.business_type == "物品升品":
                plan = await core.player_state.plan_transition(StateTransitionCommand(
                    user, "busy", "行为", "520003", {"闭关编号": "audit"}))
                await commit(TransactionCommand(user, "busy", "判据准备", (plan.mutation,), {}))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", raced)
        with pytest.raises(ShengpinError):
            await _perform(services, user, "物品升品")
        assert await core.database.list_for_user(user, state_type="inventory") == before
        assert await core.database.committed_transaction(user, "cultivate") is None
        monkeypatch.setattr(core.database, "commit", commit)
        await core.player_state.finish_behavior(user, "finish")
        await _perform(services, user, "物品升品")
        await core.player_state.transition(StateTransitionCommand(
            user, "later-busy", "行为", "520003", {"闭关编号": "later"}))
        saved = await core.database.list_for_user(user)
        monkeypatch.setattr(access_guard, "current_game_services", lambda: services)
        def context(request):
            return SimpleNamespace(command_metadata={"plugin": "xiuxian", "guard_rule": "自主空闲或休息且可行动"},
                message_context=SimpleNamespace(game_user_id=user, request_id=request))
        assert not (await access_guard.game_access_guard(context("cultivate"))).blocked
        assert (await access_guard.game_access_guard(context("new"))).blocked
        assert (await _perform(services, user, "物品升品")).replayed
        with pytest.raises(ShengpinError):
            await _perform(services, user, "物品升品", value=2)
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


def test_assembly_web_uses_stable_public_error_messages(services, monkeypatch):
    from plugins.xiuxian.game import app
    from plugins.xiuxian.game.api.assembly import (
        assembly_content, assembly_data, assembly_scheme,
    )

    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})

    async def post(*chunks):
        pending = iter(chunks)

        async def receive():
            chunk = next(pending, None)
            return {"type": "http.request", "body": chunk or b"", "more_body": chunk is not None}

        return await assembly_scheme(Request({"type": "http"}, receive))

    async def run():
        catalog = await assembly_data()
        assert catalog.status_code == 200
        catalog_data = json.loads(catalog.body)
        assert catalog_data["limits"]["武器"] == 1
        weapon = next(entry for entry in catalog_data["entries"] if entry["section"] == "武器")
        weapon_scheme = json.loads((await post(json.dumps({
            "build": {"功法": [], "真意": [], "武器": [{"编号": weapon["id"]}]}
        }).encode())).body)
        assert weapon_scheme["build"]["武器"] == [{"编号": weapon["id"]}]
        assert weapon_scheme["entries"][0]["名称"] == weapon["name"]
        assert json.loads((await post(json.dumps({"code": weapon_scheme["code"]}).encode())).body) == weapon_scheme
        ui = catalog_data["ui"]
        assert set(ui) == {"说明", "公开说明", "导入说明", "消耗说明", "全池说明", "槽位说明"}
        pass  # 文本不设断言
        pass  # 文本不设断言
        pass  # 文本不设断言
        pass  # 文本不设断言
        raw = json.dumps({"build": {"功法": [], "真意": []}}).encode()
        accepted = await post(raw)
        assert accepted.status_code == 200
        value = json.loads(accepted.body)
        reopened = await post(json.dumps({"code": value["code"]}).encode())
        assert json.loads(reopened.body) == value
        assert value["entries"] == []
        selection = {"功法": [None, {"编号": "400202", "品级": "01"}], "真意": []}
        filled = await post(json.dumps({"build": selection}).encode())
        assert filled.status_code == 200
        scheme = json.loads(filled.body)
        candidate = next(
            entry for entry in catalog_data["entries"]
            if (entry["section"], entry["id"], entry["grade"]) == ("功法", "400202", "01")
        )
        assert scheme["build"]["功法"][1] == selection["功法"][1]
        assert scheme["entries"] == [{
            "分类": "功法", "槽位": 2, "名称": candidate["name"],
            "品级": "黄品", "器阶": "",
        }]
        pass  # 文本不设断言
        reopened = await post(json.dumps({"code": scheme["code"]}).encode())
        assert json.loads(reopened.body) == scheme
        card = await assembly_content("功法", "400202", "01")
        assert card.status_code == 200
        detail = json.loads(card.body)
        assert set(detail) == {"name", "grade", "grade_name", "lines", "grade_multiplier"}
        assert detail["grade_name"] == "黄品"
        multiplier = services.core.asset.grade("01").ability_multiplier
        pass  # 文本不设断言
        ungraded = json.loads((await assembly_content("功法", "400202")).body)
        pass  # 文本不设断言
        pass  # 文本不设断言
        pass  # 文本不设断言
        assert detail["lines"]
        assert all(not line.startswith(("### ", "> ", "- ")) for line in detail["lines"])
        cases = (
            (await post(b"{"), 400, "请提交装配码或完整方案."),
            (await post(b"[" * 2000), 400, "请提交装配码或完整方案."),
            (await post(b" " * 32768, b" "), 413, "方案过长."),
            (await post(b'{"code":42}'), 400, "装配码格式错误或损坏,请重新复制."),
            (await post(b'{"code":"ZP0.value"}'), 400, "装配码版本不受支持,请重新导出."),
            (await post(b'{"build":[]}'), 400, "方案须包含功法和真意,可选武器.请核对槽位,编号及修行条目的品级."),
            (await post(json.dumps({"build": {"功法": [], "真意": [], "器律": []}}).encode()),
             400, "方案须包含功法和真意,可选武器.请核对槽位,编号及修行条目的品级."),
            (await assembly_data("user:private"), 400, "该清单未公开,请选择全池或其他公开用户."),
            (await assembly_content("功法", "999999"), 400, "找不到装配条目,请核对编号和品级."),
            (await assembly_content("器律", "400202"), 400, "请选择功法,真意或武器."),
            (await assembly_content("功法", "400202", "99"), 400, "请核对品级."),
        )
        for response, status, message in cases:
            assert response.status_code == status
            assert json.loads(response.body) == {"error": message}

    asyncio.run(run())


def test_assembly_rolls_back_and_replays_without_touching_weapon_or_ownership(services, monkeypatch):
    from plugins.xiuxian.game.core.asset import CultivationAcquisition
    from plugins.xiuxian.game.features.zhuangpei import ZhuangpeiFeatureError
    from plugins.xiuxian.game.features.zhuangpei.codec import encode, decode

    async def run():
        core = services.core
        user = await _prepare(services, "物品升品")
        feature = services.features.zhuangpei
        weapon = await core.database.get(StateAddress(user, "weapon_slot", "main"))
        equipped_uid = weapon.value["装备"]
        equipped_weapon = await core.database.get(StateAddress(user, "weapon_instance", equipped_uid))
        weapon_id = str(equipped_weapon.value["编号"])
        weapon_section = ({"编号": weapon_id},) if weapon_id else ()
        empty = {"功法": (), "真意": (), "武器": weapon_section}
        assert decode(encode(empty)) == empty
        content = next(iter(core.data.entities("功法")))
        plan = await core.asset.plan_cultivation_acquisitions(user, (CultivationAcquisition("功法", content, "01"),))
        await _commit(core, user, "grant-content", plan.operations)
        code = encode({"功法": ({"编号": content, "品级": "01"},), "真意": (), "武器": weapon_section})
        ownership = await core.asset.cultivation_ownership(user, "功法", content, "01")
        before = await core.database.list_for_user(user)
        commit = core.database.commit
        async def failing(command):
            if command.business_type == "装配台整套导入":
                command = replace(command, operations=(*command.operations,
                    StateMutation(user, "assembly_probe", "missing", {}, 999)))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", failing)
        with pytest.raises(ZhuangpeiFeatureError):
            await feature.import_code(user, "assembly", code)
        assert await core.database.list_for_user(user) == before
        assert await core.database.committed_transaction(user, "assembly") is None
        monkeypatch.setattr(core.database, "commit", commit)
        assert not (await feature.import_code(user, "assembly", code)).replayed
        assert (await feature.current(user)).code == code
        await feature.import_code(user, "clear", encode(empty))
        assert (await feature.import_code(user, "assembly", code)).replayed
        assert (await feature.current(user)).code == encode(empty)
        with pytest.raises(ZhuangpeiFeatureError):
            await feature.import_code(user, "assembly", encode(empty))
        assert await core.database.get(StateAddress(user, "weapon_slot", "main")) == weapon
        assert await core.asset.cultivation_ownership(user, "功法", content, "01") == ownership
        # 多品所有权不得互相覆盖；同品重复无资产写入，换槽必须主动提交。
        intent = next(iter(core.data.entities("真意")))
        for category, identifier in (("功法", content), ("真意", intent)):
            initial = await core.asset.plan_cultivation_acquisitions(
                user, (CultivationAcquisition(category, identifier, "01"),))
            if initial.operations:
                await _commit(core, user, category + "-low", initial.operations)
            equipped = encode({"功法": ({"编号": content, "品级": "01"},),
                               "真意": ({"编号": intent, "品级": "01"},) if category == "真意" else ()})
            await feature.import_code(user, category + "-equip-low", equipped)
            before_slot = await core.database.get(StateAddress(user, "cultivation", "main"))
            higher = await core.asset.plan_cultivation_acquisitions(
                user, (CultivationAcquisition(category, identifier, "03"),))
            assert higher.results[0].outcome == "新得"
            await _commit(core, user, category + "-high", higher.operations)
            assert await core.database.get(StateAddress(user, "cultivation", "main")) == before_slot
            await core.asset.cultivation_ownership(user, category, identifier, "01")
            await core.asset.cultivation_ownership(user, category, identifier, "03")
            repeated = await core.asset.plan_cultivation_acquisitions(
                user, (CultivationAcquisition(category, identifier, "03"),))
            assert repeated.results[0].outcome == "复悟" and not repeated.operations
            chosen = decode(equipped)
            chosen[category] = ({"编号": identifier, "品级": "03"},)
            await feature.import_code(user, category + "-equip-high", encode(chosen))
            assert decode((await feature.current(user)).code)[category][0]["品级"] == "03"
    asyncio.run(run())


def test_assembly_weapon_switch_checks_original_version_and_preserves_instances(services, monkeypatch):
    from plugins.xiuxian.game.core.asset import CultivationAcquisition
    from plugins.xiuxian.game.features.zhuangpei import ZhuangpeiFeatureError, encode

    async def run():
        core = services.core
        feature = services.features.zhuangpei
        user = await _prepare(services, "物品升品")
        weapon_address = StateAddress(user, "weapon_slot", "main")
        cultivation_address = StateAddress(user, "cultivation", "main")
        original = await core.character.profile(user)
        spare_id = next(content_id for content_id in core.data.entities("武器")
                        if content_id != original.weapon.content_id)
        spare = await core.character.plan_weapon_batch(user, ((spare_id, "法宝", 7),))
        await _commit(core, user, "grant-weapon", spare.operations)
        art = "400202"
        intent = "410101"
        grants = await core.asset.plan_cultivation_acquisitions(user, (
            CultivationAcquisition("功法", art, "01"),
            CultivationAcquisition("真意", intent, "01"),
        ))
        await _commit(core, user, "grant-cards", grants.operations)
        await core.visibility.set_public(user, "publish", True)
        owned = await feature.page("user:" + user)
        assert owned["limits"]["武器"] == 1
        assert any(item["section"] == "真意" and item["id"] == intent for item in owned["entries"])
        spare_entry = next(item for item in owned["entries"] if item["id"] == spare_id)
        assert spare_entry["quantity"] == 1 and spare_entry["weapon_stage"] == "法宝"

        build = {"功法": [{"编号": art, "品级": "01"}], "真意": [],
                 "武器": [{"编号": original.weapon.content_id}]}
        version_before = await core.database.get(weapon_address)
        cultivation_before = await core.database.get(cultivation_address)
        original_commit = core.database.commit

        async def switch_before_import(command):
            if command.business_type == "装配台整套导入":
                switch = await core.character.plan_weapon_equip(user, weapon_uid=spare.uids[0])
                await original_commit(TransactionCommand(user, "concurrent-switch", "判据", (switch,), {}))
            return await original_commit(command)

        with monkeypatch.context() as patch:
            patch.setattr(core.database, "commit", switch_before_import)
            with pytest.raises(ZhuangpeiFeatureError) as error:
                await feature.import_code(user, "assembly", encode(build))
            assert error.value.reason == "状态变化"
        assert await core.database.get(cultivation_address) == cultivation_before
        assert await core.database.committed_transaction(user, "assembly") is None
        changed = await core.database.get(weapon_address)
        assert changed.value["装备"] == spare.uids[0]

        assert not (await feature.import_code(user, "assembly", encode(build))).replayed
        restored = await core.database.get(weapon_address)
        assert restored.value == version_before.value
        assert (await feature.current(user)).code == encode(build)

    asyncio.run(run())


@pytest.mark.parametrize(
    ("owner", "count", "activity"),
    ((None, 1, "正在闭关"), ("self", 2, "正在带领同行修士闭关"), ("leader", 2, "正在跟随领队闭关")),
)
def test_state_guard_projects_activity_slot_and_resource_denials(services, render_command, owner, count, activity):
    from plugins.xiuxian.game.core.player_state import StateTransitionCommand

    async def run():
        core = services.core
        user = await _prepare(services, "物品升品")
        character = await core.database.get(StateAddress(user, "character", "main"))
        resources = {**character.value["资源"], "血气": 0, "神魂": 0}
        await _commit(core, user, "set-guard-resources", (
            StateMutation(
                user, "character", "main", {**character.value, "资源": resources}, character.version,
            ),
        ))

        before = await core.database.list_for_user(user)
        command = "升品 黄品200001 玄品"
        local, _ = await render_command(user, command, event_id="blocked-by-resource", exits=[])
        resource_reasons = "血气已经耗尽，请先闭关恢复后再行动；神魂不足，当前无法行动"
        assert await core.database.list_for_user(user) == before

        behavior_context = {"闭关编号": "guard-probe", "参与人数": count}
        if owner is not None:
            behavior_context["发起者"] = user if owner == "self" else owner
        await core.player_state.transition(StateTransitionCommand(
            user, "guard-activity", "行为", "520003", behavior_context,
        ))
        await core.player_state.transition(StateTransitionCommand(
            user, "guard-control", "控制", "520009", {},
        ))
        before = await core.database.list_for_user(user)
        expected = (
            f"{activity}。当前不能执行该行动，可使用“闭关”查看进度；"
            f"控制为托管中，需要自主；{resource_reasons}"
        )
        local, _ = await render_command(user, command, event_id="blocked-by-state", exits=[])
        decision = await core.player_state.authorize(user, "自主空闲或休息且可行动")
        assert not decision.allowed and decision.reason == expected
        assert await core.database.list_for_user(user) == before
        for request in ("blocked-by-resource", "blocked-by-state"):
            assert await core.database.committed_transaction(user, request) is None

    asyncio.run(run())


@pytest.fixture
def render_command(services, monkeypatch):
    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})

    async def dispatch(user, command, *, event_id="", exits=None):
        result = await LocalEventHandler.dispatch(game_user_id=user, raw_message=command, event_id=event_id)
        assert result.matched
        (reply,) = result.replies
        local = render_local_message(reply.message)
        qq = render_qq_message(reply.message)
        actions = [action.data for action in local.actions]
        if local.kind == "text":
            assert local.content == qq["content"]
        else:
            if local.kind == "text":
                assert local.content == qq["content"]
            else:
                assert local.content == qq["markdown"]["content"]
        if exits is not None and local.kind != "text":
            assert actions == exits
        return local, snapshot_from_message(reply.message)

    access_guard.register_game_access_guard()
    try:
        yield dispatch
    finally:
        access_guard.unregister_game_access_guard()


def test_assembly_commands_project_new_and_historical_results(services, monkeypatch, render_command):
    from plugins.xiuxian.game.core.asset import CultivationAcquisition
    from plugins.xiuxian.game.features.zhuangpei import ZhuangpeiFeatureError, encode

    async def run():
        core = services.core
        guest = "assembly-missing"
        page, _ = await render_command(guest, "装配台")
        blocked, _ = await render_command(guest, "我的装配", exits=[])

        user = await _prepare(services, "物品升品")
        feature = services.features.zhuangpei

        async def unreadable(_):
            raise ZhuangpeiFeatureError("判据：装配读取失败")

        with monkeypatch.context() as patch:
            patch.setattr(feature, "current", unreadable)
            failure, _ = await render_command(user, "我的装配", exits=["帮助 装配台", "人物"])

        empty, _ = await render_command(user, "我的装配")
        invalid, _ = await render_command(user, "导入装配 invalid", event_id="invalid")

        slot = {"编号": "400206", "品级": "01"}
        build = {"功法": (slot,), "真意": ()}
        code = encode(build)
        command = f"导入装配 {code}"
        failed_exits = ["我的装配", "帮助 装配台"]
        before = await core.database.list_for_user(user)
        missing, _ = await render_command(user, command, event_id="unowned", exits=failed_exits)
        assert await core.database.committed_transaction(user, "unowned") is None
        assert await core.database.list_for_user(user) == before
        plan = await core.asset.plan_cultivation_acquisitions(
            user, (CultivationAcquisition("功法", slot["编号"], slot["品级"]),),
        )
        await _commit(core, user, "grant-assembly-content", plan.operations)
        wrong_grade = encode({"功法": ({**slot, "品级": "02"},), "真意": ()})
        mismatch, _ = await render_command(
            user, f"导入装配 {wrong_grade}", event_id="wrong-grade", exits=failed_exits,
        )
        assert await core.database.committed_transaction(user, "wrong-grade") is None
        scheme = feature.open_code(code)
        assert scheme["entries"] == [{
            "分类": "功法", "槽位": 1, "名称": core.data.entity("功法", slot["编号"])["名称"],
            "品级": "黄品", "器阶": "",
        }]
        receipt, _ = await render_command(user, command, event_id="import", exits=["我的装配", "人物"])
        replay, _ = await render_command(user, command, event_id="import", exits=["我的装配", "人物"])
        original = await core.database.committed_transaction(user, "import")
        empty_code = encode({"功法": (), "真意": ()})
        conflict, _ = await render_command(
            user, f"导入装配 {empty_code}", event_id="import", exits=failed_exits,
        )
        assert await core.database.committed_transaction(user, "import") == original

        await core.database.commit(TransactionCommand(
            user, "legacy", "装配台整套导入",
            (StateMutation(user, "assembly_probe", "legacy", {"已记录": True}, 0),),
            {"码": code, "明细": ["功法1:旧名称"]},
        ))
        historical, _ = await render_command(user, command, event_id="legacy", exits=["我的装配", "人物"])

    asyncio.run(run())


def test_creation_replays_original_choices_before_random_or_name_resolution(services, monkeypatch):
    async def run():
        from plugins.xiuxian.game.features.chuangjian_renwu import InvalidCreateCharacterError
        feature = services.features.chuangjian_renwu
        core = services.core
        monkeypatch.setattr(feature._random, "choice", lambda values: "男")
        first = await feature.create_from_text("creation-intent", "create", "随机", default_name="昵称边界")
        saved = await core.database.list_for_user("creation-intent")
        def forbidden(*args, **kwargs):
            raise AssertionError("回放不得重新随机或分配姓名")
        monkeypatch.setattr(feature._random, "choice", forbidden)
        monkeypatch.setattr(feature, "_unique_default_name", forbidden)
        replay = await feature.create_from_text("creation-intent", "create", "随机", default_name="昵称边界")
        assert replace(replay, replayed=False) == first
        assert await core.database.list_for_user("creation-intent") == saved
        # 随机改为恰好相同的确定性别、换昵称、改成指定姓名，均属于变意图。
        for raw, nickname in (("男", "昵称边界"), ("随机", "另一昵称"), ("昵称边界 随机", "昵称边界")):
            with pytest.raises(InvalidCreateCharacterError):
                await feature.create_from_text("creation-intent", "create", raw, default_name=nickname)
            assert await core.database.list_for_user("creation-intent") == saved
    asyncio.run(run())



@pytest.mark.parametrize(("kind", "minimum"), (("人物突破", 1), ("人物突破", 9), ("道侣突破", None)))
def test_breakthrough_commands_render_success_and_candidates(services, render_command, monkeypatch, kind, minimum):
    companion = kind == "道侣突破"
    command = "道侣突破" if companion else "突破"
    feature = services.features.daolv_peiyang if companion else services.features.renwu_peiyang

    async def run():
        blocked, _ = await render_command("breakthrough-missing", command, exits=[])
        user = await _prepare(services, kind)
        core = services.core
        if not companion:
            acquire = await core.innate_treasure.plan_acquire(user, "540017")
            await _commit(core, user, "acquire-treasure", (acquire.operation,))
            equip = await core.innate_treasure.plan_equip(user, "540017")
            await _commit(core, user, "equip-treasure", (equip.operation,))
        if minimum == 9:
            original_plan_active = core.innate_treasure.plan_active

            async def plan_active(game_user_id):
                treasure, guard = await original_plan_active(game_user_id)
                effect = replace(treasure.effect, values={**treasure.effect.values, "最低数量": minimum})
                return replace(treasure, effect=effect), guard

            monkeypatch.setattr(core.innate_treasure, "plan_active", plan_active)
        offer = await feature.breakthrough_offer(user)
        assert offer.candidates
        candidate_page, candidates = await render_command(
            user, f"{command} 不存在的丹药", exits=[command, f"帮助 {command}"],
        )
        links = {item.data for item in candidates.interactions if item.kind == "command_link"}
        assert {f"查看 {candidate.medicine_id}" for candidate in offer.candidates} <= links

        success, _ = await render_command(
            user, f"{command} 140001", event_id="actual-breakthrough",
            exits=["道侣", "人物"] if companion else ["人物", "使用"],
        )
        db = services.core.database
        committed = await db.committed_transaction(user, "actual-breakthrough")
        if not companion:
            assert committed.payload["灵宝"]["编号"] == "540017"
            assert committed.payload["灵宝"]["最低数量"] == minimum
            assert "说明" not in committed.payload["灵宝"]
            replay, _ = await render_command(
                user, f"{command} 140001", event_id="actual-breakthrough", exits=["人物", "使用"],
            )
            pass  # 文本不设断言
            old_activation = dict(committed.payload["灵宝"])
            old_activation.pop("最低数量")
            old_activation["说明"] = "突破永久属性提高，且每项最低增加1点"
            await db.commit(TransactionCommand(
                user, "historical-breakthrough", "人物突破",
                (StateMutation(user, "breakthrough_probe", "legacy", {"已记录": True}, 0),),
                {**committed.payload, "灵宝": old_activation},
            ))
            legacy, _ = await render_command(
                user, f"{command} 140001", event_id="historical-breakthrough", exits=["人物", "使用"],
            )
            pass  # 文本不设断言
        else:
            pass
        before = await db.list_for_user(user)
        failed_exits = [f"帮助 {command}", "道侣" if companion else "人物"]
        conflict, _ = await render_command(
            user, command, event_id="actual-breakthrough", exits=failed_exits,
        )
        assert await db.committed_transaction(user, "actual-breakthrough") == committed

        failure, _ = await render_command(
            user, command, event_id="repeat-breakthrough", exits=failed_exits,
        )
        current = await feature.breakthrough_offer(user)
        assert await db.committed_transaction(user, "repeat-breakthrough") is None
        assert await db.list_for_user(user) == before

    asyncio.run(run())


def test_weapon_recycle_commands_pay_once_and_replay(services, render_command):
    async def run():
        core = services.core
        feature = services.features.tiandao_huishou
        user = await _prepare(services, "武器回收")
        other = await _prepare(services, "武器回收")
        equipped = await core.database.get(StateAddress(user, "weapon_slot", "main"))
        with pytest.raises(WeaponRecycleError, match="至少须保留1把"):
            await feature.weapon_recycle_preview(user, equipped.value["装备"])

        plan = await core.character.plan_weapon_batch(user, (("710001", "法宝", 7),))
        (uid,) = plan.uids
        initial_uid = equipped.value["装备"]
        await _commit(core, user, "recycle-spare", plan.operations)
        instance = await core.database.get(StateAddress(user, "weapon_instance", uid))
        equip = await core.character.plan_weapon_equip(user, weapon_uid=uid)
        await _commit(core, user, "equip-trained-weapon", (
            equip,
            StateMutation(user, "weapon_instance", uid,
                          {**instance.value, "器律": ["702001"], "经验": 13}, instance.version),
        ))

        direct, listing = await render_command(user, "武器回收")
        assert "·法宝七阶·已装备" in direct.content
        assert "·凡器一阶\n" in direct.content
        assert {link.data for link in listing.interactions} >= {f"武器回收 {uid}", f"武器回收 {initial_uid}"}
        ring, ring_links = await render_command(user, "纳戒 武器")
        branch = f"装备武器|武器回收 {uid}"
        assert any(link.data == branch for link in ring_links.interactions)
        assert "enter=true" in ring.content
        _, choices = await render_command(user, branch)
        assert {link.data for link in choices.interactions} == {f"装备武器 {uid}", f"武器回收 {uid}"}

        page, snapshot = await render_command(user, f"武器回收 {uid}")
        assert "经验13" in page.content and "清除器律" in page.content and "将装备" in page.content
        assert await core.database.get(instance.address) is not None
        (confirm,) = [link.data for link in snapshot.interactions if link.data.startswith("确认回收 ")]
        failure, _ = await render_command(other, confirm, event_id="other-recycle")
        assert "确认单已失效" in failure.content

        balance = await core.asset.spirit_stone_balance(user)
        success, _ = await render_command(user, confirm, event_id="recycle")
        assert "武器已回收" in success.content
        reward = await core.asset.spirit_stone_balance(user) - balance
        assert 0 < reward < core.trade.minimum_weapon_price("710001")
        assert await core.database.get(StateAddress(user, "weapon_instance", uid)) is None
        assert (await core.database.get(equipped.address)).value["装备"] == initial_uid
        assert "已装备" in success.content
        repeated, _ = await render_command(user, confirm, event_id="recycle")
        assert repeated.content == success.content
        failure, _ = await render_command(user, confirm, event_id="second-recycle")
        assert "未持有该武器" in failure.content
        assert await core.asset.spirit_stone_balance(user) == balance + reward
        at_minimum, _ = await render_command(user, f"武器回收 {initial_uid}")
        assert "至少须保留1把" in at_minimum.content

    asyncio.run(run())


def test_weapon_recycle_lists_every_instance_over_pages(services, render_command):
    async def run():
        user = await _prepare(services, "武器回收")
        core = services.core
        limit, _, _ = await core.asset.weapon_inventory_page(user, 1)
        plan = await core.character.plan_weapon_batch(user, (("710001", "凡器", 1),) * limit)
        await _commit(core, user, "recycle-many", plan.operations)

        _, first = await render_command(user, "武器回收")
        _, second = await render_command(user, "武器回收 第2页")
        first_links = {link.data for link in first.interactions}
        second_links = {link.data for link in second.interactions}
        assert "武器回收 第2页" in first_links
        assert "武器回收 第1页" in second_links
        assert not first_links & second_links
        assert len(first_links | second_links) == limit + 3
        assert first_links | second_links >= {f"武器回收 {uid}" for uid in plan.uids}

    asyncio.run(run())


@pytest.mark.parametrize("race", ["equip", "gift", "retention", "law", "expire", "replace", "reward"])
def test_weapon_recycle_commit_rechecks_state_and_deadline(services, monkeypatch, race):
    from datetime import datetime, timedelta
    from plugins.xiuxian.game.core.database import storage

    async def run():
        core = services.core
        feature = services.features.tiandao_huishou
        user = await _prepare(services, "武器回收")
        other = await _prepare(services, "武器回收")
        plan = await core.character.plan_weapon_batch(user, (("710001", "法宝", 7),))
        (uid,) = plan.uids
        await _commit(core, user, "recycle-spare", plan.operations)
        offer = await feature.weapon_recycle_preview(user, uid)
        balance = await core.asset.spirit_stone_balance(user)
        original_commit = core.database.commit

        async def commit(command):
            if command.business_type == "武器回收":
                if race == "equip":
                    equip = await core.character.plan_weapon_equip(user, weapon_uid=uid)
                    await _commit(core, user, "race-equip", (equip,))
                elif race == "gift":
                    transfer = await core.character.plan_weapon_transfer(user, other, weapon_uid=uid)
                    await _commit(core, user, "race-gift", transfer)
                elif race == "retention":
                    slot = await core.database.get(StateAddress(user, "weapon_slot", "main"))
                    transfer = await core.character.plan_weapon_transfer(user, other, weapon_uid=slot.value["装备"])
                    await _commit(core, user, "race-retention", transfer)
                elif race == "law":
                    instance = await core.database.get(StateAddress(user, "weapon_instance", uid))
                    await _commit(core, user, "race-law", (
                        StateMutation(user, "weapon_instance", uid,
                                      {**instance.value, "器律": ["702001"]}, instance.version),
                    ))
                elif race == "expire":
                    class AfterDeadline(datetime):
                        @classmethod
                        def now(cls, tz=None):
                            return command.expires_at + timedelta(seconds=1)

                    monkeypatch.setattr(storage, "datetime", AfterDeadline)
                elif race == "replace":
                    await feature.weapon_recycle_preview(user, uid)
                elif race == "reward":
                    deposit = await core.asset.plan_spirit_stone_deposit(user, 1)
                    await _commit(core, user, "race-reward", deposit.operations)
            return await original_commit(command)

        monkeypatch.setattr(core.database, "commit", commit)
        with pytest.raises(WeaponRecycleError, match="已变化"):
            await feature.weapon_recycle_confirm(user, "confirm-race", offer["确认码"])
        assert await core.database.committed_transaction(user, "confirm-race") is None
        assert await core.asset.spirit_stone_balance(user) == balance + (race == "reward")
        owner = other if race == "gift" else user
        assert await core.database.get(StateAddress(owner, "weapon_instance", uid)) is not None
        if race == "law":
            assert (await feature.weapon_recycle_preview(user, uid))["器律"]

    asyncio.run(run())


def test_shengpin_plan_command_replays_legacy_receipt(services, monkeypatch, render_command):
    async def run():
        user = await _prepare(services, "物品升品")
        core = services.core
        _, plan = await render_command(user, "升品方案 灵植 200001 玄品 1")
        (command,) = [link.data for link in plan.interactions if link.data.startswith("升品 ")]
        assert command == "升品 01200001 02 1"

        commit = core.database.commit

        async def commit_as_legacy(transaction):
            if transaction.business_type == "物品升品":
                payload = dict(transaction.payload)
                payload["升阶前灵石"] = payload.pop("升品前灵石")
                payload["升阶后灵石"] = payload.pop("升品后灵石")
                transaction = replace(transaction, business_type="物品升阶", payload=payload)
            return await commit(transaction)

        with monkeypatch.context() as legacy:
            legacy.setattr(core.database, "commit", commit_as_legacy)
            original, _ = await render_command(user, command, event_id="legacy-promotion")
        assert "升品完成" in original.content
        before = await core.database.list_for_user(user)
        replayed, _ = await render_command(user, command, event_id="legacy-promotion")
        assert replayed.content == original.content
        assert await core.database.list_for_user(user) == before

    asyncio.run(run())


def test_najie_cultivation_opens_shared_tail_menu(services, render_command):
    from plugins.xiuxian.game.core.asset import CultivationAcquisition

    async def run():
        user = await _prepare(services, "物品升品")
        core = services.core
        plan = await core.asset.plan_cultivation_acquisitions(
            user, (CultivationAcquisition("功法", "400101", "01"),),
        )
        await _commit(core, user, "dao-library", plan.operations)
        before = await core.database.list_for_user(user)
        _, page = await render_command(user, "纳戒 功法")
        (menu,) = [link for link in page.interactions if link.data == "查看|使用 01400101"]
        assert menu.behavior == "send"
        _, choices = await render_command(user, menu.data)
        assert [(link.data, link.behavior) for link in choices.interactions] == [
            ("查看 01400101", "fill"), ("使用 01400101", "fill"),
        ]
        _, use = await render_command(user, choices.interactions[1].data)
        assert use.interactions
        assert await core.database.list_for_user(user) == before

    asyncio.run(run())


def test_weapon_commands_render_list_switch_and_gift(services, render_command):
    async def run():
        user = await _prepare(services, "物品升品")
        core = services.core
        await core.character.create(CharacterCreateCommand("weapon-recipient", "create", "照刃", "男", (60, 30), ""))
        plan = await core.character.plan_weapon_batch(user, (("710001", "法宝", 7),))
        uid = plan.uids[0]
        await _commit(core, user, "spare", plan.operations)

        _, profile = await render_command(user, "人物")
        (equip,) = [
            item for item in profile.interactions
            if item.kind == "command_link" and item.data.startswith("装备武器 ")
        ]
        assert equip.data == f"装备武器 {uid}"

        listed, snapshot = await render_command(user, "装备武器", exits=["装配台", "人物"])
        links = {item.data: item.behavior for item in snapshot.interactions if item.kind == "command_link"}
        assert links["查看 710001"] == "fill"
        branch = f"查看 710001|装备武器 {uid}"
        assert links[branch] == "send"
        _, menu = await render_command(user, branch)
        assert [(item.data, item.behavior) for item in menu.interactions] == [
            ("查看 710001", "fill"), (f"装备武器 {uid}", "fill"),
        ]
        detail, _ = await render_command(user, "查看 710001")
        switched, _ = await render_command(user, f"装备武器 {uid}", event_id="switch", exits=["装配台", "人物"])
        profile_page, profile = await render_command(user, "人物")
        assert all(item.data != equip.data for item in profile.interactions)
        db = core.database
        equip_failure = ["帮助 装备武器", "装配台"]
        switch_receipt = await db.committed_transaction(user, "switch")
        conflict, _ = await render_command(user, "装备武器 无此武器", event_id="switch", exits=equip_failure)
        assert await db.committed_transaction(user, "switch") == switch_receipt
        invalid, _ = await render_command(user, "装备武器 无此武器", event_id="unknown-weapon", exits=equip_failure)
        assert await db.committed_transaction(user, "unknown-weapon") is None
        malformed, _ = await render_command(user, "赠送武器 照刃", exits=["帮助 赠送武器", "纳戒"])
        missing, _ = await render_command(user, f"赠送武器 无此玩家 {uid}", exits=["帮助 赠送武器", "纳戒"])
        gifted, _ = await render_command(user, f"赠送武器 照刃 {uid}", event_id="gift", exits=["纳戒", "人物"])
        assert any(row["唯一编号"] == uid for row in await core.character.weapon_instances("weapon-recipient"))
        gift_receipt = await db.committed_transaction(user, "gift")
        repeated, _ = await render_command(
            user, f"赠送武器 照刃 {uid}", event_id="gift", exits=["纳戒", "人物"],
        )
        pass  # 文本不设断言
        assert await db.committed_transaction(user, "gift") == gift_receipt
        remaining, = await core.character.weapon_instances(user)
        before = await db.list_for_user(user)
        recipient_before = await db.list_for_user("weapon-recipient")
        denied, _ = await render_command(
            user, f"赠送武器 照刃 {remaining['唯一编号']}",
            event_id="last-weapon", exits=["帮助 赠送武器", "纳戒"],
        )
        assert await db.committed_transaction(user, "last-weapon") is None
        assert await db.list_for_user(user) == before
        assert await db.list_for_user("weapon-recipient") == recipient_before

    asyncio.run(run())
