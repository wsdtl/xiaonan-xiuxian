"""判据 角色-160｜服丹与特殊改造边界

域：角色 / 战外服丹 / 特殊地点
规则来源：扣丹与效果同事务；当前准入、地点和目标一致；原请求回放原事实。
判什么：人物道侣恢复与战丹寄存，无丹突破及真实纯突破补天，易形化形洗根，失败回滚、重放及并发版本守卫。
不判什么：不判绘图、配方平衡或战斗内自动服丹。
覆盖：见 COVERS。
反例：结算前离开地点仍扣丹；切换同行后回执名称与实际目标不符；旧化形请求换种族仍成功。
"""
import asyncio
import uuid
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from game.core.asset import InventoryAdjustment
from game.core.character.contracts import CharacterCreateCommand
from game.core.companion.service import _instance_value
from game.core.database import StateAddress, StateMutation, LocationMutation, TransactionCommand
from game.core.bloodline import dna_matches_gender
from game.features.fudan import MedicineUseRequest, AutoMedicineRequest, MedicineFeatureError, MedicineFeatureConflictError
from game.features.fanben import FanbenError, FanbenConflictError
from game.features.yixing import YixingError, YixingConflictError
from game.features.xigen import XigenError, XigenConflictError
from game.features.butian import ButianError, ButianConflictError
from game.features.renwu_peiyang import CharacterBreakthroughRequest, CharacterCultivationFeatureError, CharacterCultivationConflictError
from game.features.daolv_peiyang import CompanionBreakthroughRequest, CompanionCultivationFeatureError, CompanionCultivationConflictError

COVERS = ("game/features/fudan/", "game/features/butian/", "game/features/yixing/",
          "game/features/fanben/", "game/features/xigen/", "game/core/character/",
          "game/core/companion/", "game/core/database/", "game/core/bloodline/", "game/core/player_state/", "game/features/renwu_peiyang/", "game/features/daolv_peiyang/",
          "game/cmd/修行/人物培养/", "game/cmd/修行/道侣培养/", "data/玩法/修行/人物培养/",
          "game/cmd/特殊地点/太素坊/",
          "game/cmd/特殊地点/裂天原/", "game/cmd/特殊地点/归元观/", "static/tool/butian/",
          "data/玩法/修行/自动用药/", "data/玩法/特殊地点/太素坊/",
          "data/玩法/特殊地点/裂天原/", "data/玩法/特殊地点/归元观/")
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


@pytest.mark.parametrize("kind", tuple(SPECIAL) + ("人物恢复", "道侣恢复", "人物战丹", "道侣战丹"))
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
    asyncio.run(run())


@pytest.mark.parametrize("kind,race", [(kind,race) for kind in ("易形","化形","洗根","人物补天","道侣补天","人物恢复","道侣恢复","人物战丹","道侣战丹")
    for race in ("hosting","location") if race != "location" or kind in SPECIAL])
def test_commit_rechecks_action_and_location_versions(services, monkeypatch, kind, race):
    async def run():
        core = services.core; person, item = await _prepare(services, kind)
        commit = core.database.commit; seen = False; expected = None
        async def interleave(command):
            nonlocal seen, expected
            if command.request_id == "use" and not seen:
                seen = True
                if race == "hosting":
                    await core.hosting.start(person, "host", ("闭关",), now=datetime.now(timezone.utc))
                else:
                    current = await core.location.current(person)
                    await _commit(core, person, "move", (LocationMutation(person, (15, 17), current.version),))
                expected = await _facts(core, person)
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", interleave)
        with pytest.raises(ERRORS): await _perform(services, person, kind)
        assert await _facts(core, person) == expected
    asyncio.run(run())


def test_race_replay_rejects_changed_target(services):
    async def run():
        person, _ = await _prepare(services, "化形")
        await _perform(services, person, "化形")
        with pytest.raises(FanbenConflictError):
            await services.features.fanben.change(person, "use", "魔族")
    asyncio.run(run())


def test_gender_change_preserves_bloodline_groups(services):
    async def run():
        person, _ = await _prepare(services, "易形")
        core = services.core; original = await core.bloodline.stored_dna(person)
        await _perform(services, person, "易形")
        new = await core.bloodline.stored_dna(person)
        assert original[:10] == new[:10]
        assert dna_matches_gender(new, "女")
    asyncio.run(run())


@pytest.mark.parametrize("target", ("人物", "道侣"))
def test_recovery_uses_standing_cap_instead_of_stored_base(services, target):
    async def run():
        core=services.core; person, _=await _prepare(services, target + "恢复")
        # 按正式血脉条件构造一个含血气固定加成的 DNA，不伪造能力。
        bloodline = next(row for row in core.data.entities("血脉").values()
            if any(ability.get("能力") == "固定属性加成" and
                   any(key in ability.get("属性", {}) for key in ("气血上限", "血气上限"))
                   for ability in row["能力"]))
        groups=[99]*6
        for condition in bloodline["条件"]:
            groups[int(condition["组"])-1]=condition["下限"]
        gender = "男" if target=="人物" else core.companion.definition("500001").gender
        groups[-1]=1 if gender=="男" else 0
        dna="".join(f"{number:02d}" for number in groups)
        owner=person if target=="人物" else "500001"
        state_type="bloodline_dna" if target=="人物" else "companion_dna"
        prior=await core.database.get(StateAddress(owner,state_type,"main"))
        await _commit(core,person,"bloodline",(StateMutation(owner,state_type,"main",{"DNA":dna},prior.version if prior else 0),))
        spec=await (core.character.combatant(person) if target=="人物" else core.companion.combatant(person))
        maximum=spec.attributes["血气上限"]
        if target=="人物":
            raw=await core.database.get(StateAddress(person,"character","main"))
            resources=dict(raw.value["资源"])
        else:
            raw=await core.database.get(StateAddress(person,"companion_instance","500001"))
            resources=dict(raw.value["资源"])
        assert maximum != raw.value["属性"].get("血气上限",raw.value["属性"].get("气血上限"))
        value=dict(raw.value);value["资源"]={**resources,"血气":maximum-1}
        await _commit(core,person,"almost-full",(StateMutation(person,raw.address.state_type,raw.address.state_key,value,raw.version),))
        result=await services.features.fudan.use(MedicineUseRequest(person,"recover",target,"100004"))
        assert result.before==maximum-1
        assert result.after==maximum and result.recovered==1
    asyncio.run(run())


@pytest.mark.parametrize("kind", ("道侣恢复", "道侣战丹", "自动用药"))
def test_receipts_keep_original_companion_after_switch(services, kind):
    async def run():
        core=services.core;person,_=await _prepare(services, "道侣恢复" if kind=="自动用药" else kind)
        async def perform():
            if kind=="自动用药":
                current=await core.companion.instance(person,"500001")
                return await services.features.fudan.set_automatic(AutoMedicineRequest(person,"use","道侣",not current.automatic_medicine))
            return await _perform(services,person,kind)
        first=await perform()
        active=await core.companion.active(person)
        await _mate(core,person,"500002",active.version)
        saved=await _facts(core,person)
        if kind=="自动用药":
            replay=await services.features.fudan.set_automatic(AutoMedicineRequest(person,"use","道侣",first.enabled))
        else:replay=await perform()
        assert replay==replace(first,replayed=True)
        assert await _facts(core,person)==saved
        receipt=await core.database.committed_transaction(person,"use")
        assert receipt.payload["目标编号"]=="500001"
    asyncio.run(run())


@pytest.mark.parametrize("target,source", (("人物","weapon"),("人物","cultivation"),("人物","bloodline_dna"),
    ("人物","innate_treasure"),("道侣","companion_dna"),("道侣","companion_relation"),("道侣","companion_active")))
def test_recovery_rejects_changed_standing_source(services,monkeypatch,target,source):
    async def run():
        core=services.core;person,item=await _prepare(services,target+"恢复")
        if source=="companion_dna":
            await core.bloodline.ensure_companion_dna("500001",core.companion.definition("500001").gender)
        commit=core.database.commit;expected=None
        async def interleave(command):
            nonlocal expected
            if command.request_id=="use":
                owner="500001" if source=="companion_dna" else person
                key="500001" if source=="companion_relation" else "main"
                operation=next(op for op in command.operations if isinstance(op,StateMutation) and op.state_type==source)
                await commit(TransactionCommand(person,"source-change","判据准备",(
                    StateMutation(owner,source,key,operation.value,operation.expected_version),),{}))
                expected=await _facts(core,person)
            return await commit(command)
        monkeypatch.setattr(core.database,"commit",interleave)
        with pytest.raises(ERRORS):await _perform(services,person,target+"恢复")
        assert await _facts(core,person)==expected
        assert sum(s.quantity for s in await core.asset.inventory_stacks(person,item))==3
    asyncio.run(run())


@pytest.mark.parametrize("kind", ("易形","化形","洗根","人物补天","道侣补天","人物战丹","道侣战丹"))
def test_same_request_concurrency_consumes_once(services,kind):
    async def run():
        core=services.core;person,item=await _prepare(services,kind)
        results=await asyncio.gather(*(_perform(services,person,kind) for _ in range(2)))
        assert sum(not result.replayed for result in results)==1
        assert sum(s.quantity for s in await core.asset.inventory_stacks(person,item))==2
        assert replace(results[0],replayed=True)==replace(results[1],replayed=True)
    asyncio.run(run())


def test_gender_change_replays_when_same_request_commits_between_character_and_dna(services,monkeypatch):
    """强制同请求在读取性别后、读取DNA前提交，不能把跨版本快照误报成坏存档。"""
    async def run():
        core=services.core
        person,item=await _prepare(services,"易形")
        original=core.bloodline.dna_guard
        completed=None
        async def guard(user,gender):
            nonlocal completed
            if completed is None:
                completed=False
                completed=await _perform(services,person,"易形")
            return await original(user,gender)
        monkeypatch.setattr(core.bloodline,"dna_guard",guard)
        result=await _perform(services,person,"易形")
        assert result.replayed and completed.replayed is False
        assert replace(result,replayed=False)==completed
        assert sum(row.quantity for row in await core.asset.inventory_stacks(person,item))==2
    asyncio.run(run())


def test_gender_change_keeps_data_error_without_committed_receipt(services,monkeypatch):
    async def run():
        from game.core.data import JsonDataError
        core=services.core
        person,item=await _prepare(services,"易形")
        async def invalid(user,gender): raise JsonDataError("人物DNA无效")
        monkeypatch.setattr(core.bloodline,"dna_guard",invalid)
        with pytest.raises(JsonDataError,match="人物DNA无效"):
            await _perform(services,person,"易形")
        assert sum(row.quantity for row in await core.asset.inventory_stacks(person,item))==3
        assert await core.database.committed_transaction(person,"use") is None
    asyncio.run(run())


@pytest.mark.parametrize("target", ("人物","道侣"))
def test_battle_medicine_duplicate_does_not_consume(services,target):
    async def run():
        core=services.core;person,item=await _prepare(services,target+"战丹")
        await _perform(services,person,target+"战丹")
        saved=await _facts(core,person)
        with pytest.raises(ERRORS):await _perform(services,person,target+"战丹","second")
        assert await _facts(core,person)==saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", ("易形","化形","洗根","人物补天","道侣补天"))
def test_special_receipt_replays_after_leaving_location(services,kind):
    async def run():
        core=services.core;person,_=await _prepare(services,kind)
        first=await _perform(services,person,kind)
        current=await core.location.current(person)
        await _commit(core,person,"leave",(LocationMutation(person,(15,17),current.version),))
        assert await _perform(services,person,kind)==replace(first,replayed=True)
    asyncio.run(run())


@pytest.mark.parametrize("target", ("人物", "道侣"))
def test_attributed_breakthrough_nodes_reject_correction_without_charge(services, target):
    """遍历正式有属性突破节点；拒绝补正时不扣特殊丹、不写角色与回执。"""
    async def run():
        core = services.core
        person, item = await _prepare(services, target + "补天")
        medicines = tuple(row for row in core.data.entities("丹药").values()
            if row["使用效果"]["类型"] == "境界突破"
            and row["使用效果"]["永久属性"])
        assert medicines
        for medicine in medicines:
            medicine_id = medicine["编号"]
            realm = medicine["使用效果"]["目标境界"]
            state_type = "character" if target == "人物" else "companion_instance"
            key = "main" if target == "人物" else "500001"
            raw = await core.database.get(StateAddress(person, state_type, key))
            value = dict(raw.value)
            value["境界"] = realm
            value["突破记录"] = [{"目标境界": realm, "突破丹": medicine_id}]
            await _commit(core, person, "node-" + medicine_id,
                (StateMutation(person, state_type, key, value, raw.version),))
            before = await _facts(core, person)
            request_id = "correct-" + medicine_id
            with pytest.raises(ButianError, match="只有纯突破节点可以补正"):
                await services.features.butian.apply(person, request_id, target, realm, medicine_id)
            assert await _facts(core, person) == before
            assert await core.database.committed_transaction(person, request_id) is None
        assert sum(stack.quantity for stack in await core.asset.inventory_stacks(person, item)) == 3
    asyncio.run(run())


@pytest.mark.parametrize("target", ("人物", "道侣"))
def test_pure_breakthrough_and_correction_apply_only_once(services, target):
    async def run():
        core=services.core;person,_=await _prepare(services,target+"补天")
        state_type="character" if target=="人物" else "companion_instance"
        key="main" if target=="人物" else "500001"
        before=await core.database.get(StateAddress(person,state_type,key))
        assert before.value["突破记录"][-1]["突破丹"]==""
        first=await _perform(services,person,target+"补天")
        after=await core.database.get(StateAddress(person,state_type,key))
        permanent=core.data.entity("丹药","140002")["使用效果"]["永久属性"]
        for name,value in permanent.items():
            assert after.value["属性"][name]-before.value["属性"][name]==value
        assert after.value["突破记录"][-1]["补正来源丹药"]=="140002"
        saved=await _facts(core,person)
        with pytest.raises(ButianError,match="已经补正"):
            await _perform(services,person,target+"补天","second-correction")
        assert await _facts(core,person)==saved
        with pytest.raises(ButianConflictError):
            await services.features.butian.apply(person,"use",target,"510002","140001")
        assert await _facts(core,person)==saved
    asyncio.run(run())


@pytest.mark.parametrize("target", ("人物", "道侣"))
@pytest.mark.parametrize("stock", (False,True))
def test_breakthrough_without_medicine_never_consumes_stock(services,target,stock):
    async def run():
        core=services.core;person=await _person(services)
        state_type="character" if target=="人物" else "companion_instance"
        key="main" if target=="人物" else "500001"
        if target=="道侣":await _mate(core,person)
        raw=await core.database.get(StateAddress(person,state_type,key))
        value=dict(raw.value);value["等级"]=core.growth.realm(value["境界"]).maximum_level
        await _commit(core,person,"level-cap",(StateMutation(person,state_type,key,value,raw.version),))
        if stock:
            grant=await core.asset.plan_inventory_changes(person,(InventoryAdjustment("140001","05",2),))
            await _commit(core,person,"grant-breakthrough",grant.operations)
        before=await core.database.get(StateAddress(person,state_type,key))
        inventory=await core.asset.inventory_stacks(person,"140001")
        feature=services.features.renwu_peiyang if target=="人物" else services.features.daolv_peiyang
        request_type=CharacterBreakthroughRequest if target=="人物" else CompanionBreakthroughRequest
        first=await feature.breakthrough(request_type(person,"without-medicine"))
        after=await core.database.get(StateAddress(person,state_type,key))
        assert after.value["境界"]=="510002"
        expected_growth=core.growth.cultivator_attribute_growth(after.value["等级"]-before.value["等级"])
        for name,value in before.value["属性"].items():
            growth_key="气血上限" if name=="血气上限" else name
            assert after.value["属性"][name]==value+expected_growth.get(growth_key,0)
        assert after.value["突破记录"][-1]=={"目标境界":"510002","突破丹":"","补正来源丹药":None}
        assert first.medicine_name==first.medicine_grade==""
        assert await core.asset.inventory_stacks(person,"140001")==inventory
        replay=await feature.breakthrough(request_type(person,"without-medicine"))
        assert replace(replay,replayed=False)==first
        errors=(CharacterCultivationConflictError,CompanionCultivationConflictError)
        with pytest.raises(errors):await feature.breakthrough(request_type(person,"without-medicine","140001"))
    asyncio.run(run())


@pytest.mark.parametrize("target", ("人物", "道侣"))
def test_missing_medicine_fact_is_not_treated_as_pure_breakthrough(services,target):
    async def run():
        core=services.core;person,_=await _prepare(services,target+"补天")
        state_type="character" if target=="人物" else "companion_instance"
        key="main" if target=="人物" else "500001"
        raw=await core.database.get(StateAddress(person,state_type,key))
        value=dict(raw.value);value["突破记录"]=[{"目标境界":"510002","补正来源丹药":None}]
        await _commit(core,person,"remove-fact",(StateMutation(person,state_type,key,value,raw.version),))
        saved=await _facts(core,person)
        with pytest.raises(ButianError,match="缺少用丹事实"):
            await _perform(services,person,target+"补天")
        assert await _facts(core,person)==saved
    asyncio.run(run())


@pytest.mark.parametrize("target", ("人物", "道侣"))
def test_correction_view_lists_definitions_without_source_stock(services,target):
    async def run():
        core=services.core;person,_=await _prepare(services,target+"补天")
        assert not await core.asset.inventory_stacks(person,"140002")
        page=await services.features.butian.page(person)
        row=next(row for row in page["targets"] if row["kind"]==target)
        assert row["correctable"] and not row["reason"]
        assert {"id":"140002"} in row["legal"]
        source=next(row for row in page["candidates"] if row["id"]=="140002")
        assert source=={"id":"140002","name":core.data.entity("丹药","140002")["名称"],"permanent":{"神魂上限":12}}
    asyncio.run(run())


@pytest.mark.parametrize("target", ("人物", "道侣"))
def test_correction_keeps_original_companion_and_rejects_switch_race(services,monkeypatch,target):
    async def run():
        core=services.core;person,_=await _prepare(services,target+"补天")
        first=await _perform(services,person,target+"补天")
        if target=="道侣":
            active=await core.companion.active(person)
            await _mate(core,person,"500002",active.version)
        assert await _perform(services,person,target+"补天")==replace(first,replayed=True)
        if target=="道侣":
            other,_=await _prepare(services,"道侣补天")
            commit=core.database.commit
            async def interleave(command):
                if command.request_id=="use":
                    active=await core.companion.active(other)
                    await _mate(core,other,"500002",active.version)
                return await commit(command)
            monkeypatch.setattr(core.database,"commit",interleave)
            with pytest.raises(ButianError):await _perform(services,other,"道侣补天")
            assert sum(s.quantity for s in await core.asset.inventory_stacks(other,"160002"))==3
    asyncio.run(run())


@pytest.mark.parametrize("target", ("人物", "道侣"))
def test_pure_breakthrough_rolls_back_and_parallel_request_replays(services,monkeypatch,target):
    async def run():
        core=services.core;person=await _person(services)
        if target=="道侣":await _mate(core,person)
        kind="character" if target=="人物" else "companion_instance"
        key="main" if target=="人物" else "500001"
        raw=await core.database.get(StateAddress(person,kind,key));value=dict(raw.value)
        value["等级"]=core.growth.realm(value["境界"]).maximum_level
        await _commit(core,person,"top",(StateMutation(person,kind,key,value,raw.version),))
        feature=services.features.renwu_peiyang if target=="人物" else services.features.daolv_peiyang
        request_type=CharacterBreakthroughRequest if target=="人物" else CompanionBreakthroughRequest
        commit=core.database.commit;saved=await _facts(core,person)
        async def fail(command):
            if command.request_id=="pure":
                command=replace(command,operations=(*command.operations,StateMutation(person,"probe","main",{},999)))
            return await commit(command)
        monkeypatch.setattr(core.database,"commit",fail)
        with pytest.raises((CharacterCultivationFeatureError,CompanionCultivationFeatureError,CharacterCultivationConflictError,CompanionCultivationConflictError)):
            await feature.breakthrough(request_type(person,"pure"))
        assert await _facts(core,person)==saved
        monkeypatch.setattr(core.database,"commit",commit)
        results=await asyncio.gather(*(feature.breakthrough(request_type(person,"pure")) for _ in range(2)))
        assert sum(not row.replayed for row in results)==1
        assert all(row.medicine_name==row.medicine_grade=="" for row in results)
        raw=await core.database.get(StateAddress(person,kind,key))
        assert len(raw.value["突破记录"])==1
    asyncio.run(run())


@pytest.mark.parametrize("target", ("人物", "道侣"))
@pytest.mark.parametrize("invalid", ("not-ready","top-realm","wrong-medicine"))
def test_no_medicine_does_not_bypass_breakthrough_prerequisites(services,target,invalid):
    async def run():
        core=services.core;person=await _person(services)
        if target=="道侣":await _mate(core,person)
        kind="character" if target=="人物" else "companion_instance"
        key="main" if target=="人物" else "500001"
        if invalid!="not-ready":
            raw=await core.database.get(StateAddress(person,kind,key));value=dict(raw.value)
            if invalid=="top-realm":value["境界"]="510020"
            value["等级"]=core.growth.realm(value["境界"]).maximum_level
            await _commit(core,person,"prepare",(StateMutation(person,kind,key,value,raw.version),))
        feature=services.features.renwu_peiyang if target=="人物" else services.features.daolv_peiyang
        request_type=CharacterBreakthroughRequest if target=="人物" else CompanionBreakthroughRequest
        saved=await _facts(core,person)
        with pytest.raises((CharacterCultivationFeatureError,CompanionCultivationFeatureError)):
            await feature.breakthrough(request_type(person,"bad","100004" if invalid=="wrong-medicine" else ""))
        assert await _facts(core,person)==saved
    asyncio.run(run())


def test_correction_page_selects_definition_without_grade_or_stock():
    """实际执行页面脚本：定义来源可选择并生成补天命令，不依赖品级与库存字段。"""
    import shutil
    import subprocess
    from pathlib import Path
    node=shutil.which("node")
    if node is None:pytest.skip("没有 Node.js")
    harness=r"""
const vm=require('vm');
const fs=require('fs');
const assert=require('assert');
class Element {
  constructor(tag){this.tag=tag;this.children=[];this.textContent='';this.className='';}
  append(...nodes){for(const n of nodes){this.children.push(n);if(n&&typeof n==='object')n.parentNode=this;}}
  after(node){const p=this.parentNode;p.children.splice(p.children.indexOf(this)+1,0,node);node.parentNode=p;}
  querySelectorAll(){return [];}
}
const nodes={};
const context={document:{createElement:tag=>new Element(tag),getElementById:id=>nodes[id]||(nodes[id]=new Element(id))},
  location:{search:''},localStorage:{getItem:()=>'',setItem:()=>{}},URLSearchParams,
  setTimeout:fn=>fn(),fetch:async()=>({json:async()=>({scopes:[]})})};
vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8')+`
CANDIDATES=[{id:'140002',name:'凝魂丹',permanent:{'神魂上限':12}}];
UI={'候选丹':'属性来源','丹药':'另耗丹药'};
MEDICINE={id:'160002',name:'九霄补天丹'};
globalThis.result=renderMeds({kind:'人物',realm:'炼气',legal:[{id:'140002'}]});`,context);
function texts(node){return [node.textContent,...node.children.flatMap(n=>typeof n==='object'?texts(n):[String(n)])];}
const rendered=texts(context.result).join('|');
assert(rendered.includes('凝魂丹'));
assert(rendered.includes('神魂上限+12'));
assert(rendered.includes('补天 人物 炼气 140002'));
assert(!rendered.includes('undefined'));
"""
    result=subprocess.run([node,"-e",harness,str(Path("static/tool/butian/app.js").resolve())],capture_output=True,text=True,encoding="utf-8")
    assert result.returncode==0,result.stdout+result.stderr
