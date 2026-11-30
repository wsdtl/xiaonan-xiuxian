"""解释世界道侣定义并管理玩家关系、同行位与轻实例。"""

from __future__ import annotations

import copy
import random
from collections.abc import Mapping, Sequence
from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from types import MappingProxyType

from plugins.xiuxian.game.core.asset import ItemRef, format_item_ref, parse_item_ref
from plugins.xiuxian.game.core.bloodline import BloodlineService
from plugins.xiuxian.game.core.character import load_races
from plugins.xiuxian.game.core.combat import (
    CombatantSpec,
    CombatBuildRef,
    CombatMomentumSpec,
    prepare_weapon_momentum,
    generate_five_elements,
)
from plugins.xiuxian.game.core.combat import CombatLoadout, SlotRef
from plugins.xiuxian.game.core.combat import StandingBaseSources
from plugins.xiuxian.game.core.combat import treatment_multiplier
from plugins.xiuxian.game.core.combat.elements import root_elements
from plugins.xiuxian.game.core.data import (
    ContractSet,
    JsonDataError,
    JsonDataService,
    base_resource_names,
    require_mapping,
    require_mapping,
    nonnegative_int,
    nonnegative_int,
    positive_int,
    positive_int,
    nonempty_text,
    bounded_number,
    sequence,
    resource_caps,
)
from plugins.xiuxian.game.core.data.fields import (
    clean_number,
    five_elements,
    number,
    positive_number,
    ratio,
)
from plugins.xiuxian.game.core.database import DatabaseService, StateAddress, StateMutation
from plugins.xiuxian.game.core.forging import ForgingService
from plugins.xiuxian.game.core.growth import GrowthError, GrowthService
from plugins.xiuxian.game.core.medicine import PreparedBattleMedicine
from plugins.xiuxian.game.core.medicine.contracts import from_payload, medicine_resource, to_payload
from plugins.xiuxian.game.core.medicine.service import breakthrough_medicine
from plugins.xiuxian.game.core.growth import UnitResources
from plugins.xiuxian.game.core.world import (
    WORLD_CONTRACT_DATASET,
    WORLD_CONTRACT_PATH,
    LocationQuery,
    WorldService,
)

from .contracts import (
    ActiveCompanion,
    ActiveCompanionInstance,
    CompanionBattleMedicinePlan,
    CompanionBattlePlan,
    CompanionBreakthroughCorrectionPlan,
    CompanionBreakthroughPlan,
    CompanionBreakthroughPreview,
    CompanionCultivationError,
    CompanionMedicineSettingUnchangedError,
    NoActiveCompanionError,
    CompanionCultivationResetPlan,
    CompanionDefinition,
    CompanionDialogue,
    CompanionFarewellError,
    CompanionFarewellPlan,
    CompanionGiftError,
    CompanionGiftPlan,
    CompanionGrowthPlan,
    CompanionInstance,
    CompanionInvitationError,
    CompanionInvitationPlan,
    CompanionLawPlan,
    CompanionMedicineSettingPlan,
    CompanionNotFoundError,
    CompanionRecoveryPlan,
    CompanionRelation,
    CompanionRetreatPlan,
    CompanionReward,
    CompanionRules,
    CompanionSeverancePlan,
    CompanionStateError,
    CompanionStatus,
    InvitedCompanion,
    LocalCultivator,
)
from .failures import (
    AgainInvitationGenderMismatch, CompanionRejected, FarewellTargetMismatch, FirstInvitationGenderMismatch, GiftGradeInvalid, GiftQuantity, InvitationAffectionLow, NoCompanion, OtherCompanionActive,
)
from plugins.xiuxian.game.core.data import boolean, boolean, strict_text

RELATION_STATE = "companion_relation"
ACTIVE_STATE = "companion_active"
INSTANCE_STATE = "companion_instance"
ACTIVE_KEY = "main"
_AFFECTION_QUANTUM = Decimal("0.1")


class CompanionService:
    """拥有道侣静态身份和玩家个人道侣状态的核心边界。

    双份设定：本注释 + 文档/设计/角色与成长.md。
    道侣同行上限 1、终身邀约次数 1；同行时随行路、闭关、探险同步结算。
    """

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        growth: GrowthService,
        forging: ForgingService,
        bloodline: BloodlineService,
        world: WorldService,
    ) -> None:
        self._data = data
        self._database = database
        self._growth = growth
        self._forging = forging
        self._bloodline = bloodline
        self._world = world
        self._initialized = False
        self._rules: CompanionRules | None = None
        self._definitions: Mapping[str, CompanionDefinition] = MappingProxyType({})
        self._by_name: Mapping[str, str] = MappingProxyType({})
        self._by_location: Mapping[str, tuple[LocalCultivator, ...]] = MappingProxyType(
            {}
        )
        self._attribute_definitions: Mapping[str, object] = {}
        self._five_element_rules: Mapping[str, object] = {}
        #: 种族：道侣核心构造在角色核心之前，所以种族表由组合根在角色核心就绪后回填
        #: （`attach_races`），回填时当场校验每名道侣的固定种族都登记过。
        self._races: Mapping[str, Mapping[str, object]] = MappingProxyType({})

    def initialize(self) -> CompanionStatus:
        if self._initialized:
            raise RuntimeError("道侣核心微服务已经初始化")
        if not self._data.status().loaded:
            raise RuntimeError("JSON 数据服务必须先于道侣核心启动")
        if not self._database.status().initialized:
            raise RuntimeError("核心数据库必须先于道侣核心启动")
        if not self._growth.status().initialized:
            raise RuntimeError("成长核心必须先于道侣核心启动")
        if not self._forging.status().initialized:
            raise RuntimeError("炼器核心必须先于道侣核心启动")
        if not self._bloodline.status().initialized:
            raise RuntimeError("血脉核心必须先于道侣核心启动")
        self._five_element_rules = require_mapping(
            self._data.dataset("战斗规则").get("五行"), "战斗/规则/五行.json"
        )
        #: 根性 = `五行.属性集合` 去掉 `五行.中性属性`（无相）；中性属性只属于「属性构成」。
        self._root_elements = root_elements(self._five_element_rules)
        #: 资源表只从 `战斗/定义/资源.json` 读：道侣实例只记基础资源。
        self._base_resources = base_resource_names(self._data)
        self._resource_caps = resource_caps(self._data)
        self._rules = self._load_rules()
        role = require_mapping(
            self._data.dataset("角色规则").get("人物"), "角色规则.人物"
        )
        #: 初始六项＝`人物.json.基础属性` 的键。速度只在这里（初始值），
        #: 不在 `修士修炼.等级成长.每级` 里，所以不随等级成长。
        self._base_attributes = tuple(
            str(name)
            for name in require_mapping(role.get("基础属性"), "人物.基础属性")
        )
        self._attribute_definitions = require_mapping(
            self._data.dataset("战斗字段定义").get("属性"), "战斗定义.属性"
        )
        unknown = [
            name
            for name in self._base_attributes
            if name not in self._attribute_definitions
        ]
        if unknown:
            raise JsonDataError(
                "人物.基础属性含战斗定义里没有的属性:" + ",".join(unknown)
            )
        if self._rules.active_limit != 1:
            raise JsonDataError("当前同行位契约要求道侣.同行上限为1")
        if self._rules.full_reward_lifetime_limit != 1:
            raise JsonDataError("当前回礼契约要求每名道侣终身次数为1")
        realms = self._realms()
        grade_ids = frozenset(
            strict_text(value.get("编号"), "品级.编号")
            for value in _require_sequence(
                self._data.dataset("基础定义").get("品级"), "基础/定义/品级.json"
            )
        )
        self._grade_multipliers = {
            str(row["编号"]): float(row["能力倍率"])
            for row in self._data.dataset("基础定义")["品级"]
        }
        grade_policy = require_mapping(
            self._data.dataset("角色规则")["道侣"].get("修行品级"), "道侣.修行品级"
        )
        self._initial_cultivation_grade = strict_text(grade_policy.get("初始品级"), "道侣.修行品级.初始品级")
        if self._initial_cultivation_grade not in grade_ids or grade_policy.get("允许升阶") is not False:
            raise JsonDataError("道侣修行品级必须有效且暂不开放升阶")
        races = load_races(self._data)
        self._races = MappingProxyType({str(k): v for k, v in races.items()})
        definitions: dict[str, CompanionDefinition] = {}
        by_name: dict[str, str] = {}
        by_location: dict[str, list[LocalCultivator]] = {}
        contract = ContractSet.from_dataset(
            self._data.dataset(WORLD_CONTRACT_DATASET), WORLD_CONTRACT_PATH
        )
        for companion_id, value in self._data.entities("道侣").items():
            contract.validate(value, "道侣", f"道侣 {companion_id }")
            definition = self._definition(companion_id, value, realms, grade_ids)
            normalized_name = _normalize(definition.name)
            if normalized_name in by_name:
                raise JsonDataError(f"道侣名称重复:{definition .name }")
            definitions[companion_id] = definition
            by_name[normalized_name] = companion_id
            by_location.setdefault(definition.location_name, []).append(
                LocalCultivator(
                    definition.companion_id,
                    definition.name,
                    definition.gender,
                    definition.description,
                    definition.realm_id,
                    definition.realm_name,
                    definition.level,
                )
            )
        self._definitions = MappingProxyType(definitions)
        self._by_name = MappingProxyType(by_name)
        self._by_location = MappingProxyType(
            {
                location: tuple(
                    sorted(values, key=lambda item: (item.name, item.companion_id))
                )
                for location, values in by_location.items()
            }
        )
        unknown = [
            f"{definition .companion_id }:{definition .race }"
            for definition in definitions.values()
            if definition.race not in self._races
        ]
        if unknown:
            raise JsonDataError(f"道侣固定种族里有未登记的种族:{','.join (unknown )}")
        self._initialized = True
        return self.status()

    def status(self) -> CompanionStatus:
        return CompanionStatus(
            self._initialized,
            len(self._definitions),
            len(self._by_location),
        )

    def rules(self) -> CompanionRules:
        self._require_initialized()
        if self._rules is None:
            raise CompanionStateError("道侣规则尚未完成初始化")
        return self._rules

    def definition(self, identifier: str) -> CompanionDefinition:
        self._require_initialized()
        query = str(identifier or "").strip()
        companion_id = (
            query
            if query in self._definitions
            else self._by_name.get(_normalize(query))
        )
        if companion_id is None:
            raise CompanionNotFoundError(f"未找到道侣:{query or '<空>'}")
        return self._definitions[companion_id]

    def gift_preference(self, companion_id: str, item_id: str) -> str:
        """返回赠礼在该道侣定义中的正式喜好层级。"""

        definition = self.definition(companion_id)
        normalized = str(item_id or "").strip()
        if normalized in definition.favorite_item_ids:
            return "偏爱"
        if normalized in definition.acceptable_item_ids:
            return "合意"
        return "拒绝"

    def local_cultivators(
        self,
        location_name: str,
        *,
        exclude_companion_ids: Sequence[str] = (),
    ) -> tuple[LocalCultivator, ...]:
        self._require_initialized()
        normalized = str(location_name or "").strip()
        if not normalized:
            return ()
        excluded = frozenset(
            str(value or "").strip() for value in exclude_companion_ids
        )
        return tuple(
            value
            for value in self._by_location.get(normalized, ())
            if value.companion_id not in excluded
        )

    async def relation(self, game_user_id: str, companion_id: str) -> CompanionRelation:
        self._require_initialized()
        definition = self.definition(companion_id)
        snapshot = await self._database.get(
            StateAddress(
                _user_id(game_user_id), RELATION_STATE, definition.companion_id
            )
        )
        if snapshot is None:
            return CompanionRelation(
                definition.companion_id,
                Decimal(0),
                MappingProxyType({}),
                "",
                "",
                0,
            )
        value = _state_mapping(snapshot.value, f"{RELATION_STATE }/{companion_id }")
        allowed = {"当前好感", "赠礼累计", "首次圆满时间", "首次邀约时间"}
        if unknown := set(value) - allowed:
            raise CompanionStateError(
                f"道侣关系包含未知字段:{','.join (sorted (unknown ))}"
            )
        totals_value = _state_mapping(value.get("赠礼累计"), "道侣关系.赠礼累计")
        totals: dict[str, int] = {}
        for key, raw in totals_value.items():
            ref = parse_item_ref(str(key))
            if len(ref.item) != 6 or len(ref.grade) != 2:
                raise CompanionStateError(f"赠礼累计键无效:{key }")
            totals[str(key)] = _state_positive_int(raw, f"赠礼累计.{key }")
        return self._relation_value(
            definition.companion_id, value, totals, snapshot.version
        )

    def _relation_value(
        self,
        companion_id: str,
        value: Mapping[str, object],
        totals: Mapping[str, int],
        version: int,
    ) -> CompanionRelation:
        return CompanionRelation(
            companion_id,
            _state_affection(value.get("当前好感"), "道侣关系.当前好感"),
            MappingProxyType(dict(sorted(totals.items()))),
            _optional_text(value.get("首次圆满时间")),
            _optional_text(value.get("首次邀约时间")),
            version,
        )

    async def invited(self, game_user_id: str) -> tuple[InvitedCompanion, ...]:
        """当前同行与已邀约过的道侣；按同行优先、好感降序排列。"""

        normalized_user_id = _user_id(game_user_id)
        active = await self.active(normalized_user_id)
        active_id = active.companion_id if active is not None else ""
        snapshots = await self._database.list_for_user(normalized_user_id)
        entries: list[InvitedCompanion] = []
        for snapshot in snapshots:
            if snapshot.address.state_type != RELATION_STATE:
                continue
            companion_id = snapshot.address.state_key
            value = _state_mapping(snapshot.value, f"{RELATION_STATE }/{companion_id }")
            if not _optional_text(value.get("首次邀约时间")):
                continue
            definition = self.definition(companion_id)
            totals_value = _state_mapping(value.get("赠礼累计"), "道侣关系.赠礼累计")
            totals: dict[str, int] = {}
            for key, raw in totals_value.items():
                ref = parse_item_ref(str(key))
                if len(ref.item) != 6 or len(ref.grade) != 2:
                    raise CompanionStateError(f"赠礼累计键无效:{key }")
                totals[str(key)] = _state_positive_int(raw, f"赠礼累计.{key }")
            relation = self._relation_value(
                companion_id, value, totals, snapshot.version
            )
            instance = await self.instance(normalized_user_id, companion_id)
            if instance is None:
                raise CompanionStateError("曾经邀约的道侣缺少实例")
            level = instance.level
            realm_name = self._growth.realm(instance.realm_id).name
            entries.append(
                InvitedCompanion(
                    definition,
                    relation,
                    companion_id == active_id,
                    instance,
                    level,
                    realm_name,
                )
            )
        return tuple(
            sorted(
                entries,
                key=lambda value: (
                    0 if value.is_active else 1,
                    -value.relation.current_affection,
                    value.definition.name,
                ),
            )
        )

    async def active(self, game_user_id: str) -> ActiveCompanion | None:
        self._require_initialized()
        snapshot = await self._database.get(
            StateAddress(_user_id(game_user_id), ACTIVE_STATE, ACTIVE_KEY)
        )
        if snapshot is None:
            return None
        value = _state_mapping(snapshot.value, f"{ACTIVE_STATE }/{ACTIVE_KEY }")
        if set(value) != {"道侣编号"}:
            raise CompanionStateError("同行道侣状态必须只保存道侣编号")
        companion_id = _state_text(value.get("道侣编号"), "同行道侣.道侣编号")
        self.definition(companion_id)
        return ActiveCompanion(companion_id, snapshot.version)

    async def instance(
        self, game_user_id: str, companion_id: str
    ) -> CompanionInstance | None:
        self._require_initialized()
        definition = self.definition(companion_id)
        snapshot = await self._database.get(
            StateAddress(
                _user_id(game_user_id), INSTANCE_STATE, definition.companion_id
            )
        )
        if snapshot is None:
            return None
        value = _state_mapping(snapshot.value, f"{INSTANCE_STATE }/{companion_id }")
        expected = {
            "境界",
            "等级",
            "经验",
            "属性",
            "修行槽",
            "武器",
            "突破记录",
            "资源",
            "自动用药",
            "待战战丹",
            "五行根性",
            "性别",
        }
        if set(value) != expected:
            raise CompanionStateError("道侣实例字段不完整")
        realm_id = _state_text(value.get("境界"), "道侣实例.境界")
        self._growth.realm(realm_id)
        attributes_value = _state_mapping(value.get("属性"), "道侣实例.属性")
        attributes = {
            str(key): number(
                raw, f"道侣实例.属性.{key }", preserve=True, error=CompanionStateError
            )
            for key, raw in attributes_value.items()
        }
        roots = five_elements(
            value.get("五行根性"),
            self._root_elements,
            "道侣实例",
            error=CompanionStateError,
        )
        resources_value = _state_mapping(value.get("资源"), "道侣实例.资源")
        resources = {
            name: number(
                resources_value.get(name),
                f"道侣实例.资源.{name }",
                preserve=True,
                error=CompanionStateError,
            )
            for name in self._base_resources
        }
        cultivation_value = _state_mapping(value.get("修行槽"), "道侣实例.修行槽")
        cultivation = {}
        cultivation_grades = {}
        for category in ("功法", "真意"):
            ids, grades = [], []
            for raw in _state_sequence(cultivation_value.get(category), f"道侣实例.修行槽.{category}"):
                row = _state_mapping(raw, "道侣修行实例")
                if set(row) != {"编号", "品级"}:
                    raise CompanionStateError("道侣修行实例只允许编号与品级")
                content_id = _state_text(row.get("编号"), "道侣修行编号")
                grade = _state_text(row.get("品级"), "道侣修行品级")
                if grade != self._initial_cultivation_grade:
                    raise CompanionStateError("道侣功法与真意暂不开放升阶")
                self._data.entity(category, content_id)
                ids.append(content_id)
                grades.append(grade)
            cultivation[category] = tuple(ids)
            cultivation_grades[category] = tuple(grades)
        weapon = _state_mapping(value.get("武器"), "道侣实例.武器")
        weapon_laws = tuple(
            None if raw is None else _state_text(raw, "道侣实例.武器.器律[]")
            for raw in _state_sequence(
                weapon.get("器律"), "道侣实例.武器.器律", allow_empty=True
            )
        )
        for law_id in weapon_laws:
            if law_id is not None:
                self._data.entity("器律", law_id)
        weapon_level = _state_positive_int(weapon.get("等级"), "道侣实例.武器.等级")
        stage = self._forging.stage_by_name(
            _state_text(weapon.get("器阶"), "道侣实例.武器.器阶")
        )
        stage_name, open_slots = stage.name, stage.open_law_slots
        if len(weapon_laws) > open_slots:
            raise CompanionStateError("道侣武器器律超过已开放孔位")
        for law_id in weapon_laws:
            if law_id and not self._forging.law_allowed_stage(
                stage_name, str(self._data.entity("器律", law_id)["器阶"])
            ):
                raise CompanionStateError("道侣武器已装器律高于当前器阶")
        if weapon.get("编号") != definition.weapon_id:
            raise CompanionStateError("道侣实例武器必须与自身定义绑定")
        gender = _state_text(value.get("性别"), "道侣实例.性别")
        if gender != definition.gender:
            raise CompanionStateError("道侣实例性别与定义不一致")
        return CompanionInstance(
            definition.companion_id,
            gender,
            realm_id,
            _state_positive_int(value.get("等级"), "道侣实例.等级"),
            _state_nonnegative_int(value.get("经验"), "道侣实例.经验"),
            MappingProxyType(attributes),
            MappingProxyType(cultivation),
            _state_text(weapon.get("名称"), "道侣实例.武器.名称"),
            weapon_level,
            stage_name,
            _state_nonnegative_int(weapon.get("经验"), "道侣实例.武器.经验"),
            weapon_laws,
            tuple(
                _state_mapping(raw, "道侣实例.突破记录[]")
                for raw in _state_sequence(
                    value.get("突破记录"),
                    "道侣实例.突破记录",
                    allow_empty=True,
                )
            ),
            snapshot.version,
            MappingProxyType(resources),
            _state_bool(value.get("自动用药"), "道侣实例.自动用药"),
            from_payload(
                value.get("待战战丹"), "道侣实例.待战战丹", CompanionStateError
            ),
            MappingProxyType(roots),
            weapon_id=_state_text(weapon.get("编号"), "道侣实例.武器.编号"),
            cultivation_grades=MappingProxyType(cultivation_grades),
        )

    async def active_instance(self, game_user_id: str) -> ActiveCompanionInstance:
        """取得当前同行事实及其唯一培养实例。"""

        active = await self.active(game_user_id)
        if active is None:
            raise NoActiveCompanionError("当前没有同行道侣")
        instance = await self.instance(game_user_id, active.companion_id)
        if instance is None:
            raise CompanionStateError("当前同行道侣缺少培养实例")
        return ActiveCompanionInstance(active, instance)

    def _equipped_technique_fixed(self, loadout: CombatLoadout) -> dict[str, float]:
        """已装备功法的固定属性加成；属于常驻成长值。"""

        result: dict[str, float] = {}
        for slot in loadout.techniques:
            card = self._data.entity("功法", slot.content_id)
            for ability in card.get("能力") or ():
                if not isinstance(ability, Mapping):
                    continue
                if ability.get("能力") != "固定属性加成":
                    continue
                for name, value in dict(ability.get("属性") or {}).items():
                    result[str(name)] = result.get(str(name), 0.0) + float(value) * (self._grade_multipliers[slot.grade] if slot.grade else 1.0)
        return result

    async def combatant(self, game_user_id: str) -> CombatantSpec | None:
        """返回当前同行道侣的战斗快照；没有同行道侣时返回空。

        边界：与人物共用 StandingBaseSources 与 CombatLoadout；
        功法/血脉固定进入常驻基础，百分比/觉醒只进战斗快照。
        对应 文档/架构/槽与派生边界.md。
        """

        active = await self.active(game_user_id)
        if active is None:
            return None
        instance = await self.instance(game_user_id, active.companion_id)
        if instance is None:
            raise CompanionStateError("当前同行道侣缺少培养实例")
        definition = self.definition(instance.companion_id)
        dna = await self._bloodline.ensure_companion_dna(instance.companion_id, definition.gender)
        return await self._combatant_for_instance(game_user_id, instance, dna)

    async def _combatant_for_instance(
        self, game_user_id: str, instance: CompanionInstance, dna: str
    ) -> CombatantSpec:
        definition = self.definition(instance.companion_id)
        expired = await self.lifespan_full(game_user_id, instance.companion_id)
        attributes = dict(instance.attributes)
        resources = dict(instance.resources)
        weapon = self._data.entity("武器", definition.weapon_id)
        coefficients = require_mapping(weapon.get("攻魂系数"), "道侣武器.攻魂系数")
        race = self._races.get(definition.race, {})
        affinity = require_mapping(race.get("武器适配") or {}, "道侣种族.武器适配")
        affinity_value = float(affinity.get(definition.weapon_id, 1.0))
        attack_ratio = float(coefficients.get("攻击", 0.0)) * affinity_value
        soul_ratio = float(coefficients.get("神识", 0.0)) * affinity_value
        weapon_growth = max(0, int(instance.weapon_level) - 1) * 0.30
        for name, value in require_mapping(
            weapon.get("效果"), "道侣武器.效果"
        ).items():
            attributes[str(name)] = (
                float(attributes.get(str(name), 0.0))
                + (float(value) + weapon_growth) * affinity_value
            )
        loadout = CombatLoadout.from_equipped(
            weapon=SlotRef("武器", definition.weapon_id, level=instance.weapon_level,
                           grade=instance.weapon_stage),
            equipped=tuple(
                (category, content_id, index, instance.cultivation_grades[category][index - 1])
                for category, content_ids in instance.cultivation.items()
                for index, content_id in enumerate(content_ids, start=1)
                if content_id
            ),
            laws=tuple(
                (content_id, index, "")
                for index, content_id in enumerate(instance.weapon_laws, start=1)
                if content_id
            ),
            bloodline_dna=dna,
        )
        build = tuple(
            CombatBuildRef(
                section=slot.kind,
                content_id=slot.content_id,
                instance_id=(
                    f"{game_user_id}:{instance.companion_id}:{slot.kind}:{slot.slot}"
                ),
                born_order=slot.slot or 1,
                power_multiplier=self._grade_multipliers[slot.grade] if slot.grade else 1.0,
            )
            for slot in (*loadout.techniques, *loadout.intents, *loadout.laws)
        )
        bloodline_fixed = (
            {} if expired else self._bloodline.bloodline_fixed(dna)
        )
        fixed_base = dict(bloodline_fixed)
        technique_fixed = self._equipped_technique_fixed(loadout)
        for name, value in technique_fixed.items():
            fixed_base[name] = fixed_base.get(name, 0.0) + float(value)
        for name, value in fixed_base.items():
            attributes[str(name)] = float(attributes.get(str(name), 0.0)) + float(value)
        level_growth = (
            {}
            if expired
            else {
                str(key): float(value)
                for key, value in self._growth.cultivator_attribute_growth(
                    max(0, int(instance.level) - 1)
                ).items()
            }
        )
        # 持久属性含创建、升级与突破；反推突破，避免百分比漏乘永久属性。
        creation = self._initial_attributes(definition)
        stored_growth = self._growth.cultivator_attribute_growth(max(0, instance.level - 1))
        breakthrough = {
            name: float(instance.attributes.get(name, 0))
            - float(creation.get(name, 0)) - float(stored_growth.get(name, 0))
            for name in set(creation) | set(stored_growth)
            if float(instance.attributes.get(name, 0))
            != float(creation.get(name, 0)) + float(stored_growth.get(name, 0))
        }
        sources = StandingBaseSources(
            creation={name: creation[name] for name in self._base_attributes},
            level_growth=level_growth,
            breakthrough=breakthrough,
            bloodline_fixed=bloodline_fixed,
            technique_fixed=technique_fixed,
        )
        growth_base = sources.growth_value()
        attributes.update(sources.standing_base())
        soul_maximum = float(attributes["神魂上限"])
        if soul_maximum <= 0:
            raise CompanionStateError("道侣神魂上限必须为正")
        if expired:
            # 资源到上限属性来自 `资源.json`；只有基础资源随寿元下降
            # （护盾不是基础资源，护盾上限还是血气上限的百分比，所以不钳制）。
            for resource in self._base_resources:
                cap = self._resource_caps[resource]
                if resource not in resources or cap not in attributes:
                    continue
                resources[resource] = min(
                    float(resources[resource]), float(attributes[cap])
                )
        return CombatantSpec(
            id=f"companion:{game_user_id }:{instance .companion_id }",
            name=definition.name,
            attributes=attributes,
            level=instance.level,
            combatant_type="修士",
            attack_ratio=attack_ratio,
            soul_ratio=soul_ratio,
            build=build,
            loadout=loadout,
            health=float(resources["血气"]),
            spirit=float(resources["精神"]),
            soul=float(resources["神魂"]),
            auto_medicine=instance.automatic_medicine,
            owner_id=game_user_id,
            controller_id=game_user_id,
            inventory_owner_id=game_user_id,
            gender=instance.gender,
            five_elements=dict(instance.five_elements),
            momentum=self._bingshi_momentum(
                definition.weapon_id, weapon
            ),
            dna=dna,
            bloodline_disabled=expired,
            growth_base=growth_base,
            growth_amplifier=1.0,
        )

    def weapon_momentum(self, weapon_id: str) -> CombatMomentumSpec | None:
        """读取武器的兵势定义，供道侣视图投影。"""

        return self._bingshi_momentum(weapon_id, self._data.entity("武器", weapon_id))

    def _bingshi_momentum(
        self, weapon_id: str, weapon: Mapping
    ) -> CombatMomentumSpec | None:
        """与人物共用兵势装配；独立载体，每场重新建立零阶计量。"""

        body = weapon.get("兵势")
        if not isinstance(body, Mapping) or not body:
            return None
        return prepare_weapon_momentum(body, weapon_id, str(weapon["名称"]))

    async def plan_growth(
        self,
        game_user_id: str,
        *,
        experience: int = 0,
        weapon_experience: int = 0,
    ) -> CompanionGrowthPlan:
        """只为当前同行道侣结算人物与武器成长。"""

        current = await self.active_instance(game_user_id)
        before = current.instance
        try:
            cultivator = self._growth.advance_cultivator(
                level=before.level,
                experience=before.experience,
                realm_id=before.realm_id,
                gained=_request_nonnegative_int(experience, "道侣经验"),
            )
            weapon = self._forging.advance_weapon(
                level=before.weapon_level,
                experience=before.weapon_experience,
                gained=_request_nonnegative_int(weapon_experience, "道侣武器经验"),
            )
        except ValueError as exc:
            raise CompanionCultivationError(str(exc)) from exc
        attributes = _add_numbers(
            before.attributes,
            self._growth.cultivator_attribute_growth(cultivator.levels_gained),
        )
        after = CompanionInstance(
            before.companion_id,
            before.gender,
            before.realm_id,
            cultivator.level_after,
            cultivator.experience_after,
            MappingProxyType(attributes),
            before.cultivation,
            before.weapon_name,
            weapon.level_after,
            before.weapon_stage,
            weapon.experience_after,
            before.weapon_laws,
            before.breakthrough_records,
            before.version + 1,
            before.resources,
            before.automatic_medicine,
            before.prepared_battle_medicine,
            before.five_elements,
            weapon_id=before.weapon_id,
            cultivation_grades=before.cultivation_grades,
        )
        return CompanionGrowthPlan(
            before.companion_id,
            before.level,
            after.level,
            before.weapon_level,
            after.weapon_level,
            self._active_instance_operations(game_user_id, current, after),
        )

    async def breakthrough_preview(
        self, game_user_id: str
    ) -> CompanionBreakthroughPreview:
        """只读：当前同行道侣的境界、下一境界与「能不能突破」。

        口径与 `plan_breakthrough` 的校验逐条一致（满级 → 有下一境界 → 该道侣还没突破过），
        不能突破时给出带道侣名的原因，供卡片照直说。
        """

        current = await self.active_instance(game_user_id)
        before = current.instance
        definition = self.definition(before.companion_id)
        realm = self._growth.realm(before.realm_id)
        if before.level != realm.maximum_level:
            return CompanionBreakthroughPreview(
                companion_id=before.companion_id,
                name=definition.name,
                realm_id=before.realm_id,
                realm_name=realm.name,
                level=before.level,
                maximum_level=realm.maximum_level,
                reason=(
                    f"{definition .name }达到{realm .maximum_level }级后才能突破{realm .name }"
                ),
            )
        try:
            next_realm = self._growth.next_realm(before.realm_id)
        except GrowthError:
            return CompanionBreakthroughPreview(
                companion_id=before.companion_id,
                name=definition.name,
                realm_id=before.realm_id,
                realm_name=realm.name,
                level=before.level,
                maximum_level=realm.maximum_level,
                reason="已至当前修行尽头",
            )
        if any(
            record.get("目标境界") == next_realm.realm_id
            for record in before.breakthrough_records
        ):
            return CompanionBreakthroughPreview(
                companion_id=before.companion_id,
                name=definition.name,
                realm_id=before.realm_id,
                realm_name=realm.name,
                level=before.level,
                maximum_level=realm.maximum_level,
                next_realm_id=next_realm.realm_id,
                next_realm_name=next_realm.name,
                reason="该道侣已经完成此次境界突破",
            )
        return CompanionBreakthroughPreview(
            companion_id=before.companion_id,
            name=definition.name,
            realm_id=before.realm_id,
            realm_name=realm.name,
            level=before.level,
            maximum_level=realm.maximum_level,
            next_realm_id=next_realm.realm_id,
            next_realm_name=next_realm.name,
            can_breakthrough=True,
        )

    async def plan_breakthrough(
        self, game_user_id: str, *, medicine_id: str = "",
        permanent_attribute_multiplier: float = 1.0,
    ) -> CompanionBreakthroughPlan:
        """只为当前同行道侣生成独立突破。"""

        current = await self.active_instance(game_user_id)
        before = current.instance
        realm = self._growth.realm(before.realm_id)
        if before.level != realm.maximum_level:
            raise CompanionCultivationError(
                f"{self .definition (before .companion_id ).name }达到"
                f"{realm .maximum_level }级后才能突破{realm .name }",
                reason="未满级",
            )
        if not realm.next_realm_id:
            raise CompanionCultivationError("已至当前修行尽头", reason="最高境界")
        next_realm = self._growth.next_realm(before.realm_id)
        if not isinstance(medicine_id, str):
            raise CompanionCultivationError("突破丹编号必须是文本")
        medicine_id = medicine_id.strip()
        try:
            permanent = breakthrough_medicine(
                self._data, medicine_id, next_realm.realm_id, CompanionCultivationError, "道侣的下一境界",
            )[1] if medicine_id else {}
        except CompanionCultivationError as exc:
            raise CompanionCultivationError(str(exc), reason="丹药不符") from exc
        if any(
            record.get("目标境界") == next_realm.realm_id
            for record in before.breakthrough_records
        ):
            raise CompanionCultivationError("该道侣已经完成此次境界突破", reason="已经突破")
        advance = self._growth.advance_breakthrough(
            level=before.level,
            experience=before.experience,
            realm_id=next_realm.realm_id,
        )
        permanent = {
            key: float(value) * permanent_attribute_multiplier
            for key, value in permanent.items()
        }
        attributes = _add_numbers(before.attributes, permanent)
        attributes = _add_numbers(
            attributes,
            self._growth.cultivator_attribute_growth(advance.levels_gained),
        )
        records = before.breakthrough_records + (
            MappingProxyType(
                {
                    "目标境界": next_realm.realm_id,
                    "突破丹": medicine_id,
                    "补正来源丹药": None,
                }
            ),
        )
        after = CompanionInstance(
            before.companion_id,
            before.gender,
            next_realm.realm_id,
            advance.level_after,
            advance.experience_after,
            MappingProxyType(attributes),
            before.cultivation,
            before.weapon_name,
            before.weapon_level,
            before.weapon_stage,
            before.weapon_experience,
            before.weapon_laws,
            records,
            before.version + 1,
            before.resources,
            before.automatic_medicine,
            before.prepared_battle_medicine,
            before.five_elements,
            weapon_id=before.weapon_id,
            cultivation_grades=before.cultivation_grades,
        )
        return CompanionBreakthroughPlan(
            before.companion_id,
            before.realm_id,
            next_realm.realm_id,
            next_realm.name,
            medicine_id,
            self._active_instance_operations(game_user_id, current, after),
        )

    async def plan_weapon_law(
        self, game_user_id: str, *, law_id: str, slot: int
    ) -> CompanionLawPlan:
        """只覆炼当前同行道侣自己的武器。"""

        if isinstance(slot, bool) or not isinstance(slot, int) or slot < 1:
            raise CompanionCultivationError("器律孔位必须是正整数")
        current = await self.active_instance(game_user_id)
        before = current.instance
        law = self._data.entity("器律", str(law_id or "").strip())
        law_name = strict_text(law.get("名称"), "器律.名称")
        law_stage = strict_text(law.get("器阶"), "器律.器阶")
        open_slots = self._forging.stage_by_name(before.weapon_stage).open_law_slots
        if slot > open_slots:
            raise CompanionCultivationError(f"当前道侣武器只开放{open_slots }个器律孔", reason="孔位不可用")
        if not self._forging.law_allowed_stage(before.weapon_stage, law_stage):
            raise CompanionCultivationError("该器律的器阶高于道侣武器")
        laws = list(before.weapon_laws)
        laws.extend([None] * (slot - len(laws)))
        replaced = laws[slot - 1]
        normalized_law_id = strict_text(law.get("编号") or law_id, "器律.编号")
        laws[slot - 1] = normalized_law_id
        after = CompanionInstance(
            before.companion_id,
            before.gender,
            before.realm_id,
            before.level,
            before.experience,
            before.attributes,
            before.cultivation,
            before.weapon_name,
            before.weapon_level,
            before.weapon_stage,
            before.weapon_experience,
            tuple(laws),
            before.breakthrough_records,
            before.version + 1,
            before.resources,
            before.automatic_medicine,
            before.prepared_battle_medicine,
            before.five_elements,
            weapon_id=before.weapon_id,
            cultivation_grades=before.cultivation_grades,
        )
        return CompanionLawPlan(
            before.companion_id,
            slot,
            normalized_law_id,
            law_name,
            "" if replaced is None else replaced,
            self._active_instance_operations(game_user_id, current, after),
        )

    def _active_instance_operations(
        self,
        game_user_id: str,
        current: ActiveCompanionInstance,
        after: CompanionInstance,
    ) -> tuple[StateMutation, ...]:
        normalized_user_id = _user_id(game_user_id)
        return (
            StateMutation(
                normalized_user_id,
                INSTANCE_STATE,
                after.companion_id,
                _instance_value(after, self._forging),
                current.instance.version,
            ),
            StateMutation(
                normalized_user_id,
                ACTIVE_STATE,
                ACTIVE_KEY,
                {"道侣编号": current.active.companion_id},
                current.active.version,
            ),
        )

    async def plan_medicine_setting(
        self, game_user_id: str, *, enabled: bool
    ) -> CompanionMedicineSettingPlan:
        """生成当前同行道侣的自动用药开关变更。"""

        if not isinstance(enabled, bool):
            raise CompanionCultivationError("自动用药开关必须是布尔值")
        current = await self.active_instance(game_user_id)
        before = current.instance
        if before.automatic_medicine == enabled:
            raise CompanionMedicineSettingUnchangedError(
                f"道侣自动用药已经{'开启' if enabled else '关闭'}"
            )
        after = replace(before, automatic_medicine=enabled, version=before.version + 1)
        return CompanionMedicineSettingPlan(
            before.companion_id,
            enabled,
            self._active_instance_operations(game_user_id, current, after),
        )

    async def plan_recovery(
        self,
        game_user_id: str,
        *,
        resource: str,
        recovery_percent: float,
        soul_percent: float = 0.0,
    ) -> CompanionRecoveryPlan:
        """按当前同行道侣的资源上限生成一次主动恢复。"""

        current = await self.active_instance(game_user_id)
        before = current.instance
        definition = self.definition(before.companion_id)
        relation = await self._database.get(StateAddress(game_user_id, RELATION_STATE, before.companion_id))
        if relation is None:
            raise CompanionCultivationError("道侣恢复缺少关系事实")
        dna, dna_operation = await self._bloodline.companion_dna_mutation(before.companion_id, definition.gender)
        if dna_operation is None:
            dna_snapshot = await self._database.get(StateAddress(before.companion_id, "companion_dna", "main"))
            if dna_snapshot.value["DNA"] != dna:
                raise CompanionCultivationError("道侣血脉已经变化,请重试")
            dna_operation = StateMutation(before.companion_id, "companion_dna", "main", dna_snapshot.value, dna_snapshot.version)
        spec = await self._combatant_for_instance(game_user_id, before, dna)
        normalized_resource = medicine_resource(resource, CompanionCultivationError)
        percent = positive_number(
            recovery_percent, "恢复百分比", error=CompanionCultivationError
        )
        maximum = number(
            spec.attributes.get(f"{normalized_resource }上限"),
            f"道侣{normalized_resource }上限",
            preserve=True,
        )
        current_value = bounded_number(
            before.resources.get(normalized_resource),
            maximum,
            f"道侣当前{normalized_resource }",
        )
        soul_has_gap = (normalized_resource == "血气" and soul_percent > 0
                        and float(before.resources["神魂"]) < float(spec.attributes["神魂上限"]))
        if current_value >= maximum and not soul_has_gap:
            raise CompanionCultivationError(f"道侣{normalized_resource }已满", reason="资源已满")
        after_value = min(
            maximum,
            current_value
            + maximum * percent / 100 * treatment_multiplier(spec.attributes),
        )
        resources = dict(before.resources)
        resources[normalized_resource] = clean_number(after_value)
        secondary_resource = ""
        secondary_before = secondary_after = secondary_recovered = 0.0
        if normalized_resource == "血气" and soul_percent > 0:
            soul_maximum = number(
                spec.attributes.get("神魂上限"), "道侣神魂上限", preserve=True
            )
            soul_before = bounded_number(before.resources.get("神魂"), soul_maximum, "道侣当前神魂")
            if soul_before < soul_maximum:
                soul_percent_value = positive_number(
                    soul_percent, "神魂恢复百分比", error=CompanionCultivationError
                )
                soul_after = min(
                    soul_maximum,
                    soul_before
                    + soul_maximum * soul_percent_value / 100 * treatment_multiplier(spec.attributes),
                )
                resources["神魂"] = clean_number(soul_after)
                secondary_resource = "神魂"
                secondary_before = soul_before
                secondary_after = soul_after
                secondary_recovered = soul_after - soul_before
        after = replace(
            before,
            resources=MappingProxyType(resources),
            version=before.version + 1,
        )
        return CompanionRecoveryPlan(
            before.companion_id,
            normalized_resource,
            current_value,
            after_value,
            after_value - current_value,
            self._active_instance_operations(game_user_id, current, after) + (
                dna_operation,
                StateMutation(game_user_id, RELATION_STATE, before.companion_id, relation.value, relation.version),
            ),
            secondary_resource,
            secondary_before,
            secondary_after,
            secondary_recovered,
        )

    async def plan_battle_medicine(
        self,
        game_user_id: str,
        *,
        medicine: PreparedBattleMedicine | None,
        require_empty: bool = False,
    ) -> CompanionBattleMedicinePlan:
        """寄存或清除当前同行道侣下一场正式战斗使用的战丹。"""

        current = await self.active_instance(game_user_id)
        before = current.instance
        if require_empty and before.prepared_battle_medicine is not None:
            raise CompanionCultivationError("当前同行道侣已有待战战丹")
        if before.prepared_battle_medicine == medicine:
            raise CompanionCultivationError("道侣待战战丹没有变化")
        after = replace(
            before,
            prepared_battle_medicine=medicine,
            version=before.version + 1,
        )
        return CompanionBattleMedicinePlan(
            before.companion_id,
            before.prepared_battle_medicine,
            medicine,
            self._active_instance_operations(game_user_id, current, after),
        )

    async def plan_battle_settlement(
        self,
        game_user_id: str,
        *,
        health: float,
        spirit: float,
        soul: float,
        weapon_experience: int = 0,
    ) -> CompanionBattlePlan:
        """只结算当前同行道侣的战后资源与武器经验。"""

        current = await self.active_instance(game_user_id)
        before = current.instance
        spec = await self.combatant(game_user_id)
        assert spec is not None
        caps = spec.attributes
        gained = _request_nonnegative_int(weapon_experience, "道侣武器经验")
        advance = self._forging.advance_weapon(
            level=before.weapon_level,
            experience=before.weapon_experience,
            gained=gained,
        )
        health_after = bounded_number(
            health, caps.get("血气上限"), "道侣战后血气"
        )
        spirit_after = bounded_number(
            spirit, caps.get("精神上限"), "道侣战后精神"
        )
        soul_after = bounded_number(
            soul,
            caps.get("神魂上限"), "道侣战后神魂",
        )
        after = replace(
            before,
            weapon_level=advance.level_after,
            weapon_experience=advance.experience_after,
            resources=MappingProxyType(
                {
                    "血气": health_after,
                    "精神": spirit_after,
                    "神魂": soul_after,
                }
            ),
            version=before.version + 1,
        )
        return CompanionBattlePlan(
            before.companion_id,
            health_after,
            spirit_after,
            gained,
            StateMutation(
                _user_id(game_user_id),
                INSTANCE_STATE,
                before.companion_id,
                _instance_value(after, self._forging),
                before.version,
            ),
            soul=soul_after,
        )

    async def plan_battle_delta(
        self,
        game_user_id: str,
        *,
        health_delta: float,
        spirit_delta: float,
        soul_delta: float,
        weapon_experience: int = 0,
    ) -> CompanionBattlePlan:
        """按当前道侣实例合并战后资源增量；探险预演终值不整块覆盖。"""

        current = await self.active_instance(game_user_id)
        before = current.instance
        spec = await self.combatant(game_user_id)
        assert spec is not None
        caps = spec.attributes
        gained = _request_nonnegative_int(weapon_experience, "道侣武器经验")
        advance = self._forging.advance_weapon(
            level=before.weapon_level,
            experience=before.weapon_experience,
            gained=gained,
        )
        resources = dict(before.resources)
        health_after = bounded_number(
            min(number(resources.get("血气"), "道侣.血气", preserve=True, error=CompanionStateError),
                float(caps["血气上限"]))
            + float(number(health_delta, "道侣战后血气变化", preserve=True, error=CompanionStateError)),
            caps.get("血气上限"),
            "道侣战后血气",
        )
        spirit_after = bounded_number(
            min(number(resources.get("精神"), "道侣.精神", preserve=True, error=CompanionStateError),
                float(caps["精神上限"]))
            + float(number(spirit_delta, "道侣战后精神变化", preserve=True, error=CompanionStateError)),
            caps.get("精神上限"),
            "道侣战后精神",
        )
        soul_after = bounded_number(
            min(number(resources.get("神魂"), "道侣.神魂", preserve=True, error=CompanionStateError),
                float(caps["神魂上限"]))
            + float(number(soul_delta, "道侣战后神魂变化", preserve=True, error=CompanionStateError)),
            caps.get("神魂上限"), "道侣战后神魂",
        )
        resources.update({"血气": health_after, "精神": spirit_after, "神魂": soul_after})
        after = replace(
            before,
            weapon_level=advance.level_after,
            weapon_experience=advance.experience_after,
            resources=MappingProxyType(resources),
            version=before.version + 1,
        )
        return CompanionBattlePlan(
            before.companion_id,
            health_after,
            spirit_after,
            gained,
            StateMutation(
                _user_id(game_user_id),
                INSTANCE_STATE,
                before.companion_id,
                _instance_value(after, self._forging),
                before.version,
            ),
            soul=soul_after,
        )

    async def plan_retreat_settlement(
        self,
        game_user_id: str,
        *,
        companion_id: str,
        experience: int,
        health_recovery_ratio: float,
        spirit_recovery_ratio: float,
        soul_recovery_ratio: float = 0.0,
    ) -> CompanionRetreatPlan:
        """为开始时锁定的同行道侣合并闭关经验与恢复。"""

        current = await self.active_instance(game_user_id)
        before = current.instance
        expected_id = strict_text(companion_id, "闭关道侣编号")
        if before.companion_id != expected_id:
            raise CompanionCultivationError("同行道侣已经发生变化")
        gained = _request_nonnegative_int(experience, "闭关道侣经验")
        health_ratio = ratio(
            health_recovery_ratio, "闭关血气恢复比例", error=CompanionCultivationError
        )
        spirit_ratio = ratio(
            spirit_recovery_ratio, "闭关精神恢复比例", error=CompanionCultivationError
        )
        try:
            advance = self._growth.advance_cultivator(
                level=before.level,
                experience=before.experience,
                realm_id=before.realm_id,
                gained=gained,
            )
        except ValueError as exc:
            raise CompanionCultivationError(str(exc)) from exc
        attributes = _add_numbers(
            before.attributes,
            self._growth.cultivator_attribute_growth(advance.levels_gained),
        )
        spec = await self.combatant(game_user_id)
        assert spec is not None
        caps = _add_numbers(spec.attributes,
            {} if spec.bloodline_disabled else self._growth.cultivator_attribute_growth(advance.levels_gained))
        health_maximum = number(
            caps.get("血气上限"), "道侣.血气上限", preserve=True, error=CompanionStateError
        )
        spirit_maximum = number(
            caps.get("精神上限"), "道侣.精神上限", preserve=True, error=CompanionStateError
        )
        health = bounded_number(
            number(
                before.resources.get("血气"),
                "道侣.血气",
                preserve=True,
                error=CompanionStateError,
            )
            + health_maximum * health_ratio,
            health_maximum,
            "闭关后道侣血气",
        )
        spirit = bounded_number(
            number(
                before.resources.get("精神"),
                "道侣.精神",
                preserve=True,
                error=CompanionStateError,
            )
            + spirit_maximum * spirit_ratio,
            spirit_maximum,
            "闭关后道侣精神",
        )
        soul_maximum = number(
            caps.get("神魂上限"), "道侣.神魂上限", preserve=True, error=CompanionStateError
        )
        soul_ratio = ratio(
            soul_recovery_ratio, "闭关神魂恢复比例", error=CompanionCultivationError
        )
        soul = bounded_number(
            number(
                before.resources.get("神魂"),
                "道侣.神魂",
                preserve=True,
                error=CompanionStateError,
            )
            + soul_maximum * soul_ratio,
            soul_maximum, "闭关后道侣神魂",
        )
        after = replace(
            before,
            level=advance.level_after,
            experience=advance.experience_after,
            attributes=MappingProxyType(attributes),
            resources=MappingProxyType(
                {
                    "血气": health,
                    "精神": spirit,
                    "神魂": soul,
                }
            ),
            version=before.version + 1,
        )
        return CompanionRetreatPlan(
            before.companion_id,
            gained,
            advance.level_before,
            advance.level_after,
            UnitResources(
                health=health,
                spirit=spirit,
                soul=soul,
                health_max=health_maximum,
                spirit_max=spirit_maximum,
                soul_max=soul_maximum,
            ),
            StateMutation(
                _user_id(game_user_id),
                INSTANCE_STATE,
                before.companion_id,
                _instance_value(after, self._forging),
                before.version,
            ),
        )

    async def plan_cultivation_reset(
        self, game_user_id: str, *, current: ActiveCompanionInstance | None = None
    ) -> CompanionCultivationResetPlan:
        """把当前同行道侣的等级与突破所得全部退回初始状态。"""

        current = current or await self.active_instance(game_user_id)
        before = current.instance
        definition = self.definition(before.companion_id)
        initial_realm = self._growth.realm_for_level(1)
        attributes = self._initial_attributes(definition)
        resources = {
            resource: bounded_number(
                before.resources.get(resource),
                attributes.get(f"{resource }上限"),
                f"夺元后道侣{resource }",
            )
            for resource in ("血气", "精神", "神魂")
        }
        after = replace(
            before,
            realm_id=initial_realm.realm_id,
            level=1,
            experience=0,
            attributes=MappingProxyType(attributes),
            breakthrough_records=(),
            resources=MappingProxyType(resources),
            version=before.version + 1,
        )
        user = _user_id(game_user_id)
        return CompanionCultivationResetPlan(
            before.companion_id,
            before.realm_id,
            initial_realm.realm_id,
            initial_realm.name,
            before.level,
            1,
            StateMutation(
                user,
                INSTANCE_STATE,
                before.companion_id,
                _instance_value(after, self._forging),
                before.version,
            ),
            StateMutation(
                user,
                ACTIVE_STATE,
                ACTIVE_KEY,
                {"道侣编号": before.companion_id},
                current.active.version,
            ),
        )

    async def plan_breakthrough_correction(
        self, game_user_id: str, *, source_medicine_id: str
    ) -> CompanionBreakthroughCorrectionPlan:
        """为当前同行道侣的纯突破节点写入一项永久属性。"""

        current = await self.active_instance(game_user_id)
        before = current.instance
        records = [dict(row) for row in before.breakthrough_records]
        record = next(
            (row for row in records if row.get("目标境界") == before.realm_id), None
        )
        if record is None:
            raise CompanionCultivationError("当前境界没有可补正的突破节点", reason="缺少节点")
        if record.get("补正来源丹药"):
            raise CompanionCultivationError("当前突破节点已经补正", reason="已经补正")
        original_medicine = record.get("突破丹")
        if not isinstance(original_medicine, str):
            raise CompanionCultivationError("突破记录缺少用丹事实")
        original_permanent = breakthrough_medicine(
            self._data, original_medicine, before.realm_id,
            CompanionCultivationError, "道侣的下一境界",
        )[1] if original_medicine else {}
        if original_permanent:
            raise CompanionCultivationError("只有纯突破节点可以补正", reason="非纯突破")
        try:
            _, permanent = breakthrough_medicine(
                self._data, source_medicine_id, before.realm_id, CompanionCultivationError, "道侣的下一境界",
            )
        except CompanionCultivationError as exc:
            raise CompanionCultivationError(str(exc), reason="来源不符") from exc
        if len(permanent) != 1:
            raise CompanionCultivationError("补正丹必须只提供一项永久属性", reason="来源不符")
        attributes = _add_numbers(before.attributes, permanent)
        record["补正来源丹药"] = str(source_medicine_id).strip()
        records[records.index(record)] = record
        after = replace(
            before,
            attributes=MappingProxyType(attributes),
            breakthrough_records=tuple(MappingProxyType(item) for item in records),
            version=before.version + 1,
        )
        return CompanionBreakthroughCorrectionPlan(
            before.companion_id,
            before.realm_id,
            str(source_medicine_id).strip(),
            tuple((str(key), value) for key, value in permanent.items()),
            self._active_instance_operations(game_user_id, current, after),
        )

    async def refresh_contract_time(
        self, game_user_id: str, companion_id: str, occurred_at: str
    ) -> StateMutation:
        """把「首次邀约时间」刷成指定时刻。

        夺元护契会把道侣实例重置为初境一级（新的身体），这里顺带把结契时间也刷新，
        于是道侣年龄归零、寿元将尽随之解除——这才是护契那条补救路。
        """

        relation = await self.relation(game_user_id, companion_id)
        after = CompanionRelation(
            relation.companion_id,
            relation.current_affection,
            relation.gift_totals,
            relation.first_full_at,
            occurred_at,
            relation.version + 1,
        )
        return StateMutation(
            _user_id(game_user_id),
            RELATION_STATE,
            companion_id,
            _relation_value(after),
            relation.version,
        )

    async def plan_severance(
        self, game_user_id: str, *, current: ActiveCompanionInstance | None = None
    ) -> CompanionSeverancePlan:
        """归零当前同行道侣好感并解除同行，保留全部历史事实。"""

        current = current or await self.active_instance(game_user_id)
        relation = await self.relation(game_user_id, current.instance.companion_id)
        after = CompanionRelation(
            relation.companion_id,
            Decimal(0),
            relation.gift_totals,
            relation.first_full_at,
            relation.first_invited_at,
            relation.version + 1,
        )
        user = _user_id(game_user_id)
        return CompanionSeverancePlan(
            relation.companion_id,
            relation.current_affection,
            (
                StateMutation(
                    user,
                    RELATION_STATE,
                    relation.companion_id,
                    _relation_value(after),
                    relation.version,
                ),
                StateMutation(
                    user,
                    ACTIVE_STATE,
                    ACTIVE_KEY,
                    None,
                    current.active.version,
                ),
            ),
        )

    async def plan_gift(
        self,
        game_user_id: str,
        companion_id: str,
        *,
        item_id: str,
        grade_id: str,
        quantity: int,
        affection_gain: Decimal,
        occurred_at: str,
    ) -> CompanionGiftPlan:
        definition = self.definition(companion_id)
        normalized_item_id = str(item_id or "").strip()
        if self.gift_preference(definition.companion_id, normalized_item_id) == "拒绝":
            raise CompanionRejected(definition.name)
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
            raise GiftQuantity()
        gain = _positive_affection(affection_gain, "赠礼好感")
        relation = await self.relation(game_user_id, definition.companion_id)
        after_affection = _quantize(relation.current_affection + gain)
        normalized_grade_id = str(grade_id or "").strip()
        if len(normalized_grade_id) != 2 or not normalized_grade_id.isdecimal():
            raise GiftGradeInvalid(normalized_grade_id)
        gift_key = format_item_ref(
            ItemRef(item=normalized_item_id, grade=normalized_grade_id)
        )
        totals = dict(relation.gift_totals)
        totals[gift_key] = totals.get(gift_key, 0) + quantity
        first_full = (
            not relation.first_full_at
            and after_affection >= self.rules().full_reward_affection
        )
        first_full_at = occurred_at if first_full else relation.first_full_at
        after = CompanionRelation(
            definition.companion_id,
            after_affection,
            MappingProxyType(dict(sorted(totals.items()))),
            first_full_at,
            relation.first_invited_at,
            relation.version + 1,
        )
        return CompanionGiftPlan(
            relation,
            after,
            first_full,
            StateMutation(
                _user_id(game_user_id),
                RELATION_STATE,
                definition.companion_id,
                _relation_value(after),
                relation.version,
            ),
        )

    async def plan_invitation(
        self,
        game_user_id: str,
        companion_id: str,
        *,
        player_gender: str,
        occurred_at: str,
        random_source: random.Random | None = None,
    ) -> CompanionInvitationPlan:
        definition = self.definition(companion_id)
        relation = await self.relation(game_user_id, definition.companion_id)
        invitation_affection = self.rules().invitation_affection
        if relation.current_affection < invitation_affection:
            raise InvitationAffectionLow(_display_affection(relation.current_affection), _display_affection(invitation_affection))
        active = await self.active(game_user_id)
        instance = await self.instance(game_user_id, definition.companion_id)
        if active is not None:
            if active.companion_id == definition.companion_id:
                if instance is None:
                    raise CompanionStateError("同行道侣缺少轻实例")
                return CompanionInvitationPlan(relation, instance, False, True, (
                    StateMutation(_user_id(game_user_id), RELATION_STATE,
                                  definition.companion_id, _relation_value(relation), relation.version),
                    StateMutation(_user_id(game_user_id), INSTANCE_STATE,
                                  definition.companion_id, _instance_value(instance, self._forging), instance.version),
                ))
            active_name = self.definition(active.companion_id).name
            raise OtherCompanionActive(active_name)
        first_invitation = not relation.first_invited_at
        if (
            (first_invitation or self.rules().check_gender_again)
            and self.rules().first_invitation_gender_relation == "不同"
            and str(player_gender or "").strip() == definition.gender
        ):
            raise FirstInvitationGenderMismatch() if first_invitation else AgainInvitationGenderMismatch()
        if first_invitation:
            if instance is not None:
                raise CompanionStateError("未曾邀约的道侣已经存在轻实例")
            instance = self._new_instance(definition, random_source)
        elif instance is None:
            raise CompanionStateError("曾经邀约的道侣缺少轻实例")

        operations: list[StateMutation] = []
        if first_invitation:
            relation = CompanionRelation(
                relation.companion_id,
                relation.current_affection,
                relation.gift_totals,
                relation.first_full_at,
                occurred_at,
                relation.version + 1,
            )
            operations.append(
                StateMutation(
                    _user_id(game_user_id),
                    RELATION_STATE,
                    definition.companion_id,
                    _relation_value(relation),
                    relation.version - 1,
                )
            )
            operations.append(
                StateMutation(
                    _user_id(game_user_id),
                    INSTANCE_STATE,
                    definition.companion_id,
                    _instance_value(instance, self._forging),
                    0,
                )
            )
        else:
            operations.extend((
                StateMutation(_user_id(game_user_id), RELATION_STATE,
                              definition.companion_id, _relation_value(relation), relation.version),
                StateMutation(_user_id(game_user_id), INSTANCE_STATE,
                              definition.companion_id, _instance_value(instance, self._forging), instance.version),
            ))
        operations.append(
            StateMutation(
                _user_id(game_user_id),
                ACTIVE_STATE,
                ACTIVE_KEY,
                {"道侣编号": definition.companion_id},
                0,
            )
        )
        return CompanionInvitationPlan(
            relation,
            instance,
            first_invitation,
            False,
            tuple(operations),
        )

    async def plan_farewell(
        self, game_user_id: str, companion_id: str
    ) -> CompanionFarewellPlan:
        definition = self.definition(companion_id)
        active = await self.active(game_user_id)
        if active is None:
            raise NoCompanion()
        if active.companion_id != definition.companion_id:
            active_name = self.definition(active.companion_id).name
            raise FarewellTargetMismatch(active_name)
        return CompanionFarewellPlan(
            definition.companion_id,
            StateMutation(
                _user_id(game_user_id),
                ACTIVE_STATE,
                ACTIVE_KEY,
                None,
                active.version,
            ),
        )

    def _new_instance(
        self,
        definition: CompanionDefinition,
        random_source: random.Random | None,
    ) -> CompanionInstance:
        source = random_source or random.SystemRandom()
        attributes = self._initial_attributes(definition)
        attributes = _add_numbers(
            attributes,
            self._growth.cultivator_attribute_growth(max(0, definition.level - 1)),
        )
        fixed = definition.fixed_build
        return CompanionInstance(
            definition.companion_id,
            definition.gender,
            definition.realm_id,
            definition.level,
            0,
            MappingProxyType(attributes),
            MappingProxyType(
                {
                    category: tuple(str(item) for item in fixed.get(category) or ())
                    for category in ("功法", "真意")
                }
            ),
            definition.weapon_name,
            definition.weapon_level,
            definition.weapon_stage,
            definition.weapon_experience,
            definition.weapon_laws,
            (),
            1,
            MappingProxyType(
                {
                    resource: attributes[self._resource_caps[resource]]
                    for resource in self._base_resources
                }
            ),
            self.rules().automatic_medicine_default,
            None,
            MappingProxyType(generate_five_elements(self._five_element_rules, source)),
            weapon_id=definition.weapon_id,
            cultivation_grades=MappingProxyType({
                category: tuple(self._initial_cultivation_grade for _ in fixed.get(category) or ())
                for category in ("功法", "真意")
            }),
        )

    def _initial_attributes(
        self,
        definition: CompanionDefinition,
    ) -> dict[str, int | float]:
        attributes = {
            name: number(
                require_mapping(raw, f"属性.{name }").get("默认值"),
                name,
                preserve=True,
            )
            for name, raw in self._attribute_definitions.items()
        }
        role = require_mapping(
            self._data.dataset("角色规则").get("人物"), "角色/规则/主体/人物.json"
        )
        attributes.update(require_mapping(role.get("基础属性"), "人物.基础属性"))
        attributes.update(dict(definition.attribute_overrides))
        return attributes

    def _load_rules(self) -> CompanionRules:
        value = require_mapping(
            self._data.dataset("角色规则").get("道侣"),
            "角色/规则/主体/道侣.json",
        )
        invitation = require_mapping(value.get("邀约"), "道侣.邀约")
        gift_rules = require_mapping(value.get("赠礼喜好"), "道侣.赠礼喜好")
        acceptable_rule = require_mapping(
            gift_rules.get("合意推导"), "道侣.赠礼喜好.合意推导"
        )
        if acceptable_rule != {
            "来源": "道侣.所在地地形",
            "条件": "与所在地地形相同",
        }:
            raise JsonDataError("道侣合意灵植必须按所在地地形推导")
        if gift_rules.get("拒绝倍率") != 0:
            raise JsonDataError("道侣拒绝赠礼倍率必须为0")
        reward = require_mapping(value.get("圆满回礼"), "道侣.圆满回礼")
        slots_value = require_mapping(value.get("修行槽位"), "道侣.修行槽位")
        medicine_rules = require_mapping(
            self._data.dataset("服丹规则").get("服丹"), "玩法/服丹/规则/服丹.json"
        )
        medicine_auto = require_mapping(medicine_rules.get("自动用药"), "服丹.自动用药")
        return CompanionRules(
            _positive_affection(value.get("赠礼每件好感"), "道侣.赠礼每件好感"),
            _positive_affection(gift_rules.get("偏爱倍率"), "道侣.赠礼喜好.偏爱倍率"),
            _positive_affection(gift_rules.get("合意倍率"), "道侣.赠礼喜好.合意倍率"),
            positive_int(value.get("同行上限"), "道侣.同行上限"),
            _positive_affection(invitation.get("好感要求"), "道侣.邀约.好感要求"),
            strict_text(
                invitation.get("首次邀约性别关系"),
                "道侣.邀约.首次邀约性别关系",
            ),
            boolean(
                invitation.get("再次邀约检查性别"),
                "道侣.邀约.再次邀约检查性别",
            ),
            _positive_affection(reward.get("触发好感"), "道侣.圆满回礼.触发好感"),
            positive_int(
                reward.get("每名道侣终身次数"),
                "道侣.圆满回礼.每名道侣终身次数",
            ),
            MappingProxyType(
                {
                    category: positive_int(
                        slots_value.get(category), f"道侣.修行槽位.{category }"
                    )
                    for category in ("功法", "真意")
                }
            ),
            boolean(medicine_auto.get("默认开启"), "服丹.自动用药.默认开启"),
        )

    def _realms(self) -> tuple[tuple[str, str, int, int], ...]:
        return tuple(
            (
                realm_id,
                strict_text(value.get("名称"), f"境界 {realm_id }.名称"),
                positive_int(value.get("等级下限"), f"境界 {realm_id }.等级下限"),
                positive_int(value.get("等级上限"), f"境界 {realm_id }.等级上限"),
            )
            for realm_id, value in self._data.entities("境界").items()
        )

    def _definition(
        self,
        companion_id: str,
        value: Mapping[str, object],
        realms: tuple[tuple[str, str, int, int], ...],
        grade_ids: frozenset[str],
    ) -> CompanionDefinition:
        record = self._data.entity_record("道侣", companion_id)
        location_name = strict_text(
            record.directory_owner, f"道侣 {companion_id }.归属地点"
        )
        level = positive_int(value.get("等级"), f"道侣 {companion_id }.等级")
        matches = tuple(
            (realm_id, realm_name)
            for realm_id, realm_name, minimum, maximum in realms
            if minimum <= level <= maximum
        )
        if len(matches) != 1:
            raise JsonDataError(f"道侣 {companion_id } 的等级无法唯一归属境界")
        join = require_mapping(value.get("结交"), f"道侣 {companion_id }.结交")
        favorite_pools = tuple(
            strict_text(raw, f"道侣 {companion_id }.结交.灵植池")
            for raw in _require_sequence(join.get("灵植池"), "道侣.结交.灵植池")
        )
        favorite_items = frozenset(self._data.pool_members(favorite_pools, "基础物品"))
        if not favorite_items:
            raise JsonDataError(f"道侣 {companion_id } 的喜爱灵植池为空")
        for item_id in favorite_items:
            if self._data.entity_record("基础物品", item_id).number_category != "灵植":
                raise JsonDataError(
                    f"道侣 {companion_id } 的喜爱池包含非灵植 {item_id }"
                )
                # 合意看道侣所在地的地形：地形就是灵植池名（灵植-丘陵/灵植-海岸）。
        location_terrain = self._world.locate(
            LocationQuery(location_name=location_name)
        ).terrain
        acceptable_pool = f"灵植-{location_terrain }"
        acceptable_pools = (
            ()
            if acceptable_pool in favorite_pools
            or acceptable_pool not in self._data.pools()
            else (acceptable_pool,)
        )
        acceptable_items = (
            frozenset(self._data.pool_members(acceptable_pools, "基础物品"))
            if acceptable_pools
            else frozenset()
        ) - favorite_items
        reward_value = require_mapping(join.get("圆满回礼"), "道侣.结交.圆满回礼")
        reward = CompanionReward(
            strict_text(reward_value.get("编号"), "圆满回礼.编号"),
            strict_text(reward_value.get("品级"), "圆满回礼.品级"),
            positive_int(reward_value.get("数量"), "圆满回礼.数量"),
        )
        try:
            self._data.entity("基础物品", reward.item_id)
        except JsonDataError:
            self._data.entity("丹药", reward.item_id)
        if reward.grade_id not in grade_ids:
            raise JsonDataError(f"道侣 {companion_id } 使用未知回礼品级")
        attributes: dict[str, object] = {}
        build_id = strict_text(value.get("构筑"), f"道侣 {companion_id }.构筑")
        template = require_mapping(
            self._data.entity("构筑", build_id),
            f"道侣 {companion_id }.构筑",
        )
        slot_value = value.get("修行槽位")
        if slot_value is None:
            slots = self._rules.cultivation_slots
        else:
            slot_map = require_mapping(slot_value, f"道侣 {companion_id }.修行槽位")
            slots = {
                category: positive_int(
                    slot_map.get(category),
                    f"道侣 {companion_id }.修行槽位.{category }",
                )
                for category in ("功法", "真意")
            }
        fixed_build: dict[str, tuple[str, ...]] = {}
        for category in ("功法", "真意"):
            ids = tuple(
                strict_text(item, f"构筑 {build_id }.{category }[]")
                for item in _require_sequence(
                    template.get(category),
                    f"构筑 {build_id }.{category }",
                )
            )
            expected = slots[category]
            if len(ids) != expected:
                raise JsonDataError(
                    f"道侣 {companion_id } 的构筑 {build_id }.{category } 有 {len (ids )} 条,"
                    f"但修行槽位是 {expected }"
                )
            if len(ids) != len(set(ids)):
                raise JsonDataError(
                    f"道侣 {companion_id } 的构筑 {build_id }.{category } 存在重复编号"
                )
            fixed_build[category] = ids
        fixed_build = MappingProxyType(fixed_build)
        weapon = require_mapping(value.get("武器"), f"道侣 {companion_id }.武器")
        weapon_laws = tuple(
            strict_text(raw, f"道侣 {companion_id }.武器.器律[]")
            for raw in _require_sequence(
                weapon.get("器律"),
                f"道侣 {companion_id }.武器.器律",
                allow_empty=True,
            )
        )
        for law_id in weapon_laws:
            self._data.entity("器律", law_id)
        realm_id, realm_name = matches[0]
        return CompanionDefinition(
            companion_id,
            strict_text(value.get("名称"), f"道侣 {companion_id }.名称"),
            strict_text(value.get("性别"), f"道侣 {companion_id }.性别"),
            strict_text(value.get("种族"), f"道侣 {companion_id }.种族"),
            strict_text(value.get("说明"), f"道侣 {companion_id }.说明"),
            location_name,
            realm_id,
            realm_name,
            level,
            favorite_pools,
            favorite_items,
            acceptable_pools,
            acceptable_items,
            reward,
            CompanionDialogue(
                _text_sequence(join.get("日常话语"), "道侣.结交.日常话语"),
                strict_text(join.get("喜好话语"), "道侣.结交.喜好话语"),
                _text_sequence(join.get("收礼话语"), "道侣.结交.收礼话语"),
                _text_sequence(join.get("婉拒话语"), "道侣.结交.婉拒话语"),
                strict_text(join.get("圆满话语"), "道侣.结交.圆满话语"),
                strict_text(join.get("邀约话语"), "道侣.结交.邀约话语"),
                strict_text(join.get("暂别话语"), "道侣.结交.暂别话语"),
            ),
            fixed_build,
            MappingProxyType({}),
            strict_text(weapon.get("名称"), f"道侣 {companion_id }.武器.名称"),
            positive_int(weapon.get("等级"), f"道侣 {companion_id }.武器.等级"),
            self._forging.stage_by_name(
                strict_text(weapon.get("器阶"), f"道侣 {companion_id }.武器.器阶")
            ).name,
            nonnegative_int(weapon.get("经验"), f"道侣 {companion_id }.武器.经验"),
            weapon_laws,
            strict_text(weapon.get("编号"), f"道侣 {companion_id }.武器.编号"),
        )

    def race_of(self, companion_id: str) -> str:
        """这名道侣固定是哪一族。"""

        self._require_initialized()
        if not self._races:
            raise RuntimeError("道侣核心的种族表尚未回填")
        normalized = str(companion_id or "").strip()
        if not normalized:
            raise CompanionStateError("道侣编号不能为空")
        return self.definition(normalized).race

    async def lifespan_full(self, game_user_id: str, companion_id: str) -> bool:
        """这名道侣是否寿元将尽：年龄 ≥ 境界寿元 × 种族寿元系数。

        道侣没有修行日数，也不需要玩家的年龄——**年龄按结契至今的天数走**，
        所以玩家传位换壳不影响它。没结契或没实例时算未将尽。
        """

        relation = await self.relation(game_user_id, companion_id)
        if not relation.first_invited_at:
            raise CompanionStateError("道侣关系缺[首次邀约时间],年龄无从算起")
        instance = await self.instance(game_user_id, companion_id)
        if instance is None:
            return False
        race = self.race_of(companion_id)
        entry = self._races.get(race) or {}
        factor = float(entry.get("寿元系数") or 1.0)
        lifespan = int(round(self._growth.realm(instance.realm_id).lifespan * factor))
        from datetime import datetime, timezone

        started = datetime.fromisoformat(relation.first_invited_at)
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        days = (datetime.now(timezone.utc) - started).total_seconds() / 86400
        age = int(self._relation_rule_base_age() + days)
        return age >= lifespan

    def _relation_rule_base_age(self) -> int:
        """道侣的起始年龄：与玩家同一份「创建.初始年龄」。"""

        rules = self._data.dataset("角色规则")
        person = rules.get("人物") if isinstance(rules, Mapping) else None
        creation = person.get("创建") if isinstance(person, Mapping) else None
        if not isinstance(creation, Mapping):
            return 16
        try:
            return int(creation.get("初始年龄") or 16)
        except (TypeError, ValueError):
            return 16

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("道侣核心微服务尚未初始化")


def _relation_value(relation: CompanionRelation) -> dict[str, object]:
    value: dict[str, object] = {
        "当前好感": _affection_json(relation.current_affection),
        "赠礼累计": dict(relation.gift_totals),
    }
    if relation.first_full_at:
        value["首次圆满时间"] = relation.first_full_at
    if relation.first_invited_at:
        value["首次邀约时间"] = relation.first_invited_at
    return value


def _instance_value(
    instance: CompanionInstance,
    forging: ForgingService,
) -> dict[str, object]:
    stage_name = instance.weapon_stage
    return {
        "性别": instance.gender,
        "境界": instance.realm_id,
        "等级": instance.level,
        "经验": instance.experience,
        "属性": dict(instance.attributes),
        "五行根性": dict(instance.five_elements),
        "修行槽": {
            category: [
                {"编号": content_id, "品级": grade}
                for content_id, grade in zip(content_ids, instance.cultivation_grades[category], strict=True)
            ]
            for category, content_ids in instance.cultivation.items()
        },
        "武器": {
            "编号": instance.weapon_id,
            "名称": instance.weapon_name,
            "等级": instance.weapon_level,
            "经验": instance.weapon_experience,
            "器阶": stage_name,
            "器律": list(instance.weapon_laws),
        },
        "突破记录": [dict(record) for record in instance.breakthrough_records],
        "资源": dict(instance.resources),
        "自动用药": instance.automatic_medicine,
        "待战战丹": to_payload(instance.prepared_battle_medicine),
    }


def _add_numbers(
    source: Mapping[str, int | float], additions: Mapping[str, int | float]
) -> dict[str, int | float]:
    result = dict(source)
    for name, raw in additions.items():
        before = result.get(str(name), 0)
        value = float(before) + float(raw)
        result[str(name)] = int(value) if value.is_integer() else round(value, 4)
    return result


def _request_nonnegative_int(value: object, label: str) -> int:
    return nonnegative_int(value, label, error=CompanionCultivationError)


def _affection_json(value: Decimal) -> int | float:
    normalized = _quantize(value)
    return (
        int(normalized) if normalized == normalized.to_integral() else float(normalized)
    )


def _display_affection(value: Decimal) -> str:
    return format(_quantize(value), "f").rstrip("0").rstrip(".") or "0"


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(_AFFECTION_QUANTUM, rounding=ROUND_HALF_UP)


def _positive_affection(value: object, label: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise JsonDataError(f"{label }必须是十进制数") from exc
    if not result.is_finite() or result <= 0:
        raise JsonDataError(f"{label }必须大于0")
    return _quantize(result)


def _state_affection(value: object, label: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise CompanionStateError(f"{label }必须是十进制数") from exc
    if not result.is_finite() or result < 0:
        raise CompanionStateError(f"{label }不能小于0")
    return _quantize(result)


def _state_mapping(value: object, label: str) -> Mapping[str, object]:
    return require_mapping(value, label, error=CompanionStateError)


def _require_sequence(
    value: object,
    label: str,
    *,
    allow_empty: bool = False,
) -> tuple[object, ...]:
    return sequence(value, label, JsonDataError, allow_empty=allow_empty)


def _state_sequence(
    value: object,
    label: str,
    *,
    allow_empty: bool = False,
) -> tuple[object, ...]:
    return sequence(value, label, CompanionStateError, allow_empty=allow_empty)


def _text_sequence(value: object, label: str) -> tuple[str, ...]:
    return tuple(
        strict_text(raw, f"{label }[]") for raw in _require_sequence(value, label)
    )


def _state_text(value: object, label: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise CompanionStateError(f"{label }不能为空")
    return text


def _optional_text(value: object) -> str:
    return str(value or "").strip()


def _state_positive_int(value: object, label: str) -> int:
    return positive_int(value, label, error=CompanionStateError)


def _state_nonnegative_int(value: object, label: str) -> int:
    return nonnegative_int(value, label, error=CompanionStateError)


def _state_bool(value: object, label: str) -> bool:
    return boolean(value, label, error=CompanionStateError)


def _normalize(value: object) -> str:
    return "".join(str(value or "").split()).casefold()


def _user_id(value: object) -> str:
    """取有效的 user_id：非空文本（去空白），否则抛 ValueError。逻辑在 data/fields.py 一份。"""
    return nonempty_text(value, "game_user_id", error=ValueError)


__all__ = [
    "ACTIVE_KEY",
    "ACTIVE_STATE",
    "INSTANCE_STATE",
    "RELATION_STATE",
    "CompanionService",
]
