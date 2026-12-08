"""解释 JSON 伤势并维护人物、道侣各自的长期伤势事实。"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from types import MappingProxyType

from plugins.xiuxian.game.core.combat import (
    ACTION_END,
    ACTION_SKIPPED,
    RECOVER_AFTER,
    RESOURCE_CHANGED,
    RESOURCE_SPEND_AFTER,
    BattleEvent,
    CombatantResult,
    CombatInjurySpec,
    StatusResult,
)
from plugins.xiuxian.game.core.data import (
    ContractSet,
    JsonDataError,
    JsonDataService,
    materialize,
    nonempty_text,
    nonnegative_int,
    positive_int,
    require_mapping,
)
from plugins.xiuxian.game.core.database import DatabaseService, StateAddress, StateMutation

from ..service_base import InitializedService
from .contracts import (
    InjuryChange,
    InjuryEntry,
    InjuryError,
    InjuryEvolution,
    InjurySource,
    InjuryState,
    InjuryStatus,
    InjurySummary,
    InjuryTreatment,
)

STATE_TYPE = "injury"
PLAYER_KEY = "player"


@dataclass(frozen=True)
class _Definition:
    injury_id: str
    name: str
    category: str
    realm_id: str
    match_status: str
    match_priority: int
    matcher: Mapping[str, object]
    trigger_priority: int
    trigger: Mapping[str, object]
    injury_state: Mapping[str, object]
    maximum_stacks: int
    treatment_rounds: int
    treatment_priority: int


class InjuryService(InitializedService):
    """长期伤势的唯一状态所有者。

    双份设定：本注释 + 文档/设计/长期伤势体系.md。
    长期伤势是跨战斗保留的记录，不是行为状态、第二条血条或永久属性。
    """

    def __init__(self, data: JsonDataService, database: DatabaseService) -> None:
        super().__init__(
            "长期伤势核心尚未初始化",
            "长期伤势核心已经初始化",
        )
        self._data = data
        self._database = database
        self._definitions: Mapping[str, _Definition] = MappingProxyType({})
        self._external_definitions: tuple[_Definition, ...] = ()
        self._external_by_name: dict[str, _Definition] = {}
        self._self_by_realm: Mapping[str, tuple[_Definition, ...]] = MappingProxyType(
            {}
        )
        self._self_limit = 0
        self._source_limit = 0
        self._treatment_count = 0
        self._settlement_event_kinds: tuple[str, ...] = ()

    def initialize(self) -> InjuryStatus:
        self._require_uninitialized()
        if not self._database.status().initialized:
            raise RuntimeError("核心数据库必须先于长期伤势核心启动")
        rules = _require_mapping(
            self._data.dataset("角色伤势规则").get("长期伤势"),
            "长期伤势.json",
        )
        self._self_limit = _require_positive_int(
            rules.get("每场自生上限"), "每场自生上限"
        )
        self._source_limit = _require_positive_int(
            rules.get("来源记录上限"), "来源记录上限"
        )
        treatment = _require_mapping(rules.get("闭关治疗"), "长期伤势.闭关治疗")
        self._treatment_count = _require_positive_int(
            treatment.get("每轮处理伤势数"), "闭关治疗.每轮处理伤势数"
        )
        if (
            treatment.get("恢复丹治疗") is not False
            or treatment.get("自然恢复") is not False
        ):
            raise JsonDataError("长期伤势只能通过闭关完整轮次治疗")
            # 治疗以完整轮次为单位，语义写在数据里（`闭关治疗.单位`），这里读死。
        if treatment.get("单位") != "完整轮次":
            raise JsonDataError("长期伤势闭关治疗必须以完整轮次为单位")

        contract = ContractSet.load(
            self._data.dataset("角色字段契约").get("角色字段契约"),
            "角色/规则/角色字段契约.json",
        )
        combat_fields = self._data.dataset("战斗字段定义")
        events = combat_fields["事件"]
        attributes = combat_fields["属性"]
        definitions = {}
        for injury_id, value in self._data.entities("伤势").items():
            contract.validate(value, "伤势", f"伤势 {injury_id }")
            definition = self._definition(injury_id, value)
            prefix = f"伤势 {injury_id}"
            if definition.category == "境界自生":
                trigger = definition.trigger
                kind = trigger.get("类型")
                if kind == "事件累计":
                    event = _require_text(trigger.get("事件"), f"{prefix}.触发.事件")
                    if event not in events:
                        raise JsonDataError(f"{prefix}.触发.事件未登记:{event}")
                    if trigger.get("角色") not in ("来源", "承受者"):
                        raise JsonDataError(f"{prefix}.触发.角色必须是来源或承受者")
                    _require_positive_int(trigger.get("次数"), f"{prefix}.触发.次数")
                elif kind == "资源归零":
                    if trigger.get("资源") not in ("血气", "精神"):
                        raise JsonDataError(f"{prefix}.触发.资源必须是血气或精神")
                else:
                    raise JsonDataError(f"{prefix}.触发.类型不合法:{kind}")
            else:
                matcher = definition.matcher
                for attribute in _require_texts(matcher.get("属性任一", ()), f"{prefix}.匹配.属性任一"):
                    if attribute not in attributes:
                        raise JsonDataError(f"{prefix}.匹配.属性任一包含未登记属性:{attribute}")
            definitions[injury_id] = definition
        external_values = tuple(
            sorted(
                (
                    value
                    for value in definitions.values()
                    if value.category == "外来伤势"
                ),
                key=lambda item: (item.match_priority, item.injury_id),
            )
        )
        if len({value.match_status for value in external_values}) != len(
            external_values
        ):
            raise JsonDataError("外来伤势的匹配名称不能重复")
        if sum(bool(value.matcher.get("兜底")) for value in external_values) != 1:
            raise JsonDataError("外来伤势必须恰好定义一个兜底归类")
        by_realm: dict[str, list[_Definition]] = defaultdict(list)
        for value in definitions.values():
            if value.category == "境界自生":
                by_realm[value.realm_id].append(value)
        expected = _require_positive_int(rules.get("每境界自生数量"), "每境界自生数量")
        realm_ids = set(self._data.entities("境界"))
        if set(by_realm) != realm_ids:
            raise JsonDataError("每个正式境界都必须拥有自生伤势")
        if any(len(values) != expected for values in by_realm.values()):
            raise JsonDataError(f"每个境界必须恰好拥有{expected }种自生伤势")

        self._definitions = MappingProxyType(definitions)
        self._external_definitions = tuple(value for value in external_values if value.matcher)
        self._external_by_name = {
            value.match_status: value for value in external_values if not value.matcher
        }
        self._self_by_realm = MappingProxyType(
            {
                realm_id: tuple(
                    sorted(
                        values, key=lambda item: (item.trigger_priority, item.injury_id)
                    )
                )
                for realm_id, values in by_realm.items()
            }
        )
        settlement_events = {
            _require_text(value.trigger.get("事件"), "伤势.触发.事件")
            for value in definitions.values()
            if value.trigger.get("类型") == "事件累计"
        }
        if ACTION_END in settlement_events:
            settlement_events.add(ACTION_SKIPPED)
        self._settlement_event_kinds = tuple(sorted(settlement_events))
        self._initialized = True
        return self.status()

    def status(self) -> InjuryStatus:
        values = tuple(self._definitions.values())
        return InjuryStatus(
            self._initialized,
            len(values),
            sum(value.category == "外来伤势" for value in values),
            sum(value.category == "境界自生" for value in values),
        )

    async def state(self, game_user_id: str, subject_key: str) -> InjuryState:
        self._require_initialized()
        user = _require_text(game_user_id, "game_user_id")
        subject = _subject_key(subject_key)
        snapshot = await self._database.get(StateAddress(user, STATE_TYPE, subject))
        if snapshot is None:
            return InjuryState(user, subject, (), 0)
        return self.restore(
            snapshot.value,
            game_user_id=user,
            subject_key=subject,
            version=snapshot.version,
        )

    def restore(
        self,
        value: Mapping[str, object],
        *,
        game_user_id: str,
        subject_key: str,
        version: int,
    ) -> InjuryState:
        self._require_initialized()
        raw = _require_mapping(value, "伤势状态")
        stored_subject = _subject_key(raw.get("主体"))
        if stored_subject != _subject_key(subject_key):
            raise InjuryError("伤势状态主体与状态键不一致")
        entries = tuple(
            self._entry(_require_mapping(item, "伤势状态.伤势[]"))
            for item in _require_sequence(raw.get("伤势", ()), "伤势状态.伤势")
        )
        if len({entry.injury_id for entry in entries}) != len(entries):
            raise InjuryError("同一主体的伤势编号不能重复保存")
        return InjuryState(
            _require_text(game_user_id, "game_user_id"),
            stored_subject,
            entries,
            int(version),
        )

    def serialize(self, state: InjuryState) -> dict[str, object]:
        self._require_initialized()
        return {
            "主体": state.subject_key,
            "伤势": [
                {
                    "编号": entry.injury_id,
                    "层数": entry.stacks,
                    "获得顺序": entry.acquired_order,
                    "疗养进度": entry.treatment_progress,
                    "来源": [
                        {
                            "战斗编号": source.battle_id,
                            "类别": source.category,
                            "来源编号": source.source_id,
                            "来源名称": source.source_name,
                        }
                        for source in entry.sources
                    ],
                }
                for entry in state.entries
            ],
        }

    def settlement_mutation(self, state: InjuryState) -> StateMutation:
        return StateMutation(
            state.game_user_id,
            STATE_TYPE,
            state.subject_key,
            self.serialize(state),
            state.version,
        )

    def prepared_injuries(self, state: InjuryState) -> tuple[CombatInjurySpec, ...]:
        self._require_initialized()
        result = []
        for entry in state.entries:
            definition = self._definitions[entry.injury_id]
            raw = definition.injury_state
            result.append(
                CombatInjurySpec(
                    name=definition.name,
                    category=_require_text(
                        raw.get("类别"), f"伤势 {entry .injury_id }.伤势状态.类别"
                    ),
                    remaining_actions=_require_positive_int(
                        raw.get("剩余行动"),
                        f"伤势 {entry .injury_id }.伤势状态.剩余行动",
                    ),
                    duration_unit=_require_text(
                        raw.get("持续单位"),
                        f"伤势 {entry .injury_id }.伤势状态.持续单位",
                    ),
                    modifiers=tuple(
                        (str(key), float(value))
                        for key, value in _require_mapping(
                            raw.get("属性", {}),
                            f"伤势 {entry .injury_id }.伤势状态.属性",
                        ).items()
                    ),
                    source=entry.injury_id,
                    source_name=definition.name,
                    metadata=(("伤势编号", entry.injury_id),),
                    stacks=entry.stacks,
                    maximum_stacks=definition.maximum_stacks,
                    action_limits=tuple(
                        _require_texts(raw.get("行动限制", ()), "伤势状态.行动限制")
                    ),
                )
            )
        return tuple(result)

    def settlement_event_kinds(self) -> tuple[str, ...]:
        """本轮正式伤势判定所需事件；由战斗调用方声明保留，不改变展示规则。"""
        self._require_initialized()
        return self._settlement_event_kinds

    def evolve(
        self,
        state: InjuryState,
        *,
        realm_id: str,
        combatant_result: CombatantResult,
        events: Sequence[BattleEvent],
        enemy_ids: Sequence[str],
        battle_id: str,
    ) -> InjuryEvolution:
        self._require_initialized()
        enemies = frozenset(str(value) for value in enemy_ids)
        candidates: list[tuple[_Definition, InjurySource]] = []
        for status in combatant_result.statuses:
            if (
                status.category != "负面"
                or status.remaining_turns <= 0
                or status.source not in enemies
            ):
                continue
            definition = self._external_by_name.get(status.name)
            if definition is None:
                definition = next(
                    (value for value in self._external_definitions
                     if self._matches_external(value.matcher, status)),
                    None,
                )
            if definition is None:
                continue
            candidates.append(
                (
                    definition,
                    InjurySource(
                        _require_text(battle_id, "battle_id"),
                        "外来伤势",
                        status.source,
                        status.source_name,
                    ),
                )
            )
        self_definitions = [
            definition
            for definition in self._self_by_realm.get(
                _require_text(realm_id, "realm_id"), ()
            )
            if self._triggered(definition.trigger, combatant_result, events)
        ][: self._self_limit]
        candidates.extend(
            (
                definition,
                InjurySource(
                    _require_text(battle_id, "battle_id"),
                    "境界自生",
                    combatant_result.id,
                    combatant_result.name,
                ),
            )
            for definition in self_definitions
        )
        return self._apply_candidates(state, candidates)

    @staticmethod
    def _matches_external(matcher: Mapping[str, object], status: StatusResult) -> bool:
        if matcher.get("兜底") is True:
            return True
        attributes = set(
            _require_texts(matcher.get("属性任一", ()), "外来伤势.匹配.属性任一")
        )
        limits = set(
            _require_texts(
                matcher.get("行动限制任一", ()), "外来伤势.匹配.行动限制任一"
            )
        )
        return bool(
            any(status.modifiers.get(key, 0) < 0 or status.percentage_modifiers.get(key, 0) < 0
                for key in attributes)
            or limits.intersection(status.action_limits)
        )

    async def plan_treatment(
        self, game_user_id: str, subject_key: str, completed_units: int
    ) -> InjuryTreatment:
        state = await self.state(game_user_id, subject_key)
        rounds = _nonnegative_int(completed_units, "闭关完整单位数")
        if not state.entries or rounds == 0:
            return InjuryTreatment(state, None, ())
        entries = {entry.injury_id: entry for entry in state.entries}
        changes: list[InjuryChange] = []
        for _ in range(rounds):
            for __ in range(self._treatment_count):
                if not entries:
                    break
                current = min(
                    entries.values(),
                    key=lambda entry: (
                        self._definitions[entry.injury_id].treatment_priority,
                        entry.acquired_order,
                        entry.injury_id,
                    ),
                )
                definition = self._definitions[current.injury_id]
                progress = current.treatment_progress + 1
                if progress < definition.treatment_rounds:
                    entries[current.injury_id] = replace(
                        current, treatment_progress=progress
                    )
                    continue
                after = current.stacks - 1
                changes.append(
                    InjuryChange(
                        current.injury_id,
                        current.name,
                        current.stacks,
                        after,
                        "闭关疗伤",
                    )
                )
                if after <= 0:
                    del entries[current.injury_id]
                else:
                    entries[current.injury_id] = replace(
                        current, stacks=after, treatment_progress=0
                    )
        after_state = replace(
            state,
            entries=tuple(
                sorted(entries.values(), key=lambda item: item.acquired_order)
            ),
        )
        return InjuryTreatment(
            after_state,
            self.settlement_mutation(after_state),
            tuple(changes),
        )

    def summary(self, state: InjuryState) -> InjurySummary:
        return InjurySummary(
            state.subject_key,
            tuple(
                MappingProxyType(
                    {
                        "编号": entry.injury_id,
                        "名称": entry.name,
                        "类别": entry.category,
                        "层数": entry.stacks,
                        "疗养进度": entry.treatment_progress,
                        "每层所需轮数": self._definitions[
                            entry.injury_id
                        ].treatment_rounds,
                    }
                )
                for entry in state.entries
            ),
        )

    def _apply_candidates(
        self,
        state: InjuryState,
        candidates: Sequence[tuple[_Definition, InjurySource]],
    ) -> InjuryEvolution:
        entries = {entry.injury_id: entry for entry in state.entries}
        order = max((entry.acquired_order for entry in entries.values()), default=0)
        changes: list[InjuryChange] = []
        seen: set[str] = set()
        for definition, source in candidates:
            if definition.injury_id in seen:
                continue
            seen.add(definition.injury_id)
            previous = entries.get(definition.injury_id)
            before = previous.stacks if previous else 0
            after = min(definition.maximum_stacks, before + 1)
            if previous is None:
                order += 1
                entries[definition.injury_id] = InjuryEntry(
                    definition.injury_id,
                    definition.name,
                    definition.category,
                    after,
                    order,
                    0,
                    (source,),
                )
            else:
                entries[definition.injury_id] = replace(
                    previous,
                    stacks=after,
                    sources=(*previous.sources, source)[-self._source_limit :],
                )
            if after != before:
                changes.append(
                    InjuryChange(
                        definition.injury_id,
                        definition.name,
                        before,
                        after,
                        definition.category,
                    )
                )
        return InjuryEvolution(
            replace(
                state,
                entries=tuple(
                    sorted(entries.values(), key=lambda item: item.acquired_order)
                ),
            ),
            tuple(changes),
        )

    @staticmethod
    def _triggered(
        trigger: Mapping[str, object],
        result: CombatantResult,
        events: Sequence[BattleEvent],
    ) -> bool:
        kind = str(trigger.get("类型") or "")
        if kind == "资源归零":
            resource = str(trigger.get("资源") or "")
            return (resource == "血气" and result.health <= 0) or (
                resource == "精神" and result.spirit <= 0
            )
        if kind != "事件累计":
            raise InjuryError(f"未知境界伤势触发类型:{kind or '<空>'}")
        event_name = _require_text(trigger.get("事件"), "伤势.触发.事件")
        role = _require_text(trigger.get("角色"), "伤势.触发.角色")
        required = _require_positive_int(trigger.get("次数"), "伤势.触发.次数")
        skipped_actions = {
            (event.source_id, event.turn)
            for event in events
            if event.kind == ACTION_SKIPPED
        } if event_name == ACTION_END else set()
        count = sum(
            1
            for event in events
            if event.kind == event_name
            and (event_name not in {RESOURCE_SPEND_AFTER, RECOVER_AFTER} or event.amount > 0)
            and (event_name != RESOURCE_CHANGED or event.amount != 0)
            and (event.source_id, event.turn) not in skipped_actions
            and ((role == "来源" and event.source_id == result.id)
                 or (role == "承受者" and event.target_combatant_id == result.id))
        )
        return count >= required

    def _entry(self, value: Mapping[str, object]) -> InjuryEntry:
        injury_id = _require_text(value.get("编号"), "伤势状态.编号")
        definition = self._definitions.get(injury_id)
        if definition is None:
            raise InjuryError(f"伤势状态引用未知编号:{injury_id }")
        stacks = _require_positive_int(value.get("层数"), "伤势状态.层数")
        if stacks > definition.maximum_stacks:
            raise InjuryError(f"伤势 {injury_id } 层数超过定义上限")
        progress = _nonnegative_int(value.get("疗养进度", 0), "伤势状态.疗养进度")
        if progress >= definition.treatment_rounds:
            raise InjuryError(f"伤势 {injury_id } 疗养进度应已结算层数")
        sources = tuple(
            InjurySource(
                _require_text(raw.get("战斗编号"), "伤势来源.战斗编号"),
                _require_text(raw.get("类别"), "伤势来源.类别"),
                str(raw.get("来源编号") or "").strip(),
                str(raw.get("来源名称") or "").strip(),
            )
            for raw in (
                _require_mapping(item, "伤势状态.来源[]")
                for item in _require_sequence(value.get("来源", ()), "伤势状态.来源")
            )
        )
        return InjuryEntry(
            injury_id,
            definition.name,
            definition.category,
            stacks,
            _require_positive_int(value.get("获得顺序"), "伤势状态.获得顺序"),
            progress,
            sources[-self._source_limit :],
        )

    @staticmethod
    def _definition(injury_id: str, value: Mapping[str, object]) -> _Definition:
        raw = materialize(value)
        category = _require_text(raw.get("来源类别"), f"伤势 {injury_id }.来源类别")
        if category not in {"外来伤势", "境界自生"}:
            raise JsonDataError(f"伤势 {injury_id } 来源类别不合法")
        matcher = _require_mapping(raw.get("匹配", {}), "伤势.匹配")
        unknown_matchers = set(matcher) - {
            "属性任一",
            "行动限制任一",
            "兜底",
        }
        if unknown_matchers:
            raise JsonDataError(
                f"伤势 {injury_id } 使用未知匹配条件:{','.join (sorted (unknown_matchers ))}"
            )
        match_status = str(raw.get("名称") or "").strip()
        if category == "外来伤势" and not matcher and not match_status:
            raise JsonDataError(f"外来伤势 {injury_id } 必须定义实际负面状态匹配条件")
        if category == "境界自生" and matcher:
            raise JsonDataError(f"境界自生伤势 {injury_id } 不能定义外来状态匹配条件")
        return _Definition(
            injury_id,
            _require_text(raw.get("名称"), f"伤势 {injury_id }.名称"),
            category,
            str(raw.get("境界") or "").strip(),
            str(raw.get("名称") or "").strip(),
            (
                _require_positive_int(raw.get("匹配优先级"), "伤势.匹配优先级")
                if category == "外来伤势"
                else 0
            ),
            MappingProxyType(matcher),
            int(raw.get("触发优先级") or 0),
            MappingProxyType(_require_mapping(raw.get("触发", {}), "伤势.触发")),
            MappingProxyType(_require_mapping(raw.get("伤势状态"), "伤势.伤势状态")),
            _require_positive_int(
                _require_mapping(raw.get("叠加"), "伤势.叠加").get("层数上限"),
                "伤势.层数上限",
            ),
            _require_positive_int(
                _require_mapping(raw.get("治疗"), "伤势.治疗").get("每层所需轮数"),
                "伤势.每层所需轮数",
            ),
            _require_positive_int(
                _require_mapping(raw.get("治疗"), "伤势.治疗").get("优先级"),
                "伤势.治疗优先级",
            ),
        )


def companion_subject(companion_id: str) -> str:
    return f"companion:{_require_text (companion_id ,'道侣编号')}"


def _subject_key(value: object) -> str:
    result = _require_text(value, "伤势主体")
    if result != PLAYER_KEY and not result.startswith("companion:"):
        raise InjuryError("伤势主体只能是人物或具体道侣")
    return result


# 本文件四个转发的标签带尾随空格：本域文案在标签与说明之间本来就有一个空格，文案不变。
def _require_mapping(value: object, path: str) -> Mapping[str, object]:
    return require_mapping(value, f"{path} ", error=JsonDataError)


def _require_sequence(value: object, path: str) -> tuple[object, ...]:
    if not isinstance(value, (list, tuple)):
        raise InjuryError(f"{path } 必须是数组")
    return tuple(value)


def _require_texts(value: object, path: str) -> tuple[str, ...]:
    return tuple(
        _require_text(item, f"{path }[]") for item in _require_sequence(value, path)
    )


def _mappings(value: object, path: str) -> tuple[Mapping[str, object], ...]:
    return tuple(
        _require_mapping(item, f"{path }[]") for item in _require_sequence(value, path)
    )


def _require_text(value: object, path: str) -> str:
    return nonempty_text(value, f"{path} ", error=InjuryError)


def _require_positive_int(value: object, path: str) -> int:
    return positive_int(value, f"{path} ", error=InjuryError)


def _nonnegative_int(value: object, path: str) -> int:
    return nonnegative_int(value, f"{path} ", error=InjuryError)


__all__ = ["PLAYER_KEY", "STATE_TYPE", "InjuryService", "companion_subject"]
