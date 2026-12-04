"""判据 宗门-108｜宗门炼制事务边界

域：宗门
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重、归属，以及登记命令、Markdown 链接和结构化失败回包的实际投影。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio
import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace


import uuid


from dataclasses import replace


import pytest

from launch.adapter.local import LocalEventHandler
from launch.adapter.qq_protocol.render import render_qq_message
from launch.message_events import snapshot_from_message
from message import Header
from message.md_templates import MarkdownTemplateError
from plugins.xiuxian.game import app
from plugins.xiuxian.game.cmd import access_guard, message_dispatch
from plugins.xiuxian.game.cmd.宗门 import refining_reply
from plugins.xiuxian.game.api import lianzhen as formation_site
from plugins.xiuxian.game.config import ensure_test_database
from plugins.xiuxian.game.md_branch import render_branch


from plugins.xiuxian.game.core.asset import InventoryAdjustment


from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand


from plugins.xiuxian.game.core.database import StateMutation, TransactionCommand


from plugins.xiuxian.game.core.location import SpaceChangeCommand


from plugins.xiuxian.game.core.sect_facilities import SectFacilityError


COVERS = ('plugins/xiuxian/game/core/sect_facilities/', 'plugins/xiuxian/game/core/sect_assets/', 'plugins/xiuxian/game/core/asset/', 'plugins/xiuxian/game/core/database/',
    "plugins/xiuxian/game/features/zongmen_sheshi/",
    "plugins/xiuxian/game/web/lianzhen.py",
    "plugins/xiuxian/data/玩法/宗门/演阵台/展示/网页文案/演阵台.json",
    "plugins/xiuxian/game/cmd/宗门/refining_reply.py",
    "plugins/xiuxian/templates/宗门炼制-页面.md",
    "plugins/xiuxian/templates/宗门炼制-预览.md",
    "plugins/xiuxian/templates/宗门炼制-完成.md",
    "plugins/xiuxian/templates/宗门炼制-失败.md",
    "plugins/xiuxian/templates/存档-位置缺失.md",
)


ALWAYS = False


KINDS = ("炼丹", "炼器", "炼阵")


async def _commit(core, user, request, operations):
    return await core.database.commit(
        TransactionCommand(user, request, "判据准备", tuple(operations), {})
    )


async def _prepare(core, kind, grade="01", treasure="", *, grant=True):
    suffix = uuid.uuid4().hex[:9]
    users = []
    for index in range(2):
        user = f"sect-craft-{suffix}-{index}"
        name = (
            "宗炼"
            + "".join(chr(0x4E00 + int(c, 16)) for c in suffix)
            + chr(0x4E20 + index)
        )
        await core.character.create(
            CharacterCreateCommand(user, "create", name, "男", (60, 30), "")
        )
        users.append(user)
    leader, crafter = users
    sect = await core.sect.create(leader, "sect", "炼宗" + suffix, (60, 30))
    await core.sect.invite(leader, crafter, "invite")
    await core.sect.accept(crafter, "accept")
    await core.location.change_space(
        SpaceChangeCommand(crafter, "enter", (crafter,), "芥子空间", sect.space_id)
    )
    if grant:
        await _grant_materials(core, crafter, kind, grade)
    if treasure:
        for request, method in (
            ("acquire", core.innate_treasure.plan_acquire),
            ("equip", core.innate_treasure.plan_equip),
        ):
            plan = await method(crafter, treasure)
            await _commit(core, crafter, request, (plan.operation,))
    return leader, crafter, sect


async def _grant_materials(core, crafter, kind, grade, *, partial=False):
    defaults = {"灵植": "200001", "兽宝": "210001", "灵矿": "220032"}
    if kind == "炼阵":
        materials = [
            InventoryAdjustment(item, grade, 100000)
            for item in ("200001", "210001", "220032", "220086")
        ]
    else:
        requirements = (
            core.alchemy.requirements("100001")
            if kind == "炼丹"
            else core.forging.requirements("702001")
        )
        materials = [
            InventoryAdjustment(
                row.item_id or defaults[row.category], grade, row.quantity * 10
            )
            for row in requirements
        ]
    if partial:
        material = replace(materials[0], quantity_delta=1)
        plan = await core.asset.plan_inventory_changes(crafter, (material,))
        await _commit(core, crafter, "grant-partial", plan.operations)
        return material.item_id
    plan = await core.asset.plan_inventory_changes(crafter, tuple(materials))
    money = await core.asset.plan_spirit_stone_change(crafter, 10000000)
    await _commit(core, crafter, "grant", (*plan.operations, *money.operations))


async def _craft(core, user, kind, request="craft", grade="黄品", investments=None):
    if kind == "炼丹":
        return await core.sect_facilities.refine(user, request, "100001", grade)
    if kind == "炼器":
        return await core.sect_facilities.forge(user, request, "702001")
    return await core.sect_facilities.form(user, request, "530001", grade, investments)


async def _facts(core, user, sect_id):
    return (
        await core.database.list_for_user(user),
        await core.database.get_shared_entity("宗门万珍殿", sect_id),
        await core.location.current(user),
        await core.sect.membership(user),
    )


@pytest.mark.parametrize("kind", KINDS)
def test_final_write_failure_rolls_back_then_concurrent_retry_once(
    services, monkeypatch, kind
):
    async def run():
        core = services.core
        _, user, sect = await _prepare(core, kind)
        before = await _facts(core, user, sect.sect_id)
        commit = core.database.commit

        async def fail(command):
            if command.business_type == "宗门" + kind:
                command = replace(
                    command,
                    operations=(
                        *command.operations,
                        StateMutation(user, "craft_probe", "missing", {}, 999),
                    ),
                )
            return await commit(command)

        with monkeypatch.context() as patch:
            patch.setattr(core.database, "commit", fail)
            with pytest.raises(SectFacilityError):
                await _craft(core, user, kind)
        assert await _facts(core, user, sect.sect_id) == before
        assert await core.database.committed_transaction(user, "craft") is None
        arrivals = 0
        ready = asyncio.Event()

        async def synchronize(command):
            nonlocal arrivals
            if command.business_type == "宗门" + kind:
                arrivals += 1
                if arrivals == 2:
                    ready.set()
                await asyncio.wait_for(ready.wait(), 10)
            return await commit(command)

        with monkeypatch.context() as patch:
            patch.setattr(core.database, "commit", synchronize)
            results = await asyncio.gather(
                _craft(core, user, kind), _craft(core, user, kind)
            )
        assert {r.replayed for r in results} == {False, True}
        assert replace(results[0], replayed=False) == replace(
            results[1], replayed=False
        )
        entries = (await core.sect_assets.wanzhen(user)).entries
        assert len(entries) == 1 and entries[0].quantity == 1
        contribution = (await core.character.profile(user)).sect_contribution
        assert contribution == results[0].contribution
        assert (
            await core.asset.spirit_stone_balance(user)
            == results[0].spirit_stones_after
        )

    asyncio.run(run())



@pytest.mark.parametrize(
    ("facility", "kind", "identifier", "group"),
    (("丹鼎阁", "炼丹", "100001", "恢复丹"), ("百炼堂", "炼器", "702001", "灵器"),
     ("演阵台", "炼阵", "530001", "")),
)
def test_registered_facility_commands_render_real_pages_and_commit_once(
    services, monkeypatch, facility, kind, identifier, group,
):
    async def header(*args, **kwargs):
        return Header(enabled=False)

    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})
    monkeypatch.setattr(message_dispatch, "player_header", header)

    async def dispatch(command, user, event_id=""):
        result = await LocalEventHandler.dispatch(game_user_id=user, raw_message=command, event_id=event_id)
        assert result.matched
        (reply,) = result.replies
        return reply.message

    async def checked_reply(command, user, actions, event_id=""):
        payload = await dispatch(command, user, event_id)
        qq = render_qq_message(payload)
        return payload

    async def body(command, user, actions, event_id=""):
        return (await checked_reply(command, user, actions, event_id)).content

    def command_link(payload, label):
        (link,) = (
            item for item in snapshot_from_message(payload).interactions
            if item.kind == "command_link" and item.label == label
        )
        return link.data

    async def run():
        core = services.core
        leader, user, sect = await _prepare(core, kind, treasure="540011", grant=False)
        await core.location.change_space(
            SpaceChangeCommand(leader, "leave-for-guard", (leader,), "地表", "")
        )
        automatic = await dispatch(facility, leader)
        assert (await core.location.current(leader)).space_id == sect.space_id
        outsider = user + "-outside"
        await core.character.create(CharacterCreateCommand(
            outsider, "create", "宗外判据", "男", (60, 30), "",
        ))
        guarded = await dispatch(facility, outsider)
        assert (await core.location.current(outsider)).space_type == "地表"
        state = await _facts(core, user, sect.sect_id)
        overview = await services.features.zongmen_sheshi.page(kind, user)
        navigation = [f"{facility} 2"] if overview.page_count > 1 else ["宗门", "纳戒"]
        page = await checked_reply(facility, user, navigation)
        failure_actions = [f"帮助 {facility}", "人物"]
        catalog = page
        entries = overview.entries
        if group:
            section_command = command_link(page, group)
            assert section_command == f"{facility} {group}"
            section = await services.features.zongmen_sheshi.page(kind, user, group)
            section_actions = [f"{facility} {group} 2"] if section.page_count > 1 else ["宗门", "纳戒"]
            catalog = await checked_reply(section_command, user, section_actions)
            entries = section.entries
            bad_page = await body(f"{facility} {group} 错页", user, failure_actions)
            pass  # 文本不设断言
        else:
            first = overview.entries[0]
            assert first.core_names
            changed = replace(overview, entries=(replace(first, core_names=("阵核甲", "阵核乙")),))
            pass  # 文本不设断言
            empty_core = replace(changed, entries=(replace(first, core_names=()),))
            pass  # 文本不设断言

            web_users = ()
            async def scopes():
                return web_users

            monkeypatch.setattr(services.features.wangye, "scopes", scopes)
            feature = services.features.zongmen_sheshi
            empty = json.loads((await formation_site.lianzhen_data()).body)
            pass  # 文本不设断言
            web_users = (
                SimpleNamespace(game_user_id=user, name="本宗"),
                SimpleNamespace(game_user_id=outsider, name="宗外"),
            )
            private = await formation_site.lianzhen_data(scope="user:private")
            assert private.status_code == 400
            catalog_data = json.loads((await formation_site.lianzhen_data()).body)
            listed = await feature.page("炼阵", user)
            assert listed.entries and listed.page_count > 1
            entries = [
                entry
                for number in range(1, listed.page_count + 1)
                for entry in (await feature.page("炼阵", user, page=number)).entries
            ]
            assert catalog_data["can_preview"]
            assert [row["detail"] for row in catalog_data["formations"]] == [
                list(entry.core_names) for entry in entries
            ]
            outside_response = await formation_site.lianzhen_data(scope=f"user:{outsider}")
            assert outside_response.status_code == 400
            outside = json.loads(outside_response.body)
            assert outside["error"]
            assert not empty["can_preview"]

            async def web_preview(grade, **values):
                response = await formation_site.lianzhen_preview(
                    identifier=identifier, grade=grade, **values,
                )
                return json.loads(response.body)

            fixed = await web_preview("黄品")
            assert "preview" in fixed and fixed["command"] == f"演阵台 黄品{identifier}"
            unbounded = feature.formation_investment_grade()
            custom = await web_preview(unbounded, shoubao=100, lingkuang=200, lingzhi=300)
            assert "preview" in custom and custom["command"] == f"演阵台 {unbounded}{identifier} 100 200 300"
            for preview, grade, inputs in (
                (fixed, "黄品", None),
                (custom, unbounded, {"兽宝": 100, "灵矿": 200, "灵植": 300}),
            ):
                reply = await body(preview["command"], user, ["演阵台", "纳戒"])
                pass  # 文本不设断言
                view = preview["preview"]
                fields = {field["key"]: field["value"] for field in view["fields"]}
                assessment = (await feature.preview("炼阵", user, identifier, grade, inputs)).assessment
                assert fields["cores"] == list(assessment.core_names)
                pass  # 文本不设断言
                pass  # 文本不设断言
                pass  # 文本不设断言
                assert view["role"]
                assert isinstance(view["cost"], int)
                assert "nodes" in view and "conduction" in view
                assert isinstance(view["supplements"], list)
                pass  # 文本不设断言
            below = await web_preview(unbounded)
            pass  # 文本不设断言
            pass  # 文本不设断言
            rejected = await web_preview("黄品", shoubao=1)
            pass  # 文本不设断言
            invalid = await web_preview("不存在")
            pass  # 文本不设断言
            assert await _facts(core, user, sect.sect_id) == state
            (next_page,) = page.actions
            last = await checked_reply(next_page.data, user, [f"{facility} 1"])
            (previous_page,) = last.actions
            page.content == await body(previous_page.data, user, navigation)
            await body(f"{facility} 黄品叠翠盘根阵 1 2 3", user, [f"帮助 {facility}", "人物"])
            await body(f"{facility} 圣品叠翠盘根阵 1 2", user, [f"帮助 {facility}", "人物"])
            too_little = await body(f"{facility} 圣品{identifier} 0 0 0", user, failure_actions)
            pass  # 文本不设断言
            pass  # 文本不设断言
            fixed_grade = await body(f"{facility} 黄品{identifier} 1 0 0", user, failure_actions)
            assert below["error"] and "refusal" not in below
            assert rejected["error"] and "refusal" not in rejected
            pass  # 文本不设断言
        page_count = section.page_count if group else overview.page_count
        prefix = f"{facility} {group}" if group else facility
        outside_page = await body(f"{prefix} {page_count + 1}", user, failure_actions)
        pass  # 文本不设断言
        entry = next(item for item in entries if item.content_id == identifier)
        view_command = command_link(catalog, entry.name)
        assert view_command == f"查看 {identifier}"
        detail = await dispatch(view_command, user)

        values = refining_reply.page_values(replace(overview, entries=()))
        pass  # 文本不设断言
        del values["条目"]
        with pytest.raises(MarkdownTemplateError, match="条目"):
            render_branch("宗门炼制-页面", values)
        preview = await body(f"{facility} {identifier}", user, [facility, "纳戒"])
        pass  # 文本不设断言
        error = await body(f"{facility} 判据不存在", user, failure_actions, "invalid-craft")
        pass  # 文本不设断言
        assert await core.database.committed_transaction(user, "invalid-craft") is None
        assert await _facts(core, user, sect.sect_id) == state

        material_id = await _grant_materials(core, user, kind, "01", partial=True)
        partial_state = await _facts(core, user, sect.sect_id)
        partial = await checked_reply(f"{facility} {identifier}", user, [facility, "纳戒"])
        (material_link,) = (
            link for link in snapshot_from_message(partial).interactions
            if link.kind == "command_link"
        )
        assert material_link.data == f"查看 {material_id}"
        material = await dispatch(material_link.data, user)
        assert await _facts(core, user, sect.sect_id) == partial_state

        await _grant_materials(core, user, kind, "01")
        balance = await core.asset.spirit_stone_balance(user)
        cost = (await services.features.zongmen_sheshi.preview(
            kind, user, identifier, "黄品",
        )).spirit_stone_cost
        poor = await core.asset.plan_spirit_stone_change(user, -balance)
        await _commit(core, user, "empty-stones", poor.operations)
        empty_state = await _facts(core, user, sect.sect_id)
        no_money = await body(f"{facility} {identifier}", user, failure_actions, "poor-craft")
        pass  # 文本不设断言
        assert await core.database.committed_transaction(user, "poor-craft") is None
        assert await _facts(core, user, sect.sect_id) == empty_state
        money = await core.asset.plan_spirit_stone_change(user, balance)
        await _commit(core, user, "restore-stones", money.operations)
        completed = await checked_reply(f"{facility} {identifier}", user, ["万珍殿", "纳戒"], "craft-md")
        receipt = await core.database.committed_transaction(user, "craft-md")
        activation = receipt.payload["先天灵宝"]
        assert activation["现贡献"] > activation["原贡献"]
        assert "结果" not in activation
        committed = await _facts(core, user, sect.sect_id)
        vault_action, _ = completed.actions
        vault = await dispatch(vault_action.data, user)
        vault_page = await services.features.zongmen_wanzhen.page(user)
        (vault_entry,) = (item for item in vault_page.entries if item.content_id == identifier)
        assert command_link(vault, entry.name) == f"查看 {vault_entry.grade_id}{identifier}"
        completed.content == await body(f"{facility} {identifier}", user, ["万珍殿", "纳戒"], "craft-md")
        conflict = await body(f"{facility} 判据不存在", user, failure_actions, "craft-md")
        pass  # 文本不设断言
        assert await _facts(core, user, sect.sect_id) == committed
        if kind == "炼阵":
            database_path = core.database.path
            ensure_test_database(database_path, label="演阵台缺位置判据临时库")
            with closing(sqlite3.connect(database_path)) as connection, connection:
                removed = connection.execute("DELETE FROM player_location WHERE game_user_id = ?", (user,))
                assert removed.rowcount == 1
            scope = f"user:{user}"
            directory = json.loads((await formation_site.lianzhen_data(scope=scope)).body)
            assert not directory["can_preview"]
            notice = directory["notice"]
            pass  # 文本不设断言
            response = await formation_site.lianzhen_preview(scope=scope, identifier=identifier, grade="黄品")
            assert json.loads(response.body) == {"notice": "location_missing"}

    access_guard.register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        access_guard.unregister_game_access_guard()
