"""战斗核心公共微服务。"""

from __future__ import annotations

import asyncio
import copy
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from plugins.xiuxian.game.core.bloodline import BloodlineService
from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService, materialize
from plugins.xiuxian.game.core.formation import FormationService

from .catalog import BattleReportCatalog
from .builds import load_build_contracts, validate_build_templates, validate_builds
from .display_text import configure as configure_display_text
from .contracts import (
    CombatantSpec,
    CombatFieldSpec,
    CombatFormationSpec,
    CombatInjurySpec,
    CombatMomentumSpec,
    CombatRequest,
    CombatResult,
    CombatStatus,
    CombatStatusSpec,
)
from .engine import BattleEngine
from .events import (
    ACTION_START,
    ACTION_END,
    RESOURCE_CHANGED,
    SKILL_BEFORE,
    NORMAL_ATTACK_BEFORE,
    FOLLOWUP_ATTACK_BEFORE,
    PILL_BEFORE,
    all_event_names,
)
from .foundation import load_battle_foundation
from .models import (
    PreparedCombatField,
    PreparedFieldStage,
    PreparedFormation,
    RuntimeCombatantSnapshot,
)
from .report import RuntimeBattleReportParticipant, build_battle_report
from .boundaries import audit_source_boundaries
from .response_contract import audit_response_contract


# 展示包生成仍需这些过程事件；业务结算的额外轨迹不扩充展示战报。
_REPORT_RUNTIME_EVENT_KINDS = frozenset({
    ACTION_START, ACTION_END, RESOURCE_CHANGED, SKILL_BEFORE, NORMAL_ATTACK_BEFORE,
    FOLLOWUP_ATTACK_BEFORE, PILL_BEFORE,
})


def _validate_event_constant_parity(events: Mapping[str, object]) -> None:
    """代码事件名常量与数据侧事件定义必须一一对应。

    `events.py` 是事件名的代码侧唯一引用点；`事件.json` 是权威全集。两侧键集
    不一致说明有一边加了事件却漏了另一边，当场拒绝启动。
    """

    declared = frozenset(str(key) for key in events)
    constants = all_event_names()
    if declared != constants:
        missing = sorted(constants - declared)
        extra = sorted(declared - constants)
        details = []
        if missing:
            details.append("代码常量缺数据事件:" + "、".join(missing))
        if extra:
            details.append("数据事件缺代码常量:" + "、".join(extra))
        raise ValueError("事件名常量与数据事件定义不一致;" + ";".join(details))


def _bind_bingshi_counter(
    value: object, base: str, target: str, cap: int = 9
) -> object:
    """把数据里的基础计量名绑定到当前武器：兵势档 → 兵势档·武器名。

    同时把武器的上限落到每一条「修改构筑计量」：计量的最高值以武器声明的
    上限为准，满阶事件才能在正确的档位派发。
    """

    if isinstance(value, Mapping):
        bound = {
            key: (
                target
                if str(key) == "计量" and str(item) == base
                else _bind_bingshi_counter(item, base, target, cap)
            )
            for key, item in value.items()
        }
        if str(value.get("能力")) == "修改构筑计量":
            bound.setdefault("最低值", 0)
            bound.setdefault("最高值", cap)
        return bound
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return [
            _bind_bingshi_counter(item, base, target, cap)
            for item in value
        ]
    return value

def prepare_weapon_momentum(
    body: Mapping[str, object], weapon_id: str, weapon_name: str
) -> CombatMomentumSpec | None:
    """把调用方提供的武器兵势规则绑定为独立载体；不读取资产或存档。"""
    if not body:
        return None
    counter_base = str(body.get("计量") or "兵势档")
    counter_name = f"{counter_base}·{weapon_name}"
    raw_abilities = body.get("能力") or ()
    if not isinstance(raw_abilities, Sequence) or isinstance(
        raw_abilities, (str, bytes)
    ):
        raise JsonDataError(f"武器 {weapon_id}.兵势.能力 必须是数组")
    initial_tier = 0
    cap = int(body.get("上限") or 9)
    listeners = [
        _bind_bingshi_counter(dict(value), counter_base, counter_name, cap)
        for value in raw_abilities
        if isinstance(value, Mapping)
    ]
    listeners.append(
        {
            "能力": "监听事件",
            "事件": ACTION_START,
            "观察角色": "行动者",
            "阵营关系": "自身",
            "效果": [
                {
                    "能力": "修改构筑计量",
                    "计量": counter_name,
                    "方式": "增加",
                    "数值": 0,
                    "初始值": initial_tier,
                    "最低值": 0,
                    "最高值": cap,
                    "目标": {"能力": "选择目标", "范围": "自身"},
                }
            ],
            "每次全场主行动最多触发": 1,
        }
    )
    decay = int(body.get("掉层", 2))
    listeners.append(
        {
            "能力": "监听事件",
            "事件": ACTION_START,
            "观察角色": "行动者",
            "效果": [
                {
                    "能力": "修改构筑计量",
                    "计量": counter_name,
                    "方式": "减少",
                    "数值": decay,
                    "不足时是否失败": False,
                    "最低值": 0,
                    "最高值": cap,
                    "目标": {"能力": "选择目标", "范围": "自身"},
                }
            ],
            "每次全场主行动最多触发": 1,
        }
    )
    momentum = CombatMomentumSpec(
        name=f"兵势·{weapon_name}",
        listeners=tuple(listeners),
        source=weapon_id,
        source_name=weapon_name,
        initial_tier=initial_tier,
        max_tier=cap,
    )
    return momentum


class CombatService:
    """消费 JSON 数据微服务，统一提供战斗执行与战报生成。"""

    def __init__(
        self,
        data: JsonDataService,
        formation: FormationService,
        bloodline: BloodlineService,
    ) -> None:
        self._data = data
        self._formation = formation
        self._bloodline = bloodline
        self._engine: BattleEngine | None = None
        self._report_catalog: BattleReportCatalog | None = None
        self._build_count = 0

    def initialize(self) -> CombatStatus:
        if self._engine is not None:
            raise RuntimeError("战斗核心已经初始化")
        if not self._formation.status().initialized:
            raise RuntimeError("阵法核心必须先于战斗核心启动")
        if not self._bloodline.status().initialized:
            raise RuntimeError("血脉核心必须先于战斗核心启动")

        foundation = load_battle_foundation(
            self._data,
            formation_rules=self._formation.node_rules(),
        )
        build_counts = validate_builds(self._data, load_build_contracts(self._data))
        validate_build_templates(self._data)
        # 战斗槽位类别 = 构筑类别（功法/真意）+ 器律（武器槽位）。
        self._slot_sections = frozenset((*self._data.build_card_sections(), "器律"))
        audit_response_contract(self._data, self._data.numbered_entities())
        audit_source_boundaries(
            self._data.numbered_entities(),
            self._data.dataset("战斗规则").get("战斗能力边界") or {},
        )
        self._build_count = sum(build_counts.values())
        report_dataset = materialize(self._data.dataset("战斗页面文案"))
        # 事件标签的释义住在定义文件里（与本文件同级的 `事件标签.json`），
        # 作者加一个新标签时在定义里写一句，卡面直接用它，不需要另维护展示词表。
        field_dataset = materialize(self._data.dataset("战斗字段定义"))
        # 卡面与武器卡面共用同一份事件短语；基础属性集合来自人物.json。
        configure_display_text(
            event_phrases=report_dataset.get("事件短语"),
            base_attributes=foundation["基础属性"],
            tag_phrases=field_dataset.get("事件标签"),
        )
        report_catalog = BattleReportCatalog.from_mapping(
            report_dataset["战报"], foundation["属性"]
        )
        # 记录事实名单来自展示配置，所以先把展示目录建好，再把它接给引擎：日志在
        # **记录那一刻**就按它筛（见 `mechanics._recorded_facts`），存储与战报都不带杂物。
        self._engine = BattleEngine(
            foundation,
            recorded_facts=report_catalog.recorded_facts,
            bloodline=self._bloodline,
        )
        report_catalog.validate_event_kinds(tuple(self._engine.catalog.events))
        # 事件名常量（events.py）与数据侧事件定义必须一一对应，防漂移。
        _validate_event_constant_parity(self._engine.catalog.events)
        self._report_catalog = report_catalog
        return self.status()

    def status(self) -> CombatStatus:
        engine = self._engine
        if engine is None:
            return CombatStatus(False, 0, 0, 0, 0)
        return CombatStatus(
            initialized=True,
            build_count=self._build_count,
            ability_count=len(engine.catalog.abilities),
            event_count=len(engine.catalog.events),
            environment_count=len(engine.catalog.environments),
            formation_count=self._formation.status().formation_count,
        )

    def report_catalog(self) -> BattleReportCatalog:
        """战报展示目录的公共读口，读取 `战斗/展示/战报.json`。

        战报页、查看页、渲染工具和判据通过此目录将存档战报投影为展示包。
        """

        return self._require_report_catalog()

    def build_report_animation(self, report: Mapping[str, object]) -> dict[str, object]:
        """将保存的战报投影为文本与动画共用的整场载荷。"""

        from .animation import build_animation_view

        return build_animation_view(report, self._require_report_catalog())

    async def execute(self, request: CombatRequest) -> CombatResult:
        """执行唯一的公共战斗请求，不阻塞异步消息驱动。"""

        return await asyncio.to_thread(self._execute_sync, request)

    def _execute_sync(self, request: CombatRequest) -> CombatResult:
        required_event_kinds = self._validate_request(request)
        left = tuple(self._runtime_snapshot(value) for value in request.left_team)
        right = tuple(self._runtime_snapshot(value) for value in request.right_team)
        medicine_definitions = self._medicine_definitions(request)
        field = self._prepared_field(request.field)
        formations = self._prepare_formations(request)
        result = self._simulate_runtime_teams(
            left=left,
            right=right,
            medicine_definitions=medicine_definitions,
            medicine_selection_strategy=request.medicine_selection_strategy,
            seed=request.seed,
            action_limit=request.action_limit,
            field=field,
            formations=formations,
            event_capture_filter=(
                self._require_report_catalog().compact_hidden_kinds
                - _REPORT_RUNTIME_EVENT_KINDS
                - required_event_kinds
                if request.report is not None
                else None
            ),
        )
        if request.report is None:
            return result
        return self._attach_report(result, request, (*left, *right))

    def _validate_request(self, request: CombatRequest) -> frozenset[str]:
        if int(request.action_limit) < 1:
            raise ValueError("战斗行动上限必须是正整数")
        if not request.left_team or not request.right_team:
            raise ValueError("战斗双方都必须有参战者")
        self._validate_groups(request)
        self._validate_identities(request)
        required_event_kinds = frozenset(request.required_event_kinds)
        unknown_events = required_event_kinds - self._require_engine().catalog.events.keys()
        if unknown_events:
            raise ValueError("结算事件引用未知类型:" + ",".join(sorted(unknown_events)))
        return required_event_kinds

    def _prepare_formations(self, request: CombatRequest) -> tuple[PreparedFormation, ...]:
        left_formations = tuple(
            value
            for index, spec in enumerate(request.left_formations)
            for value in (self._prepared_formation(spec, side=0, ordinal=index),)
            if value is not None
        )
        right_formations = tuple(
            value
            for index, spec in enumerate(request.right_formations)
            for value in (self._prepared_formation(spec, side=1, ordinal=index),)
            if value is not None
        )
        return left_formations + right_formations

    def _simulate_runtime_teams(
        self,
        *,
        left: tuple[RuntimeCombatantSnapshot, ...],
        right: tuple[RuntimeCombatantSnapshot, ...],
        medicine_definitions: dict[str, Any],
        medicine_selection_strategy: str,
        seed: int,
        action_limit: int,
        field: PreparedCombatField | None = None,
        formations: tuple[PreparedFormation, ...] = (),
        event_capture_filter: frozenset[str] | None = None,
    ) -> CombatResult:
        """供战斗服务自身测试和基准使用的内部同步入口。"""

        return self._require_engine().simulate_teams(
            left=left,
            right=right,
            medicine_definitions=medicine_definitions,
            medicine_selection_strategy=medicine_selection_strategy,
            seed=seed,
            action_limit=action_limit,
            field=field,
            formations=formations,
            event_capture_filter=event_capture_filter,
        )

    def _prepared_formation(
        self, spec: CombatFormationSpec | None, *, side: int, ordinal: int
    ) -> PreparedFormation | None:
        if spec is None:
            return None
        profile = self._formation.battle_profile(
            spec.formation_id,
            spec.grade,
            spec.materials,
            position=spec.position,
        )
        return PreparedFormation(
            profile.formation_id,
            profile.name,
            profile.grade_name,
            side,
            profile.position,
            profile.capacity,
            profile.impact,
            profile.nodes,
            profile.transmission,
            profile.abilities,
            profile.rotation or {},
            spec.target_policy,
            spec.owner_group,
            instance_id=f"{side }:{spec .owner_group or 'unowned'}:{spec .formation_id }:{spec .position }:{ordinal }",
        )

    def _prepared_field(
        self,
        spec: CombatFieldSpec | None,
    ) -> PreparedCombatField | None:
        if spec is None:
            return None
        environment_id = str(spec.environment_id or "").strip()
        try:
            raw = self._require_engine().catalog.environments[environment_id]
        except KeyError as exc:
            raise ValueError(
                f"战斗核心未登记战场环境:{environment_id or '<空>'}"
            ) from exc
        origin = str(spec.origin or "").strip()
        if origin not in {"地表", "秘境"}:
            raise ValueError(f"未知战场来源:{origin or '<空>'}")
        xy = spec.xy
        altitude = spec.altitude
        terrain = str(spec.terrain or "").strip()
        if origin == "地表":
            if xy is None or len(xy) != 2:
                raise ValueError("地表战场必须提供 xy")
            if altitude is None or not terrain:
                raise ValueError("地表战场必须提供海拔和区域地形")
            xy = (int(xy[0]), int(xy[1]))
            altitude = int(altitude)
        elif xy is not None or altitude is not None:
            raise ValueError("秘境战场不能伪造地表 xy 或海拔")
        stages = tuple(
            PreparedFieldStage(
                name=str(stage["名称"]),
                threshold=float(stage["起始承伤比例"]),
                entry_abilities=tuple(copy.deepcopy(stage["入阶能力"])),
                passive_abilities=tuple(copy.deepcopy(stage["常驻能力"])),
            )
            for stage in raw["阶段"]
        )
        return PreparedCombatField(
            environment_id=environment_id,
            name=str(raw["名称"]),
            scene=str(spec.scene or "").strip() or str(raw["名称"]),
            origin=origin,
            xy=xy,
            altitude=altitude,
            terrain=terrain,
            stages=stages,
        )

    def _runtime_snapshot(self, value: CombatantSpec) -> RuntimeCombatantSnapshot:
        techniques = []
        for index, reference in enumerate(value.build):
            section = str(reference.section or "").strip()
            content_id = str(reference.content_id or "").strip()
            if section not in self._slot_sections:
                raise ValueError(f"战斗构筑不支持实体类别:{section or '<空>'}")
            definition = materialize(self._data.entity(section, content_id))
            definition["来源类别"] = section
            definition["实例"] = (
                reference.instance_id or f"{value .id }:{section }:{index }"
            )
            definition["出生序号"] = int(reference.born_order)
            definition["品级倍率"] = float(reference.grade_multiplier)
            techniques.append(definition)
        war_pills = [
            status
            for status in value.prepared_statuses
            if status.source == "丹药"
            or any(str(key) == "战丹编号" for key, _ in status.metadata)
        ]
        if len(war_pills) > 1:
            raise ValueError(f"{value.id}:战前只能寄存一颗战丹")
        prepared_statuses = tuple(
            self._prepared_status(status) for status in value.prepared_statuses
        )
        prepared_injuries = tuple(
            self._prepared_injury(injury) for injury in value.prepared_injuries
        )
        return RuntimeCombatantSnapshot(
            content_id=value.content_id,
            id=value.id,
            name=value.name,
            attributes=_merge_race_bonus(value.attributes, value.race_bonus),
            level=value.level,
            combatant_type=value.combatant_type,
            gender=value.gender,
            attack_ratio=value.attack_ratio,
            soul_ratio=value.soul_ratio,
            techniques=tuple(techniques),
            loadout=value.loadout,
            health=value.health,
            spirit=value.spirit,
            soul=value.soul,
            shield=value.shield,
            statuses=(*copy.deepcopy(value.statuses), *prepared_statuses),
            momentum=self._prepared_momentum(value.momentum),
            injuries=prepared_injuries,
            cooldowns=copy.deepcopy(dict(value.cooldowns)),
            inventory=copy.deepcopy(dict(value.inventory)),
            inventory_owner_id=value.inventory_owner_id,
            auto_medicine=value.auto_medicine,
            medicine_threshold=value.medicine_threshold,
            medicine_multiplier=value.medicine_multiplier,
            skill_cursor=value.skill_cursor,
            owner_id=value.owner_id,
            controller_id=value.controller_id,
            combat_group_id=value.combat_group_id,
            group_role=value.group_role,
            form=value.form,
            forms=copy.deepcopy(dict(value.forms)),
            counts_for_victory=value.counts_for_victory,
            tags=tuple(value.tags),
            tactic=tuple(copy.deepcopy(value.tactic)),
            dna=value.dna,
            bloodline_disabled=bool(value.bloodline_disabled),
            growth_base=dict(value.growth_base),
            growth_percentages=dict(value.growth_percentages),
            growth_amplifier=float(value.growth_amplifier),
            five_elements=copy.deepcopy(dict(value.five_elements)),
        )

    @staticmethod
    def _validate_identities(request: CombatRequest) -> None:
        """入口唯一性与阵法归属边界：不把问题留到战报映射阶段。"""

        specs = (*request.left_team, *request.right_team)
        ids = [str(value.id or "").strip() for value in specs]
        if any(not value for value in ids):
            raise ValueError("参战者编号不能为空")
        if len(set(ids)) != len(ids):
            raise ValueError("参战者编号不能重复")
        for side, formations, team, groups in (
            ("左方", request.left_formations, request.left_team, request.left_groups),
            (
                "右方",
                request.right_formations,
                request.right_team,
                request.right_groups,
            ),
        ):
            owners: set[str] = set()
            members_by_group: dict[str, list[CombatantSpec]] = {}
            for member in team:
                if member.combat_group_id:
                    members_by_group.setdefault(str(member.combat_group_id), []).append(
                        member
                    )
            for formation in formations:
                owner = str(formation.owner_group or "").strip()
                if groups and not owner:
                    raise ValueError(f"{side }阵法必须声明主人编组")
                if owner:
                    if owner in owners:
                        raise ValueError(f"{side }每个战斗单位只能有一座阵法:{owner }")
                    owners.add(owner)
                    members = members_by_group.get(owner) or []
                    if not members:
                        raise ValueError(f"{side }阵法主人编组不存在:{owner }")
                    primaries = [
                        value for value in members if value.group_role == "主战者"
                    ]
                    if not primaries:
                        raise ValueError(
                            f"{side }阵法主人编组必须至少有一名主战者:{owner }"
                        )
        instance_ids = [
            f"{side }:{formation .owner_group or 'unowned'}:{formation .formation_id }:{formation .position }:{index }"
            for side, formations in (
                ("0", request.left_formations),
                ("1", request.right_formations),
            )
            for index, formation in enumerate(formations)
        ]
        if len(set(instance_ids)) != len(instance_ids):
            raise ValueError("阵法实例编号不能重复")

    @staticmethod
    def _validate_groups(request: CombatRequest) -> None:
        for side, groups, members in (
            ("左方", request.left_groups, request.left_team),
            ("右方", request.right_groups, request.right_team),
        ):
            if not groups:
                continue
            known = {value.id for value in members}
            declared: set[str] = set()
            grouped: set[str] = set()
            for group in groups:
                if group.combat_group_id in declared:
                    raise ValueError(
                        f"{side }编组编号不能重复:{group .combat_group_id }"
                    )
                declared.add(group.combat_group_id)
                current = set(group.member_ids)
                if current - known:
                    raise ValueError(f"{side }编组引用未知参战者")
                for member in members:
                    if (
                        member.id in current
                        and member.combat_group_id
                        and member.combat_group_id != group.combat_group_id
                    ):
                        raise ValueError(f"{side }参战者的编组归属与编组契约不一致")
                if current & grouped:
                    raise ValueError(f"{side }参战者不能同时属于多个编组")
                grouped.update(current)
            if grouped != known:
                raise ValueError(f"{side }编组必须覆盖全部参战者")

    @staticmethod
    def _prepared_injury(value: CombatInjurySpec) -> dict[str, Any]:
        return {
            "名称": value.name,
            "类别": value.category,
            "剩余行动": value.remaining_actions,
            "持续单位": value.duration_unit,
            "属性": dict(value.modifiers),
            "行动限制": list(value.action_limits),
            "来源": value.source,
            "来源名称": value.source_name,
            "记录": dict(value.metadata),
            "层数": value.stacks,
            "层数上限": value.maximum_stacks,
        }

    @staticmethod
    def _prepared_momentum(value: CombatMomentumSpec | None) -> CombatMomentumSpec | None:
        if value is None:
            return None
        listeners = []
        for index, node in enumerate(value.listeners):
            if not isinstance(node, Mapping) or node.get("能力") != "监听事件":
                raise ValueError(f"兵势第{index}个监听不是监听事件节点")
            listeners.append(materialize(node))
        return replace(value, listeners=tuple(listeners))

    def _prepared_status(self, value: CombatStatusSpec) -> dict[str, Any]:
        listeners = []
        for index, node in enumerate(value.listeners):
            if not isinstance(node, Mapping) or node.get("能力") != "监听事件":
                raise ValueError(f"战前状态第{index }个监听不是监听事件节点")
            listeners.append(materialize(node))
        record = dict(value.metadata)
        return {
            "名称": value.name,
            "类别": value.category,
            "剩余行动": value.remaining_actions,
            "持续单位": value.duration_unit,
            "属性": dict(value.modifiers),
            "层数": value.stacks,
            "层数上限": value.maximum_stacks,
            "行动限制": list(value.action_limits),
            "监听": listeners,
            "来源": value.source,
            "来源名称": value.source_name,
            "构筑实例": value.build_instance,
            "记录": record,
        }

    @staticmethod
    def _medicine_definitions(request: CombatRequest) -> dict[str, Any]:
        definitions = {value.stack_key: value for value in request.medicine_definitions}
        if len(definitions) != len(request.medicine_definitions):
            raise ValueError("恢复丹堆叠键不能重复")
        if definitions and request.medicine_selection_strategy != "缺口优先":
            raise ValueError("恢复丹选药策略必须由调用方明确提交为缺口优先")
        inventory_ids = {
            str(item_id)
            for combatant in (*request.left_team, *request.right_team)
            for item_id, quantity in combatant.inventory.items()
            if int(quantity) > 0
        }
        unknown = set(definitions) - inventory_ids
        if unknown:
            raise ValueError(
                "恢复丹定义未被任何参战者携带:" + ",".join(sorted(unknown))
            )
        return definitions

    def _attach_report(
        self,
        result: CombatResult,
        request: CombatRequest,
        runtime_snapshots: tuple[RuntimeCombatantSnapshot, ...],
    ) -> CombatResult:
        report_spec = request.report
        if report_spec is None:
            return result
        metadata = {value.id: value for value in report_spec.participants}
        if len(metadata) != len(report_spec.participants):
            raise ValueError("战报补充信息的参战者 ID 不能重复")
        requested = (*request.left_team, *request.right_team)
        requested_by_id = {value.id: value for value in requested}
        unknown = set(metadata) - set(requested_by_id)
        if unknown:
            raise ValueError(
                "战报补充信息引用未知参战者:" + ",".join(sorted(unknown))
            )
        runtime_by_id = {value.id: value for value in runtime_snapshots}
        participants = []
        for value in (*result.left_results, *result.right_results):
            original = requested_by_id.get(value.id)
            runtime = runtime_by_id.get(value.id)
            display = metadata.get(value.id)
            attributes = dict(value.attributes)
            if value.effective_speed is not None:
                attributes["速度"] = value.effective_speed
            participants.append(
                RuntimeBattleReportParticipant(
                    content_id=runtime.content_id if runtime else "",
                    combat_group_id=value.combat_group_id,
                    id=value.id,
                    name=value.name,
                    title=(
                        display.title
                        if display and display.title
                        else value.combatant_type
                    ),
                    attributes=attributes,
                    initial_health=value.initial_resources["health"],
                    initial_soul=value.initial_resources["soul"],
                    initial_spirit=value.initial_resources["spirit"],
                    initial_shield=value.initial_resources["shield"],
                    initial_max=value.initial_max,
                    final_health=value.health,
                    final_soul=value.soul,
                    final_spirit=value.spirit,
                    final_shield=value.shield,
                    health_max=value.health_max,
                    soul_max=value.soul_max,
                    spirit_max=value.spirit_max,
                    shield_max=value.shield_max,
                    initial_statuses=(
                        runtime.statuses
                        if runtime is not None
                        else original.statuses if original is not None else ()
                    ),
                    statuses=value.statuses,
                    techniques=runtime.techniques if runtime is not None else (),
                    moves=display.moves if display else (),
                    abilities=display.abilities if display else (),
                    ability_definitions=self._require_engine().catalog.abilities,
                    color=display.color if display else "",
                    extra=display.extra if display else {},
                    level=value.level,
                    combatant_type=value.combatant_type,
                )
            )
        display_hidden_kinds = (
            self._require_report_catalog().compact_hidden_kinds
            - _REPORT_RUNTIME_EVENT_KINDS
        )
        report_result = replace(
            result,
            events=tuple(event for event in result.events if event.kind not in display_hidden_kinds),
        )
        report = build_battle_report(
            report_result,
            participants,
            catalog=self._require_report_catalog(),
            seed=request.seed,
            generated_at=report_spec.generated_at,
            scene=result.field.scene if result.field is not None else report_spec.scene,
        )
        return replace(result, report=report)

    def _require_engine(self) -> BattleEngine:
        if self._engine is None:
            raise RuntimeError("战斗核心尚未初始化")
        return self._engine

    def _require_report_catalog(self) -> BattleReportCatalog:
        if self._report_catalog is None:
            raise RuntimeError("战斗核心尚未初始化")
        return self._report_catalog


__all__ = ["CombatService"]


def _merge_race_bonus(attributes, bonus):
    """种族天生属性叠加到属性表上；数值口径直接相加。"""
    merged = copy.deepcopy(dict(attributes))
    for key, value in dict(bonus or {}).items():
        try:
            delta = float(value)
        except (TypeError, ValueError):
            continue
        merged[str(key)] = float(merged.get(str(key), 0.0)) + delta
    return merged
