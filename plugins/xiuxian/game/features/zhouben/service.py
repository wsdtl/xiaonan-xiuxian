"""周本的场次、首领装配和单场事务。"""
from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
import json
from random import Random
from uuid import uuid4

from plugins.xiuxian.game.core.action_group import ActionGroupError
from plugins.xiuxian.game.core.asset import CultivationAcquisition
from plugins.xiuxian.game.core.battle_rewards import LootRules, allocate_battle_loot
from plugins.xiuxian.game.core.combat import CombatantSpec, CombatBuildRef, CombatGroupSpec, CombatRequest, CombatReportSpec, StandingBaseSources, generate_five_elements, prepare_weapon_momentum, technique_fixed_bonus
from plugins.xiuxian.game.core.data import JsonDataError, materialize
from plugins.xiuxian.game.core.database import DatabaseError, StateAddress, StateConflictError, StateMutation, TransactionCommand, replay_after_race
from plugins.xiuxian.game.core.enemy import EnemyDrop, EnemyReward
from plugins.xiuxian.game.core.player_state import PlayerStateError, PlayerStateService

from .configuration import load_event
from .contracts import Challenge, WeeklyEvent, WeeklyPreview
from .failures import WeeklyError, action_group_failure

GUARD = "自主空闲或休息且可行动"
BUSINESS = "周本结算"


class WeeklyFeature:
    def __init__(self, data, database, action_group, player_state, growth, character,
                 companion, asset, forging, combat, reports):
        self._database = database
        self._groups = action_group
        self._growth = growth
        self._character = character
        self._companion = companion
        self._asset = asset
        self._combat = combat
        self._reports = reports
        player_state.validate_guard_rule(GUARD)
        action_group.require_common_action("周本", "周本玩法")
        rules = data.dataset("战斗规则")
        self._five_elements = rules["五行"]
        self._categories = data.build_card_sections()
        self._loot = LootRules.load(rules["战利品分配"], self._categories)
        self._defaults = {
            key: float(value["默认值"])
            for key, value in data.dataset("战斗字段定义")["属性"].items()
        }
        self._roles = {
            row["阶梯"]: row for row in data.dataset("角色规则")["敌方修士"]["阶梯"]
        }
        growth_keys = growth.cultivator_attribute_growth(0).keys()
        self._events = tuple(
            load_event(data, asset, forging, self._roles, self._categories, growth_keys, record)
            for record in data.numbered_entities() if record.section == "周本活动"
        )
        windows = sorted((event.opens, event.closes) for event in self._events if event.opens)
        if any(previous[1] > current[0] for previous, current in zip(windows, windows[1:])):
            raise JsonDataError("已启用的周本开放窗口不可重叠")

    def current(self, now=None):
        now = now or datetime.now(timezone.utc)
        return next((event for event in self._events
                     if event.opens is not None and event.opens <= now < event.closes), None)

    def require_current(self) -> WeeklyEvent:
        event = self.current()
        if event is None:
            raise WeeklyError("当前没有开放的周本.")
        return event

    @staticmethod
    def challenge(event: WeeklyEvent, tier: str) -> Challenge:
        if tier not in event.challenges:
            raise WeeklyError("请从本期挑战阶级中选择.")
        return event.challenges[tier]

    async def preview(self, game_user_id: str, tier: str) -> WeeklyPreview:
        event = self.require_current()
        challenge = self.challenge(event, tier)
        try:
            group = await self._groups.group_for_user(game_user_id)
        except ActionGroupError as exc:
            raise action_group_failure(exc.code) from exc
        players = await self._character.public_profiles(group.participant_user_ids)
        companions = await asyncio.gather(
            *(self._companion.active(user) for user in group.participant_user_ids)
        )
        return WeeklyPreview(
            event=event,
            challenge=challenge,
            grade_name=self._asset.grade(challenge.grade).name,
            players=tuple(player.name for player in players),
            companions=tuple(
                self._companion.definition(active.companion_id).name
                for active in companions if active
            ),
            can_start=group.leader_user_id == game_user_id,
        )

    def boss(self, event, challenge, seed):
        raw = event.boss
        level = challenge.level
        growth = self._growth.cultivator_attribute_growth(level - 1)
        fixed = Counter()
        grade_multiplier = self._asset.ability_multiplier(challenge.grade)
        for category, _, card in event.build:
            if category == "功法":
                fixed.update(technique_fixed_bonus(card, grade_multiplier))
        sources = StandingBaseSources(
            creation={key: self._defaults[key] for key in growth},
            level_growth={key: value * raw["等级成长倍率"][key] for key, value in growth.items()},
            technique_fixed=fixed,
        )
        attributes = {**self._defaults, **sources.standing_base()}
        base_speed = self._defaults["速度"] + challenge.role["每级速度"] * (level - 1)
        attributes["速度"] = base_speed * raw["基础速度倍率"] + fixed["速度"]
        attributes["控制抵抗率"] = challenge.role["固定控制抵抗率"]
        attributes["韧性"] = challenge.role["固定韧性"]
        weapon = event.weapon
        for key, value in weapon["效果"].items():
            attributes[key] += value
        coefficients = weapon["攻魂系数"]
        return CombatantSpec(
            id=f"weekly:{raw['编号']}", content_id=raw["编号"], name=raw["名称"],
            attributes=attributes, level=level, gender=raw["性别"],
            attack_ratio=coefficients["攻击"], soul_ratio=coefficients["神识"],
            build=tuple(CombatBuildRef(category, identifier, born_order=index)
                        for index, (category, identifier, _) in enumerate(event.build, 1)),
            growth_base=sources.growth_value(),
            momentum=prepare_weapon_momentum(materialize(weapon["兵势"]), weapon["编号"], weapon["名称"]),
            five_elements=generate_five_elements(self._five_elements, Random(seed)),
        )

    async def _sources(self, user):
        keys = tuple(StateAddress(user, name, "main") for name in
                     ("character", "cultivation", "weapon_slot", "bloodline_dna", "companion_active"))
        rows = {row.address: row for row in await self._database.get_many(keys)}
        extra = []
        slot = rows.get(keys[2])
        active = rows.get(keys[4])
        if slot is not None:
            extra.append(StateAddress(user, "weapon_instance", slot.value["装备"]))
        if active is not None:
            identifier = active.value["道侣编号"]
            extra.extend((StateAddress(user, "companion_instance", identifier),
                          StateAddress(user, "companion_relation", identifier)))
        rows.update((row.address, row) for row in await self._database.get_many(tuple(extra)))
        return tuple(StateMutation(address.game_user_id, address.state_type, address.state_key,
                                   rows[address].value if address in rows else None,
                                   rows[address].version if address in rows else 0, check_only=True)
                     for address in (*keys, *extra))

    async def _party(self, users):
        party, groups, checks = [], [], []
        for user in users:
            checks.extend(await self._sources(user))
            player = await self._character.combatant(user)
            companion = await self._companion.combatant(user)
            members = tuple(spec for spec in (player, companion)
                            if spec is not None and spec.health > 0 and spec.soul > 0)
            if player not in members:
                raise WeeklyError("有参与用户血气或神魂耗尽,请恢复后再挑战.")
            group_id = f"玩家编组:{user}"
            identifiers = tuple(spec.id for spec in members)
            groups.append(CombatGroupSpec(group_id, identifiers, identifiers))
            party.extend(replace(spec, combat_group_id=group_id) for spec in members)
        return tuple(party), tuple(groups), tuple(checks)

    def _rewards(self, event, challenge, result, party, seed):
        if result.winner_side != "left":
            return {}
        alive = {row.id for row in result.left_results if row.alive}
        receivers = {spec.owner_id for spec in party if spec.id in alive and spec.id.startswith("player:")}
        if not receivers:
            return {}
        candidates = list(event.drops)
        cards, weapons = [], []
        source = Random(seed)
        for _ in range(event.count):
            index = source.choices(range(len(candidates)), weights=[row[3] for row in candidates])[0]
            category, identifier, _, _ = candidates.pop(index)
            if category == "武器":
                weapons.append(EnemyDrop("", "", 1, identifier, challenge.weapon_stage, 1, category))
            else:
                cards.append(EnemyDrop(identifier, challenge.grade, 1, category=category))
        return allocate_battle_loot(
            (EnemyReward(0, challenge.experience, tuple(cards), tuple(weapons)),),
            receivers, self._loot, seed=source.getrandbits(64),
        )

    async def _settlement(self, event, challenge, party, result, seed):
        allocations = self._rewards(event, challenge, result, party, seed)
        outcomes = {row.id: row for row in result.left_results}
        cards = {identifier: (category, name) for category, identifier, name, _ in event.drops}
        writes, actors, prizes = [], [], []
        for spec in party:
            outcome = outcomes[spec.id]
            user = spec.owner_id
            companion = spec.id.startswith("companion:")
            experience = challenge.experience if result.winner_side == "left" and outcome.alive else 0
            delta = dict(health_delta=outcome.health - outcome.initial_resources["health"],
                         soul_delta=outcome.soul - outcome.initial_resources["soul"],
                         spirit_delta=outcome.spirit - outcome.initial_resources["spirit"],
                         weapon_experience=experience)
            if companion:
                plan = await self._companion.plan_battle_delta(user, **delta)
                writes.append(plan.operation)
            else:
                loot = allocations.get(user)
                weapons = tuple((row["编号"], row["器阶"], row["等级"]) for row in loot.weapons) if loot else ()
                plan = await self._character.plan_battle_delta(user, weapon_drops=weapons, **delta)
                writes.extend(plan.operations)
                if loot:
                    acquisitions = tuple(
                        CultivationAcquisition(cards[identifier][0], identifier, grade)
                        for (identifier, grade), count in loot.items.items() for _ in range(count)
                    )
                    if acquisitions:
                        acquired = await self._asset.plan_cultivation_acquisitions(user, acquisitions)
                        writes.extend(acquired.operations)
                        prizes.extend({"得主": spec.name, "名称": cards[row.content_id][1],
                                       "引用": row.grade.grade_id + row.content_id, "结果": row.outcome}
                                      for row in acquired.results)
                    prizes.extend({"得主": spec.name, "名称": cards[identifier][1],
                                   "引用": identifier, "结果": stage}
                                  for identifier, stage, _ in weapons)
            actors.append({"名称": spec.name, "道侣": companion, "存活": outcome.alive,
                           "武器经验": experience})
        return writes, actors, prizes

    async def start(self, game_user_id: str, request_id: str, tier: str) -> dict[str, object]:
        try:
            return await self._start(game_user_id, request_id, tier)
        except ActionGroupError as exc:
            raise action_group_failure(exc.code) from exc
        except (StateConflictError, PlayerStateError) as exc:
            raise WeeklyError("参战状态有变化,请重试.") from exc

    @replay_after_race()
    async def _start(self, game_user_id: str, request_id: str, tier: str) -> dict[str, object]:
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is not None:
            if committed.receipt.business_type != BUSINESS or committed.payload.get("阶级") != tier:
                raise WeeklyError("该请求已用于其他操作.")
            return materialize(committed.payload)

        event = self.require_current()
        challenge = self.challenge(event, tier)
        group = await self._groups.resolve(game_user_id)
        guards = await self._groups.plan_guard(group, GUARD)
        party, groups, sources = await self._party(group.participant_user_ids)
        if self.current() is not event:
            raise WeeklyError("本期周本已结束,请重新查看.")
        seed = int.from_bytes(sha256(f"{event.id}:{tier}:{game_user_id}:{request_id}".encode()).digest()[:8], "big")
        boss = self.boss(event, challenge, seed)
        result = await self._combat.execute(CombatRequest(
            left_team=party, right_team=(boss,), seed=seed, action_limit=2400,
            left_groups=groups, report=CombatReportSpec(scene=event.name),
        ))
        writes, actors, prizes = await self._settlement(event, challenge, party, result, seed)
        state_checks = { (row.game_user_id, row.state_type, row.state_key): row for row in sources}
        other_checks = []
        for row in guards:
            if isinstance(row, StateMutation):
                key = (row.game_user_id, row.state_type, row.state_key)
                if key in state_checks and state_checks[key].expected_version != row.expected_version:
                    raise WeeklyError("参战状态有变化,请重试.")
                state_checks[key] = row
            else:
                other_checks.append(row)
        operations = PlayerStateService.merge_guard(tuple(state_checks.values()), (*writes, *other_checks))
        report_id = uuid4().hex
        finished = datetime.now(timezone.utc)
        await asyncio.to_thread(
            self._reports.save, report_id=report_id, kind="周本",
            participants=group.participant_user_ids, finished_at=finished.isoformat(),
            finished_timestamp=finished.timestamp(),
            report_json=json.dumps({"战报编号": report_id, "战报": materialize(result.report)}, ensure_ascii=False),
        )
        payload = {"活动编号": event.id, "名称": event.name, "阶级": tier,
                   "结束": {"left": "胜利", "right": "战败", None: "未分胜负"}[result.winner_side],
                   "战报编号": report_id, "参战者": actors, "掉落": prizes}
        try:
            receipt = await self._database.commit(TransactionCommand(
                game_user_id, request_id, BUSINESS, operations, payload,
            ))
        except DatabaseError:
            await asyncio.to_thread(self._reports.discard_weekly_attempt, report_id)
            raise
        if receipt.replayed:
            return materialize((await self._database.committed_transaction(game_user_id, request_id)).payload)
        return payload

