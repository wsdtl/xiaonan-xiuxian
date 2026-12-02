"""由角色 JSON 驱动的玩家创建与初始状态服务。"""

from __future__ import annotations

from plugins.xiuxian.game.core.bloodline import BloodlineService
from plugins.xiuxian.game.core.database import (
    StateSnapshot,
    DatabaseService,
    IdempotencyConflictError,
    SharedConstraintError,
    SharedEntityMutation,
    SharedMemberMutation,
    StateAddress,
    StateConflictError,
    StateMutation,
    TransactionCommand,
)
from plugins.xiuxian.game.core.asset import AssetService, AssetStateError
from plugins.xiuxian.game.core.growth import UnitResources
from plugins.xiuxian.game.core.asset import ItemRefError, parse_item_ref

import math
import random
import re
import uuid
from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import TYPE_CHECKING

from plugins.xiuxian.game.core.combat import (
    CombatantSpec,
    CombatBuildRef,
    CombatMomentumSpec,
    prepare_weapon_momentum,
    generate_five_elements,
)
from plugins.xiuxian.game.core.combat import final_speed
from plugins.xiuxian.game.core.combat import treatment_multiplier
from plugins.xiuxian.game.core.combat import CombatLoadout, SlotRef
from plugins.xiuxian.game.core.combat import root_elements
from plugins.xiuxian.game.core.combat import StandingBaseSources
from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    base_resource_names,
    require_mapping,
    nonnegative_int,
    positive_int,
    boolean,
    sequence,
    strict_text,
    bounded_number,
    resource_caps,
)
from plugins.xiuxian.game.core.data import (
    clean_number,
    five_elements,
    number,
    positive_number,
    ratio,
)
from plugins.xiuxian.game.core.forging import ForgingError, ForgingService
from plugins.xiuxian.game.core.growth import GrowthError, GrowthService
from plugins.xiuxian.game.core.location import LocationService
from plugins.xiuxian.game.core.medicine import PreparedBattleMedicine
from plugins.xiuxian.game.core.medicine import breakthrough_medicine, from_payload, medicine_resource, to_payload
from plugins.xiuxian.game.core.player_state import PlayerStateService

if TYPE_CHECKING:
    from plugins.xiuxian.game.core.sect_library import SectLibraryService

from .races import load_races
from .contracts import (
    CreationIntent,
    EquipTarget,
    EquipSlots,
    WeaponBatchPlan,
    MedicineState,
    WeaponPurchasePlan,
    EquipSource,
    CharacterSlotPlan,
    CharacterAssemblyPlan,
    CharacterAbsorptionPlan,
    CharacterAlreadyExistsError,
    CharacterBattleMedicinePlan,
    CharacterBattlePlan,
    CharacterBreakthroughCorrectionPlan,
    CharacterBreakthroughPlan,
    CharacterBreakthroughPreview,
    CharacterContributionPlan,
    CharacterCreateCommand,
    CharacterCreationResult,
    CharacterCultivationError,
    CharacterSpiritStoneInsufficientError,
    CharacterMedicineSettingUnchangedError,
    CharacterRedemptionLimitError,
    CharacterEquipPlan,
    CharacterGenderPlan,
    CharacterGrowthPlan,
    CharacterFiveElementsPlan,
    CharacterRedemptionPlan,
    CharacterIdentityPlan,
    CharacterInputError,
    CharacterLawPlan,
    CharacterMedicineSettingPlan,
    CharacterNotFoundError,
    CharacterProfile,
    CharacterPublicProfile,
    CharacterRecoveryPlan,
    CharacterRetreatPlan,
    CharacterSpiritStonePlan,
    CharacterStateError,
    WeaponRecyclePlan,
    WeaponRetentionError,
    CharacterStatus,
    CharacterSuccessionPlan,
    EquippedContent,
    InventorySummary,
    WeaponProfile,
)


def _apply_speed_percentage(
    attributes: dict[str, object], speed_base: float, percentage: float
) -> None:
    """速度：百分比乘基础速度，额外基础速度最后加。

    公式见 game/core/combat/attribute_pipeline.py:final_speed。
    """

    current = float(attributes.get("速度", speed_base))
    attributes["速度"] = final_speed(
        speed_base, percentage * 100.0, current - speed_base
    )


class CharacterService:
    """拥有玩家角色状态写权限的唯一核心服务。"""

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        player_state: PlayerStateService,
        location: LocationService,
        asset: AssetService,
        growth: GrowthService,
        forging: ForgingService,
        bloodline: BloodlineService,
        sect_library: SectLibraryService | None = None,
    ) -> None:
        self._data = data
        self._database = database
        self._player_state = player_state
        self._location = location
        self._asset = asset
        self._growth = growth
        self._forging = forging
        self._sect_library = sect_library
        #: 血脉核心：规则、DNA 与觉醒倍率都由它解释；角色不再接收玩法回调。
        self._bloodline = bloodline
        self._initialized = False
        self._role_rule: Mapping[str, object] = {}
        self._gender_values: tuple[str, ...] = ()
        self._grade_values: frozenset[str] = frozenset()
        self._attributes: Mapping[str, object] = {}
        self._medicine_default = True
        self._five_element_rules: Mapping[str, object] = {}
        self._races: Mapping[str, Mapping[str, object]] = MappingProxyType({})
        self._races_by_id: Mapping[str, Mapping[str, object]] = MappingProxyType({})
        self._initial_race = ""

    def _bloodline_service(self) -> BloodlineService:
        if self._bloodline is None:
            raise RuntimeError("血脉核心必须先于角色核心注入")
        return self._bloodline

    def initialize(self) -> CharacterStatus:
        if self._initialized:
            raise RuntimeError("角色核心微服务已经初始化")
        if not self._data.status().loaded:
            raise RuntimeError("JSON 数据服务必须先于角色服务启动")
        if not self._database.status().initialized:
            raise RuntimeError("核心数据库必须先于角色服务启动")
        if not self._player_state.status().initialized:
            raise RuntimeError("人物状态服务必须先于角色服务启动")
        if not self._location.status().initialized:
            raise RuntimeError("玩家位置服务必须先于角色服务启动")
        if not self._asset.status().initialized:
            raise RuntimeError("玩家资产服务必须先于角色服务启动")
        if not self._growth.status().initialized:
            raise RuntimeError("成长核心必须先于角色服务启动")
        if not self._forging.status().initialized:
            raise RuntimeError("炼器核心必须先于角色服务启动")
        if not self._bloodline_service().status().initialized:
            raise RuntimeError("血脉核心必须先于角色服务启动")
        role_rules = self._data.dataset("角色规则")
        role_rule = role_rules.get("人物")
        if not isinstance(role_rule, Mapping):
            raise JsonDataError("角色规则缺少人物.json")
        gender_definition = self._data.dataset("角色定义").get("性别")
        if not isinstance(gender_definition, Mapping):
            raise JsonDataError("角色定义缺少性别.json")
        genders = gender_definition.get("取值")
        if not _strings(genders):
            raise JsonDataError("角色定义.性别.取值不能为空")
        grade_rows = self._data.dataset("基础定义").get("品级")
        if not isinstance(grade_rows, Sequence) or isinstance(grade_rows, (str, bytes)):
            raise JsonDataError("基础定义缺少品级.json")
        creation = require_mapping(role_rule.get("创建"), "人物.json.创建")
        self._data.entity(
            "武器", strict_text(creation.get("初始武器"), "人物.json.创建.初始武器")
        )
        attributes = self._data.dataset("战斗字段定义").get("属性")
        self._five_element_rules = require_mapping(
            self._data.dataset("战斗规则").get("五行"), "战斗/规则/五行.json"
        )
        #: 根性 = `五行.属性集合` 去掉 `五行.中性属性`（无相）；中性属性只属于「属性构成」。
        self._root_elements = root_elements(self._five_element_rules)
        #: 资源表只从 `战斗/定义/资源.json` 读：基础资源集合与「资源→上限属性」都由它声明。
        self._base_resources = base_resource_names(self._data)
        self._resource_caps = resource_caps(self._data)
        medicine_rules = require_mapping(
            self._data.dataset("服丹规则").get("服丹"), "玩法/服丹/规则/服丹.json"
        )
        medicine_auto = require_mapping(medicine_rules.get("自动用药"), "服丹.自动用药")
        self._role_rule = role_rule
        training = require_mapping(role_rule.get("修行日"), "人物.修行日")
        self._training_excluded = frozenset(
            strict_text(value, "人物.修行日.不计事务[]")
            for value in sequence(training.get("不计事务"), "人物.修行日.不计事务")
        )
        transfer = require_mapping(role_rule.get("武器转赠"), "人物.json.武器转赠")
        self._minimum_retained_weapons = positive_int(
            transfer.get("最少保留数量"), "人物.json.武器转赠.最少保留数量"
        )
        #: 初始六项＝`人物.json.基础属性` 的键。速度只在这里（初始值），
        #: 不在 `修士修炼.等级成长.每级` 里，所以不随等级成长。
        self._base_attributes = tuple(
            str(name)
            for name in require_mapping(
                self._role_rule.get("基础属性"), "人物.json.基础属性"
            )
        )
        self._gender_values = _strings(genders)
        self._grade_values = frozenset(
            str(require_mapping(raw, "品级.json").get("编号") or "").strip()
            for raw in grade_rows
        )
        self._attributes = require_mapping(attributes, "战斗定义.属性")
        self._medicine_default = boolean(
            medicine_auto.get("默认开启"), "服丹.自动用药.默认开启"
        )
        self._races = MappingProxyType(self._load_races())
        self._races_by_id = MappingProxyType(
            {str(entry["编号"]): entry for entry in self._races.values()}
        )
        self._initial_race = str(creation.get("初始种族") or "").strip()
        if self._initial_race not in self._races:
            raise JsonDataError(
                f"人物.json.创建.初始种族不是登记的种族:{self ._initial_race or '<空>'}"
            )
        self._validate_static_rules()
        self._initialized = True
        initial_items = _initial_items(self._role_rule)
        return CharacterStatus(
            initialized=True,
            role_name=str(self._role_rule.get("角色类型") or ""),
            gender_count=len(self._gender_values),
            initial_item_count=len(initial_items),
        )

    def _load_races(self) -> dict[str, Mapping[str, object]]:
        """种族登记表：结构由 `races` 模块统一读取。"""

        return load_races(self._data)

    def races(self) -> Mapping[str, Mapping[str, object]]:
        """种族登记表（只读）。"""

        self._require_initialized()
        return self._races

    def race_by_id(self) -> Mapping[str, Mapping[str, object]]:
        """种族登记表（按编号索引，只读）。"""

        self._require_initialized()
        return self._races_by_id

    def initial_race(self) -> str:
        """没指定种族时用的那一族（人物.json 的 `创建.初始种族`，现在是基准族人族）。"""

        self._require_initialized()
        return self._initial_race

    def race_lifespan_factor(self, race: str) -> float:
        """种族的**寿元系数**：没写就是 1.0（人族基准）。

        寿元上限 = 当前境界的 `寿元` × 种族寿元系数。
        """

        self._require_initialized()
        name = str(race or "").strip()
        entry = self._races.get(name)
        if entry is None:
            raise JsonDataError(f"未登记的种族:{name or '<空>'}")
        return float(entry.get("寿元系数") or 1.0)

    def _age(self, character: Mapping[str, object], lifespan: int) -> int:
        """**一生修行累计**的岁数（不设上限）：初始年龄 + 累计修行日数。

        注意这里**不钳制**：累计是「活过多少年」，上限只是「这一生允许活多少年」。
        钳制交给 `_clamp_age`——这样上限变化（换种族、换境界）时两边都能自洽。
        """

        creation = require_mapping(self._role_rule.get("创建"), "人物.json.创建")
        base = int(creation.get("初始年龄") or 16)
        trained = int(character["修行日数"])
        if trained < 0:
            raise CharacterStateError("修行日数不能为负数")
        return base + trained

    def _without_level_growth(
        self, attributes: Mapping[str, float], level: int
    ) -> dict[str, float]:
        """寿元将尽：扣掉等级成长那一份，只留基础、装备、血脉等非成长加成。"""

        growth = self._growth.cultivator_attribute_growth(max(0, level - 1))
        result = dict(attributes)
        for name, amount in growth.items():
            result[str(name)] = max(
                0.0, float(result.get(str(name), 0.0)) - float(amount)
            )
        return result

    def status(self) -> CharacterStatus:
        initial_items = _initial_items(self._role_rule) if self._initialized else ()
        return CharacterStatus(
            initialized=self._initialized,
            role_name=(
                str(self._role_rule.get("角色类型") or "") if self._initialized else ""
            ),
            gender_count=len(self._gender_values),
            initial_item_count=len(initial_items),
        )

    async def profile(
        self, game_user_id: str, *, include_collections: bool = True
    ) -> CharacterProfile:
        """读取一个人物的完整角色事实，不补造缺失状态。"""

        self._require_initialized()
        normalized_user_id = str(game_user_id or "").strip()
        if not normalized_user_id:
            raise ValueError("user_id 不能为空")
        if include_collections:
            snapshots = await self._database.list_for_user(normalized_user_id)
        else:
            snapshots = await self._database.get_many(tuple(
                StateAddress(normalized_user_id, kind, "main")
                for kind in ("character", "cultivation", "weapon_slot")
            ))
        states = {
            (snapshot.address.state_type, snapshot.address.state_key): snapshot.value
            for snapshot in snapshots
        }
        character = states.get(("character", "main"))
        if character is None:
            raise CharacterNotFoundError("尚未创建人物")
        cultivation = states.get(("cultivation", "main"))
        weapon = states.get(("weapon_slot", "main"))
        if cultivation is None or weapon is None:
            raise CharacterStateError("人物资产不完整:缺少修行槽或武器")

        realm_id = _state_text(character.get("境界"), "人物.境界")
        realm_name = _state_text(
            self._data.entity("境界", realm_id).get("名称"),
            f"境界 {realm_id }.名称",
        )
        if self._sect_library is not None:
            cultivation = await self._sect_library.effective_cultivation(
                normalized_user_id, cultivation
            )
        cultivation_slots, equipped_content = self._cultivation_profile(cultivation)
        equipped_uid = _state_text(weapon.get("装备"), "武器.装备")
        weapon_instances = {key: value for (kind, key), value in states.items()
                            if kind == "weapon_instance"}
        if not include_collections:
            equipped = await self._database.get(
                StateAddress(normalized_user_id, "weapon_instance", equipped_uid)
            )
            if equipped is not None:
                weapon_instances[equipped_uid] = equipped.value
        if equipped_uid not in weapon_instances:
            raise CharacterStateError("武器装备引用不存在")
        weapon_profile = self._weapon_profile(equipped_uid, weapon_instances[equipped_uid])
        weapons = tuple(
            self._weapon_profile(uid, value) for uid, value in sorted(weapon_instances.items())
        )
        inventory = _inventory_summary(states)
        race = _state_text(character.get("种族"), "人物.种族")
        # 寿元上限 = 当前境界的寿元 × 种族的寿元系数。
        lifespan = int(
            round(
                self._growth.realm(realm_id).lifespan * self.race_lifespan_factor(race)
            )
        )
        lifetime = self._age(character, lifespan)
        age, lifespan_full = _clamp_age(lifetime, lifespan)
        level = _state_positive_int(character.get("等级"), "人物.等级")
        attributes = _state_numbers(character.get("属性"), "人物.属性")
        resources = _state_numbers(character.get("资源"), "人物.资源")
        if {name for name, _ in resources} != set(self._base_resources):
            raise CharacterStateError("人物资源字段不完整")
        dna_guard = await self._bloodline_service().dna_guard(
            normalized_user_id, _state_text(character.get("性别"), "人物.性别")
        )
        dna = dna_guard.value["DNA"]
        profile_loadout = CombatLoadout.from_equipped(
            weapon=SlotRef(
                "武器",
                weapon_profile.content_id,
                level=weapon_profile.level,
                grade=weapon_profile.stage,
            ),
            equipped=tuple(
                (value.category, value.content_id, value.slot, value.grade)
                for value in equipped_content
            ),
            laws=tuple(
                (value.content_id, value.slot, value.grade)
                for value in weapon_profile.equipped_laws
            ),
            bloodline_dna=dna,
        )
        if lifespan_full:
            attributes = self._without_level_growth(attributes, level)
        standing_attributes = tuple(
            self._standing_sources(
                dict(attributes), level, dna, lifespan_full, profile_loadout
            ).standing_base().items()
        )
        resources = _clamp_life_resources(
            resources,
            dict(standing_attributes),
            self._resource_caps,
            self._base_resources,
        )
        return CharacterProfile(
            game_user_id=normalized_user_id,
            name=_state_text(character.get("姓名"), "人物.姓名"),
            gender=_state_text(character.get("性别"), "人物.性别"),
            character_type=_state_text(character.get("角色类型"), "人物.角色类型"),
            realm_id=realm_id,
            realm_name=realm_name,
            level=level,
            experience=_state_nonnegative_int(character.get("经验"), "人物.经验"),
            spirit_stones=await self._asset.spirit_stone_balance(normalized_user_id),
            sect_contribution=_state_nonnegative_int(
                character.get("宗门贡献", 0), "人物.宗门贡献"
            ),
            automatic_medicine=_state_bool(character.get("自动用药"), "人物.自动用药"),
            prepared_battle_medicine=from_payload(
                character.get("待战战丹"), "人物.待战战丹", CharacterStateError
            ),
            attributes=attributes,
            resources=resources,
            cultivation_slots=cultivation_slots,
            equipped_content=equipped_content,
            weapon=weapon_profile,
            inventory=inventory,
            five_elements=five_elements(
                character.get("五行根性"),
                self._root_elements,
                "人物",
                error=CharacterStateError,
            ),
            dna=dna,
            age=age,
            lifespan_full=lifespan_full,
            race=race,
            lifespan=lifespan,
            weapons=weapons,
            standing_attributes=standing_attributes,
            loadout=profile_loadout,
        )

    async def find_by_name(self, name: str) -> str | None:
        """全局按姓名找唯一玩家；创建约束保证姓名不重，找不到返回 None。"""
        self._require_initialized()
        wanted = str(name or "").strip()
        if not wanted:
            return None
        claim = await self._database.get_shared_entity_by_name("角色姓名", wanted)
        if claim is not None:
            return str(claim.entity_id)
        return None

    async def public_profiles(
        self, user_ids: tuple[str, ...]
    ) -> tuple[CharacterPublicProfile, ...]:
        """批量读取人物公开摘要。"""

        self._require_initialized()
        normalized = _user_ids(user_ids)
        snapshots = await self._database.get_many(
            tuple(
                StateAddress(game_user_id, "character", "main")
                for game_user_id in normalized
            )
        )
        by_user = {
            snapshot.address.game_user_id: snapshot.value for snapshot in snapshots
        }
        result: list[CharacterPublicProfile] = []
        for game_user_id in normalized:
            value = by_user.get(game_user_id)
            if value is None:
                continue
            realm_id = _state_text(value.get("境界"), "人物.境界")
            realm_name = _state_text(
                self._data.entity("境界", realm_id).get("名称"),
                f"境界 {realm_id }.名称",
            )
            result.append(
                CharacterPublicProfile(
                    game_user_id=game_user_id,
                    name=_state_text(value.get("姓名"), "人物.姓名"),
                    gender=_state_text(value.get("性别"), "人物.性别"),
                    realm_id=realm_id,
                    realm_name=realm_name,
                    level=_state_positive_int(value.get("等级"), "人物.等级"),
                )
            )
        return tuple(result)

    async def contributions(
        self, user_ids: tuple[str, ...]
    ) -> tuple[tuple[str, int], ...]:
        """批量读取个人宗门贡献，供宗门等级汇总使用。"""

        self._require_initialized()
        normalized = _user_ids(user_ids)
        snapshots = await self._database.get_many(
            tuple(
                StateAddress(game_user_id, "character", "main")
                for game_user_id in normalized
            )
        )
        by_user = {
            snapshot.address.game_user_id: snapshot.value for snapshot in snapshots
        }
        if len(by_user) != len(normalized):
            raise CharacterStateError("宗门成员缺少人物主体")
        return tuple(
            (
                game_user_id,
                _state_nonnegative_int(
                    by_user[game_user_id].get("宗门贡献", 0), "人物.宗门贡献"
                ),
            )
            for game_user_id in normalized
        )

    def _equipped_technique_fixed(self, loadout: CombatLoadout) -> dict[str, float]:
        """已装备功法的固定属性加成；属于常驻成长值，不进战斗临时效果。"""

        result: dict[str, float] = {}
        for slot in loadout.techniques:
            card = self._data.entity("功法", slot.content_id)
            for ability in card.get("能力") or ():
                if not isinstance(ability, Mapping):
                    continue
                if ability.get("能力") != "固定属性加成":
                    continue
                for name, value in dict(ability.get("属性") or {}).items():
                    result[str(name)] = result.get(str(name), 0.0) + float(value) * (float(self._asset.grade(slot.grade).ability_multiplier) if slot.grade else 1.0)
        return result

    def _standing_sources(
        self,
        attributes: Mapping[str, object],
        level: int,
        dna: str,
        lifespan_full: bool,
        loadout: CombatLoadout,
    ) -> StandingBaseSources:
        """把持久事实和装载槽合成常驻基础来源。

        公式：
            创建 + 升级 + 突破 + 血脉固定 + 功法固定
        突破由当前基础反推：当前基础 - 创建 - 升级。

        双份来源：本注释 + 文档/设计/角色与成长.md 第八节；
        成长值/常驻基础的唯一实现为 StandingBaseSources。
        """

        creation = {
            str(key): float(value)
            for key, value in require_mapping(
                self._role_rule.get("基础属性"), "人物.json.基础属性"
            ).items()
        }
        level_growth = (
            {}
            if lifespan_full
            else {
                str(key): float(value)
                for key, value in self._growth.cultivator_attribute_growth(
                    max(0, int(level) - 1)
                ).items()
            }
        )
        breakthrough: dict[str, float] = {}
        for name in set(creation) | set(level_growth):
            current = float(attributes.get(name, 0.0))
            base = creation.get(name, 0.0) + level_growth.get(name, 0.0)
            delta = current - base
            if delta:
                breakthrough[name] = delta
        bloodline_fixed = (
            {}
            if lifespan_full
            else self._bloodline_service().bloodline_fixed(dna)
        )
        technique_fixed = self._equipped_technique_fixed(loadout)
        return StandingBaseSources(
            creation=creation,
            level_growth=level_growth,
            breakthrough=breakthrough,
            bloodline_fixed=bloodline_fixed,
            technique_fixed=technique_fixed,
        )

    @staticmethod
    def _bingshi_battle(
        body: Mapping[str, object], weapon_id: str, weapon_name: str,
        attributes: dict[str, object],
    ) -> tuple[CombatMomentumSpec | None, dict[str, float], float, None]:
        """兵势不写常驻属性；绑定与解释统一走战斗包公共入口。"""
        return prepare_weapon_momentum(body, weapon_id, weapon_name), {}, 0.0, None

    async def combatant(
        self, game_user_id: str, *, profile: CharacterProfile | None = None
    ) -> CombatantSpec:
        """把人物事实转换成战斗核心公共快照。

        `profile` 可由调用方传入——同一次命令里**刚读过**的同一个人物事实。一个人物的
        整份状态读取实测约 2 ms（每次都要新开一次 sqlite 连接），而一次 15 对 15
        的宗门战要读 30 个人物，能省一趟是一趟。不传时的行为与从前完全一致；
        传进来的人物对不上号时也退回自己读，绝不拿错人。
        """

        normalized = str(game_user_id or "").strip()
        if profile is None or profile.game_user_id != normalized:
            profile = await self.profile(game_user_id, include_collections=False)
        attributes = dict(profile.attributes)
        resources = dict(profile.resources)
        weapon = self._data.entity("武器", profile.weapon.content_id)
        coefficients = require_mapping(
            weapon.get("攻魂系数"), f"武器 {profile .weapon .content_id }.攻魂系数"
        )
        race = self._races.get(profile.race, {})
        affinity = require_mapping(
            race.get("武器适配") or {}, f"种族 {profile .race }.武器适配"
        )
        affinity_value = float(affinity.get(profile.weapon.content_id, 1.0))
        attack_ratio = float(coefficients.get("攻击", 0.0)) * affinity_value
        soul_ratio = float(coefficients.get("神识", 0.0)) * affinity_value
        weapon_growth = max(0, int(profile.weapon.level) - 1) * 0.30
        for name, value in require_mapping(
            weapon.get("效果"), f"武器 {profile .weapon .content_id }.效果"
        ).items():
            attributes[str(name)] = (
                float(attributes.get(str(name), 0.0))
                + (float(value) + weapon_growth) * affinity_value
            )
        (
            bingshi_momentum,
            growth_percentages,
            speed_percentage,
            _,
        ) = self._bingshi_battle(
            profile.weapon.bingshi,
            profile.weapon.content_id,
            profile.weapon.name,
            attributes,
        )
        if speed_percentage:
            speed_definition = require_mapping(
                self._attributes.get("速度"), "属性.速度"
            )
            speed_base = float(speed_definition.get("默认值") or 100.0)
            _apply_speed_percentage(attributes, speed_base, speed_percentage)
        dna = profile.dna
        loadout = profile.loadout or CombatLoadout.from_equipped(
            weapon=SlotRef(
                "武器",
                profile.weapon.content_id,
                level=profile.weapon.level,
                grade=profile.weapon.stage,
            ),
            equipped=tuple(
                (value.category, value.content_id, value.slot, value.grade)
                for value in profile.equipped_content
            ),
            laws=tuple(
                (value.content_id, value.slot, value.grade)
                for value in profile.weapon.equipped_laws
            ),
            bloodline_dna=dna,
        )
        build = tuple(
            CombatBuildRef(
                section=slot.kind,
                content_id=slot.content_id,
                instance_id=(
                    f"{profile.game_user_id}:{slot.kind}:{slot.slot or slot.content_id}"
                ),
                born_order=slot.slot or 1,
                power_multiplier=(
                    float(self._asset.grade(slot.grade).ability_multiplier)
                    if slot.grade
                    else 1.0
                ),
            )
            for slot in (*loadout.techniques, *loadout.intents, *loadout.laws)
        )
        sources = self._standing_sources(
            attributes, profile.level, dna, profile.lifespan_full, loadout
        )
        growth_base = sources.growth_value()
        for name, value in sources.standing_base().items():
            attributes[str(name)] = float(value)
        return CombatantSpec(
            id=f"player:{profile .game_user_id }",
            name=profile.name,
            dna=dna,
            bloodline_disabled=bool(profile.lifespan_full),
            attributes=attributes,
            level=profile.level,
            combatant_type=profile.character_type,
            attack_ratio=attack_ratio,
            soul_ratio=soul_ratio,
            build=build,
            loadout=loadout,
            health=float(resources["血气"]),
            spirit=float(resources["精神"]),
            soul=float(resources["神魂"]),
            auto_medicine=profile.automatic_medicine,
            owner_id=profile.game_user_id,
            controller_id=profile.game_user_id,
            inventory_owner_id=profile.game_user_id,
            gender=profile.gender,
            five_elements=dict(profile.five_elements),
            momentum=bingshi_momentum,
            # 等级成长已按各属性自己的百分比放大；这里只留血脉觉醒这一层全局倍数。
            growth_base=growth_base,
            growth_percentages=growth_percentages,
            growth_amplifier=1.0,
        )

    def plan_training_day(self, command: TransactionCommand, read) -> tuple:
        """只为主动操作本人计日；由存储在同事务锁内调用，回放不重复执行。"""
        from dataclasses import replace
        from datetime import date
        if command.business_type in self._training_excluded:
            return command.operations
        # 托管派生执行不代表本人当天主动操作；显式启停托管仍属主动行为。
        state = read(StateAddress(command.game_user_id, "player_state", "main"))
        if state is not None and not command.business_type.startswith("托管:"):
            control = state.value.get("控制", {})
            if control.get("上下文", {}).get("托管编号"):
                return command.operations
        today = date.today().isoformat()
        address = StateAddress(command.game_user_id, "character", "main")
        operations = list(command.operations)
        index = next((i for i, op in enumerate(operations)
                      if isinstance(op, StateMutation)
                      and (op.game_user_id, op.state_type, op.state_key) ==
                      (address.game_user_id, address.state_type, address.state_key)), None)
        if index is not None:
            operation = replace(operations[index], check_only=False)
            if operation.value is None:
                return command.operations
            value = dict(operation.value)
        else:
            snapshot = read(address)
            if snapshot is None:
                return command.operations
            value = dict(snapshot.value)
            operation = StateMutation(address.game_user_id, address.state_type,
                                      address.state_key, value, snapshot.version)
        if value["最近修行日"] == today:
            return command.operations
        value["最近修行日"] = today
        value["修行日数"] = int(value["修行日数"]) + 1
        stamped = replace(operation, value=value)
        if index is None:
            operations.append(stamped)
        else:
            operations[index] = stamped
        return tuple(operations)

    async def create(self, command: CharacterCreateCommand) -> CharacterCreationResult:
        self._require_initialized()
        replay = await self.creation_replay(command)
        if replay is not None:
            return replay
        self._validate_command(command)
        creation = require_mapping(self._role_rule.get("创建"), "人物.json.创建")
        realm_id = str(creation.get("初始境界") or "").strip()
        realm = self._data.entity("境界", realm_id)
        realm_name = str(realm.get("名称") or "").strip()
        if not realm_name:
            raise JsonDataError(f"初始境界缺少名称:{realm_id }")
        initial_level = positive_int(self._role_rule.get("等级"), "人物初始等级")
        if not _in_range(initial_level, realm.get("等级下限"), realm.get("等级上限")):
            raise JsonDataError("初始等级不属于初始境界")

        if await self.find_by_name(command.name) is not None:
            raise CharacterInputError("姓名已被使用", reason="姓名占用")
        character_state = self._character_state(command, realm_id)
        cultivation_state = self._cultivation_state()
        initial_weapon = self._new_weapon_instances(command.game_user_id, ((
            strict_text(creation.get("初始武器"), "人物.json.创建.初始武器"), "凡器", 1,
        ),))[0]
        item_rows = _initial_items(self._role_rule)
        operations = [
            StateMutation(
                command.game_user_id, "character", "main", character_state, 0
            ),
            SharedEntityMutation(
                "角色姓名",
                command.game_user_id,
                {"名称": command.name},
                0,
            ),
            StateMutation(
                command.game_user_id, "cultivation", "main", cultivation_state, 0
            ),
            initial_weapon,
            StateMutation(command.game_user_id, "weapon_slot", "main",
                          {"装备": initial_weapon.state_key}, 0),
            self._player_state.initial_mutation(command.game_user_id),
            self._location.initial_mutation(command.game_user_id, command.birth_xy),
        ]
        operations.extend(
            self._asset.initial_inventory_mutations(command.game_user_id, item_rows)
        )
        _dna, dna_mutation = await self._bloodline_service().plan_dna(
            command.game_user_id, command.gender
        )
        if dna_mutation is not None:
            operations.append(dna_mutation)
        try:
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id=command.game_user_id,
                    request_id=command.request_id,
                    business_type="创建人物",
                    operations=tuple(operations),
                    payload={
                        "请求意图": list(self._creation_intent(command).values()),
                        "姓名": command.name,
                        "性别": command.gender,
                        "种族": command.race or self._initial_race,
                        "出生地": list(command.birth_xy),
                        "初始境界": realm_id,
                        "初始境界名称": realm_name,
                        "初始物品": list(item_rows),
                    },
                )
            )
        except (SharedConstraintError, StateConflictError, IdempotencyConflictError) as exc:
            replay = await self.creation_replay(command)
            if replay is not None:
                return replay
            if isinstance(exc, SharedConstraintError):
                raise CharacterInputError("姓名已被使用", reason="姓名占用") from exc
            existing = await self._database.get(StateAddress(command.game_user_id, "character", "main"))
            if existing is not None:
                raise CharacterAlreadyExistsError("该用户已经创建过人物") from exc
            raise
        return CharacterCreationResult(
            game_user_id=command.game_user_id,
            name=command.name,
            gender=command.gender,
            realm_id=realm_id,
            realm_name=realm_name,
            birth_xy=command.birth_xy,
            initial_items=item_rows,
            replayed=receipt.replayed,
            race=command.race or self._initial_race,
        )

    def _creation_intent(self, command: CharacterCreateCommand) -> CreationIntent:
        mode, name, gender, race = command.original_intent or ("指定", command.name, command.gender, command.race)
        return CreationIntent(mode, name, gender, race or self._initial_race)

    async def creation_replay(self, command: CharacterCreateCommand):
        """核验原始创建选择并读取原结果；命名及随机处理前即可调用。"""
        self._require_initialized()
        committed = await self._database.committed_transaction(command.game_user_id, command.request_id)
        if committed is None:
            return None
        payload = committed.payload
        if (committed.receipt.business_type != "创建人物"
                or tuple(payload.get("请求意图") or ()) != self._creation_intent(command).values()
                or tuple(payload.get("出生地") or ()) != command.birth_xy):
            raise CharacterInputError("请求编号已经用于不同操作", reason="请求冲突")
        return CharacterCreationResult(command.game_user_id, payload["姓名"], payload["性别"],
            payload["初始境界"], payload["初始境界名称"], tuple(payload["出生地"]),
            tuple(tuple(row) for row in payload["初始物品"]), True, payload["种族"])

    async def plan_growth(
        self,
        game_user_id: str,
        *,
        experience: int = 0,
        weapon_experience: int = 0,
    ) -> CharacterGrowthPlan:
        """生成一次人物与其武器的独立成长变更。"""

        self._require_initialized()
        normalized_user_id = _required_user_id(game_user_id)
        character_snapshot, weapon_slot, weapon_snapshot = await self._growth_snapshots(
            normalized_user_id
        )
        character = dict(_state_mapping(character_snapshot.value, "character/main"))
        weapon = dict(weapon_snapshot.value)
        try:
            cultivator_advance = self._growth.advance_cultivator(
                level=_state_positive_int(character.get("等级"), "人物.等级"),
                experience=_state_nonnegative_int(character.get("经验"), "人物.经验"),
                realm_id=_state_text(character.get("境界"), "人物.境界"),
                gained=_nonnegative_request_int(experience, "人物经验"),
            )
            weapon_advance = self._forging.advance_weapon(
                level=_state_positive_int(weapon.get("等级"), "武器.等级"),
                experience=_state_nonnegative_int(weapon.get("经验"), "武器.经验"),
                gained=_nonnegative_request_int(weapon_experience, "武器经验"),
            )
        except (GrowthError, ForgingError) as exc:
            raise CharacterCultivationError(str(exc)) from exc
        character["等级"] = cultivator_advance.level_after
        character["经验"] = cultivator_advance.experience_after
        # 种族不再提供成长倍率（种族只留寿元系数）：等级成长直接并入，不乘任何倍率。
        grown = self._growth.cultivator_attribute_growth(
            cultivator_advance.levels_gained
        )
        await self.profile(normalized_user_id, include_collections=False)
        character["属性"] = _add_numbers(
            _state_mapping(character.get("属性"), "人物.属性"),
            grown,
        )
        weapon["等级"] = weapon_advance.level_after
        weapon["经验"] = weapon_advance.experience_after
        return CharacterGrowthPlan(
            cultivator_advance.level_before,
            cultivator_advance.level_after,
            weapon_advance.level_before,
            weapon_advance.level_after,
            (
                StateMutation(
                    normalized_user_id,
                    "character",
                    "main",
                    character,
                    character_snapshot.version,
                ),
                _check_weapon_snapshot(weapon_slot),
                StateMutation(normalized_user_id, "weapon_instance",
                              weapon_snapshot.address.state_key, weapon, weapon_snapshot.version),
            ),
        )

    async def plan_absorb_experience(
        self, game_user_id: str, *, experience: int
    ) -> CharacterAbsorptionPlan:
        """生成不允许越过当前境界等级上限的修为承接计划。"""

        self._require_initialized()
        normalized_user_id = _required_user_id(game_user_id)
        snapshot = await self._database.get(
            StateAddress(normalized_user_id, "character", "main")
        )
        if snapshot is None:
            raise CharacterNotFoundError("尚未创建人物")
        offered = _nonnegative_request_int(experience, "夺元修为")
        character = dict(_state_mapping(snapshot.value, "character/main"))
        level_before = _state_positive_int(character.get("等级"), "人物.等级")
        experience_before = _state_nonnegative_int(character.get("经验"), "人物.经验")
        realm_id = _state_text(character.get("境界"), "人物.境界")
        realm = self._growth.realm(realm_id)
        capacity = -experience_before
        for level in range(level_before, realm.maximum_level):
            capacity += self._growth.experience_required(level)
        accepted = min(offered, max(0, capacity))
        advance = self._growth.advance_cultivator(
            level=level_before,
            experience=experience_before,
            realm_id=realm_id,
            gained=accepted,
        )
        character["等级"] = advance.level_after
        character["经验"] = advance.experience_after
        character["属性"] = _add_numbers(
            _state_mapping(character.get("属性"), "人物.属性"),
            self._growth.cultivator_attribute_growth(advance.levels_gained),
        )
        return CharacterAbsorptionPlan(
            offered,
            accepted,
            offered - accepted,
            level_before,
            advance.level_after,
            advance.experience_after,
            StateMutation(
                normalized_user_id,
                "character",
                "main",
                character,
                snapshot.version,
            ),
        )

    async def plan_medicine_setting(
        self, game_user_id: str, *, enabled: bool
    ) -> CharacterMedicineSettingPlan:
        """生成只改变自动用药开关的状态变更。"""

        if not isinstance(enabled, bool):
            raise CharacterCultivationError("自动用药开关必须是布尔值")
        state = await self._medicine_state(game_user_id)
        user, snapshot, character = state.user, state.snapshot, state.character
        if _state_bool(character.get("自动用药"), "人物.自动用药") == enabled:
            raise CharacterMedicineSettingUnchangedError(
                f"自动用药已经{'开启' if enabled else '关闭'}"
            )
        character["自动用药"] = enabled
        return CharacterMedicineSettingPlan(
            enabled,
            StateMutation(user, "character", "main", character, snapshot.version),
        )

    async def plan_recovery(
        self,
        game_user_id: str,
        *,
        resource: str,
        recovery_percent: float,
        soul_percent: float = 0.0,
    ) -> CharacterRecoveryPlan:
        """按人物资源上限生成一次主动恢复。"""

        state = await self._medicine_state(game_user_id)
        user, snapshot, character = state.user, state.snapshot, state.character
        source_operations = []
        for state_type in ("cultivation", "bloodline_dna"):
            source = await self._database.get(StateAddress(user, state_type, "main"))
            if source is None:
                raise CharacterCultivationError(f"人物恢复缺少{state_type}事实")
            source_operations.append(StateMutation(user, state_type, "main", source.value, source.version))
        weapon_slot, equipped_weapon = await self._equipped_weapon_snapshots(user)
        source_operations.extend((_check_weapon_snapshot(weapon_slot), _check_weapon_snapshot(equipped_weapon)))
        member = await self._database.get_shared_member("宗门", user)
        source_operations.append(SharedMemberMutation(
            "宗门", user, member.entity_id if member else None,
            member.role if member else "", member.join_order if member else 0,
            member.version if member else 0, check_only=True,
        ))
        spec = await self.combatant(user)
        normalized_resource = medicine_resource(resource, CharacterCultivationError)
        percent = positive_number(
            recovery_percent, "恢复百分比", error=CharacterCultivationError
        )
        attributes = spec.attributes
        resources = dict(_state_mapping(character.get("资源"), "人物.资源"))
        maximum = number(
            attributes.get(f"{normalized_resource }上限"),
            f"{normalized_resource }上限",
            preserve=True,
        )
        before = bounded_number(
            resources.get(normalized_resource), maximum, f"当前{normalized_resource }"
        )
        soul_has_gap = (normalized_resource == "血气" and soul_percent > 0
                        and float(resources["神魂"]) < float(attributes["神魂上限"]))
        if before >= maximum and not soul_has_gap:
            raise CharacterCultivationError(f"人物{normalized_resource }已满", reason="资源已满")
        after = min(
            maximum,
            before + maximum * percent / 100 * treatment_multiplier(attributes),
        )
        resources[normalized_resource] = clean_number(after)
        secondary_resource = ""
        secondary_before = secondary_after = secondary_recovered = 0.0
        if normalized_resource == "血气" and soul_percent > 0:
            soul_maximum = number(
                attributes.get("神魂上限"), "神魂上限", preserve=True
            )
            soul_before = bounded_number(resources.get("神魂"), soul_maximum, "当前神魂")
            if soul_before < soul_maximum:
                soul_percent_value = positive_number(
                    soul_percent, "神魂恢复百分比", error=CharacterCultivationError
                )
                soul_after = min(
                    soul_maximum,
                    soul_before
                    + soul_maximum * soul_percent_value / 100 * treatment_multiplier(attributes),
                )
                resources["神魂"] = clean_number(soul_after)
                secondary_resource = "神魂"
                secondary_before = soul_before
                secondary_after = soul_after
                secondary_recovered = soul_after - soul_before
        character["资源"] = resources
        return CharacterRecoveryPlan(
            normalized_resource,
            before,
            after,
            after - before,
            StateMutation(user, "character", "main", character, snapshot.version),
            tuple(source_operations),
            secondary_resource,
            secondary_before,
            secondary_after,
            secondary_recovered,
        )

    async def plan_identity_change(
        self, game_user_id: str, *, race: str
    ) -> CharacterIdentityPlan:
        """把人物换成另一个种族（换种族丹用）。

        目标种族必须在登记表里，取不到就报错、不静默；已经长出来的属性**不回溯**（换种族不重算历史成长），
        但卡池来源、寿元系数都是现算的派生值，改完立刻跟着换。
        """

        state = await self._medicine_state(game_user_id)
        user, snapshot, character = state.user, state.snapshot, state.character
        wanted = str(race or "").strip()
        if not wanted:
            raise CharacterCultivationError("换种族丹没有指明目标种族")
        if wanted not in self._races:
            raise JsonDataError(f"未登记的种族:{wanted }")
        before = _state_text(character.get("种族"), "人物.种族")
        if before == wanted:
            raise CharacterCultivationError(f"你已经就是{wanted }", reason="种族相同")
        character["种族"] = wanted
        return CharacterIdentityPlan(
            before,
            wanted,
            StateMutation(user, "character", "main", character, snapshot.version),
        )

    async def plan_succession(
        self, game_user_id: str, *, gender: str, race: str
    ) -> CharacterSuccessionPlan:
        """传位换壳：只改性别、种族、诞生时间与修行日数，姓名保留。"""

        from datetime import date, datetime, timezone

        state = await self._medicine_state(game_user_id)
        user, snapshot, character = state.user, state.snapshot, state.character
        wanted_gender = str(gender or "").strip()
        if wanted_gender not in self._gender_values:
            raise CharacterInputError(
                f"性别只能填写{'或'.join (self ._gender_values )}"
            )
        wanted_race = str(race or "").strip()
        if wanted_race not in self._races:
            raise JsonDataError(f"未登记的种族:{wanted_race }")
        character["性别"] = wanted_gender
        character["种族"] = wanted_race
        # 新壳从初始年龄重新开始；年龄由初始年龄和修行日数确定。
        character["诞生"] = datetime.now(timezone.utc).isoformat()
        character["修行日数"] = 0
        character["最近修行日"] = date.today().isoformat()
        return CharacterSuccessionPlan(
            wanted_race,
            wanted_gender,
            StateMutation(user, "character", "main", character, snapshot.version),
        )

    async def plan_five_elements_change(
        self, game_user_id: str, *, seed: str
    ) -> CharacterFiveElementsPlan:
        """把五行根性整体重掷一次（洗根丹用）。

        与建号时同一套生成规则（generate_five_elements：一条主、一条次、三条余，合计一百），
        所以产出照样过得了入库校验。随机种子由调用方给——同一条请求重放必须掷出同一副，
        换一条请求才是新的一掷。撞回原来那副就继续掷（洗根的意义就是换个样子），
        掷到第几次也算得出来，重放因此仍然一致。
        """

        state = await self._medicine_state(game_user_id)
        user, snapshot, character = state.user, state.snapshot, state.character
        before = five_elements(
            character.get("五行根性"),
            self._root_elements,
            "人物",
            error=CharacterStateError,
        )
        source = random.Random(seed)
        after = before
        repeated = 0
        for _ in range(50):
            after = generate_five_elements(self._five_element_rules, source)
            if after != before:
                break
            repeated += 1
        character["五行根性"] = after
        return CharacterFiveElementsPlan(
            before,
            after,
            repeated,
            StateMutation(user, "character", "main", character, snapshot.version),
        )

    async def plan_code_redemption(
        self, game_user_id: str, *, code_id: str, limit: int, spirit_stones: int = 0
    ) -> CharacterRedemptionPlan:
        """兑换码的人物侧交割：记一次兑换，并可同时发放灵石。

            每人限次只看状态里的「已兑换码」，**不看请求编号**——请求编号管的是同一条请求重放，
        换一条请求就能再兑一次，那是两回事。灵石与兑换记录同址，所以合成一份变更。
        """

        state = await self._medicine_state(game_user_id)
        user, snapshot, character = state.user, state.snapshot, state.character
        wanted = str(code_id or "").strip()
        if len(wanted) != 6 or not wanted.isdigit():
            raise CharacterCultivationError("兑换码编号必须是六位数字")
        times = _nonnegative_request_int(limit, "每人限次") or 1
        redeemed = _state_redeemed(character.get("已兑换码"))
        used = sum(1 for item in redeemed if item == wanted)
        if used >= times:
            raise CharacterRedemptionLimitError("这个兑换码的领取次数已经用尽")
        stones = _request_int(spirit_stones, "灵石发放")
        before_stones = await self._asset.spirit_stone_balance(user)
        after_stones = before_stones + stones
        stone_plan = await self._asset.plan_spirit_stone_change(user, stones)
        character["已兑换码"] = list(redeemed) + [wanted]
        return CharacterRedemptionPlan(
            wanted,
            used,
            used + 1,
            before_stones,
            after_stones,
            (StateMutation(user, "character", "main", character, snapshot.version),)
            + stone_plan.operations,
        )

    async def plan_battle_medicine(
        self,
        game_user_id: str,
        *,
        medicine: PreparedBattleMedicine | None,
        require_empty: bool = False,
    ) -> CharacterBattleMedicinePlan:
        """寄存或清除人物下一场正式战斗使用的战丹。"""

        state = await self._medicine_state(game_user_id)
        user, snapshot, character = state.user, state.snapshot, state.character
        before = from_payload(
            character.get("待战战丹"), "人物.待战战丹", CharacterStateError
        )
        if require_empty and before is not None:
            raise CharacterCultivationError("人物已有待战战丹")
        if before == medicine:
            raise CharacterCultivationError("人物待战战丹没有变化")
        character["待战战丹"] = to_payload(medicine)
        return CharacterBattleMedicinePlan(
            before,
            medicine,
            StateMutation(user, "character", "main", character, snapshot.version),
        )

    async def _medicine_state(
        self, game_user_id: str
    ) -> MedicineState:
        self._require_initialized()
        normalized_user_id = _required_user_id(game_user_id)
        snapshot = await self._database.get(
            StateAddress(normalized_user_id, "character", "main")
        )
        if snapshot is None:
            raise CharacterNotFoundError("尚未创建人物")
        return MedicineState(
            normalized_user_id,
            snapshot,
            dict(_state_mapping(snapshot.value, "character/main")),
        )

    async def plan_battle_settlement(
        self,
        game_user_id: str,
        *,
        health: float,
        spirit: float,
        soul: float,
        spirit_stones_delta: int = 0,
        weapon_experience: int = 0,
    ) -> CharacterBattlePlan:
        """只结算战后资源、灵石和武器经验。"""

        self._require_initialized()
        normalized_user_id = _required_user_id(game_user_id)
        character_snapshot, weapon_slot, weapon_snapshot = await self._growth_snapshots(
            normalized_user_id
        )
        character = dict(_state_mapping(character_snapshot.value, "character/main"))
        weapon = dict(weapon_snapshot.value)
        attributes = dict((await self.profile(normalized_user_id, include_collections=False)).standing_attributes)
        resources = dict(_state_mapping(character.get("资源"), "人物.资源"))
        health_after = bounded_number(health, attributes.get("血气上限"), "战后血气")
        spirit_after = bounded_number(spirit, attributes.get("精神上限"), "战后精神")
        soul_after = bounded_number(
            soul,
            attributes.get("神魂上限"), "战后神魂",
        )
        stone_delta = _request_int(spirit_stones_delta, "灵石变化")
        stone_plan = await self._asset.plan_spirit_stone_change(
            normalized_user_id, stone_delta
        )
        gained = _nonnegative_request_int(weapon_experience, "武器经验")
        try:
            advance = self._forging.advance_weapon(
                level=_state_positive_int(weapon.get("等级"), "武器.等级"),
                experience=_state_nonnegative_int(weapon.get("经验"), "武器.经验"),
                gained=gained,
            )
        except ForgingError as exc:
            raise CharacterCultivationError(str(exc)) from exc
        resources.update({"血气": health_after, "精神": spirit_after, "神魂": soul_after})
        character["资源"] = resources
        weapon["等级"] = advance.level_after
        weapon["经验"] = advance.experience_after
        return CharacterBattlePlan(
            health_after,
            spirit_after,
            stone_delta,
            gained,
            (
                StateMutation(
                    normalized_user_id,
                    "character",
                    "main",
                    character,
                    character_snapshot.version,
                ),
                _check_weapon_snapshot(weapon_slot),
                StateMutation(normalized_user_id, "weapon_instance",
                              weapon_snapshot.address.state_key, weapon, weapon_snapshot.version),
            )
            + stone_plan.operations,
            soul=soul_after,
        )

    async def plan_battle_delta(
        self,
        game_user_id: str,
        *,
        health_delta: float,
        spirit_delta: float,
        soul_delta: float,
        spirit_stones_delta: int = 0,
        weapon_experience: int = 0,
        weapon_drops: Sequence[tuple[str, str, int]] = (),
    ) -> CharacterBattlePlan:
        """结算战后资源增量、灵石、武器经验和新掉落实例。

        探险在开局预演战斗，结算时不能把预演终值整块盖回当前人物；
        这里读当前资源，加上「本场终值 − 开局快照」的变化量，再夹上限。
        """

        self._require_initialized()
        normalized_user_id = _required_user_id(game_user_id)
        character_snapshot, weapon_slot, weapon_snapshot = await self._growth_snapshots(
            normalized_user_id
        )
        character = dict(_state_mapping(character_snapshot.value, "character/main"))
        weapon = dict(weapon_snapshot.value)
        attributes = dict((await self.profile(normalized_user_id, include_collections=False)).standing_attributes)
        resources = dict(_state_mapping(character.get("资源"), "人物.资源"))
        health_change = number(health_delta, "战后血气变化", preserve=True)
        spirit_change = number(spirit_delta, "战后精神变化", preserve=True)
        health_after = bounded_number(
            min(number(resources.get("血气"), "人物.血气", preserve=True),
                float(attributes["血气上限"])) + float(health_change),
            attributes.get("血气上限"),
            "战后血气",
        )
        spirit_after = bounded_number(
            min(number(resources.get("精神"), "人物.精神", preserve=True),
                float(attributes["精神上限"])) + float(spirit_change),
            attributes.get("精神上限"),
            "战后精神",
        )
        soul_after = bounded_number(
            min(number(resources.get("神魂"), "人物.神魂", preserve=True),
                float(attributes["神魂上限"]))
            + float(number(soul_delta, "战后神魂变化", preserve=True)),
            attributes.get("神魂上限"), "战后神魂",
        )
        stone_delta = _request_int(spirit_stones_delta, "灵石变化")
        stone_plan = await self._asset.plan_spirit_stone_change(
            normalized_user_id, stone_delta
        )
        gained = _nonnegative_request_int(weapon_experience, "武器经验")
        try:
            advance = self._forging.advance_weapon(
                level=_state_positive_int(weapon.get("等级"), "武器.等级"),
                experience=_state_nonnegative_int(weapon.get("经验"), "武器.经验"),
                gained=gained,
            )
        except ForgingError as exc:
            raise CharacterCultivationError(str(exc)) from exc
        resources.update({"血气": health_after, "精神": spirit_after, "神魂": soul_after})
        character["资源"] = resources
        weapon["等级"] = advance.level_after
        weapon["经验"] = advance.experience_after
        drops = self._new_weapon_instances(normalized_user_id, weapon_drops)
        slot_guard = (
            StateMutation(normalized_user_id, "weapon_slot", "main", weapon_slot.value, weapon_slot.version)
            if drops else _check_weapon_snapshot(weapon_slot)
        )
        return CharacterBattlePlan(
            health_after,
            spirit_after,
            stone_delta,
            gained,
            (
                StateMutation(
                    normalized_user_id,
                    "character",
                    "main",
                    character,
                    character_snapshot.version,
                ),
                slot_guard,
                StateMutation(normalized_user_id, "weapon_instance",
                              weapon_snapshot.address.state_key, weapon, weapon_snapshot.version),
            )
            + drops + stone_plan.operations,
            soul=soul_after,
        )

    async def plan_retreat_settlement(
        self,
        game_user_id: str,
        *,
        experience: int,
        health_recovery_ratio: float,
        spirit_recovery_ratio: float,
        soul_recovery_ratio: float,
    ) -> CharacterRetreatPlan:
        """合并闭关经验与资源恢复，只修改人物主体。"""

        self._require_initialized()
        normalized_user_id = _required_user_id(game_user_id)
        snapshot = await self._database.get(
            StateAddress(normalized_user_id, "character", "main")
        )
        if snapshot is None:
            raise CharacterNotFoundError("尚未创建人物")
        character = dict(_state_mapping(snapshot.value, "character/main"))
        gained = _nonnegative_request_int(experience, "闭关人物经验")
        health_ratio = ratio(
            health_recovery_ratio, "闭关血气恢复比例", error=CharacterCultivationError
        )
        spirit_ratio = ratio(
            spirit_recovery_ratio, "闭关精神恢复比例", error=CharacterCultivationError
        )
        soul_ratio = ratio(
            soul_recovery_ratio, "闭关神魂恢复比例", error=CharacterCultivationError
        )
        try:
            advance = self._growth.advance_cultivator(
                level=_state_positive_int(character.get("等级"), "人物.等级"),
                experience=_state_nonnegative_int(character.get("经验"), "人物.经验"),
                realm_id=_state_text(character.get("境界"), "人物.境界"),
                gained=gained,
            )
        except GrowthError as exc:
            raise CharacterCultivationError(str(exc)) from exc
        attributes = _add_numbers(
            _state_mapping(character.get("属性"), "人物.属性"),
            self._growth.cultivator_attribute_growth(advance.levels_gained),
        )
        resources = dict(_state_mapping(character.get("资源"), "人物.资源"))
        profile = await self.profile(normalized_user_id, include_collections=False)
        caps = _add_numbers(dict(profile.standing_attributes),
            {} if profile.lifespan_full else self._growth.cultivator_attribute_growth(advance.levels_gained))
        health_maximum = number(caps.get("血气上限"), "血气上限", preserve=True)
        spirit_maximum = number(caps.get("精神上限"), "精神上限", preserve=True)
        soul_maximum = number(caps.get("神魂上限"), "神魂上限", preserve=True)
        health = bounded_number(
            number(resources.get("血气"), "人物.血气", preserve=True)
            + health_maximum * health_ratio,
            health_maximum,
            "闭关后血气",
        )
        spirit = bounded_number(
            number(resources.get("精神"), "人物.精神", preserve=True)
            + spirit_maximum * spirit_ratio,
            spirit_maximum,
            "闭关后精神",
        )
        soul = bounded_number(
            number(resources.get("神魂"), "人物.神魂", preserve=True)
            + soul_maximum * soul_ratio,
            soul_maximum,
            "闭关后神魂",
        )
        resources.update({"血气": health, "精神": spirit, "神魂": soul})
        character.update(
            {
                "等级": advance.level_after,
                "经验": advance.experience_after,
                "属性": attributes,
                "资源": resources,
            }
        )
        return CharacterRetreatPlan(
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
                normalized_user_id,
                "character",
                "main",
                character,
                snapshot.version,
            ),
        )

    async def plan_borrow_slot(
        self,
        game_user_id: str,
        slot: int,
        content_id: str,
        grade_id: str,
        sect_id: str,
    ) -> "CharacterSlotPlan":
        """藏经阁借阅：把某一格功法换成借来的那本，并记住原本的功法。"""

        positive_int(slot, "功法槽位", error=CharacterStateError)
        self._data.entity("功法", content_id)
        self._asset.grade(grade_id)
        snapshot = await self._database.get(
            StateAddress(game_user_id, "cultivation", "main")
        )
        if snapshot is None:
            raise CharacterStateError("人物缺少修行构筑")
        cultivation = dict(require_mapping(snapshot.value, "cultivation/main"))
        if self._sect_library is not None:
            cultivation = dict(await self._sect_library.effective_cultivation(game_user_id, cultivation))
        slots = list(_state_slots(cultivation.get("功法"), "功法"))
        if slot < 1 or slot > len(slots):
            raise CharacterCultivationError(f"人物只有{len(slots)}个功法槽", reason="槽位超限")
        if any(index != slot - 1 and isinstance(row, Mapping) and row.get("编号") == content_id
               for index, row in enumerate(slots)):
            raise CharacterCultivationError("功法不能重复装配同一内容", reason="功法重复")
        current = slots[slot - 1]
        original = current
        if isinstance(current, Mapping):
            borrowed = current.get("藏经阁借阅")
            if isinstance(borrowed, Mapping):
                original = borrowed.get("原功法")
        slots[slot - 1] = {
            "编号": content_id,
            "品级": grade_id,
            "藏经阁借阅": {"宗门编号": sect_id, "原功法": original},
        }
        cultivation["功法"] = slots
        return CharacterSlotPlan(
            snapshot.version,
            (
                StateMutation(
                    game_user_id, "cultivation", "main", cultivation, snapshot.version
                ),
            ),
        )

    async def plan_restore_borrowed(
        self, game_user_id: str
    ) -> "CharacterSlotPlan":
        """离开宗门时还原借阅；无借阅时也守卫构筑，拒绝并发借入。"""

        snapshot = await self._database.get(
            StateAddress(game_user_id, "cultivation", "main")
        )
        if snapshot is None:
            return CharacterSlotPlan(0, ())
        cultivation = dict(require_mapping(snapshot.value, "cultivation/main"))
        slots = list(_state_slots(cultivation.get("功法"), "功法"))
        cleared = 0
        for index, raw in enumerate(slots):
            if not isinstance(raw, Mapping):
                continue
            borrowed = raw.get("藏经阁借阅")
            if not isinstance(borrowed, Mapping):
                continue
            slots[index] = borrowed.get("原功法")
            cleared += 1
        if not cleared:
            return CharacterSlotPlan(snapshot.version, (
                StateMutation(game_user_id, "cultivation", "main", snapshot.value,
                              snapshot.version, check_only=True),
            ))
        cultivation["功法"] = slots
        return CharacterSlotPlan(
            snapshot.version,
            (
                StateMutation(
                    game_user_id, "cultivation", "main", cultivation, snapshot.version
                ),
            ),
            cleared,
        )

    async def plan_equip(
        self,
        game_user_id: str,
        *,
        category: str,
        content_id: str,
        grade_id: str,
        slot: int,
    ) -> CharacterEquipPlan:
        """验证道藏所有权，并生成一个人物修行槽替换。

        五个阶段各自成函数：校验入参（`_equip_target`）、读修行快照
        （`_equip_slots`，顺带做槽位范围与重复装配检查）、写槽、取内容来源
        （`_equip_source`，功法与真意都查道藏所有权）、组装计划。
        """

        target = self._equip_target(game_user_id, category, slot, content_id, grade_id)
        normalized_user_id = target.game_user_id
        normalized_category = target.category
        normalized_content_id = target.content_id
        grade = target.grade
        equip = await self._equip_slots(normalized_user_id, normalized_category, slot)
        snapshot, cultivation, slots = equip.snapshot, equip.cultivation, equip.slots
        replaced = self._equip_replaced(
            normalized_category, normalized_content_id, grade.grade_id, slots, slot
        )
        slots[slot - 1] = {
            "编号": normalized_content_id,
            "品级": grade.grade_id,
        }
        cultivation[normalized_category] = slots
        source = await self._equip_source(
            normalized_user_id,
            normalized_category,
            normalized_content_id,
            grade.grade_id,
        )
        content_name, reserve_operation = source.name, source.operation
        replaced_id, replaced_grade_id = self._equip_replaced_ids(replaced)
        return CharacterEquipPlan(
            normalized_category,
            slot,
            normalized_content_id,
            content_name,
            grade.grade_id,
            replaced_id,
            replaced_grade_id,
            StateMutation(
                normalized_user_id,
                "cultivation",
                "main",
                cultivation,
                snapshot.version,
            ),
            reserve_operation,
        )

    def assembly_limits(self) -> dict[str, int]:
        """公开装配工具的功法、真意槽位上限。"""
        self._require_initialized()
        return dict(self._role_rule["修行槽位"])

    async def plan_assembly(
        self,
        game_user_id: str,
        build: Mapping[str, Sequence[Mapping[str, str] | None]],
    ) -> CharacterAssemblyPlan:
        """整套计划只校验最终构筑；保持槽位不重复消耗，所有写入一次提交。"""
        from .assembly import plan_assembly

        self._require_initialized()
        return await plan_assembly(self, game_user_id, build)

    def _equip_target(
        self,
        game_user_id: str,
        category: str,
        slot: int,
        content_id: str,
        grade_id: str,
    ) -> EquipTarget:
        """入参校验：编号、类别、槽位，并把实体记录与品级取出来。

        实体记录与品级放在同一个 `try` 里，报错统一转成修行错误——这一段别拆开。
        """

        normalized_user_id = _required_user_id(game_user_id)
        normalized_category = str(category or "").strip()
        if normalized_category not in self._data.build_card_sections():
            raise CharacterCultivationError("人物只能装配功法或真意")
        if isinstance(slot, bool) or not isinstance(slot, int) or slot < 1:
            raise CharacterCultivationError("修行槽位必须是正整数")
        normalized_content_id = str(content_id or "").strip()
        if not normalized_content_id:
            raise CharacterCultivationError("修行编号不能为空")
        try:
            record = self._data.entity_record(
                normalized_category, normalized_content_id
            )
            if record.number_category != normalized_category:
                raise CharacterCultivationError("修行编号类别不匹配")
            grade = self._asset.grade(grade_id)
        except (AssetStateError, JsonDataError, ValueError) as exc:
            raise CharacterCultivationError(str(exc)) from exc
        return EquipTarget(normalized_user_id, normalized_category, normalized_content_id, grade)

    async def _equip_slots(
        self, game_user_id: str, category: str, slot: int
    ) -> EquipSlots:
        """读修行快照并取出该类别的槽位；顺手校验槽位号在范围内。"""

        snapshot = await self._database.get(
            StateAddress(game_user_id, "cultivation", "main")
        )
        if snapshot is None:
            raise CharacterStateError("人物缺少修行槽状态")
        cultivation = dict(_state_mapping(snapshot.value, "cultivation/main"))
        slots = list(_state_slots(cultivation.get(category), category))
        if slot > len(slots):
            raise CharacterCultivationError(f"{category }槽位只有{len (slots )}个")
        return EquipSlots(snapshot, cultivation, slots)

    def _equip_replaced(
        self, category: str, content_id: str, grade_id: str, slots: list, slot: int
    ) -> object | None:
        """同一个内容不能占两个槽，也不能重复装进同一个槽；返回被替换的那个槽。"""

        for equipped_slot, raw in enumerate(slots, start=1):
            if raw is None or equipped_slot == slot:
                continue
            equipped = _state_mapping(raw, f"{category }槽[{equipped_slot }]")
            if _state_text(equipped.get("编号"), f"{category }槽.编号") == content_id:
                raise CharacterCultivationError(
                    f"该{category }已装配在{equipped_slot }号槽"
                )
        replaced = slots[slot - 1]
        if replaced is not None:
            replaced_value = _state_mapping(replaced, "原修行槽")
            if (
                _state_text(replaced_value.get("编号"), "原修行槽.编号") == content_id
                and _state_text(replaced_value.get("品级"), "原修行槽.品级") == grade_id
            ):
                raise CharacterCultivationError("该槽位已经装配相同内容")
        return replaced

    async def _equip_source(
        self, game_user_id: str, category: str, content_id: str, grade_id: str
    ) -> EquipSource:
        """内容从哪来：功法与真意都查道藏唯一所有权。"""

        try:
            ownership = await self._asset.cultivation_ownership(
                game_user_id, category, content_id, grade_id
            )
            return EquipSource(ownership.name, None)
        except (AssetStateError, ValueError) as exc:
            raise CharacterCultivationError(str(exc)) from exc

    def _equip_replaced_ids(self, replaced: object) -> tuple[str, str]:
        """被替换槽位的编号与品级；空槽给空串。"""

        if replaced is None:
            return "", ""
        value = _state_mapping(replaced, "原修行槽")
        return (
            _state_text(value.get("编号"), "原修行槽.编号"),
            _state_text(value.get("品级"), "原修行槽.品级"),
        )

    async def plan_spirit_stone_change(
        self, game_user_id: str, *, delta: int, contribution_delta: int = 0
    ) -> CharacterSpiritStonePlan:
        """生成灵石余额变更，并可在同一角色状态中增加宗门贡献。"""

        self._require_initialized()
        normalized_user_id = _required_user_id(game_user_id)
        stone_delta = _request_int(delta, "灵石变化")
        gained_contribution = _nonnegative_request_int(
            contribution_delta, "宗门贡献变化"
        )
        if stone_delta == 0:
            raise CharacterCultivationError("灵石变化不能为零")
        snapshot = await self._database.get(
            StateAddress(normalized_user_id, "character", "main")
        )
        if snapshot is None:
            raise CharacterNotFoundError("尚未创建人物")
        character = dict(_state_mapping(snapshot.value, "character/main"))
        before = await self._asset.spirit_stone_balance(normalized_user_id)
        after = before + stone_delta
        if after < 0:
            raise CharacterSpiritStoneInsufficientError(before, -stone_delta)
        stone_plan = await self._asset.plan_spirit_stone_change(
            normalized_user_id, stone_delta
        )
        if gained_contribution:
            character["宗门贡献"] = (
                _state_nonnegative_int(character.get("宗门贡献", 0), "人物.宗门贡献")
                + gained_contribution
            )
        return CharacterSpiritStonePlan(
            before,
            after,
            stone_delta,
            (
                StateMutation(
                    normalized_user_id,
                    "character",
                    "main",
                    character,
                    snapshot.version,
                ),
            )
            + stone_plan.operations,
        )

    async def plan_contribution_change(
        self, game_user_id: str, *, delta: int
    ) -> CharacterContributionPlan:
        """生成个人宗门贡献变更；贡献随角色保存，不属于宗门状态。"""

        self._require_initialized()
        normalized_user_id = _required_user_id(game_user_id)
        contribution_delta = _nonnegative_request_int(delta, "宗门贡献变化")
        if contribution_delta == 0:
            raise CharacterCultivationError("宗门贡献变化不能为零")
        snapshot = await self._database.get(
            StateAddress(normalized_user_id, "character", "main")
        )
        if snapshot is None:
            raise CharacterNotFoundError("尚未创建人物")
        character = dict(_state_mapping(snapshot.value, "character/main"))
        before = _state_nonnegative_int(character.get("宗门贡献", 0), "人物.宗门贡献")
        after = before + contribution_delta
        character["宗门贡献"] = after
        return CharacterContributionPlan(
            before,
            after,
            contribution_delta,
            StateMutation(
                normalized_user_id,
                "character",
                "main",
                character,
                snapshot.version,
            ),
        )

    async def breakthrough_preview(
        self, game_user_id: str
    ) -> CharacterBreakthroughPreview:
        """只读：当前境界、下一境界与「能不能突破」。

        口径与 `plan_breakthrough` 的校验逐条一致（满级 → 有下一境界 → 该境界还没突破过），
        不能突破时给出原因，供卡片照直说。
        """

        self._require_initialized()
        normalized_user_id = _required_user_id(game_user_id)
        snapshot = await self._database.get(
            StateAddress(normalized_user_id, "character", "main")
        )
        if snapshot is None:
            raise CharacterNotFoundError("尚未创建人物")
        character = dict(_state_mapping(snapshot.value, "character/main"))
        realm_id = _state_text(character.get("境界"), "人物.境界")
        realm = self._growth.realm(realm_id)
        level = _state_positive_int(character.get("等级"), "人物.等级")
        if level != realm.maximum_level:
            return CharacterBreakthroughPreview(
                realm_id=realm_id,
                realm_name=realm.name,
                level=level,
                maximum_level=realm.maximum_level,
                reason=f"达到{realm .maximum_level }级后才能突破{realm .name }",
            )
        try:
            next_realm = self._growth.next_realm(realm_id)
        except GrowthError:
            return CharacterBreakthroughPreview(
                realm_id=realm_id,
                realm_name=realm.name,
                level=level,
                maximum_level=realm.maximum_level,
                reason="已至当前修行尽头",
            )
        records = [
            dict(record)
            for record in _state_records(character.get("突破记录"), "人物.突破记录")
        ]
        if any(record.get("目标境界") == next_realm.realm_id for record in records):
            return CharacterBreakthroughPreview(
                realm_id=realm_id,
                realm_name=realm.name,
                level=level,
                maximum_level=realm.maximum_level,
                next_realm_id=next_realm.realm_id,
                next_realm_name=next_realm.name,
                reason="该境界已经完成突破",
            )
        return CharacterBreakthroughPreview(
            realm_id=realm_id,
            realm_name=realm.name,
            level=level,
            maximum_level=realm.maximum_level,
            next_realm_id=next_realm.realm_id,
            next_realm_name=next_realm.name,
            can_breakthrough=True,
        )

    async def plan_breakthrough(
        self,
        game_user_id: str,
        *,
        medicine_id: str = "",
        permanent_attribute_ratio: float = 0.0,
        permanent_attribute_minimum: int = 1,
        permanent_attribute_multiplier: float = 1.0,
    ) -> CharacterBreakthroughPlan:
        """结算人物境界、可选丹药永久属性和积压经验。"""

        self._require_initialized()
        normalized_user_id = _required_user_id(game_user_id)
        snapshot = await self._database.get(
            StateAddress(normalized_user_id, "character", "main")
        )
        if snapshot is None:
            raise CharacterNotFoundError("尚未创建人物")
        character = dict(_state_mapping(snapshot.value, "character/main"))
        current_realm_id = _state_text(character.get("境界"), "人物.境界")
        current_realm = self._growth.realm(current_realm_id)
        level_before = _state_positive_int(character.get("等级"), "人物.等级")
        if level_before != current_realm.maximum_level:
            raise CharacterCultivationError(
                f"达到{current_realm .maximum_level }级后才能突破{current_realm .name }",
                reason="未满级",
            )
        if not current_realm.next_realm_id:
            raise CharacterCultivationError("已至当前修行尽头", reason="最高境界")
        next_realm = self._growth.next_realm(current_realm_id)
        if not isinstance(medicine_id, str):
            raise CharacterCultivationError("突破丹编号必须是文本")
        medicine_id = medicine_id.strip()
        try:
            permanent = breakthrough_medicine(
                self._data, medicine_id, next_realm.realm_id, CharacterCultivationError,
            )[1] if medicine_id else {}
        except CharacterCultivationError as exc:
            raise CharacterCultivationError(str(exc), reason="丹药不符") from exc
        if (
            isinstance(permanent_attribute_ratio, bool)
            or not isinstance(permanent_attribute_ratio, (int, float))
            or permanent_attribute_ratio < 0
        ):
            raise CharacterCultivationError("突破永久属性倍率不能为负数")
        if type(permanent_attribute_minimum) is not int or permanent_attribute_minimum < 1:
            raise CharacterCultivationError("突破永久属性最低增量必须为正整数")
        if permanent and permanent_attribute_ratio:
            permanent = {
                key: value + max(permanent_attribute_minimum, math.ceil(float(value) * permanent_attribute_ratio))
                for key, value in permanent.items()
            }
        if permanent and permanent_attribute_multiplier != 1.0:
            permanent = {
                key: float(value) * permanent_attribute_multiplier
                for key, value in permanent.items()
            }
        records = [
            dict(record)
            for record in _state_records(character.get("突破记录"), "人物.突破记录")
        ]
        if any(record.get("目标境界") == next_realm.realm_id for record in records):
            raise CharacterCultivationError("该境界已经完成突破", reason="已经突破")
        attributes = _add_numbers(
            _state_mapping(character.get("属性"), "人物.属性"), permanent
        )
        advance = self._growth.advance_breakthrough(
            level=level_before,
            experience=_state_nonnegative_int(character.get("经验"), "人物.经验"),
            realm_id=next_realm.realm_id,
        )
        attributes = _add_numbers(
            attributes,
            self._growth.cultivator_attribute_growth(advance.levels_gained),
        )
        records.append(
            {
                "目标境界": next_realm.realm_id,
                "突破丹": medicine_id,
                "补正来源丹药": None,
            }
        )
        character.update(
            {
                "境界": next_realm.realm_id,
                "等级": advance.level_after,
                "经验": advance.experience_after,
                "属性": attributes,
                "突破记录": records,
            }
        )
        return CharacterBreakthroughPlan(
            current_realm_id,
            next_realm.realm_id,
            next_realm.name,
            medicine_id,
            tuple(sorted(permanent.items())),
            StateMutation(
                normalized_user_id,
                "character",
                "main",
                character,
                snapshot.version,
            ),
        )

    async def plan_weapon_batch(
        self, game_user_id: str, rows: Sequence[tuple[str, str, int]],
    ) -> WeaponBatchPlan:
        """按实例生成新增武器操作。"""

        owner = _required_user_id(game_user_id)
        slot = await self._weapon_slot(owner)
        count = await self._database.count_weapon_instances(owner)
        operations = self._new_weapon_instances(owner, rows)
        # 同步武器库版本，购买回执的总数与转赠保留数量均由该版本约束。
        slot_change = StateMutation(owner, "weapon_slot", "main", slot.value, slot.version)
        return WeaponBatchPlan(tuple(op.state_key for op in operations),
                               (*operations, slot_change), count + len(operations))

    def _new_weapon_instances(
        self, owner: str, rows: Sequence[tuple[str, str, int]],
    ) -> tuple[StateMutation, ...]:
        operations = []
        for content_id, stage, level in rows:
            weapon = self._data.entity("武器", str(content_id or "").strip())
            stage_name = self._forging.stage_by_name(stage).name
            if isinstance(level, bool) or not isinstance(level, int) or level < 1:
                raise CharacterStateError("武器实例等级必须是正整数")
            uid = f"weapon-{uuid.uuid4().hex[:16]}"
            value = {
                "编号": strict_text(weapon.get("编号"), "武器.编号"),
                "等级": level,
                "经验": 0,
                "器阶": stage_name,
                "器律": [],
            }
            operations.append(StateMutation(owner, "weapon_instance", uid, value, 0))
        return tuple(operations)

    async def plan_weapon_purchase(
        self, game_user_id: str, *, content_id: str, stage: str = "凡器"
    ) -> WeaponPurchasePlan:
        plan = await self.plan_weapon_batch(game_user_id, ((content_id, stage, 1),))
        return WeaponPurchasePlan(plan.uids[0], plan.operations, plan.count)

    def _weapon_instance_view(self, snapshot: StateSnapshot) -> dict[str, object]:
        value = dict(snapshot.value)
        uid = snapshot.address.state_key
        if not value.get("名称"):
            value["名称"] = self._data.entity("武器", value["编号"])["名称"]
        return {**value, "唯一编号": uid}

    async def weapon_instances(self, game_user_id: str) -> tuple[Mapping[str, object], ...]:
        owner = _required_user_id(game_user_id)
        await self._weapon_slot(owner)
        snapshots = await self._database.list_for_user(owner, state_type="weapon_instance")
        return tuple(self._weapon_instance_view(snapshot) for snapshot in snapshots)

    async def find_weapon_instances(
        self, owner: str, token: str,
    ) -> tuple[Mapping[str, object], ...]:
        snapshots = await self._database.find_weapon_instances(owner, token)
        if snapshots and token.startswith("weapon-"):
            return tuple(self._weapon_instance_view(snapshot) for snapshot in snapshots)
        content_ids = {
            content_id for content_id, definition in self._data.entities("武器").items()
            if str(definition.get("名称") or "") == token
        }
        by_uid = {snapshot.address.state_key: snapshot for snapshot in snapshots}
        for content_id in content_ids:
            for snapshot in await self._database.find_weapon_instances(owner, content_id):
                by_uid[snapshot.address.state_key] = snapshot
        return tuple(self._weapon_instance_view(snapshot) for snapshot in by_uid.values())

    async def _weapon_slot(self, owner: str) -> StateSnapshot:
        slot = await self._database.get(StateAddress(owner, "weapon_slot", "main"))
        if slot is None:
            raise CharacterStateError("人物缺少武器状态")
        return slot

    async def _equipped_weapon_snapshots(self, owner: str) -> tuple[StateSnapshot, StateSnapshot]:
        slot = await self._weapon_slot(owner)
        uid = _state_text(slot.value.get("装备"), "武器.装备")
        weapon = await self._database.get(StateAddress(owner, "weapon_instance", uid))
        if weapon is None:
            raise CharacterStateError("武器装备引用不存在或已经变化")
        return slot, weapon

    async def plan_weapon_equip(
        self, game_user_id: str, *, weapon_uid: str
    ) -> StateMutation:
        """切换装备时只写装备引用。持有校验在同一提交内执行。"""

        owner = _required_user_id(game_user_id)
        uid = strict_text(weapon_uid, "武器.装备")
        slot = await self._weapon_slot(owner)
        if await self._database.get(StateAddress(owner, "weapon_instance", uid)) is None:
            raise CharacterStateError(f"武器实例不存在:{uid}")
        return StateMutation(owner, "weapon_slot", "main", {"装备": uid}, slot.version)

    async def _plan_assembly_weapon(self, owner: str, content_id: str) -> StateMutation:
        slot, equipped = await self._equipped_weapon_snapshots(owner)
        if equipped.value.get("编号") == content_id:
            return _check_weapon_snapshot(slot)
        matches = await self._database.find_weapon_instances(owner, content_id, limit=2)
        if not matches:
            raise CharacterCultivationError(f"未持有武器:{content_id}")
        if len(matches) != 1:
            raise CharacterCultivationError(f"武器 {content_id} 持有多个实例,请先装备所需实例")
        return StateMutation(owner, "weapon_slot", "main",
                             {"装备": matches[0].address.state_key}, slot.version)

    async def plan_weapon_transfer(
        self, from_user: str, to_user: str, *, weapon_uid: str,
    ) -> tuple[StateMutation, ...]:
        """把同一个武器实例及成长转给另一位玩家。"""

        source, target = _required_user_id(from_user), _required_user_id(to_user)
        if source == target:
            raise CharacterStateError("不能把武器转给自己")
        uid = strict_text(weapon_uid, "武器.装备")
        source_slot = await self._weapon_slot(source)
        target_slot = await self._weapon_slot(target)
        instance = await self._database.get(StateAddress(source, "weapon_instance", uid))
        if instance is None:
            raise CharacterStateError(f"武器实例不存在:{uid}")
        equipped = await self._equipment_after_weapon_removal(source, source_slot, uid)
        return (
            StateMutation(source, "weapon_slot", "main", {"装备": equipped}, source_slot.version),
            StateMutation(target, "weapon_slot", "main", target_slot.value, target_slot.version),
            StateMutation(source, "weapon_instance", uid, None, instance.version),
            StateMutation(target, "weapon_instance", uid, instance.value, 0,
                          insert_version=instance.version + 1),
        )

    async def _equipment_after_weapon_removal(self, owner: str, slot: StateSnapshot, uid: str) -> str:
        count = await self._database.count_weapon_instances(owner)
        if count - 1 < self._minimum_retained_weapons:
            raise WeaponRetentionError(self._minimum_retained_weapons)
        equipped = slot.value["装备"]
        if equipped != uid:
            return equipped
        replacement = await self._database.first_weapon_instance(owner, exclude=uid)
        if replacement is None:
            raise WeaponRetentionError(self._minimum_retained_weapons)
        return replacement

    async def plan_weapon_recycle(self, game_user_id: str, weapon_uid: str) -> WeaponRecyclePlan:
        """生成单实例回收计划，当前装备被回收时沿用转赠的替补规则。"""
        self._require_initialized()
        owner = _required_user_id(game_user_id)
        uid = strict_text(weapon_uid, "武器实例编号")
        slot = await self._weapon_slot(owner)
        instance = await self._database.get(StateAddress(owner, "weapon_instance", uid))
        if instance is None:
            raise CharacterCultivationError("你未持有该武器实例.")
        equipped = await self._equipment_after_weapon_removal(owner, slot, uid)
        # 增删实例和切换装备共用槽位版本，提交时核验持有数和装备选择。
        return WeaponRecyclePlan(
            instance,
            StateMutation(owner, "weapon_slot", "main", {"装备": equipped}, slot.version),
            StateMutation(owner, "weapon_instance", uid, None, instance.version),
            equipped if equipped != slot.value["装备"] else "",
        )

    async def plan_weapon_law(
        self, game_user_id: str, *, law_id: str, slot: int
    ) -> CharacterLawPlan:
        """生成玩家武器指定孔位的器律覆炼。"""

        self._require_initialized()
        normalized_user_id = _required_user_id(game_user_id)
        if isinstance(slot, bool) or not isinstance(slot, int) or slot < 1:
            raise CharacterCultivationError("器律孔位必须是正整数")
        law = self._data.entity("器律", str(law_id or "").strip())
        law_name = str(law.get("名称") or "").strip()
        law_stage = str(law.get("器阶") or "").strip()
        weapon_slot, snapshot = await self._equipped_weapon_snapshots(normalized_user_id)
        weapon = dict(snapshot.value)
        stage_name = _state_text(weapon.get("器阶"), "武器.器阶")
        open_slots = self._forging.stage_by_name(stage_name).open_law_slots
        if slot > open_slots:
            raise CharacterCultivationError(f"当前武器只开放{open_slots }个器律孔")
        if not self._forging.law_allowed_stage(stage_name, law_stage):
            raise CharacterCultivationError("该器律的器阶高于当前武器")
        laws = list(_state_law_slots(weapon.get("器律"), "武器.器律"))
        laws.extend([None] * (slot - len(laws)))
        replaced = laws[slot - 1]
        laws[slot - 1] = str(law.get("编号") or law_id)
        weapon["器律"] = laws
        return CharacterLawPlan(
            slot,
            str(law.get("编号") or law_id),
            law_name,
            "" if replaced is None else replaced,
            (
                _check_weapon_snapshot(weapon_slot),
                StateMutation(normalized_user_id, "weapon_instance", snapshot.address.state_key,
                              weapon, snapshot.version),
            ),
            snapshot.address.state_key,
        )

    async def plan_breakthrough_correction(
        self, game_user_id: str, *, source_medicine_id: str
    ) -> CharacterBreakthroughCorrectionPlan:
        """为尚未补正的人物纯突破节点写入一项永久属性。"""

        self._require_initialized()
        normalized_user_id = _required_user_id(game_user_id)
        snapshot = await self._database.get(
            StateAddress(normalized_user_id, "character", "main")
        )
        if snapshot is None:
            raise CharacterNotFoundError("尚未创建人物")
        character = dict(_state_mapping(snapshot.value, "character/main"))
        records = [
            dict(record)
            for record in _state_records(character.get("突破记录"), "人物.突破记录")
        ]
        realm_id = _state_text(character.get("境界"), "人物.境界")
        record = next((row for row in records if row.get("目标境界") == realm_id), None)
        if record is None:
            raise CharacterCultivationError("当前境界没有可补正的突破节点", reason="缺少节点")
        if record.get("补正来源丹药"):
            raise CharacterCultivationError("当前突破节点已经补正", reason="已经补正")
        original_medicine = record.get("突破丹")
        if not isinstance(original_medicine, str):
            raise CharacterCultivationError("突破记录缺少用丹事实")
        original_permanent = breakthrough_medicine(
            self._data, original_medicine, realm_id, CharacterCultivationError
        )[1] if original_medicine else {}
        if original_permanent:
            raise CharacterCultivationError("只有纯突破节点可以补正", reason="非纯突破")
        try:
            _, permanent = breakthrough_medicine(
                self._data, source_medicine_id, realm_id, CharacterCultivationError,
            )
        except CharacterCultivationError as exc:
            raise CharacterCultivationError(str(exc), reason="来源不符") from exc
        if len(permanent) != 1:
            raise CharacterCultivationError("补正丹必须只提供一项永久属性", reason="来源不符")
        attributes = _add_numbers(
            _state_mapping(character.get("属性"), "人物.属性"), permanent
        )
        record["补正来源丹药"] = str(source_medicine_id).strip()
        character["属性"] = attributes
        character["突破记录"] = records
        return CharacterBreakthroughCorrectionPlan(
            realm_id,
            str(source_medicine_id).strip(),
            tuple((str(key), value) for key, value in permanent.items()),
            StateMutation(
                normalized_user_id, "character", "main", character, snapshot.version
            ),
        )

    async def plan_gender_change(self, game_user_id: str) -> CharacterGenderPlan:
        """只把玩家性别切换到另一项正式性别。"""

        self._require_initialized()
        normalized_user_id = _required_user_id(game_user_id)
        snapshot = await self._database.get(
            StateAddress(normalized_user_id, "character", "main")
        )
        if snapshot is None:
            raise CharacterNotFoundError("尚未创建人物")
        character = dict(_state_mapping(snapshot.value, "character/main"))
        before = _state_text(character.get("性别"), "人物.性别")
        choices = tuple(value for value in self._gender_values if value != before)
        if len(choices) != 1:
            raise CharacterCultivationError("当前性别定义不支持两仪易形")
        character["性别"] = choices[0]
        # 性别改变必须同步 DNA 的 G6 奇偶，不能留下旧性别的血脉位。
        dna_guard = await self._bloodline_service().dna_guard(normalized_user_id, before)
        dna = dna_guard.value["DNA"]
        slot = int(dna[-2:]) ^ 1
        dna_operation = StateMutation(normalized_user_id, dna_guard.state_type, dna_guard.state_key,
            {"DNA": dna[:10] + f"{slot:02d}"}, dna_guard.expected_version)
        return CharacterGenderPlan(
            before,
            choices[0],
            StateMutation(
                normalized_user_id, "character", "main", character, snapshot.version
            ),
            dna_operation,
        )

    async def _growth_snapshots(
        self, game_user_id: str
    ) -> tuple[StateSnapshot, StateSnapshot, StateSnapshot]:
        character = await self._database.get(StateAddress(game_user_id, "character", "main"))
        if character is None:
            raise CharacterNotFoundError("尚未创建人物")
        slot, weapon = await self._equipped_weapon_snapshots(game_user_id)
        return character, slot, weapon

    def _validate_static_rules(self) -> None:
        creation = require_mapping(self._role_rule.get("创建"), "人物.json.创建")
        name_rule = require_mapping(creation.get("姓名"), "人物.json.创建.姓名")
        minimum = positive_int(name_rule.get("最短长度"), "姓名最短长度")
        maximum = positive_int(name_rule.get("最长长度"), "姓名最长长度")
        if minimum > maximum:
            raise JsonDataError("人物.json.创建.姓名长度范围无效")
        pattern = str(name_rule.get("匹配") or "")
        if not pattern:
            raise JsonDataError("人物.json.创建.姓名缺少匹配规则")
        try:
            re.compile(pattern)
        except re.error as exc:
            raise JsonDataError("人物.json.创建.姓名匹配规则无效") from exc
        self._data.entity("境界", str(creation.get("初始境界") or ""))
        require_mapping(creation.get("初始出生地"), "人物.json.创建.初始出生地")
        self._data.entity(
            "武器", strict_text(creation.get("初始武器"), "人物.json.创建.初始武器")
        )
        _initial_items(self._role_rule)
        for dataset, item_id, grade, _ in _initial_items(self._role_rule):
            self._data.entity(dataset, item_id)
            if grade not in self._grade_values:
                raise JsonDataError(f"人物初始物品使用未知品级:{item_id } -> {grade }")
        if not self._attributes:
            raise JsonDataError("战斗定义.属性不能为空")
        if not self._base_attributes:
            raise JsonDataError("人物.json.基础属性不能为空")
        unknown = [
            name for name in self._base_attributes if name not in self._attributes
        ]
        if unknown:
            raise JsonDataError(
                "人物.json.基础属性含战斗定义里没有的属性:" + ",".join(unknown)
            )

    def _cultivation_profile(
        self, cultivation: Mapping[str, object]
    ) -> tuple[tuple[tuple[str, int], ...], tuple[EquippedContent, ...]]:
        slot_counts: list[tuple[str, int]] = []
        equipped: list[EquippedContent] = []
        for category in self._data.build_card_sections():
            raw_slots = cultivation.get(category)
            if not isinstance(raw_slots, Sequence) or isinstance(
                raw_slots, (str, bytes)
            ):
                raise CharacterStateError(f"修行槽.{category }必须是数组")
            slot_counts.append((category, len(raw_slots)))
            for slot, raw in enumerate(raw_slots, start=1):
                if raw is None:
                    continue
                entry = _state_mapping(raw, f"修行槽.{category }[{slot }]")
                content_id = _state_text(
                    entry.get("编号"), f"修行槽.{category }[{slot }].编号"
                )
                grade = _state_text(
                    entry.get("品级"), f"修行槽.{category }[{slot }].品级"
                )
                name = _state_text(
                    self._data.entity(category, content_id).get("名称"),
                    f"{category } {content_id }.名称",
                )
                equipped.append(
                    EquippedContent(
                        category,
                        slot,
                        content_id,
                        name,
                        grade,
                        self._asset.grade(grade).name,
                    )
                )
        return tuple(slot_counts), tuple(equipped)

    def _weapon_profile(self, uid: str, weapon: Mapping[str, object]) -> WeaponProfile:
        level = _state_positive_int(weapon.get("等级"), "武器.等级")
        stored_stage = _state_text(weapon.get("器阶"), "武器.器阶")
        stage = self._forging.stage_by_name(stored_stage)
        open_slots = stage.open_law_slots
        raw_laws = weapon.get("器律")
        if not isinstance(raw_laws, Sequence) or isinstance(raw_laws, (str, bytes)):
            raise CharacterStateError("武器.器律必须是编号数组")
        if len(raw_laws) > open_slots:
            raise CharacterStateError("武器已装器律超过当前开放孔数")
        equipped_laws: list[EquippedContent] = []
        for slot, raw in enumerate(raw_laws, start=1):
            if raw is None:
                continue
            content_id = _state_text(raw, f"武器.器律[{slot }]")
            law = self._data.entity("器律", content_id)
            if not self._forging.law_allowed_stage(stage.name, str(law["器阶"])):
                raise CharacterStateError("武器已装器律高于当前器阶")
            name = _state_text(
                law.get("名称"),
                f"器律 {content_id }.名称",
            )
            equipped_laws.append(EquippedContent("器律", slot, content_id, name))
        content_id = _state_text(weapon.get("编号"), "武器.编号")
        definition = self._data.entity("武器", content_id)
        bingshi = require_mapping(definition.get("兵势"), f"武器 {content_id }.兵势")
        return WeaponProfile(
            name=_state_text(weapon.get("名称", definition.get("名称")), "武器.名称"),
            level=level,
            experience=_state_nonnegative_int(weapon.get("经验"), "武器.经验"),
            stage=stage.name,
            open_law_slots=open_slots,
            equipped_laws=tuple(equipped_laws),
            content_id=content_id,
            uid=uid,
            bingshi=bingshi,
        )

    def _validate_command(self, command: CharacterCreateCommand) -> None:
        if not command.game_user_id.strip() or not command.request_id.strip():
            raise CharacterInputError("身份和请求编号不能为空")
        if not command.birth_xy or len(command.birth_xy) != 2:
            raise CharacterInputError("出生地坐标无效")
        name = command.name.strip()
        if name != command.name:
            raise CharacterInputError("姓名不能带首尾空白", reason="姓名空白")
        creation = require_mapping(self._role_rule.get("创建"), "人物.json.创建")
        name_rule = require_mapping(creation.get("姓名"), "人物.json.创建.姓名")
        minimum = int(name_rule["最短长度"])
        maximum = int(name_rule["最长长度"])
        if not minimum <= len(name) <= maximum:
            raise CharacterInputError(
                f"姓名长度必须在 {minimum } 到 {maximum } 个字符之间",
                reason="姓名长度", name_limits=(minimum, maximum),
            )
        if name.startswith("·") or name.endswith("·") or name.count("·") > 1:
            raise CharacterInputError("姓名里的[·]只能有一个,且不能在首尾", reason="姓名间隔符")
        pattern = str(name_rule["匹配"])
        if re.fullmatch(pattern, name) is None:
            raise CharacterInputError("姓名只能使用中文,字母或数字", reason="姓名字符")
            # 名字不许"长得像指称"：像了就会和编号撞车（查看 100005 到底是人还是丹药）。
            # 编号是 6 位（项目规范：2 位前缀 + 4 位流水），所以名字里出现 6 位以上连续数字即算 id 化；
            # 中文数字混排（如"晓楠3号"）不算。
        name_id_width = 6
        if name.isdigit() or re.search(rf"\d{{{name_id_width },}}", name):
            raise CharacterInputError("姓名不能写成编号或物品指称的样子", reason="姓名似编号")
            # 再让唯一解析口兜一层：能解析成指称、且带品级/灵宝/扩展位的名字同样拒掉。
        try:
            parsed = parse_item_ref(name)
        except ItemRefError:
            parsed = None
        if parsed is not None and (parsed.grade or parsed.treasure or parsed.extra):
            raise CharacterInputError("姓名不能写成编号或物品指称的样子", reason="姓名似编号")
        if command.gender not in self._gender_values:
            choices = "或".join(self._gender_values)
            raise CharacterInputError(f"性别只能填写{choices }", reason="性别无效")
        if command.race and command.race not in self._races:
            raise CharacterInputError(f"种族只能填写登记的种族:{command .race }", reason="种族无效")

    def _character_state(
        self, command: CharacterCreateCommand, realm_id: str
    ) -> dict[str, object]:
        base = require_mapping(self._role_rule.get("基础属性"), "人物.json.基础属性")
        attributes: dict[str, object] = {
            name: require_mapping(raw, f"属性.{name }").get("默认值")
            for name, raw in self._attributes.items()
        }
        attributes.update(base)
        blood = number(attributes.get("血气上限"), "血气上限", preserve=True)
        spirit = number(attributes.get("精神上限"), "精神上限", preserve=True)
        soul = number(attributes.get("神魂上限"), "神魂上限", preserve=True)
        source = random.Random(f"人物五行:{command .game_user_id }")
        five_elements = generate_five_elements(self._five_element_rules, source)
        from datetime import datetime, timezone

        return {
            "姓名": command.name,
            "修行日数": 0,
            "最近修行日": "",
            #: 诞生记录身份事实；年龄只读取累计修行日数。
            "诞生": datetime.now(timezone.utc).isoformat(),
            "性别": command.gender,
            "种族": command.race or self._initial_race,
            "角色类型": str(self._role_rule.get("角色类型") or "修士"),
            "境界": realm_id,
            "等级": positive_int(self._role_rule.get("等级"), "人物初始等级"),
            "经验": int(self._role_rule.get("经验") or 0),
            "宗门贡献": 0,
            "属性": attributes,
            "五行根性": five_elements,
            "资源": {"血气": blood, "精神": spirit, "神魂": soul},
            "自动用药": self._medicine_default,
            "待战战丹": self._role_rule.get("待战战丹"),
            "突破记录": [],
        }

    def _cultivation_state(self) -> dict[str, object]:
        slots = require_mapping(self._role_rule.get("修行槽位"), "人物.json.修行槽位")
        return {
            category: [None] * positive_int(slots.get(category), f"{category }槽位")
            for category in self._data.build_card_sections()
        }

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("角色核心微服务尚未初始化")


def _state_mapping(value: object, label: str) -> Mapping[str, object]:
    return require_mapping(value, label, error=CharacterStateError)


def _check_weapon_snapshot(snapshot: StateSnapshot) -> StateMutation:
    address = snapshot.address
    return StateMutation(address.game_user_id, address.state_type, address.state_key,
                         snapshot.value, snapshot.version, check_only=True)


def _clamp_life_resources(
    resources: Mapping[str, float],
    attributes: Mapping[str, float],
    caps: Mapping[str, str],
    base_resources: Sequence[str],
) -> dict[str, float]:
    """寿元将尽后属性上限下降，基础资源不能高于新上限。

    资源到上限属性的对应关系来自 `资源.json` 的 `上限属性`，参与钳制的只有
    `基础资源`（护盾不是基础资源，护盾上限还是血气上限的百分比，所以不钳制）。
    """

    result = dict(resources)
    for resource in base_resources:
        attribute = caps[resource]
        if resource not in result or attribute not in attributes:
            continue
        result[resource] = min(
            float(result[resource]), float(attributes[attribute])
        )
    return result


def _clamp_age(lifetime: int, lifespan: int) -> tuple[int, bool]:
    """把「一生累计岁数」钳进「寿元上限」——**边界只在这里处理**。

    两个方向都要自洽：
    · 累计 ≥ 上限（努力不够，或上限被换种族/换境界压低）：年龄 = 上限，标志为「已满」；
    · 上限 ≥ 累计（换到长寿种族、突破抬高上限）：**把之前被上限盖住的年岁放回来**，年龄 = 累计。

    所以「超过上限」永远不表现为越界数字，而是表现为「年龄 = 上限」；上限一变，年龄自动重算。
    """

    if lifespan <= 0:
        return 0, True
    return min(lifetime, lifespan), lifetime >= lifespan


def _state_text(value: object, label: str) -> str:
    return strict_text(value, label, error=CharacterStateError)


def _state_positive_int(value: object, label: str) -> int:
    return positive_int(value, label, error=CharacterStateError)


def _state_nonnegative_int(value: object, label: str) -> int:
    return nonnegative_int(value, label, error=CharacterStateError)


def _nonnegative_request_int(value: object, label: str) -> int:
    return nonnegative_int(value, label, error=CharacterCultivationError)


def _request_int(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise CharacterCultivationError(f"{label }必须是整数")
    return value


def _required_user_id(value: object) -> str:
    result = str(value or "").strip()
    if not result:
        raise CharacterCultivationError("user_id不能为空")
    return result


def _state_slots(value: object, category: str) -> tuple[object | None, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise CharacterStateError(f"修行槽.{category }必须是数组")
    return tuple(value)


def _state_law_slots(value: object, label: str) -> tuple[str | None, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise CharacterStateError(f"{label }必须是数组")
    result: list[str | None] = []
    for index, raw in enumerate(value, start=1):
        result.append(None if raw is None else _state_text(raw, f"{label }[{index }]"))
    return tuple(result)


def _state_records(value: object, label: str) -> tuple[Mapping[str, object], ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise CharacterStateError(f"{label }必须是数组")
    return tuple(_state_mapping(raw, f"{label }[]") for raw in value)


def _add_numbers(
    source: Mapping[str, object], additions: Mapping[str, int | float]
) -> dict[str, int | float]:
    result: dict[str, int | float] = {}
    for name, raw in source.items():
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise CharacterStateError(f"属性.{name }必须是数值")
        result[str(name)] = raw
    for name, raw in additions.items():
        before = result.get(str(name), 0)
        value = float(before) + float(raw)
        result[str(name)] = int(value) if value.is_integer() else round(value, 4)
    return result


def _subtract_numbers(
    source: Mapping[str, object], subtractions: Mapping[str, int | float]
) -> dict[str, int | float]:
    """从生效属性里扣掉一份来源；结果不落到负数。"""

    result: dict[str, int | float] = {
        str(name): raw
        for name, raw in source.items()
        if isinstance(raw, (int, float)) and not isinstance(raw, bool)
    }
    for name, raw in subtractions.items():
        before = float(result.get(str(name), 0.0))
        value = max(0.0, before - float(raw))
        result[str(name)] = int(value) if value.is_integer() else round(value, 4)
    return result


def _state_bool(value: object, label: str) -> bool:
    return boolean(value, label, error=CharacterStateError)


def _user_ids(values: tuple[str, ...]) -> tuple[str, ...]:
    normalized = tuple(str(value or "").strip() for value in values)
    if any(not value for value in normalized):
        raise ValueError("user_id不能为空")
    if normalized != values:
        raise ValueError("user_id不能带首尾空白")
    if len(normalized) != len(set(normalized)):
        raise ValueError("user_id不能重复")
    return normalized


def _state_numbers(value: object, label: str) -> tuple[tuple[str, int | float], ...]:
    fields = _state_mapping(value, label)
    result: list[tuple[str, int | float]] = []
    for name, raw in fields.items():
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise CharacterStateError(f"{label }.{name }必须是数值")
        result.append((str(name), raw))
    return tuple(result)


def _realm_order(lower_level: object) -> int:
    """境界序号：每境界五级，用现成的等级下限推，不新增字段（1~20）。"""

    return (positive_int(lower_level, "境界.等级下限") - 1) // 5 + 1


def _state_redeemed(value: object) -> tuple[str, ...]:
    """已兑换事件清单：每次成功记录一个六位编号，同编号出现次数即领取次数。"""

    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise CharacterStateError("人物.已兑换码必须是编号清单")
    items = tuple(str(item) for item in value)
    for item in items:
        if len(item) != 6 or not item.isdigit():
            raise CharacterStateError("人物.已兑换码每一项都必须是六位数字")
    return items


def _inventory_summary(
    states: Mapping[tuple[str, str], Mapping[str, object]],
) -> InventorySummary:
    quantities = tuple(
        _state_positive_int(value.get("数量"), f"背包.{state_key }.数量")
        for (state_type, state_key), value in states.items()
        if state_type == "inventory"
    )
    return InventorySummary(len(quantities), sum(quantities))


def _strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return ()
    return tuple(str(item).strip() for item in value if str(item).strip())


def _initial_items(
    role_rule: Mapping[str, object],
) -> tuple[tuple[str, str, str, int], ...]:
    """人物初始物品，每项形如 `(数据集, 编号, 品级, 数量)`。

    数据集由**数据自己声明**：初始物品可以来自任何数据集（现在是丹药），Python 不猜。
    校验与创建共用这一处解析。
    """

    raw_items = role_rule.get("初始物品")
    if not isinstance(raw_items, Sequence) or isinstance(raw_items, (str, bytes)):
        raise JsonDataError("人物.json.初始物品必须是字典列表")
    result: list[tuple[str, str, str, int]] = []
    for index, raw in enumerate(raw_items):
        entry = require_mapping(raw, f"人物.json.初始物品[{index }]")
        dataset = str(entry.get("数据集") or "").strip()
        item_id = str(entry.get("编号") or "").strip()
        grade = str(entry.get("品级") or "").strip()
        quantity = entry.get("数量")
        if (
            not dataset
            or not item_id
            or not grade
            or isinstance(quantity, bool)
            or not isinstance(quantity, int)
            or quantity < 1
        ):
            raise JsonDataError(f"人物.json.初始物品[{index }]字段无效")
        result.append((dataset, item_id, grade, quantity))
    if len({(dataset, item_id, grade) for dataset, item_id, grade, _ in result}) != len(
        result
    ):
        raise JsonDataError("人物.json.初始物品不能重复同一数据集,编号和品级")
    return tuple(result)


def _in_range(value: int, lower: object, upper: object) -> bool:
    return (
        isinstance(lower, int)
        and not isinstance(lower, bool)
        and isinstance(upper, int)
        and not isinstance(upper, bool)
        and lower <= value <= upper
    )


__all__ = ["CharacterService"]
