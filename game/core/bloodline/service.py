"""血脉核心服务：规则、DNA 生成与匹配。

它只解释「一段 DNA 命中哪些血脉、加多少属性、觉醒几倍」；
族谱状态与传位仍归玩法层。
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from game.core.data import JsonDataError, JsonDataService, nonnegative_int, boolean, strict_text, sequence
from game.core.database import (
    DatabaseService,
    StateAddress,
    StateMutation,
    TransactionCommand,
)

from .dna import breed, dna_matches_gender, random_dna
from .rules import (
    BloodlineRules,
    awaken_multiplier,
    load_bloodline_rules,
    matched,
)

#: 玩家 DNA 的独立状态；与族谱状态分开，DNA 归核心，族谱归玩法。
DNA_STATE_TYPE = "bloodline_dna"
DNA_STATE_KEY = "main"
#: 道侣 DNA 的独立状态（按世界道侣编号存，不是按玩家）。
COMPANION_DNA_STATE_TYPE = "companion_dna"
#: 族谱状态：由血脉核心统一持有，xuemai/hunpei 只经核心读写。
GENEALOGY_STATE_TYPE = "xuemai_genealogy"
GENEALOGY_STATE_KEY = "main"


@dataclass(frozen=True)
class BloodlineStatus:
    """血脉核心的装载状态。"""

    initialized: bool
    bloodline_count: int


class BloodlineService:
    """血脉规则与 DNA 的公共解释入口，不拥有玩家族谱状态。"""

    def __init__(self, data: JsonDataService, database: DatabaseService) -> None:
        self._data = data
        self._database = database
        self._initialized = False
        self._rules: BloodlineRules | None = None
        self._random = random.SystemRandom()

    def initialize(self) -> BloodlineStatus:
        if self._initialized:
            raise RuntimeError("血脉核心微服务已经初始化")
        if not self._data.status().loaded:
            raise RuntimeError("JSON 数据服务必须先于血脉核心启动")
        if not self._database.status().initialized:
            raise RuntimeError("核心数据库必须先于血脉核心启动")
        rule_block = self._data.dataset("血脉规则")
        body = rule_block.get("血脉")
        if not isinstance(body, Mapping):
            raise JsonDataError("血脉规则数据集缺少「血脉」块")
        content = self._data.dataset("血脉内容")
        rows: list[object] = []
        if isinstance(content, Mapping):
            if "血脉" in content and isinstance(content["血脉"], Mapping):
                content = content["血脉"]
            for value in content.values():
                if isinstance(value, (list, tuple)):
                    rows.extend(value)
                elif isinstance(value, Mapping):
                    rows.append(value)
        elif isinstance(content, (list, tuple)):
            rows.extend(content)
        else:
            raise JsonDataError("血脉内容数据集格式不正确")
        merged = dict(body)
        merged["血脉"] = tuple(
            row for row in rows if isinstance(row, Mapping)
        )
        self._rules = load_bloodline_rules(merged)
        self._initialized = True
        return BloodlineStatus(True, len(self._rules.bloodlines))

    def status(self) -> BloodlineStatus:
        count = len(self._rules.bloodlines) if self._rules is not None else 0
        return BloodlineStatus(self._initialized, count)

    async def _value(self, owner: str, state_type: str) -> dict[str, object]:
        snapshot = await self._database.get(StateAddress(owner, state_type, "main"))
        return (
            dict(snapshot.value)
            if snapshot is not None and isinstance(snapshot.value, Mapping)
            else {}
        )

    async def _snapshot(self, owner: str, state_type: str):
        return await self._database.get(StateAddress(owner, state_type, "main"))

    async def stored_dna(self, game_user_id: str) -> str:
        """只读玩家 DNA；没有就是空串。"""

        self._require_initialized()
        value = await self._value(game_user_id, DNA_STATE_TYPE)
        return str(value.get("DNA") or "")

    async def plan_dna(
        self, game_user_id: str, gender: str
    ) -> tuple[str, StateMutation | None]:
        """给建人物用：返回 DNA 与要并进同一笔事务的写入操作。"""

        self._require_initialized()
        snapshot = await self._snapshot(game_user_id, DNA_STATE_TYPE)
        value = (
            dict(snapshot.value)
            if snapshot is not None and isinstance(snapshot.value, Mapping)
            else {}
        )
        dna = str(value.get("DNA") or "")
        if snapshot is not None:
            if set(snapshot.value) != {"DNA"} or not dna_matches_gender(dna, gender):
                raise JsonDataError("道侣 DNA 状态字段或性别无效")
            return dna, None
            # 旧 DNA 与指定性别不一致时重定，保证 G6 奇偶只由实例性别决定。
        dna = self.random_dna(gender)
        return dna, StateMutation(
            game_user_id,
            DNA_STATE_TYPE,
            DNA_STATE_KEY,
            {"DNA": dna},
            snapshot.version if snapshot is not None else 0,
        )

    async def ensure_dna(self, game_user_id: str, gender: str) -> str:
        """读玩家 DNA；没有就落新状态（供缺 DNA 的异常路径补齐）。"""

        dna, mutation = await self.plan_dna(game_user_id, gender)
        if mutation is not None:
            await self._database.commit(
                TransactionCommand(
                    game_user_id=game_user_id,
                    request_id="定DNA:%s" % game_user_id,
                    business_type="血脉定DNA",
                    operations=(mutation,),
                    payload={"DNA": dna},
                )
            )
        return dna

    async def dna_mutation(self, game_user_id: str, dna: str) -> StateMutation:
        """给传位用：把新壳 DNA 写进同一笔事务。"""

        self._require_initialized()
        snapshot = await self._snapshot(game_user_id, DNA_STATE_TYPE)
        return StateMutation(
            game_user_id,
            DNA_STATE_TYPE,
            DNA_STATE_KEY,
            {"DNA": str(dna or "")},
            snapshot.version if snapshot is not None else 0,
        )

    async def genealogy_snapshot(self, game_user_id: str):
        """族谱状态快照；没有就返回 None。"""

        self._require_initialized()
        snapshot = await self._snapshot(game_user_id, GENEALOGY_STATE_TYPE)
        if snapshot is not None:
            self._validate_genealogy(snapshot.value)
        return snapshot

    async def genealogy_state(self, game_user_id: str):
        """读取同一份族谱快照；尚未生育的玩家有正常的空族谱初值。"""
        snapshot = await self.genealogy_snapshot(game_user_id)
        if snapshot is None:
            return None, {"代次": 0, "胎次": 0, "当前壳": game_user_id, "族谱": []}
        value = dict(snapshot.value)
        value["族谱"] = [dict(row) for row in value["族谱"]]
        return snapshot, value

    @staticmethod
    def _validate_genealogy(value: Mapping[str, object]) -> None:
        if set(value) != {"代次", "胎次", "当前壳", "族谱"}:
            raise JsonDataError("族谱状态字段不完整")
        nonnegative_int(value["代次"], "族谱.代次")
        nonnegative_int(value["胎次"], "族谱.胎次")
        strict_text(value["当前壳"], "族谱.当前壳")
        codes = set()
        for row in sequence(value["族谱"], "族谱.记录"):
            if not isinstance(row, Mapping) or set(row) != {
                "编号", "族谱名", "玩家名", "性别", "种族", "代次", "父编号", "母编号", "DNA", "已传位"
            }:
                raise JsonDataError("族谱记录字段不完整")
            code = strict_text(row["编号"], "族谱记录.编号")
            if code in codes:
                raise JsonDataError("族谱记录编号重复")
            codes.add(code)
            strict_text(row["种族"], "族谱记录.种族")
            nonnegative_int(row["代次"], "族谱记录.代次")
            boolean(row["已传位"], "族谱记录.已传位")
            for key in ("族谱名", "玩家名", "父编号", "母编号"):
                if not isinstance(row[key], str):
                    raise JsonDataError(f"族谱记录.{key}必须是文本")
            if not dna_matches_gender(row["DNA"], row["性别"]):
                raise JsonDataError("族谱记录 DNA 与性别不一致")

    async def dna_guard(self, game_user_id: str, gender: str) -> StateMutation:
        """既有人物 DNA 的只读版本守卫；不得补造缺失事实。"""
        snapshot = await self._snapshot(game_user_id, DNA_STATE_TYPE)
        if snapshot is None or set(snapshot.value) != {"DNA"}:
            raise JsonDataError("人物 DNA 状态缺失或字段无效")
        dna = strict_text(snapshot.value["DNA"], "人物 DNA")
        if not dna_matches_gender(dna, gender):
            raise JsonDataError("人物 DNA 与性别不一致")
        return StateMutation(game_user_id, DNA_STATE_TYPE, DNA_STATE_KEY, snapshot.value, snapshot.version)

    def genealogy_mutation(
        self, game_user_id: str, value: Mapping[str, object], expected_version: int
    ) -> StateMutation:
        """族谱写入操作；让调用方并进自己的事务。"""

        self._require_initialized()
        self._validate_genealogy(value)
        return StateMutation(
            game_user_id,
            GENEALOGY_STATE_TYPE,
            GENEALOGY_STATE_KEY,
            dict(value),
            expected_version,
        )

    async def companion_dna(self, companion_code: str) -> str:
        """只读道侣 DNA；没有就是空串。"""

        self._require_initialized()
        value = await self._value(companion_code, COMPANION_DNA_STATE_TYPE)
        return str(value.get("DNA") or "")

    async def companion_dna_mutation(
        self, companion_code: str, gender: str
    ) -> tuple[str, StateMutation | None]:
        """道侣 DNA 计划：首次固定，已有合法事实不重复写入。"""

        self._require_initialized()
        snapshot = await self._snapshot(companion_code, COMPANION_DNA_STATE_TYPE)
        value = (
            dict(snapshot.value)
            if snapshot is not None and isinstance(snapshot.value, Mapping)
            else {}
        )
        dna = str(value.get("DNA") or "")
        if snapshot is not None:
            if set(snapshot.value) != {"DNA"} or not dna_matches_gender(dna, gender):
                raise JsonDataError("道侣 DNA 状态字段或性别无效")
            return dna, None
        dna = self.random_dna(gender)
        return dna, StateMutation(
            companion_code,
            COMPANION_DNA_STATE_TYPE,
            "main",
            {"DNA": dna},
            snapshot.version if snapshot is not None else 0,
        )

    async def ensure_companion_dna(self, companion_code: str, gender: str) -> str:
        """读道侣 DNA；缺失或 G6 与性别不一致时重定并落库。"""

        dna, mutation = await self.companion_dna_mutation(companion_code, gender)
        if mutation is not None:
            await self._database.commit(
                TransactionCommand(
                    game_user_id=companion_code,
                    request_id="定道侣DNA:%s" % companion_code,
                    business_type="血脉定道侣DNA",
                    operations=(mutation,),
                    payload={"DNA": dna},
                )
            )
        return dna

    def rules(self) -> BloodlineRules:
        self._require_initialized()
        if self._rules is None:
            raise RuntimeError("血脉规则尚未装载")
        return self._rules

    def bloodline_fixed(self, dna: str) -> dict[str, float]:
        """命中血脉的固定属性加成；固定值不参与觉醒。"""

        out: dict[str, float] = {}
        for blood in matched(self.rules(), dna):
            for ability in blood.abilities:
                if str(ability.get("能力")) != "固定属性加成":
                    continue
                for key, value in dict(ability.get("属性") or {}).items():
                    out[str(key)] = out.get(str(key), 0.0) + float(value)
        return out

    def bloodline_percentages(
        self, dna: str, *, awakenable: bool | None = None
    ) -> dict[str, float]:
        """命中血脉的百分比加成；可只取能觉醒或不能觉醒的那一份。"""

        out: dict[str, float] = {}
        for blood in matched(self.rules(), dna):
            if awakenable is True and not blood.awake:
                continue
            if awakenable is False and blood.awake:
                continue
            for ability in blood.abilities:
                if str(ability.get("能力")) != "百分比加成":
                    continue
                key = str(ability.get("属性") or "")
                if key:
                    out[key] = out.get(key, 0.0) + float(ability.get("百分比", 0.0))
        return out

    def awaken(
        self,
        dna: str,
        hp_percent: object,
        soul_percent: object,
    ) -> Decimal:
        """气血与神魂同步取低；没有能觉醒血脉时恒为 1.0。"""

        rules = self.rules()
        if not any(blood.awake for blood in matched(rules, dna)):
            return Decimal("1.0")
        ratio = min(Decimal(str(hp_percent)), Decimal(str(soul_percent)))
        return awaken_multiplier(rules, ratio)

    def bloodlines(self, dna: str) -> tuple[str, ...]:
        """按 DNA 匹配出的血脉名字，按等级顺序。"""

        return tuple(blood.name for blood in matched(self.rules(), dna))

    def matched(self, dna: str):
        return matched(self.rules(), dna)

    def random_dna(self, gender: str, randomizer: random.Random | None = None) -> str:
        return random_dna(gender, randomizer or self._random)

    def breed(
        self,
        father: str,
        mother: str,
        gender: str,
        randomizer: random.Random | None = None,
    ) -> str:
        return breed(father, mother, gender, randomizer or self._random)

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("血脉核心微服务尚未初始化")


__all__ = ["BloodlineService", "BloodlineStatus"]
