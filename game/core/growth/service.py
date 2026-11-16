"""只解释正式 JSON 的共用成长计算服务。"""

from __future__ import annotations

import math
import random
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import replace
from types import MappingProxyType

from game.core.data import (
    ContractSet,
    JsonDataError,
    JsonDataService,
    require_mapping,
    positive_int,
)
from game.core.pool import PoolService

from .contracts import (
    CultivationCategoryBuild,
    ExperienceAdvance,
    GrowthError,
    GrowthStatus,
    RandomCultivationBuild,
    RealmDefinition,
)
from game.core.data import number, strict_text

_CATEGORIES = ("功法", "真意")


class GrowthService:
    """为人物和道侣提供同一套等级、境界与构筑计算。"""

    def __init__(self, data: JsonDataService, pool: PoolService) -> None:
        self._data = data
        self._pool = pool
        self._initialized = False
        self._cultivator_rule: Mapping[str, object] = {}
        self._base_attribute_percentage_bases: Mapping[str, str] = MappingProxyType({})
        self._realms: dict[str, RealmDefinition] = {}

    def initialize(self) -> GrowthStatus:
        if self._initialized:
            raise RuntimeError("成长核心微服务已经初始化")
        if not self._data.status().loaded:
            raise RuntimeError("JSON 数据微服务必须先于成长核心启动")
        if not self._pool.status().initialized:
            raise RuntimeError("资源池微服务必须先于成长核心启动")
        rules = self._data.dataset("角色规则")
        self._cultivator_rule = require_mapping(rules.get("修士修炼"), "修士修炼.json")
        contract = ContractSet.load(
            self._data.dataset("角色字段契约").get("角色字段契约"),
            "角色/规则/角色字段契约.json",
        )
        self._realms = {}
        for realm_id, value in self._data.entities("境界").items():
            contract.validate(value, "境界", f"境界 {realm_id }")
            self._realms[realm_id] = RealmDefinition(
                realm_id,
                strict_text(value.get("名称"), f"境界 {realm_id }.名称"),
                positive_int(value.get("等级下限"), f"境界 {realm_id }.等级下限"),
                positive_int(value.get("等级上限"), f"境界 {realm_id }.等级上限"),
                str(value.get("下一境界") or "").strip(),
                positive_int(value.get("寿元"), f"境界 {realm_id }.寿元"),
            )
        self._validate_static_rules()
        self._initialized = True
        return self.status()

    def status(self) -> GrowthStatus:
        return GrowthStatus(
            self._initialized,
            len(self._realms),
            int(self._cultivator_rule.get("等级上限") or 0),
        )

    def realm(self, realm_id: str) -> RealmDefinition:
        self._require_initialized()
        value = self._realms.get(str(realm_id or "").strip())
        if value is None:
            raise GrowthError(f"未知境界：{realm_id or '<空>'}")
        return value

    def next_realm(self, realm_id: str) -> RealmDefinition:
        current = self.realm(realm_id)
        if not current.next_realm_id:
            raise GrowthError(f"{current .name }已经是最高境界")
        return self.realm(current.next_realm_id)

    def realm_for_level(self, level: int) -> RealmDefinition:
        """返回唯一覆盖指定等级的正式境界。"""

        self._require_initialized()
        if isinstance(level, bool) or not isinstance(level, int) or level < 1:
            raise GrowthError("等级必须是正整数")
        matches = tuple(
            realm
            for realm in self._realms.values()
            if realm.minimum_level <= level <= realm.maximum_level
        )
        if len(matches) != 1:
            raise GrowthError(f"等级{level }无法唯一归属境界")
        return matches[0]

    def experience_required(self, level: int) -> int:
        """等级经验：幂次曲线 + 40 级后中段/高段/终段倍率。

        双份设定：本注释 + 文档/设计/角色与成长.md 第 21 条；
        从 1 到 100 累计约 4906 万经验。
        """
        self._require_initialized()
        maximum = positive_int(self._cultivator_rule.get("等级上限"), "成长.等级上限")
        if (
            isinstance(level, bool)
            or not isinstance(level, int)
            or not 1 <= level <= maximum
        ):
            raise GrowthError(f"等级必须在1至{maximum }之间")
        if level >= maximum:
            return 0
        curve = require_mapping(self._cultivator_rule.get("经验"), "成长.经验")
        base = math.floor(
            number(curve.get("幂次基数"), "经验.幂次基数")
            * level ** number(curve.get("等级幂次"), "经验.等级幂次")
            + number(curve.get("等级基数"), "经验.等级基数") * level
        )
        late = require_mapping(curve.get("后段"), "经验.后段")
        start = positive_int(late.get("起始等级"), "经验.后段.起始等级")
        if level <= start:
            return max(1, base)
        span = positive_int(late.get("跨度"), "经验.后段.跨度")
        progress = max(0.0, (level - start) / span)
        multiplier = 1.0
        for prefix in ("中段", "高段", "终段"):
            multiplier += number(
                late.get(f"{prefix }系数"), f"经验.后段.{prefix }系数"
            ) * (progress ** number(late.get(f"{prefix }幂次"), f"经验.后段.{prefix }幂次"))
        return max(1, math.floor(base * multiplier))

    def advance_cultivator(
        self,
        *,
        level: int,
        experience: int,
        realm_id: str,
        gained: int,
    ) -> ExperienceAdvance:
        """结算经验与突破。

        双份设定：本注释 + 文档/设计/角色与成长.md。
        突破必成功；永久属性只增不减，每个目标境界最多一条记录。
        """
        self._require_initialized()
        current_realm = self.realm(realm_id)
        return self._advance(
            level=level,
            experience=experience,
            gained=gained,
            maximum_level=current_realm.maximum_level,
        )

    def advance_breakthrough(
        self, *, level: int, experience: int, realm_id: str
    ) -> ExperienceAdvance:
        """突破到新境界：等级至少落在新境界下限，差级按正常成长补足。"""

        advance = self.advance_cultivator(
            level=level,
            experience=experience,
            realm_id=realm_id,
            gained=0,
        )
        realm = self.realm(realm_id)
        if advance.level_after >= realm.minimum_level:
            return advance
        extra_levels = realm.minimum_level - advance.level_after
        return replace(
            advance,
            level_after=realm.minimum_level,
            levels_gained=advance.levels_gained + extra_levels,
            capped=realm.minimum_level >= realm.maximum_level,
        )

    def cultivator_attribute_growth(
        self, levels: int, *, multiplier: float = 1.0
    ) -> Mapping[str, int | float]:
        """计算若干次升级带来的属性增量。"""

        self._require_initialized()
        if isinstance(levels, bool) or not isinstance(levels, int) or levels < 0:
            raise GrowthError("升级次数必须是非负整数")
        if (
            isinstance(multiplier, bool)
            or not isinstance(multiplier, (int, float))
            or multiplier <= 0
        ):
            raise GrowthError("成长倍率必须大于0")
        growth = require_mapping(
            require_mapping(
                self._cultivator_rule.get("等级成长"), "修士修炼.等级成长"
            ).get("每级"),
            "修士修炼.等级成长.每级",
        )
        result: dict[str, int | float] = {}
        for attribute, raw in growth.items():
            value = number(raw, f"每级成长.{attribute }") * levels * multiplier
            result[str(attribute)] = (
                int(value) if value.is_integer() else round(value, 4)
            )
        return result

    def redraw_companion_category(
        self,
        *,
        current: Mapping[str, Sequence[str]],
        category: str,
        seed: int | None = None,
    ) -> CultivationCategoryBuild:
        """重排道侣某一类构筑的顺序（固定构筑不再换卡）。"""

        self._require_initialized()
        normalized = str(category or "").strip()
        if normalized not in _CATEGORIES:
            raise GrowthError("只能重做功法或真意")
        chosen = [str(item) for item in current.get(normalized, ())]
        random.Random(secrets.randbits(64) if seed is None else seed).shuffle(chosen)
        return CultivationCategoryBuild(normalized, tuple(chosen))

    def _advance(
        self,
        *,
        level: int,
        experience: int,
        gained: int,
        maximum_level: int,
    ) -> ExperienceAdvance:
        if any(
            isinstance(value, bool) or not isinstance(value, int)
            for value in (level, experience, gained)
        ):
            raise GrowthError("等级和经验必须是整数")
        if level < 1 or experience < 0 or gained < 0:
            raise GrowthError("等级必须为正，经验不能为负")
        current_level = level
        current_experience = experience + gained
        while current_level < maximum_level:
            required = self.experience_required(current_level)
            if current_experience < required:
                break
            current_experience -= required
            current_level += 1
        return ExperienceAdvance(
            level,
            current_level,
            experience,
            current_experience,
            gained,
            current_level - level,
            current_level >= maximum_level,
        )

    def _validate_static_rules(self) -> None:
        self._validate_growth_contract()
        maximum = positive_int(self._cultivator_rule.get("等级上限"), "修士等级上限")
        if maximum != 100:
            raise JsonDataError("当前成长契约要求人物等级上限为100")
        if not self._realms:
            raise JsonDataError("境界定义不能为空")
        for realm in self._realms.values():
            if realm.next_realm_id and realm.next_realm_id not in self._realms:
                raise JsonDataError(f"境界下一境界不存在：{realm .realm_id }")
                # 寿元必须随境界**不倒退**（种族的 `寿元系数` 乘在它上面，倒退会让高境界更短命）。
        ordered = sorted(self._realms.values(), key=lambda item: item.minimum_level)
        previous = 0
        for realm in ordered:
            if realm.lifespan < previous:
                raise JsonDataError(
                    f"境界 {realm .name } 的寿元比上一境界低：{realm .lifespan } < {previous }"
                )
            previous = realm.lifespan
        for level in range(1, maximum + 1):
            matches = tuple(
                realm
                for realm in self._realms.values()
                if realm.minimum_level <= level <= realm.maximum_level
            )
            if len(matches) != 1:
                raise JsonDataError(f"等级{level }必须唯一归属一个境界")

    def _validate_growth_contract(self) -> None:
        """基础属性必须六项齐全，且固定每级表只覆盖其中的“每级”项。"""

        expected = ("力量", "气血上限", "神魂上限", "精神上限", "防御", "速度")
        raw_attributes = self._cultivator_rule.get("基础属性")
        if (
            not isinstance(raw_attributes, Sequence)
            or isinstance(raw_attributes, (str, bytes))
            or not raw_attributes
        ):
            raise JsonDataError("修士修炼.基础属性必须是非空列表")
        names: list[str] = []
        mechanisms: dict[str, str] = {}
        percent_bases: dict[str, str] = {}
        for index, raw in enumerate(raw_attributes):
            item = require_mapping(raw, f"修士修炼.基础属性[{index }]")
            name = strict_text(item.get("名称"), f"修士修炼.基础属性[{index }].名称")
            mechanism = strict_text(
                item.get("机制"), f"修士修炼.基础属性[{index }].机制"
            )
            percent_base = strict_text(
                item.get("百分比基数"), f"修士修炼.基础属性[{index }].百分比基数"
            )
            if mechanism not in {"每级", "另计"}:
                raise JsonDataError(f"基础属性 {name } 的机制不合法：{mechanism }")
            if percent_base not in {"成长值", "基础数值"}:
                raise JsonDataError(
                    f"基础属性 {name } 的百分比基数不合法：{percent_base }"
                )
            if name in mechanisms:
                raise JsonDataError(f"基础属性重复：{name }")
            names.append(name)
            mechanisms[name] = mechanism
            percent_bases[name] = percent_base
        if tuple(names) != expected:
            raise JsonDataError("修士修炼.基础属性必须依次为：" + "、".join(expected))

        level_growth = require_mapping(
            self._cultivator_rule.get("等级成长"), "修士修炼.等级成长"
        )
        per_level = require_mapping(level_growth.get("每级"), "修士修炼.等级成长.每级")
        expected_per_level = set(expected[:5])
        if set(per_level) != expected_per_level:
            raise JsonDataError(
                "等级成长.每级必须恰好覆盖力量/气血/神魂/精神/防御五项固定成长"
            )
        if any(mechanisms[name] != "每级" for name in per_level):
            raise JsonDataError("等级成长.每级包含未声明为“每级”的属性")
        if mechanisms.get("速度") != "另计":
            raise JsonDataError("速度必须是“另计”成长，不得写入固定每级表")
        if percent_bases.get("速度") != "基础数值":
            raise JsonDataError("速度百分比基数必须是基础数值")
        for name in expected[:5]:
            if percent_bases.get(name) != "成长值":
                raise JsonDataError(f"{name }百分比基数必须是成长值")
        self._base_attribute_percentage_bases = MappingProxyType(dict(percent_bases))

    def base_attribute_percentage_bases(self) -> Mapping[str, str]:
        """六项基础属性的百分比基数：成长值（升级、突破、血脉固定、功法固定）或基础数值。"""

        self._require_initialized()
        return self._base_attribute_percentage_bases

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("成长核心微服务尚未初始化")


__all__ = ["GrowthService"]
