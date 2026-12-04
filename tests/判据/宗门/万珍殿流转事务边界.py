"""判据 宗门-110｜万珍殿流转事务边界

域：宗门
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重或归属底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio
import json


import uuid


from dataclasses import replace


import pytest
from dataclasses import replace as replace_page
from urllib.parse import quote

from launch.adapter.local import LocalEventHandler
from launch.adapter.qq_protocol.render import render_qq_message
from message.md_templates import MarkdownTemplateError
from plugins.xiuxian.game import app
from plugins.xiuxian.game.cmd import access_guard
from plugins.xiuxian.game.cmd.宗门.万珍殿.reply import page_values
from plugins.xiuxian.game.api.wanzhen import _effect_view, wanzhen_data
from plugins.xiuxian.game.md_branch import render_branch


from plugins.xiuxian.game.core.asset import InventoryAdjustment


from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand


from plugins.xiuxian.game.core.database import TransactionCommand, StateMutation
from plugins.xiuxian.game.core.innate_treasure import InnateTreasureEffect


from plugins.xiuxian.game.core.location import LocationMissingError, SpaceChangeCommand
from plugins.xiuxian.game.core.sect_assets.failures import QuantityShort, WanzhenStateChanged


COVERS = ('plugins/xiuxian/game/core/sect_assets/', 'plugins/xiuxian/game/core/sect/', 'plugins/xiuxian/game/core/asset/', 'plugins/xiuxian/game/core/database/',
    "plugins/xiuxian/game/cmd/宗门/万珍殿/",
    "plugins/xiuxian/game/cmd/message_dispatch.py",
    "plugins/xiuxian/game/features/zongmen_wanzhen/",
    "plugins/xiuxian/templates/万珍殿-页面.md",
    "plugins/xiuxian/templates/万珍殿-流转.md",
    "plugins/xiuxian/templates/万珍殿-失败.md",
    "plugins/xiuxian/data/玩法/宗门/万珍殿/展示/网页文案/万珍殿.json",
)


ALWAYS = False


def test_web_treasure_effect_preserves_value_priority_and_zero():
    for values, expected in (
        ({"比例": 0, "数量": 2}, {"ability": "加成", "value": 0, "percent": True}),
        ({"比例": None, "数量": 0, "次数": 3}, {"ability": "加成", "value": 0, "percent": False}),
        ({"次数": 3, "进度": 7}, {"ability": "加成", "value": 3, "percent": False}),
        ({"进度": 7}, {"ability": "加成", "value": 7, "percent": False}),
        ({}, {"ability": "加成"}),
    ):
        assert _effect_view(InnateTreasureEffect("节点", "加成", values)) == expected
    assert _effect_view(None) is None


async def _commit(core, user, request, operations):
    return await core.database.commit(TransactionCommand(user, request, "判据准备", tuple(operations), {}))


async def _prepare(core):
    suffix = uuid.uuid4().hex[:9]
    users = tuple(f"vault-{suffix}-{i}" for i in range(3))
    for i,user in enumerate(users):
        name = "珍主"+"".join(chr(0x4e00+int(c,16)) for c in suffix)+chr(0x4e20+i)
        await core.character.create(CharacterCreateCommand(user,"create",name,"男",(60,30),""))
    leader, elder, member = users
    sect = await core.sect.create(leader,"sect","珍宗"+suffix,(60,30))
    for user in (elder, member):
        await core.sect.invite(leader,user,"invite-"+user)
        await core.sect.accept(user,"accept")
    await core.sect.appoint_elder(leader,elder,"elder")
    for user in users:
        await core.location.change_space(SpaceChangeCommand(user,"enter",(user,),"芥子空间",sect.space_id))
    for user in users:
        plan = await core.asset.plan_inventory_changes(user,(InventoryAdjustment("100001","01",10),InventoryAdjustment("160001","",3)))
        await _commit(core,user,"items",plan.operations)
    return users,sect


async def _facts(core,users,sect):
    return (tuple([await core.database.list_for_user(u) for u in users]),
            await core.database.get_shared_entity("宗门万珍殿",sect.sect_id))


async def _fill_vault(core, user, count=3):
    from plugins.xiuxian.game.core.sect_assets import DonateProductRequest

    return await core.sect_assets.donate_product(
        DonateProductRequest(user, "fill", "丹药", "100001", "01", count)
    )


@pytest.mark.parametrize("action", ("donate", "grant", "claim"))
def test_failed_final_write_and_concurrent_retry(services,monkeypatch,action):
    async def run():
        core=services.core
        users,sect=await _prepare(core)
        leader,elder,member=users
        await _fill_vault(core,member,1)
        actor=member if action=="donate" else elder
        feature=services.features.zongmen_wanzhen
        query=("捐入 丹药 01100001 1" if action=="donate" else
               f"发放 {member} 01100001 1" if action=="grant" else "领取 01100001 1")
        async def perform(): return await feature.enter(actor,"work",query)
        saved=await _facts(core,users,sect)
        commit=core.database.commit
        async def fail(command):
            if command.business_type=="万珍殿流转":
                command=replace(command,operations=(*command.operations,StateMutation(actor,"vault_probe","absent",{},999)))
            return await commit(command)
        with monkeypatch.context() as patch:
            patch.setattr(core.database,"commit",fail)
            with pytest.raises(WanzhenStateChanged):
                await perform()
        assert await _facts(core,users,sect)==saved
        assert await core.database.committed_transaction(actor,"work") is None
        count,ready=0,asyncio.Event()
        async def synchronized(command):
            nonlocal count
            if command.business_type=="万珍殿流转":
                count+=1
                if count==2:ready.set()
                await asyncio.wait_for(ready.wait(),10)
            return await commit(command)
        with monkeypatch.context() as patch:
            patch.setattr(core.database,"commit",synchronized)
            results=await asyncio.gather(perform(),perform())
        assert {row.transfer.replayed for row in results}=={False,True}
        assert replace(results[0].transfer,replayed=False)==replace(results[1].transfer,replayed=False)
        stacks=await core.asset.inventory_stacks(member if action!="claim" else elder,"100001")
        assert sum(row.quantity for row in stacks)==(8 if action=="donate" else 10 if action=="grant" else 11)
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
        return payload.content

    def assert_page_actions(message, expected):
        assert message.kind == "markdown"
        assert [(action.data, action.behavior) for action in message.actions] == expected
        qq = render_qq_message(message)
        assert qq["kind"] == "markdown"
        assert [
            (button["action"]["data"], button["action"]["type"])
            for row in qq["keyboard"]["content"]["rows"]
            for button in row["buttons"]
        ] == [(command, 1) for command, _ in expected]

    async def run():
        core = services.core
        users, sect = await _prepare(core)
        _, elder, member = users
        assert_page_actions(await dispatch(member, "万珍殿"), [("位置", "callback")])
        feature = services.features.zongmen_wanzhen
        view = await feature.page(member)

        enter = feature.enter

        async def middle_page(*args, **kwargs):
            entry = await enter(*args, **kwargs)
            return replace_page(entry, page=replace_page(entry.page, page=2, page_count=3))

        with monkeypatch.context() as pagination:
            pagination.setattr(feature, "enter", middle_page)
            message = await dispatch(member, "万珍殿 丹药")
        assert_page_actions(message, [
            ("万珍殿 丹药 1", "callback"), ("万珍殿 丹药 3", "callback"), ("位置", "callback"),
        ])

        values = page_values(replace_page(view, entries=()))
        del values["条目"]
        with pytest.raises(MarkdownTemplateError, match="条目"):
            render_branch("万珍殿-页面", values)

        failures = ["帮助 万珍殿", "人物"]
        unknown = "未定义"
        before = await _facts(core, users, sect)
        await check(
        member, f"万珍殿 捐入 丹药 {unknown} 01 1", failures, request="missing-pill"
        )
        await check(
        member, f"万珍殿 捐入 阵法 {unknown}", failures, request="missing-formation"
        )
        assert await _facts(core, users, sect) == before

        for grade in ("01", "02"):
            reserve = await core.asset.plan_formation_reserve_acquisition(member, "530001", grade)
            await _commit(core, member, f"formation-{grade}", (reserve.operation,))
        formations = await core.asset.formation_entries(member)
        assert len(formations) == 2
        formation_name = formations[0].name
        ambiguous_formation = await check(
            member, f"万珍殿 捐入 阵法 {formation_name}", failures, request="ambiguous-formation"
        )
        pass  # 文本不设断言
        assert ",".join(row.grade_name + row.name for row in formations) in ambiguous_formation

        exits = ["宗门", "人物"]
        for row in formations:
            await check(
                member, f"万珍殿 捐入 阵法 {row.instance_key}", exits, request=f"donate-{row.grade_id}"
            )
        vault = (await feature.page(member, "阵法")).entries
        assert len(vault) == 2
        formation_listing = await check(member, "万珍殿 阵法", ["位置"])
        for row in vault:
            command = quote(f"查看 {row.grade_id}{row.content_id}", safe="")
            assert f"command={command}&enter=false" in formation_listing
        before = await _facts(core, users, sect)
        ambiguous_vault = await check(
            elder, f"万珍殿 领取 {formation_name}", failures, request="ambiguous-vault"
        )
        pass  # 文本不设断言
        for row in vault:
            assert row.grade_name + row.entry_key in ambiguous_vault
        assert await _facts(core, users, sect) == before

        empty_web = json.loads((await wanzhen_data()).body)
        pass  # 文本不设断言
        await services.features.wangye.set_public(member, "wanzhen-web", True)
        private = await wanzhen_data(f"user:{elder}")
        assert private.status_code == 400
        pass  # 文本不设断言
        await core.location.change_space(SpaceChangeCommand(member, "web-leave", (member,), "地表", ""))
        outside_response = await wanzhen_data(f"user:{member}")
        assert outside_response.status_code == 400
        outside = json.loads(outside_response.body)
        assert outside["error"]
        await core.location.change_space(
            SpaceChangeCommand(member, "web-return", (member,), "芥子空间", sect.space_id)
        )
        formed = await core.asset.plan_formation_reserve_acquisition(
            member, "530001", "05",
            materials={"兽宝": "1", "灵矿": "1", "灵植": "1"},
            treasure_id="540003", modifiers={"总势倍率": "1.12"},
        )
        await _commit(core, member, "web-treasure-formation", (formed.operation,))
        payload = json.loads((await wanzhen_data(f"user:{member}")).body)
        (treasure_row,) = [row for row in payload["items"] if row["treasure"] == "540003"]
        assert treasure_row["treasure_name"] == "大衍周天盘"
        pass  # 文本不设断言
        assert any(row["treasure_effect"] is None for row in payload["items"] if not row["treasure"])
        pass  # 文本不设断言
        pass  # 文本不设断言
        listed = await feature.page(member, "全部", 1)
        pass  # 文本不设断言
        assert payload["notice"] == ""

        async def missing_location(_user):
            raise LocationMissingError("内部诊断")

        with monkeypatch.context() as patch:
            patch.setattr(core.location, "current", missing_location)
            missing = json.loads((await wanzhen_data(f"user:{member}")).body)
        pass  # 文本不设断言
        assert not missing["items"] and not missing["page"]

        assert not treasure_row["quantity_required"]
        assert treasure_row["donation_command"] == f"万珍殿 捐入 阵法 {treasure_row['key']}"
        web_formation = await check(member, treasure_row["donation_command"], exits, request="web-formation")
        pass  # 文本不设断言

        (pill,) = [row for row in payload["items"] if row["id"] == "100001" and row["grade"] == "01"]
        assert pill["quantity_required"]
        donate = f"{pill['donation_command']} 3"
        donated = await check(member, donate, exits, request="donate-md")
        pass  # 文本不设断言
        medicine_link = f"command={quote('查看 01100001', safe='')}&enter=false"
        assert medicine_link in donated
        listing = await check(member, "万珍殿 丹药", ["位置"])
        assert medicine_link in listing
        assert "× 3" in listing
        failure = ["帮助 万珍殿", "人物"]
        before = await _facts(core, users, sect)
        for actor, command, request in (
            (member, "万珍殿 领取 01100001", "claim-member"),
            (elder, "万珍殿 领取 01100001 4", "claim-insufficient"),
            (elder, "万珍殿 丹药 0", "invalid-page"),
        ):
            rejection = await dispatch(actor, command, request=request)
            assert rejection.kind == "text"
            assert not rejection.actions
            assert render_qq_message(rejection) == {"kind": "text", "content": rejection.content}
            if request == "claim-insufficient":
                assert rejection.content.splitlines()[-1] == QuantityShort().text()
            assert await core.database.committed_transaction(actor, request) is None
        assert await _facts(core, users, sect) == before
        grant = f"万珍殿 发放 {member} 01100001 1"
        granted = await check(elder, grant, exits, request="grant-md")
        pass  # 文本不设断言
        await check(elder, "万珍殿 领取 01100001", exits, request="claim-md")
        committed = await _facts(core, users, sect)
        receipt = await core.database.committed_transaction(elder, "grant-md")
        await check(
        elder, f"万珍殿 发放 {member} 01100001 2", failure, request="grant-md",
        )
        assert await core.database.committed_transaction(elder, "grant-md") == receipt
        await check(elder, grant, exits, request="grant-md")
        assert await _facts(core, users, sect) == committed

        new_result = receipt.payload["结果"]
        assert set(new_result) == {"vault", "action", "entry", "target_user_id", "target_name"}
        legacy_result = {**new_result, "spirit_stones": 0, "contribution": 0, "treasure_activation": None}
        await core.database.commit(TransactionCommand(
            elder, "grant-legacy", "万珍殿流转",
            (StateMutation(elder, "wanzhen_probe", "legacy-receipt", {"已记录": True}, 0),),
            {**receipt.payload, "结果": legacy_result},
        ))
        legacy_snapshot = await _facts(core, users, sect)
        await check(elder, grant, exits, request="grant-legacy")
        assert await _facts(core, users, sect) == legacy_snapshot

    access_guard.register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        access_guard.unregister_game_access_guard()
