"""解释世界敌人定义并生成完整、可复现的战斗实例。"""

from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import replace
from types import MappingProxyType

from plugins.xiuxian.game.core.asset import AssetService
from plugins.xiuxian.game.core.bloodline import random_dna
from plugins.xiuxian.game.core.combat import (
    CombatantSpec, CombatBuildRef, base_attribute_names, generate_five_elements,
    growth_attribute_names, prepare_weapon_momentum,
)
from plugins.xiuxian.game.core.combat import CombatLoadout, SlotRef
from plugins.xiuxian.game.core.combat import StandingBaseSources
from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    number,
    require_mapping,
    positive_int,
)
from plugins.xiuxian.game.core.bloodline import BloodlineService
from plugins.xiuxian.game.core.forging import ForgingService
from plugins.xiuxian.game.core.growth import GrowthService
from plugins.xiuxian.game.core.pool import PoolService, inverse_weighted_sample
from plugins.xiuxian.game.core.data import sequence, strict_text

from .contracts import EnemyDrop, EnemyGroup, EnemyInstance, EnemyReward, EnemyStatus


class EnemyService:
    """拥有敌人 JSON 的解释权，不持有运行中的敌人状态。"""

    def __init__(
        self,
        data: JsonDataService,
        pool: PoolService,
        growth: GrowthService,
        asset: AssetService,
        forging: ForgingService,
        bloodline: BloodlineService,
    ) -> None:
        self._data = data
        self._pool = pool
        self._growth = growth
        self._asset = asset
        self._forging = forging
        self._bloodline = bloodline
        self._initialized = False
        self._definitions: Mapping[str, Mapping[str, object]] = MappingProxyType({})
        self._definitions_by_section: dict[str, Mapping[str, Mapping[str, object]]] = {}
        self._role_rules: Mapping[str, Mapping[str, object]] = MappingProxyType({})
        self._attribute_definitions: Mapping[str, Mapping[str, object]] = (
            MappingProxyType({})
        )
        self._genders: tuple[str, ...] = ()
        self._five_element_rules: Mapping[str, object] = {}
        self._builds: Mapping[str, Mapping[str, object]] = MappingProxyType({})
        self._races: Mapping[str, Mapping[str, object]] = MappingProxyType({})

    def initialize(self) -> EnemyStatus:
        if self._initialized:
            raise RuntimeError("敌人核心已经初始化")
        role_rules = self._data.dataset("角色规则")
        self._five_element_rules = require_mapping(
            self._data.dataset("战斗规则").get("五行"), "战斗/规则/五行.json"
        )
        self._role_rules = MappingProxyType(
            {
                name: require_mapping(role_rules.get(name), f"角色规则.{name }")
                for name in ("敌方修士", "灵兽")
            }
        )
        character_rule = require_mapping(role_rules.get("人物"), "角色规则.人物")
        self._base_attributes = base_attribute_names(character_rule)
        self._growth_attributes = growth_attribute_names(
            character_rule,
            require_mapping(role_rules.get("修士修炼"), "角色规则.修士修炼"),
        )
        self._attribute_definitions = MappingProxyType(
            {
                str(name): require_mapping(raw, f"属性.{name }")
                for name, raw in require_mapping(
                    self._data.dataset("战斗字段定义").get("属性"), "战斗定义.属性"
                ).items()
            }
        )
        if not self._forging.status().initialized:
            raise RuntimeError("炼器核心必须先于敌人核心启动")
        weapon_rule = require_mapping(self._role_rules["敌方修士"].get("武器"), "敌方修士.武器")
        self._weapon_level = positive_int(weapon_rule.get("等级"), "敌方修士.武器.等级")
        if self._weapon_level > self._forging.status().weapon_maximum_level:
            raise JsonDataError("敌方修士武器等级超过武器上限")
        self._weapon_stage = self._forging.weapon_stage(self._weapon_level)
        self._laws_per_stage = positive_int(
            weapon_rule.get("每器阶器律数"), "敌方修士.武器.每器阶器律数"
        )
        self._build_drop_percent = _drop_percent(
            self._role_rules["敌方修士"].get("构筑掉落概率百分数"),
            "敌方修士.构筑掉落概率百分数",
        )
        # 阶梯分别声明构筑掉落品级与武器掉落器阶。
        for tier_raw in sequence(self._role_rules["敌方修士"].get("阶梯"), "敌方修士.阶梯"):
            tier = require_mapping(tier_raw, "敌方修士.阶梯[]")
            self._asset.grade(
                strict_text(tier.get("构筑掉落品级"), "敌方修士.阶梯.构筑掉落品级")
            )
            self._forging.stage_by_name(
                strict_text(tier.get("武器掉落器阶"), "敌方修士.阶梯.武器掉落器阶")
            )
        # 校验阶梯的兽宝品级（兽宝掉落品级 = 阶级）
        for tier_raw in sequence(self._role_rules["灵兽"].get("阶梯"), "灵兽.阶梯"):
            tier = require_mapping(tier_raw, "灵兽.阶梯[]")
            self._asset.grade(
                strict_text(tier.get("兽宝掉落品级"), "灵兽.阶梯.兽宝掉落品级")
            )
        # 器律池不再由敌方规则另抄：取器阶表 `有器律` 的阶（凡器不参与）。
        law_ids = self._data.pool_members(self._forging.law_stages(), "器律")
        self._law_candidates = {}
        for stage in self._forging.stages():
            if not stage.open_law_slots or not self._forging.law_allowed_stage(self._weapon_stage.name, stage.name):
                continue
            candidates = tuple(content_id for content_id in law_ids
                               if self._data.entity("器律", content_id).get("器阶") == stage.name)
            if len(candidates) < self._laws_per_stage:
                raise JsonDataError(f"敌方修士器律池缺少足量的{stage.name}器律")
            self._law_candidates[stage.name] = candidates
        if len(self._law_candidates) * self._laws_per_stage > self._weapon_stage.open_law_slots:
            raise JsonDataError("敌方修士器律数量超过武器孔位")
        gender = require_mapping(self._data.dataset("角色定义").get("性别"), "性别")
        self._genders = _require_texts(gender.get("取值"), "性别.取值")
        self._build_categories = self._data.build_card_sections()
        self._builds = self._load_builds()
        self._races = MappingProxyType(self._load_races())
        for section in ("敌人",):
            try:
                entities = self._data.entities(section)
            except JsonDataError:
                entities = {}
            definitions = {
                name: require_mapping(raw, f"{section }.{name }")
                for name, raw in entities.items()
            }
            for name, raw in definitions.items():
                self._validate_definition(name, raw)
            self._definitions_by_section[section] = MappingProxyType(definitions)
        self._definitions = self._definitions_by_section["敌人"]
        self._initialized = True
        return self.status()

    def _load_races(self) -> dict[str, Mapping[str, object]]:
        """种族登记表：只查名称与重名。"""

        entries = self._data.entities("种族")
        result: dict[str, Mapping[str, object]] = {}
        for race_id, raw in entries.items():
            where = f"种族[{race_id }]"
            entry = require_mapping(raw, where)
            name = strict_text(entry.get("名称"), f"{where }.名称")
            if name in result:
                raise JsonDataError(f"{where }.种族重名:{name }")
            result[name] = entry
        return result

    def _load_builds(self) -> Mapping[str, Mapping[str, object]]:
        """构筑模板：只校验三类编号，不假定六槽；槽位由实体声明。"""

        builds: dict[str, Mapping[str, object]] = {}
        for build_id, raw in self._data.entities("构筑").items():
            template = require_mapping(raw, f"构筑.{build_id }")
            for category in self._build_categories:
                ids = _require_texts(
                    template.get(category), f"构筑.{build_id }.{category }"
                )
                if len(ids) != len(set(ids)):
                    raise JsonDataError(f"构筑.{build_id }.{category } 存在重复编号")
            builds[str(build_id)] = template
        if not builds:
            raise JsonDataError("构筑模板不能为空")
        return MappingProxyType(builds)

    def races(self) -> Mapping[str, Mapping[str, object]]:
        """种族登记表（只读）。"""

        self._require_initialized()
        return self._races

    def status(self) -> EnemyStatus:
        return EnemyStatus(self._initialized, len(self._definitions))

    def generate(
        self,
        *,
        pool_names: tuple[str, ...],
        count: int,
        seed: int,
        instance_prefix: str,
        level_range: tuple[int, int] | None = None,
        required_tier: str | None = None,
    ) -> tuple[EnemyInstance, ...]:
        return self.generate_category(
            section="敌人",
            pool_names=pool_names,
            count=count,
            seed=seed,
            instance_prefix=instance_prefix,
            level_range=level_range,
            required_tier=required_tier,
        )

    def generate_category(
        self,
        *,
        section: str,
        pool_names: tuple[str, ...],
        count: int,
        seed: int,
        instance_prefix: str,
        required_tier: str | None = None,
        level_range: tuple[int, int] | None = None,
    ) -> tuple[EnemyInstance, ...]:
        self._require_initialized()
        definitions = self._definitions_by_section.get(str(section))
        if definitions is None:
            raise JsonDataError(f"未登记敌方内容类别:{section }")
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            raise ValueError("敌人数量必须是正整数")
        source = random.Random(seed)
        candidates = list(self._data.pool_members(pool_names, section))
        if required_tier is not None:
            required_tier = strict_text(required_tier, "敌方阶梯")
            candidates = [
                item
                for item in candidates
                if self._definition_hits_tier(definitions[item], required_tier)
            ]
            if not candidates:
                raise JsonDataError(f"{section }池没有符合阶梯的实体:{required_tier }")
        if not candidates:
            raise JsonDataError("地点敌人池不能为空")
        weights = tuple(
            positive_int(definitions[item].get("权重"), f"{item }.权重")
            for item in candidates
        )
        # 先按公共逆权重无放回抽取；候选全部耗尽才放回补足。
        unique_count = min(count, len(candidates))
        selected = inverse_weighted_sample(
            source, candidates, weights, count=unique_count, replace=False,
        )
        if count > unique_count:
            selected += inverse_weighted_sample(
                source, candidates, weights, count=count - unique_count, replace=True,
            )
        return tuple(
            self._instance(
                name,
                source,
                instance_id=f"{instance_prefix }:{index }",
                definitions=definitions,
                required_tier=required_tier,
                level_range=level_range,
            )
            for index, name in enumerate(selected, start=1)
        )

    def generate_groups(
        self,
        *,
        pool_names: tuple[str, ...],
        group_count: int,
        unit_count_range: tuple[int, int],
        seed: int,
        instance_prefix: str,
        level_range: tuple[int, int] | None = None,
        required_tier: str | None = None,
    ) -> tuple[EnemyGroup, ...]:
        """按组独立抽取；每组独立决定数量、成员、等级和奖励。"""

        if (
            isinstance(group_count, bool)
            or not isinstance(group_count, int)
            or group_count < 1
        ):
            raise ValueError("敌方编组数量必须是正整数")
        low, high = unit_count_range
        if low < 1 or high < low:
            raise ValueError("敌方编组人数范围无效")
        source = random.Random(seed)
        groups: list[EnemyGroup] = []
        for index in range(1, group_count + 1):
            combat_group_id = f"{instance_prefix }:组{index :02d}"
            members = self.generate(
                pool_names=pool_names,
                count=source.randint(low, high),
                seed=source.getrandbits(64),
                instance_prefix=combat_group_id,
                level_range=level_range,
                required_tier=required_tier,
            )
            grouped = tuple(
                EnemyInstance(
                    item.name,
                    replace(item.combatant, combat_group_id=combat_group_id),
                    item.reward,
                )
                for item in members
            )
            groups.append(
                EnemyGroup(
                    combat_group_id=combat_group_id,
                    combatants=grouped,
                    primary_ids=tuple(item.combatant.id for item in grouped),
                )
            )
        return tuple(groups)

    # 敌人是临时战斗快照，不写玩家存档；
    # 但常驻基础、 CombatLoadout 与人物/道侣共用同一套边界。
    # 灵兽不走经验曲线：按等级命中唯一阶梯。
    def _instance(
        self,
        name: str,
        source: random.Random,
        *,
        instance_id: str,
        definitions: Mapping[str, Mapping[str, object]] | None = None,
        required_tier: str | None = None,
        level_range: tuple[int, int] | None = None,
    ) -> EnemyInstance:
        raw = (definitions or self._definitions)[name]
        # 池成员现在是编号（编号实体池）：显示名与兽宝池名一律取定义里的「名称」。
        display_name = str(raw.get("名称") or name)
        role_name = strict_text(raw.get("角色规则"), f"{name }.角色规则")
        role = self._role_rules[role_name]
        low, high = _range(raw.get("等级"), f"{name }.等级")
        if level_range is not None:
            low = max(low, int(level_range[0]))
            high = min(high, int(level_range[1]))
            if low > high:
                raise JsonDataError(f"敌人 {name } 的等级区间与地点区间无交集")
        level = source.randint(low, high)
        tier = _tier(role, level, role_name)
        if (
            required_tier is not None
            and str(tier.get("阶梯") or "").strip() != required_tier
        ):
            raise JsonDataError(f"{name }实际等级未命中要求阶梯:{required_tier }")
        attributes = {
            key: _require_number(value.get("默认值"), f"属性.{key }.默认值")
            for key, value in self._attribute_definitions.items()
        }
        attributes.update(self._attribute_overrides(name, raw, role_name))
        # 种族由实体在设计时选定，不再从档次里随机抽。
        race = str(raw.get("种族") or "").strip()
        creation = {
            key: float(attributes[key]) for key in self._growth_attributes
        }
        if role_name == "灵兽":
            per_level = require_mapping(raw.get("每级成长"), f"{name }.每级成长")
            growth = {
                str(key): _require_number(value, f"{name }.每级成长.{key }")
                * max(0, level - 1)
                for key, value in per_level.items()
            }
        else:
            growth = dict(self._growth.cultivator_attribute_growth(max(0, level - 1)))
        for key, value in growth.items():
            # 种族不再提供成长倍率：成长那一份直接并入，不乘任何倍率。
            attributes[key] = float(attributes.get(key, 0)) + float(value)
        attributes["速度"] = float(attributes.get("速度", 0)) + _require_number(
            tier.get("每级速度"), f"{role_name }.每级速度"
        ) * max(0, level - 1)
        attributes["控制抵抗率"] = _require_number(
            tier.get("固定控制抵抗率"), f"{role_name }.固定控制抵抗率"
        )
        attributes["韧性"] = _require_number(
            tier.get("固定韧性"), f"{role_name }.固定韧性"
        )
        attributes = {
            key: _clamp_attribute(key, value, self._attribute_definitions)
            for key, value in attributes.items()
        }
        build_id = str(raw.get("构筑") or "").strip()
        if build_id:
            template = require_mapping(self._builds.get(build_id), f"{name }.构筑")
            slot_value = raw.get("修行槽位")
            slots = require_mapping(
                slot_value if slot_value is not None else tier.get("修行槽位"),
                f"{name }.修行槽位",
            )
            fixed: dict[str, tuple[str, ...]] = {}
            for category in self._build_categories:
                ids = _require_texts(
                    template.get(category), f"{name }.构筑.{category }"
                )
                expected = positive_int(
                    slots.get(category),
                    f"{role_name }.修行槽位.{category }",
                )
                if len(ids) != expected:
                    raise JsonDataError(
                        f"{name }.构筑.{category } 有 {len (ids )} 条,"
                        f"但 {role_name }.修行槽位.{category } 是 {expected }"
                    )
                if len(ids) != len(set(ids)):
                    raise JsonDataError(f"{name }.构筑.{category } 存在重复编号")
                fixed[category] = ids
        else:
            fixed = {}
        attack_ratio = 1.0
        soul_ratio = 0.0
        weapon_id = ""
        momentum = None
        laws: list[str] = []
        gender = str(raw.get("性别") or "").strip()
        if not gender and role_name in {"敌方修士", "灵兽"}:
            raise JsonDataError(f"{name } 缺少性别")
        if role_name == "敌方修士":
            weapon_id = strict_text(template.get("武器"), f"{name }.构筑.武器")
            weapon_entity = self._data.entity("武器", weapon_id)
            coefficients = require_mapping(
                weapon_entity.get("攻魂系数"), f"武器 {weapon_id }.攻魂系数"
            )
            affinity = require_mapping(
                self._races.get(race, {}).get("武器适配") or {},
                f"{name }.种族.武器适配",
            )
            affinity_value = float(affinity.get(weapon_id, 1.0))
            attack_ratio = float(coefficients.get("攻击", 0.0)) * affinity_value
            soul_ratio = float(coefficients.get("神识", 0.0)) * affinity_value
            for stat_name, stat_value in require_mapping(
                weapon_entity.get("效果"), f"武器 {weapon_id }.效果"
            ).items():
                attributes[str(stat_name)] = (
                    float(attributes.get(str(stat_name), 0.0))
                    + (float(stat_value) + (self._weapon_level - 1) * 0.30) * affinity_value
                )
            attributes.setdefault("力量", attributes.get("攻击", 0.0))
            # 兵势、等级、固定器阶、器律都属于实际参战武器；掉落另行生成。
            momentum = prepare_weapon_momentum(
                require_mapping(weapon_entity.get("兵势"), f"武器 {weapon_id}.兵势"),
                weapon_id, str(weapon_entity["名称"]),
            )
            for candidates in self._law_candidates.values():
                laws.extend(source.sample(candidates, self._laws_per_stage))
        if role_name == "灵兽":
            coefficients = require_mapping(raw.get("攻魂系数"), f"{name }.攻魂系数")
            attack_ratio = float(coefficients.get("攻击", 1.0))
            soul_ratio = float(coefficients.get("神识", 0.0))
            attributes.setdefault("力量", attributes.get("攻击", 0.0))
            # 性别先定，DNA 的 G6 只跟随性别；不从 G6 反推性别。
        loadout = CombatLoadout.from_equipped(
            weapon=(
                SlotRef("武器", weapon_id, level=self._weapon_level, grade=self._weapon_stage.name)
                if weapon_id
                else None
            ),
            equipped=tuple(
                (category, str(content_id), index, "")
                for category, content_ids in fixed.items()
                for index, content_id in enumerate(content_ids, start=1)
            ),
            laws=tuple(
                (str(content_id), index, "")
                for index, content_id in enumerate(laws, start=1)
            ),
            bloodline_dna="",
        )
        build_refs = [
            CombatBuildRef(
                section=slot.kind,
                content_id=slot.content_id,
                instance_id=f"{instance_id}:{slot.kind}:{slot.slot}",
                born_order=slot.slot or 1,
                power_multiplier=self._content_multiplier(slot.kind, slot.content_id),
            )
            for slot in (*loadout.techniques, *loadout.intents, *loadout.laws)
        ]
        dna = random_dna(gender, source)
        technique_fixed: dict[str, float] = {}
        for category, content_ids in fixed.items():
            if category != "功法":
                continue
            for content_id in content_ids:
                card = self._data.entity("功法", str(content_id))
                for ability in card.get("能力") or ():
                    if not isinstance(ability, Mapping):
                        continue
                    if ability.get("能力") != "固定属性加成":
                        continue
                    for attribute, value in dict(ability.get("属性") or {}).items():
                        technique_fixed[str(attribute)] = technique_fixed.get(str(attribute), 0.0) + float(value) * self._content_multiplier(category, content_id)
        bloodline_fixed = self._bloodline.bloodline_fixed(dna)
        fixed_base = dict(technique_fixed)
        for attribute, value in bloodline_fixed.items():
            fixed_base[str(attribute)] = fixed_base.get(str(attribute), 0.0) + float(value)
        for attribute, value in fixed_base.items():
            attributes[str(attribute)] = float(attributes.get(str(attribute), 0.0)) + float(value)
        sources = StandingBaseSources(
            creation=creation,
            level_growth=growth,
            bloodline_fixed=bloodline_fixed,
            technique_fixed=technique_fixed,
        )
        growth_base = sources.growth_value()
        # 常驻基础只归一化「创建值 + 成长值」这六项；其余属性（速度、效果等）
        # 来自属性默认值与武器/功法加成，不能被 update 覆盖掉。
        standing = sources.standing_base()
        for attribute in creation:
            if attribute in standing:
                attributes[attribute] = standing[attribute]
        combatant = CombatantSpec(
            id=instance_id,
            content_id=str(raw.get("编号") or ""),
            name=display_name,
            attributes=MappingProxyType(attributes),
            level=level,
            combatant_type=strict_text(role.get("角色类型"), f"{role_name }.角色类型"),
            attack_ratio=attack_ratio,
            soul_ratio=soul_ratio,
            build=tuple(build_refs),
            loadout=loadout,
            momentum=momentum,
            health=float(attributes["血气上限"]),
            spirit=float(attributes["精神上限"]),
            soul=float(attributes["神魂上限"]),
            gender=gender,
            dna=dna,
            growth_base=growth_base,
            five_elements=generate_five_elements(self._five_element_rules, source),
            race_bonus=(
                dict(self._races.get(race, {}).get("天生属性") or {}) if race else {}
            ),
        )
        return EnemyInstance(
            name,
            combatant,
            self._reward(name, raw, source, tier),
        )

    def _reward(
        self,
        name: str,
        raw: Mapping[str, object],
        source: random.Random,
        tier: Mapping[str, object],
    ) -> EnemyReward:
        loot = require_mapping(raw.get("战利品掉落"), f"{name }.战利品掉落")
        stones = source.randint(*_range(loot.get("灵石"), f"{name }.掉落.灵石"))
        rewards = require_mapping(raw.get("战斗经验"), f"{name }.战斗经验")
        weapon_exp = source.randint(
            *_range(rewards.get("武器经验"), f"{name }.武器经验")
        )
        drops: list[EnemyDrop] = []
        weapon_drops: list[EnemyDrop] = []
        beast_pool = loot.get("兽宝池", ())
        if beast_pool:
            # 兽宝：专属必掉 1 个，品级 = 阶级（与修士构筑掉落的品级口径一致）
            item_id = self._pool.draw_pools(
                tuple(_require_texts(beast_pool, f"{name }.兽宝池")),
                count=1,
                seed=source.getrandbits(64),
            )[0]
            grade_id = strict_text(tier.get("兽宝掉落品级"), "灵兽.阶梯.兽宝掉落品级")
            drops.append(EnemyDrop(item_id, grade_id, 1))
        extra = loot.get("丹药池", ())
        if extra:
            # 同一组候选只抽一次，避免三个恢复丹文件各掉一颗。
            item_id = self._pool.draw_pools(
                tuple(_require_texts(extra, f"{name }.丹药池")),
                count=1,
                seed=source.getrandbits(64),
            )[0]
            grade = self._asset.draw_drop_grade(seed=source.getrandbits(64))
            drops.append(EnemyDrop(item_id, grade.grade_id, 1))
        if loot.get("启用构筑掉落"):
            build_id = str(raw.get("构筑") or "").strip()
            template = self._builds.get(build_id)
            if template is not None and source.randrange(100) < self._build_drop_percent:
                # 构筑掉落：从 6 功法 + 6 真意 + 1 武器（13 项）按逆权重抽 1 个。
                # 功法/真意品级 = 阶级；武器器阶 = 阶级（1:1 对应）。
                category, content_id = self._draw_build_card(template, source)
                if category == "武器":
                    stage_name = strict_text(
                        tier.get("武器掉落器阶"), "敌方修士.阶梯.武器掉落器阶"
                    )
                    weapon_drops.append(EnemyDrop("", "", 1, content_id, stage_name, 1))
                else:
                    grade_id = strict_text(
                        tier.get("构筑掉落品级"), "敌方修士.阶梯.构筑掉落品级"
                    )
                    drops.append(EnemyDrop(content_id, grade_id, 1, category=category))
        return EnemyReward(stones, weapon_exp, tuple(drops), tuple(weapon_drops))

    def _draw_build_card(
        self, template: Mapping[str, object], source: random.Random
    ) -> tuple[str, str]:
        """从构筑 13 项（6 功法 + 6 真意 + 1 武器）按逆权重抽 1 个，返回 (类别, 编号)。"""

        candidates: list[tuple[str, str]] = []
        weights: list[int] = []
        for category in self._build_categories:
            for content_id in _require_texts(
                template.get(category), f"构筑.{category }"
            ):
                weight = positive_int(
                    self._data.entity(category, content_id).get("权重"),
                    f"{category }.{content_id }.权重",
                )
                candidates.append((category, content_id))
                weights.append(weight)
        weapon_id = strict_text(template.get("武器"), "构筑.武器")
        weight = positive_int(
            self._data.entity("武器", weapon_id).get("权重"),
            f"武器.{weapon_id }.权重",
        )
        candidates.append(("武器", weapon_id))
        weights.append(weight)
        return inverse_weighted_sample(
            source, candidates, weights, count=1, replace=False
        )[0]

    def _content_multiplier(self, category: str, content_id: str) -> float:
        grade_id = str(self._data.entity(category, content_id).get("品级") or "01")
        return float(self._asset.grade(grade_id).ability_multiplier)

    def _definition_hits_tier(
        self, raw: Mapping[str, object], required_tier: str
    ) -> bool:
        """敌人等级区间是否与指定阶梯的等级范围相交。"""

        role_name = strict_text(raw.get("角色规则"), "敌人.角色规则")
        role = self._role_rules[role_name]
        low, high = _range(raw.get("等级"), "敌人.等级")
        for tier_raw in sequence(role.get("阶梯"), f"{role_name }.阶梯"):
            tier = require_mapping(tier_raw, f"{role_name }.阶梯[]")
            if str(tier.get("阶梯") or "").strip() != required_tier:
                continue
            tier_low, tier_high = _range(
                tier.get("等级范围"), f"{role_name }.{required_tier }.等级范围"
            )
            return max(low, tier_low) <= min(high, tier_high)
        raise JsonDataError(f"{role_name } 没有阶梯:{required_tier }")

    def _attribute_overrides(
        self, name: str, raw: Mapping[str, object], role_name: str
    ) -> dict[str, float]:
        if role_name == "敌方修士":
            if "属性覆盖" in raw:
                raise JsonDataError(f"敌方修士 {name} 不能声明属性覆盖")
            return {}
        overrides = require_mapping(raw.get("属性覆盖"), f"{name}.属性覆盖")
        unknown = set(overrides) - set(self._attribute_definitions)
        if unknown:
            raise JsonDataError(f"{name}.属性覆盖含未知属性:" + ",".join(sorted(unknown)))
        return {
            key: _require_number(value, f"{name}.属性覆盖.{key}")
            for key, value in overrides.items()
        }

    def _validate_definition(self, name: str, raw: Mapping[str, object]) -> None:
        role_name = strict_text(raw.get("角色规则"), f"{name }.角色规则")
        if role_name not in self._role_rules:
            raise JsonDataError(f"敌人 {name } 使用未知角色规则:{role_name }")
        positive_int(raw.get("权重"), f"{name }.权重")
        _range(raw.get("等级"), f"{name }.等级")
        overrides = self._attribute_overrides(name, raw, role_name)
        if role_name == "灵兽":
            growth = require_mapping(raw.get("每级成长"), f"{name}.每级成长")
            fixed = {"控制抵抗率", "韧性"}.intersection(overrides.keys() | growth.keys())
            if fixed:
                fields = "、".join(sorted(fixed))
                raise JsonDataError(f"灵兽 {name} 的{fields}由阶梯固定，模板不能声明")
        loot = require_mapping(raw.get("战利品掉落"), f"{name }.战利品掉落")
        _range(loot.get("灵石"), f"{name }.战利品掉落.灵石")
        if "启用构筑掉落" in loot and not isinstance(loot["启用构筑掉落"], bool):
            raise JsonDataError(f"{name } 启用构筑掉落必须为布尔值")
        experience = require_mapping(raw.get("战斗经验"), f"{name }.战斗经验")
        _range(experience.get("武器经验"), f"{name }.战斗经验.武器经验")
        if role_name == "敌方修士":
            build_id = strict_text(raw.get("构筑"), f"{name }.构筑")
            if build_id not in self._builds:
                raise JsonDataError(f"敌人 {name } 使用未知构筑:{build_id }")
        elif "构筑" in raw:
            raise JsonDataError(f"敌人 {name } 不是修士,不能声明构筑")

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("敌人核心尚未初始化")


def _tier(role: Mapping[str, object], level: int, label: str) -> Mapping[str, object]:
    matches = [
        require_mapping(raw, f"{label }.阶梯[]")
        for raw in sequence(role.get("阶梯"), f"{label }.阶梯")
        if _range(require_mapping(raw, "阶梯").get("等级范围"), "阶梯.等级范围")[0]
        <= level
        <= _range(require_mapping(raw, "阶梯").get("等级范围"), "阶梯.等级范围")[1]
    ]
    if len(matches) != 1:
        raise JsonDataError(f"{label }等级 {level } 无法唯一命中阶梯")
    return matches[0]


def _clamp_attribute(
    name: str,
    value: float,
    definitions: Mapping[str, Mapping[str, object]],
) -> int | float:
    definition = definitions[name]
    result = min(
        max(float(value), float(definition["最低值"])),
        float(definition["最高值"]),
    )
    rounded = round(result, 4)
    return int(rounded) if rounded.is_integer() else rounded


def _require_texts(value: object, label: str) -> tuple[str, ...]:
    result = tuple(strict_text(raw, f"{label }[]") for raw in sequence(value, label))
    if not result:
        raise JsonDataError(f"{label }不能为空")
    return result


def _range(value: object, label: str) -> tuple[int, int]:
    values = sequence(value, label)
    if len(values) != 2:
        raise JsonDataError(f"{label }必须包含下限和上限")
    low = positive_int(values[0], f"{label }.下限")
    high = positive_int(values[1], f"{label }.上限")
    if low > high:
        raise JsonDataError(f"{label }下限不能大于上限")
    return low, high


def _drop_percent(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
        raise JsonDataError(f"{label }必须是 0-100 的整数")
    return value


def _require_number(value: object, label: str) -> int | float:
    return number(value, label, error=JsonDataError, preserve=True)


__all__ = ["EnemyService"]
