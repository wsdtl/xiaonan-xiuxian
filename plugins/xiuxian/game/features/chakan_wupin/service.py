"""查看实体的玩法编排：编号实体按编号或名称查，命名实体池（敌人）另认名字。"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from types import MappingProxyType

from plugins.xiuxian.game.core.asset import (
    AssetService,
    AssetStateError,
    InventoryChangeError,
    ItemRefError,
    parse_item_ref,
)
from plugins.xiuxian.game.core.bloodline import BloodlineService
from plugins.xiuxian.game.core.character import CharacterService
from plugins.xiuxian.game.core.plain import plain
from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService
from plugins.xiuxian.game.core.combat import (
    CombatService,
    card_view_text,
    environment_view,
    is_base_attribute,
    medicine_listener_text,
    weapon_text_lines,
)
from plugins.xiuxian.game.core.formation import FormationError, FormationService
from plugins.xiuxian.game.core.item_catalog import (
    ItemCatalogService,
    ItemDetail,
    ItemNameAmbiguousError,
    ItemNotFoundError,
)
from plugins.xiuxian.game.core.medicine import MedicineService
from ...core.service_base import InitializedService

from .contracts import (
    BaikeCatalog,
    BaikeDetail,
    BaikeEntry,
    BaikePrefixRow,
    BaikeReference,
    EnvironmentStage,
    FormationStats,
    GradePreview,
    HeldGrade,
    ItemGradeQueryError,
    ItemInspectionResult,
)

#: 种族在登记表里的编号前缀（唯一不由数据索引提供的一类）。
_RACE_PREFIX = "55"


class ItemInspectionFeature(InitializedService):
    """把实体查询结果交给命令层，不携带命令或消息协议依赖。"""

    def __init__(
        self,
        catalog: ItemCatalogService,
        combat: CombatService,
        asset: AssetService,
        data: JsonDataService,
        character: CharacterService,
        formation: FormationService,
        bloodline: BloodlineService,
        medicine: MedicineService,
    ) -> None:
        super().__init__(
            "查看实体玩法微服务尚未初始化",
            "查看实体玩法微服务已经初始化",
        )
        self._catalog = catalog
        self._data = data
        self._combat = combat
        self._asset = asset
        self._character = character
        self._formation = formation
        self._bloodline = bloodline
        self._medicine = medicine
        self._enemy_ids: frozenset[str] | None = None

    def initialize(self) -> None:
        self._require_uninitialized()
        if not self._catalog.status().initialized:
            raise RuntimeError("实体查询微服务必须先于查看实体玩法启动")
        if not self._combat.status().initialized:
            raise RuntimeError("战斗核心必须先于查看实体玩法启动")
        if not self._character.status().initialized:
            raise RuntimeError("角色核心必须先于查看实体玩法启动")
        if not self._formation.status().initialized:
            raise RuntimeError("阵法核心必须先于查看实体玩法启动")
        if not self._bloodline.status().initialized:
            raise RuntimeError("血脉核心必须先于查看实体玩法启动")
        if not self._medicine.status().initialized:
            raise RuntimeError("丹药核心必须先于查看实体玩法启动")
        self._initialized = True

    def _grade_aliases(self) -> Mapping[str, str]:
        aliases: dict[str, str] = {}
        for grade in self._asset.grades():
            aliases[grade.name] = grade.grade_id
            aliases[grade.name[:1]] = grade.grade_id
            aliases[grade.grade_id] = grade.grade_id
        return aliases

    def _parse_query(self, query: str) -> tuple[str, str]:
        """拆出「物品名 + 显式品级编号」；没写品级返回空串。"""

        try:
            ref = parse_item_ref(query, grades=self._grade_aliases())
        except ItemRefError:
            return query, ""
        return ref.item, ref.grade

    async def inspect(self, query: str, game_user_id: str = "") -> ItemInspectionResult:
        if not self._initialized:
            raise RuntimeError("查看实体玩法微服务尚未初始化")
        normalized = " ".join(str(query or "").split())
        item_query, grade_token = self._parse_query(normalized)
        try:
            detail = self._catalog.inspect_entity(item_query)
        except ItemNameAmbiguousError as exc:
            return ItemInspectionResult(item_query, candidates=exc.candidates)
        except ItemNotFoundError:
            return ItemInspectionResult(item_query)
        requested = None
        if grade_token:
            if detail.section == "丹药" and detail.fields.get("无品级") is True:
                raise ItemGradeQueryError("无品级", detail, grade_token)
            try:
                requested = self._asset.grade(grade_token)
            except InventoryChangeError as exc:
                raise ItemGradeQueryError("未登记品级", detail, grade_token) from exc
        held = () if detail.section == "阵法" else await self._held_grades(game_user_id, detail.item_id)
        previews = await self._grade_previews(detail, requested, held, game_user_id)
        controls = self._data.dataset("战斗规则")["行动"]["公共控制"]
        # 器律没有品级、走「器阶」体系，不套品级循环；单独生成器阶 + 卡面正文。
        law = (
            (detail.fields.get("器阶", ""), card_view_text(detail.fields, controls))
            if detail.section == "器律" else None
        )
        weapon = (
            weapon_text_lines(
                detail.fields,
                self._data.dataset("战斗字段定义").get("属性"),
            )
            if detail.section == "武器" else None
        )
        bloodline = None
        awakening_tiers = ()
        if detail.section == "血脉":
            rules = self._bloodline.rules()
            bloodline = next((row for row in rules.bloodlines if row.code == detail.item_id), None)
            if bloodline is None:
                raise ValueError(f"血脉规则缺少定义:{detail.item_id}")
            if bloodline.awake:
                awakening_tiers = rules.awaken_tiers
        stages = []
        if detail.section == "战场环境":
            for stage in detail.fields["阶段"]:
                entry_text, listener_text = environment_view(stage, controls)
                stages.append(EnvironmentStage(
                    name=stage["名称"],
                    threshold=stage["起始承伤比例"],
                    entry_text=entry_text,
                    listener_text=listener_text,
                ))
        injury_attributes = (
            detail.fields["伤势状态"].get("属性", {}) if detail.section == "伤势" else {}
        )
        use_location, use_purposes = self._use_profile(detail)
        return ItemInspectionResult(
            item_query,
            detail=detail,
            related_details=self._related_details(detail),
            weapon=weapon,
            held_grades=held,
            grade_previews=previews,
            law=law,
            use_location=use_location,
            use_purposes=use_purposes,
            bloodline=bloodline,
            awakening_tiers=awakening_tiers,
            environment_stages=tuple(stages),
            injury_percent_attributes=frozenset(
                name for name in injury_attributes if not is_base_attribute(name)
            ),
        )

    async def _grade_previews(
        self,
        detail: ItemDetail,
        requested: object | None,
        held: tuple[HeldGrade, ...],
        game_user_id: str,
    ) -> tuple[GradePreview, ...]:
        """丹药/构筑/阵法按品级算一份展示快照。"""

        if detail.section not in _GRADE_SECTIONS:
            return ()
        if detail.section == "阵法":
            grades = tuple(self._asset.grades())
            quantities = await self._formation_quantities(game_user_id, detail.item_id)
        else:
            if detail.fields.get("无品级"):
                grades = (self._asset.inventory_grade(detail.item_id, ""),)
            elif requested is not None:
                grades = (requested,)
            elif held:
                grades = tuple(self._asset.grade(value.grade_id) for value in held)
            else:
                grades = (self._asset.grade("01"),)
            quantities = {value.grade_id: value.quantity for value in held}
        battle_medicine = detail.section == "丹药" and self._medicine.is_battle(detail.item_id)
        recovery_medicine = detail.section == "丹药" and self._medicine.is_recovery(detail.item_id)
        previews: list[GradePreview] = []
        for grade in grades:
            if detail.section == "阵法":
                try:
                    assessment = self._formation.assess(detail.item_id, grade.name, ())
                except (FormationError, JsonDataError, KeyError):
                    stats = None
                else:
                    stats = FormationStats(
                        assessment.capacity, assessment.impact, assessment.nodes, assessment.transmission,
                    )
                previews.append(GradePreview(
                    grade.grade_id, grade.name, float(grade.ability_multiplier),
                    quantities.get(grade.grade_id, 0), formation_stats=stats,
                ))
                continue

            multiplier = float(grade.ability_multiplier)
            recovery_percentages = {}
            if recovery_medicine:
                recovery = self._medicine.recovery(detail.item_id, grade.grade_id)
                recovery_percentages = recovery.recovery_percentages
                fields = detail.fields
            elif battle_medicine:
                definition = self._medicine.battle(detail.item_id, grade.grade_id)
                prepared = self._medicine.prepared_status(definition)
                fields = {
                    **detail.fields,
                    "效果": {
                        **detail.fields["效果"],
                        "战前状态": definition.prepared_status,
                        "监听": prepared.listeners,
                    },
                }
            else:
                fields = _scale_fields(detail.fields, multiplier)
            controls = self._data.dataset("战斗规则")["行动"]["公共控制"]
            listener_text = ()
            card_text = ()
            if detail.section == "丹药":
                effect = fields.get("效果")
                if isinstance(effect, Mapping):
                    listener_text = medicine_listener_text(effect, controls)
            else:
                card_text = card_view_text(fields, controls)
            previews.append(
                GradePreview(
                    grade.grade_id,
                    grade.name,
                    multiplier,
                    quantities.get(grade.grade_id, 0),
                    fields,
                    listener_text=listener_text,
                    card_text=card_text,
                    recovery_percentages=recovery_percentages,
                )
            )
        return tuple(previews)

    def _use_profile(self, detail: ItemDetail) -> tuple[str, tuple[str, ...]]:
        """特殊丹药的使用地点与用途名；普通丹药没有地点门槛。"""

        if detail.section != "丹药" or not detail.fields.get("无品级"):
            return "", ()
        effect = detail.fields.get("效果")
        if not isinstance(effect, Mapping):
            return "", ()
        kind = str(effect.get("类型") or "").strip()
        if not kind:
            return "", ()
        dataset = self._data.dataset("使用规则")
        if "使用" in dataset:
            document = dataset.get("使用")
        elif len(dataset) == 1:
            document = next(iter(dataset.values()))
        else:
            document = dataset
        rows = document.get("使用方式") if isinstance(document, Mapping) else None
        if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
            return "", ()
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            if row.get("前缀") != detail.item_id[:2] or row.get("效果") != kind:
                continue
            location = str(row.get("地点") or "").strip()
            purposes: list[str] = []
            actions = row.get("帮助")
            if isinstance(actions, Sequence) and not isinstance(actions, (str, bytes)):
                for action in actions:
                    if isinstance(action, str) and action.startswith("帮助 "):
                        name = action.removeprefix("帮助 ").strip()
                        if name and name not in purposes:
                            purposes.append(name)
            return location, tuple(purposes or [kind])
        return "", ()

    async def _formation_quantities(
        self, game_user_id: str, formation_id: str
    ) -> dict[str, int]:
        if not str(game_user_id or "").strip():
            return {}
        try:
            entries = await self._asset.formation_entries(game_user_id)
        except AssetStateError:
            return {}
        counts: dict[str, int] = {}
        for entry in entries:
            if entry.content_id != formation_id or not entry.grade_id:
                continue
            counts[entry.grade_id] = counts.get(entry.grade_id, 0) + int(entry.quantity)
        return counts

    def id_aliases(self, sections: Sequence[str]) -> Mapping[str, str]:
        """「中文名 / 品级名 → 编号」的别名表。

        `sections` 是调用方要认的实体节——**范围由调用方定**（帮助那条给机器读的 `help` 命令
        只在自己列的那几节里认名称）；本口只负责把事实取出来。品级照资产核心的品级表来，
        连它的首字一起认（「黄」→ 01），不硬编码。
        """

        aliases: dict[str, str] = {}
        for section in sections:
            try:
                table = self._data.entities(section)
            except JsonDataError:
                continue
            for content_id, value in table.items():
                name = str(value.get("名称") or "").strip()
                if name and name not in aliases:
                    aliases[name] = str(content_id)
        for grade in self._asset.grades():
            grade_name = str(getattr(grade, "name", "") or "").strip()
            grade_id = str(getattr(grade, "grade_id", "") or "").strip()
            if not grade_name or not grade_id:
                continue
            for token in (grade_name, grade_name[:1]):
                aliases.setdefault(token, grade_id)
        return MappingProxyType(aliases)

    def id_alias_table(self) -> Mapping[str, str]:
        """编号帮助只替换在正式编号实体中唯一的名称。"""

        identifiers: dict[str, set[str]] = defaultdict(set)
        for entity in self._data.numbered_entities():
            name = str(entity.value.get("名称") or "").strip()
            if name:
                identifiers[name].add(entity.entity_id)
        return MappingProxyType({
            name: next(iter(ids)) for name, ids in identifiers.items() if len(ids) == 1
        })

    def is_race(self, entity_id: str) -> bool:
        """这个编号是不是种族（前缀 55）——百科页用它决定缺号时回哪一句。"""

        return str(entity_id or "").strip().startswith(_RACE_PREFIX)

    def catalog(self) -> BaikeCatalog:
        """百科总表：全部带编号的条目（编号实体 + 角色核心的种族）与登记表前缀计数。"""

        entries = self._catalog_entries()
        return BaikeCatalog(entries, self._prefix_rows(entries))

    def detail(self, entity_id: str) -> BaikeDetail | None:
        """单条详情。种族走角色核心的登记表（前缀 55），其余走编号实体索引。"""

        identifier = str(entity_id or "").strip()
        if not identifier:
            return None
        if identifier.startswith(_RACE_PREFIX):
            race = self._character.races().get(identifier) or self._find_race(
                identifier
            )
            if race is None:
                return None
            return BaikeDetail(
                identifier,
                str(race.get("名称") or ""),
                "种族",
                "",
                race,
                self.references(identifier, race),
            )
        record = next(
            (
                item
                for item in self._data.numbered_entities()
                if item.entity_id == identifier
            ),
            None,
        )
        if record is None:
            return None
        return BaikeDetail(
            identifier,
            str(record.value.get("名称") or identifier),
            str(record.section),
            str(record.number_category),
            record.value,
            self.references(identifier, record.value),
        )

    def references(self, entity_id: str, value: object) -> tuple[BaikeReference, ...]:
        """实体字段里指向别的实体的**编号式**引用。

        只认「6 位数字且确实在目录里」的值——名字式引用（器阶、卡池来源、属性名一类）不是带
        编号的实体，页面不生成链接。引用识别由玩法层负责，命令层只渲染结果。
        """

        catalog: dict[str, object] = {
            item.entity_id: item for item in self._data.numbered_entities()
        }
        for race in self._character.races().values():
            number = str(race.get("编号") or "")
            if number:
                catalog.setdefault(number, race)
        found: list[BaikeReference] = []
        seen: set[str] = set()

        def visit(path: str, node: object) -> None:
            if isinstance(node, Mapping):
                for key, child in node.items():
                    visit((path + "." + str(key)) if path else str(key), child)
                return
            if isinstance(node, (list, tuple)):
                for child in node:
                    visit(path, child)
                return
            text = str(node or "").strip()
            if (
                len(text) != 6
                or not text.isdigit()
                or text == entity_id
                or text in seen
            ):
                return
            target = catalog.get(text)
            if target is None:
                return
            seen.add(text)
            name = None
            if isinstance(target, Mapping):
                name = target.get("名称")
            if name is None:
                inner = getattr(target, "value", None)
                name = inner.get("名称") if isinstance(inner, Mapping) else None
            found.append(BaikeReference(path, text, str(name or text)))

        visit("", value)
        return tuple(found)

    def _catalog_entries(self) -> tuple[BaikeEntry, ...]:
        """全部带编号的条目：数据索引（种族已在内），按编号排序。"""

        rows = [
            BaikeEntry(
                str(entity.entity_id),
                str(entity.value.get("名称") or entity.entity_id),
                str(entity.section),
                str(entity.value.get("图片") or ""),
                str(entity.value.get("器阶") or ""),
            )
            for entity in self._data.numbered_entities()
        ]
        return tuple(
            sorted(
                (row for row in rows if row.entity_id), key=lambda row: row.entity_id
            )
        )

    def _prefix_rows(self, entries: Sequence[BaikeEntry]) -> tuple[BaikePrefixRow, ...]:
        """登记表里的前缀各数一数有多少条。

        只走登记表自己那一层键，不做遍历：正式 JSON 的结构由 `game.core.data` 建索引。
        """

        document = self._data.dataset("基础定义").get("编号") or {}
        registry = (
            document.get("编号前缀") or () if isinstance(document, Mapping) else ()
        )
        counted: dict[str, int] = {}
        for entry in entries:
            key = entry.entity_id[:2]
            counted[key] = counted.get(key, 0) + 1
        return tuple(
            BaikePrefixRow(
                str(row.get("前缀") or ""),
                str(row.get("主体") or ""),
                str(row.get("类别") or ""),
                counted.get(str(row.get("前缀") or ""), 0),
            )
            for row in registry
            if isinstance(row, Mapping)
        )

    def _find_race(self, entity_id: str) -> Mapping | None:
        """种族登记表按名字索引，详情按编号取，所以要按编号再找一遍。"""

        for race in self._character.races().values():
            if str(race.get("编号") or "") == entity_id:
                return race
        return None

    def enemy_identifiers(self) -> frozenset[str]:
        """敌人能被查的所有写法：编号与名字。"""

        """判据：显示用中文、隐式受理 id —— 所以两种写法都必须认。"""
        if self._enemy_ids is None:
            rows = self._data.entity_fields("敌人", ["编号", "名称"])
            found: set[str] = set()
            for key, value in rows:
                # 池成员键是编号；名字取定义里的「名称」，缺了才退回键。
                display = str(value.get("名称") or key)
                found.add(display)
                number = str(value.get("编号") or "")
                if number:
                    found.add(number)
            self._enemy_ids = frozenset(found)
        return self._enemy_ids

    def inspect_enemy(self, identifier: str) -> ItemDetail | None:
        """按敌人编号造一个可渲染的实体详情。"""

        if not self._initialized:
            raise RuntimeError("查看实体玩法微服务尚未初始化")
        wanted = str(identifier or "").strip()
        by_id = {
            str(value["编号"]): str(value.get("名称") or key)
            for key, value in self._data.entity_fields("敌人", ["编号", "名称"])
        }
        if wanted in by_id:
            number, name = wanted, by_id[wanted]
        else:
            by_name = {value: key for key, value in by_id.items()}
            number, name = by_name.get(wanted, ""), wanted
        if not number:
            return None
        entry = self._data.entity("敌人", number)
        fields = {str(key): value for key, value in entry.items() if key != "编号"}
        stage = self._enemy_stage(entry)
        if stage:
            fields["境界"] = stage
        return ItemDetail(
            item_id=number,
            category="敌人",
            name=name,
            description=str(entry.get("说明") or "").strip(),
            fields=MappingProxyType(fields),
            section="敌人",
            picture=str(entry.get("图片") or ""),
        )

    def _enemy_stage(self, entry: Mapping[str, object]) -> str:
        """按敌人等级区间匹配角色规则里的阶梯名；跨阶写「A~B」。"""

        rules = self._data.dataset("角色规则").get("敌方修士")
        tiers = rules.get("阶梯") if isinstance(rules, Mapping) else None
        level = entry.get("等级")
        if not isinstance(tiers, Sequence) or isinstance(tiers, (str, bytes)):
            return ""
        if (
            not isinstance(level, Sequence)
            or isinstance(level, (str, bytes))
            or len(level) != 2
        ):
            return ""
        low, high = int(level[0]), int(level[1])
        names: list[str] = []
        for tier in tiers:
            if not isinstance(tier, Mapping):
                continue
            span = tier.get("等级范围")
            if (
                not isinstance(span, Sequence)
                or isinstance(span, (str, bytes))
                or len(span) != 2
            ):
                continue
            if max(low, int(span[0])) <= min(high, int(span[1])):
                name = str(tier.get("阶梯") or "").strip()
                if name:
                    names.append(name)
        return " ~ ".join(names)

    async def _held_grades(
        self, game_user_id: str, content_id: str
    ) -> tuple[HeldGrade, ...]:
        """执行者持有该编号的品级。没创建人物、没持有，都按「未持有」处理。

        查看是公开查询：实体本身没有品级，能显示的唯一品级事实就是「我手里那份是哪一品」。
        """

        normalized = str(game_user_id or "").strip()
        if not normalized:
            return ()
        try:
            snapshot = await self._asset.snapshot(normalized)
        except (ValueError, AssetStateError):
            return ()
        found: dict[str, HeldGrade] = {}
        for entry in snapshot.entries:
            if entry.content_id != content_id or (not entry.grade_id and self._asset.inventory_grade_ids(content_id) != ("",)):
                continue
            previous = found.get(entry.grade_id)
            grade = self._asset.inventory_grade(entry.content_id, entry.grade_id)
            found[entry.grade_id] = HeldGrade(
                grade.grade_id,
                grade.name,
                float(grade.ability_multiplier),
                entry.quantity + (previous.quantity if previous else 0),
            )
        return tuple(sorted(found.values(), key=lambda item: item.multiplier))

    def related_details(self, detail: ItemDetail) -> tuple[ItemDetail, ...]:
        """公开的详情引用解析：敌人页也要用同一份构筑/卡名。"""

        return self._related_details(detail)

    def _related_details(self, detail: ItemDetail) -> tuple[ItemDetail, ...]:
        """解析详情实际引用的编号实体，供玩家页显示名称和真实效果。"""

        pending = list(_entity_references(detail.fields))
        resolved: list[ItemDetail] = []
        seen: set[str] = {detail.item_id}
        while pending:
            entity_id = pending.pop(0)
            if entity_id in seen:
                continue
            seen.add(entity_id)
            try:
                related = self._catalog.inspect_entity(entity_id)
            except ItemNotFoundError:
                continue
            resolved.append(related)
            pending.extend(_entity_references(related.fields))
            # 境界链是单向的（每个境界只写「下一境界」），要显示「从哪一段突破过来」得反查一次：
            # 扫全库找出 `下一境界` 指向已解析境界的那一条，一并放进 related 供渲染层用。
        for one in tuple(resolved):
            previous_id = self._previous_realm_id(one.item_id)
            if previous_id and previous_id not in seen:
                seen.add(previous_id)
                try:
                    resolved.append(self._catalog.inspect_entity(previous_id))
                except ItemNotFoundError:
                    continue
        return tuple(resolved)

    def _previous_realm_id(self, realm_id: str) -> str:
        """反查 `下一境界` 指向 `realm_id` 的那一条境界（数据驱动，不写死编号）。"""

        for record in self._data.numbered_entities():
            if str(record.section) != "境界":
                continue
            if str(record.value.get("下一境界") or "") == realm_id:
                return str(record.entity_id)
        return ""


def _entity_references(value: object) -> Iterator[str]:
    if isinstance(value, Mapping):
        for child in value.values():
            yield from _entity_references(child)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for child in value:
            yield from _entity_references(child)
    elif isinstance(value, str) and value.isdigit() and len(value) == 6:
        yield value


#: 器律走「器阶」体系（凡器/灵器/法器/法宝/后天灵宝），没有品级，不在品级预览之列。
_GRADE_SECTIONS = frozenset({"丹药", "功法", "真意", "阵法"})
_SCALE_KEYS = frozenset(
    {
        "数值",
        "属性",
        "永久属性",
        "威力倍率",
        "恢复百分比",
        "保留血气",
        "保留神魂",
        "护盾比例",
        "治疗比例",
    }
)
#: 伤害系数字段：只应在「造成伤害/双资源伤害/追加攻击」能力下缩放。
#: 战斗侧这些系数随 `威力倍率` 放大，文案必须如实同步，否则圣品显示仍是黄品值。
_DAMAGE_COEFFICIENT_KEYS = frozenset({"攻击系数", "神识系数"})


def _scale_fields(fields: Mapping[str, object], multiplier: float) -> dict[str, object]:
    value = plain(fields)
    assert isinstance(value, dict)
    _scale_node(value, multiplier)
    return value


def _scale_node(value: object, multiplier: float, ability: str = "") -> None:
    """按能力上下文放大展示用数值——品级「能力倍率」对全部效果统一缩放。

    - 通用数值键（`数值`/`属性`/…）照常缩放；
    - 伤害系数（`攻击系数`/`神识系数`）在造成伤害类能力下缩放；
    - 状态「效果」（添加状态）、形态「属性变化」（切换形态）同样缩放。
    """

    if isinstance(value, dict):
        # 效果能力节点：锁定当前能力上下文。
        node_ability = value.get("能力")
        current_ability = str(node_ability) if isinstance(node_ability, str) else ability
        for key, raw in list(value.items()):
            scaled = False
            if key in _SCALE_KEYS or (
                key in _DAMAGE_COEFFICIENT_KEYS
                and current_ability in {"造成伤害", "双资源伤害", "追加攻击"}
            ) or (
                key == "效果"
                and current_ability == "添加状态"
            ) or (
                key == "属性变化"
                and current_ability == "切换形态"
            ):
                if isinstance(raw, bool):
                    scaled = True
                elif isinstance(raw, (int, float)):
                    value[key] = round(float(raw) * multiplier, 4)
                    scaled = True
                elif isinstance(raw, dict):
                    for name, number in list(raw.items()):
                        if isinstance(number, (int, float)) and not isinstance(
                            number, bool
                        ):
                            raw[name] = round(float(number) * multiplier, 4)
                    scaled = True
                elif isinstance(raw, list):
                    value[key] = [
                        (
                            round(float(item) * multiplier, 4)
                            if isinstance(item, (int, float))
                            and not isinstance(item, bool)
                            else item
                        )
                        for item in raw
                    ]
                    scaled = True
            if not scaled:
                _scale_node(raw, multiplier, current_ability)
    elif isinstance(value, list):
        for raw in value:
            _scale_node(raw, multiplier, ability)


__all__ = ["ItemInspectionFeature"]
