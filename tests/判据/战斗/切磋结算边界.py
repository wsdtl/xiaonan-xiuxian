"""判据 战斗-193｜切磋结算边界

域：切磋 / 非资产战报 / 事务防重
规则来源：切磋纯模拟，接受事务和非资产战报失败可重试，成功后只回放。
判什么：战报写入失败不吞邀约，接受提交失败不被预存战报绕过，完成重放不重复战斗/结算。
不判什么：不判切磋胜率或战报排版。
覆盖：见 COVERS。
反例：先删邀约后写报失败，无法重试；或有孤儿战报就误认事务已完成。
"""
import asyncio
import uuid

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.database import StateAddress
from game.core.duel import DuelStartCommand

COVERS = ("game/core/duel/", "data/玩法/战斗/切磋/")
ALWAYS = False


class ReportProbe:
    def __init__(self, delegate):
        self.delegate = delegate
        self.fail = False
        self.saves = 0

    def save(self, **kwargs):
        self.saves += 1
        if self.fail:
            raise OSError("判据注入战报保存失败")
        return self.delegate.save(**kwargs)

    def load(self, key):
        return self.delegate.load(key)


async def _setup(core):
    suffix = uuid.uuid4().hex[:8]
    display = "".join(chr(ord("甲")+int(c,16)) for c in suffix)
    for uid, name in (("duel-bound-a-"+suffix, "终局甲"+display), ("duel-bound-b-"+suffix, "终局乙"+display)):
        await core.character.create(CharacterCreateCommand(uid, "create-"+uid, name, "男", (15,17), ""))
    duel = core.duel
    probe = ReportProbe(duel._battle_reports)
    duel._battle_reports = probe
    challenge = await duel.start(DuelStartCommand("duel-bound-a-"+suffix, "duel-bound-b-"+suffix, "duel-start"))
    return duel, probe, challenge


async def _pending(core, uid):
    return await core.database.get(StateAddress(uid, "duel_challenge", "main"))


def test_report_write_failure_preserves_invitation_and_accept_can_retry(services):
    async def run():
        core = services.core
        duel, probe, challenge = await _setup(core)
        a, b = challenge.game_user_id, challenge.target_leader_user_id
        before = await _pending(core, b)
        probe.fail = True
        with pytest.raises(OSError, match="战报保存失败"):
            await duel.accept(b, "duel-accept")
        assert await _pending(core, b) == before
        assert await core.database.committed_transaction(b, "duel-accept") is None
        probe.fail = False
        result = await duel.accept(b, "duel-accept")
        assert result.report_id == challenge.challenge_id
        assert await _pending(core, b) is None
    asyncio.run(run())


def test_pre_saved_report_does_not_bypass_accept_transaction(services, monkeypatch):
    async def run():
        core = services.core
        duel, probe, challenge = await _setup(core)
        a, b = challenge.game_user_id, challenge.target_leader_user_id
        commit = duel._commit
        failed = False
        async def fail_commit(*args, **kwargs):
            nonlocal failed
            if args[2] == "接受切磋" and not failed:
                failed = True
                raise RuntimeError("判据注入接受提交失败")
            return await commit(*args, **kwargs)
        monkeypatch.setattr(duel, "_commit", fail_commit)
        with pytest.raises(RuntimeError, match="接受提交失败"):
            await duel.accept(b, "duel-accept")
        assert probe.load(challenge.challenge_id) is not None
        assert await _pending(core, b) is not None
        async def forbidden(*args, **kwargs):
            raise AssertionError("保存成功、提交失败的重试不应重跑战斗")
        monkeypatch.setattr(core.combat, "execute", forbidden)
        result = await duel.accept(b, "duel-accept")
        assert result.report_id == challenge.challenge_id
        assert await _pending(core, b) is None
        assert await core.database.committed_transaction(b, "duel-accept") is not None
    asyncio.run(run())


def test_successful_duel_replay_preserves_assets_and_does_not_rerun(services, monkeypatch):
    async def run():
        core = services.core
        duel, probe, challenge = await _setup(core)
        a, b = challenge.game_user_id, challenge.target_leader_user_id
        async def states():
            rows = []
            for uid in (a, b):
                rows.append(await core.asset.snapshot(uid))
                for kind in ("character", "weapon", "companion_active"):
                    rows.append(await core.database.get(StateAddress(uid, kind, "main")))
            return tuple(rows)
        before = await states()
        result = await duel.accept(b, "duel-accept")
        async def forbidden(*args, **kwargs):
            raise AssertionError("接受成功后不应重复战斗")
        monkeypatch.setattr(core.combat, "execute", forbidden)
        repeated = await duel.accept(b, "duel-accept")
        assert repeated.replayed and repeated.report_id == result.report_id == challenge.challenge_id
        assert await states() == before
        assert probe.saves == 1
    asyncio.run(run())
