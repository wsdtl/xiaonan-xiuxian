"""万珍殿查询、存入与宗主发放编排。"""

from __future__ import annotations

from collections.abc import Sequence

from collections.abc import Mapping
from math import ceil
from types import MappingProxyType

from game.core.asset import AssetEntry, AssetService
from game.core.character import CharacterService
from game.core.data import (
    JsonDataError,
    JsonDataService,
    nonempty_text as _text,
    positive_int as _positive_int,
)
from game.core.innate_treasure import (
    InnateTreasureError,
    InnateTreasureService,
    effect_text,
)
from game.core.location import LocationService
from game.core.player_state import PlayerStateService
from game.core.sect import SectService
from game.core.sect_assets import SectAssetEntry, SectAssetError, SectAssetService

from game.features.presentation import (
    ItemRef,
    ItemRefError,
    format_item_ref,
    parse_item_ref,
    project_dungeon_buttons,
    require_mapping,
)

from .contracts import (
    WanzhenAction,
    WanzhenCopy,
    WanzhenEntry,
    WanzhenFeatureError,
    WanzhenOwnProduct,
    WanzhenPage,
    WanzhenTransferResult,
)


def _has_cjk(value: str) -> bool:
    return any('\u4e00' <= ch <= '\u9fff' for ch in value)


class WanzhenFeature:
    """只编排万珍殿核心，不拥有个人资产或成员关系。"""

    def __init__(
        self,
        data: JsonDataService,
        assets: SectAssetService,
        character: CharacterService,
        sect: SectService,
        location: LocationService,
        player_state: PlayerStateService,
        innate_treasure: InnateTreasureService,
        asset: AssetService,
    ) -> None:
        self._data = data
        self._assets = assets
        self._asset = asset
        self._character = character
        self._sect = sect
        self._location = location
        self._player_state = player_state
        self._innate_treasure = innate_treasure
        self._copy: WanzhenCopy | None = None
        self._buttons: tuple[Mapping[str, str], ...] = ()
        self._page_limit = 0
        self._guard_rule = ""
        self._categories: tuple[tuple[str, tuple[str, ...]], ...] = ()

    def initialize(self) -> None:
        if self._copy is not None:
            raise RuntimeError("万珍殿玩法已经初始化")
        if not self._assets.status().initialized:
            raise RuntimeError("宗门公共资产核心必须先于万珍殿玩法启动")
        rule = require_mapping(self._data.dataset("万珍殿存储规则").get("万珍殿"), "万珍殿规则")
        storing = require_mapping(rule.get("存入"), "万珍殿.存入")
        distribution = require_mapping(rule.get("发放"), "万珍殿.发放")
        store_guard = _text(storing.get("状态守卫"), "万珍殿.存入.状态守卫")
        grant_guard = _text(distribution.get("状态守卫"), "万珍殿.发放.状态守卫")
        if store_guard != grant_guard:
            raise JsonDataError("万珍殿存入和发放必须使用同一状态守卫")
        # 存入只收五类成品，声明写在数据里（`成品类别` 与 `存入.允许类别` 必须一致）。
        if list(storing.get("允许类别") or ()) != list(rule.get("成品类别") or ()):
            raise JsonDataError("万珍殿存入允许类别必须与成品类别一致")
        self._guard_rule = store_guard
        self._page_limit = _positive_int(rule.get("每页上限"), "万珍殿.每页上限")
        raw_categories = self._data.dataset("万珍殿分类").get("分类")
        if not isinstance(raw_categories, Sequence) or isinstance(
            raw_categories, (str, bytes)
        ):
            raise JsonDataError("万珍殿分类必须是字典列表")
        categories: list[tuple[str, tuple[str, ...]]] = []
        for raw_category in raw_categories:
            category_row = require_mapping(raw_category, "万珍殿分类[]")
            name = str(category_row.get("名称") or "").strip()
            subcategories = category_row.get("子类")
            if not name or not isinstance(subcategories, Sequence) or isinstance(
                subcategories, (str, bytes)
            ):
                raise JsonDataError("万珍殿分类名称与子类必须完整")
            sub = tuple(str(value or "").strip() for value in subcategories)
            if any(not value for value in sub):
                raise JsonDataError("万珍殿子类不能为空")
            categories.append((name, sub))
        self._categories = tuple(categories)
        raw_copy = require_mapping(self._data.dataset("万珍殿页面文案").get("文本"), "万珍殿展示")
        self._copy = WanzhenCopy(
            MappingProxyType({str(key): str(value) for key, value in raw_copy.items()})
        )
        self._buttons = project_dungeon_buttons(
            self._data.dataset("万珍殿页面按钮").get("按钮"), "万珍殿按钮"
        )

    def copy(self) -> WanzhenCopy:
        if self._copy is None:
            raise RuntimeError("万珍殿玩法尚未初始化")
        return self._copy

    def categories(self) -> tuple[tuple[str, tuple[str, ...]], ...]:
        return self._categories

    def _line(
        self,
        key: str,
        fallback: str,
        values: Mapping[str, object] | None = None,
    ) -> str:
        """从展示数据取一句话并填占位符；键缺了就用兜底句。

        **不许把 KeyError 或 TypeError 抛给玩家**：文案是数据，代码只负责把事实填进去。
        """

        template = str(self.copy().text.get(key) or "").strip()
        return (template or fallback).format_map(values or {})

    def page_actions(self, value: WanzhenPage) -> tuple[WanzhenAction, ...]:
        variables = {
            "分类": value.category,
            "上一页": str(value.page - 1),
            "下一页": str(value.page + 1),
        }
        conditions = {""}
        if value.page > 1:
            conditions.add("有上一页")
        if value.page < value.page_count:
            conditions.add("有下一页")
        return tuple(
            WanzhenAction(
                button["编号"],
                button["名称"],
                button["命令"].format_map(variables),
                button["行为"],
                button["样式"],
            )
            for button in self._buttons
            if button["条件"] in conditions
        )

    async def enter(
        self, user_id: str, request_id: str, raw_message: str
    ) -> WanzhenEntry:
        """解析万珍殿根命令；分支与参数合规只由本玩法判定。"""

        raw = str(raw_message or "").strip()
        head, _, rest = raw.partition(" ")
        if head == "捐入":
            return await self._enter_donate(user_id, request_id, rest)
        if head == "发放":
            return await self._enter_grant(user_id, request_id, rest)
        if head == "领取":
            return await self._enter_claim(user_id, request_id, rest)
        parts = raw.split()
        if len(parts) > 2:
            raise WanzhenFeatureError("格式：万珍殿 [类别] [页码]")
        category = parts[0] if parts else "全部"
        page = self._positive(parts[1], "万珍殿页码") if len(parts) == 2 else 1
        return WanzhenEntry("page", page=await self.page(user_id, category, page))

    async def _enter_donate(
        self, user_id: str, request_id: str, raw: str
    ) -> WanzhenEntry:
        parts = str(raw or "").split()
        categories = {name for name, _sub in self._categories}
        if not parts or parts[0] not in categories:
            raise WanzhenFeatureError("格式：万珍殿 捐入 类别 内容 ...")
        category = parts[0]
        if category == "阵法" and 2 <= len(parts) <= 3:
            name_word = parts[1]
            old_qualifier = parts[2] if len(parts) == 3 else ""
            try:
                ref = parse_item_ref(name_word)
            except ItemRefError:
                ref = None
            if ref is not None and (ref.grade or ref.treasure):
                wanted = format_item_ref(
                    ItemRef(item=ref.item, treasure=ref.treasure)
                )
                identifier = await self._formation_key(
                    user_id, wanted, ref.grade or old_qualifier
                )
            else:
                identifier = await self._formation_key(
                    user_id, name_word, old_qualifier
                )
            grade_or_key, quantity = identifier, 1
        elif category == "器律" and len(parts) == 3:
            identifier, grade_or_key = parts[1], ""
            quantity = self._positive(parts[2], "数量")
        elif category in {"丹药", "真意", "气机"} and len(parts) in {3, 4}:
            if len(parts) == 4:
                identifier, grade_or_key = parts[1], parts[2]
            else:
                ref = parse_item_ref(parts[1])
                identifier, grade_or_key = ref.item, ref.grade
            quantity = self._positive(parts[-1], "数量")
        else:
            raise WanzhenFeatureError("万珍殿存入参数与类别不匹配")
        return WanzhenEntry(
            "transferred",
            transfer=await self.donate(
                user_id,
                request_id,
                category,
                identifier,
                grade_or_key,
                quantity,
            ),
        )

    async def _enter_grant(
        self, user_id: str, request_id: str, raw: str
    ) -> WanzhenEntry:
        parts = str(raw or "").split()
        if len(parts) not in {2, 3}:
            raise WanzhenFeatureError("格式：万珍殿 发放 目标 条目编号 [数量]")
        quantity = self._positive(parts[2], "数量") if len(parts) == 3 else 1
        entry_key = await self.resolve_vault_entry(user_id, parts[1])
        return WanzhenEntry(
            "transferred",
            transfer=await self.grant(
                user_id, request_id, parts[0], entry_key, quantity
            ),
        )

    async def _enter_claim(
        self, user_id: str, request_id: str, raw: str
    ) -> WanzhenEntry:
        parts = str(raw or "").split()
        if len(parts) not in {1, 2}:
            raise WanzhenFeatureError("格式：万珍殿 领取 条目 [数量]")
        quantity = self._positive(parts[1], "数量") if len(parts) == 2 else 1
        entry_key = await self.resolve_vault_entry(user_id, parts[0])
        return WanzhenEntry(
            "transferred",
            transfer=await self.claim(
                user_id, request_id, entry_key, quantity
            ),
        )

    async def _formation_key(
        self, user_id: str, wanted: str, qualifier: str
    ) -> str:
        query = str(wanted or "").strip()
        bracket = ""
        if query.endswith("]") and "[" in query:
            head, _, bracket = query[:-1].partition("[")
            head, bracket = head.strip(), bracket.strip()
            if head.isdecimal():
                text = self.copy().text
                raise WanzhenFeatureError(
                    str(text.get("阵法编号别带方括号") or "阵法编号别带方括号").format(
                        number=head
                    )
                )
            query = head
        if bracket and not qualifier:
            qualifier = bracket
        return await self.resolve_formation_entry(
            user_id, query, qualifier, treasure=bracket
        )

    def _positive(self, value: str, label: str) -> int:
        if not value.isdecimal() or int(value) < 1:
            raise WanzhenFeatureError(f"{label}必须是正整数")
        return int(value)

    async def page(
        self, user_id: str, category: str = "全部", page: int = 1
    ) -> WanzhenPage:
        await self._require_cave(user_id)
        normalized = str(category or "全部").strip()
        allowed = ("全部", *(name for name, _sub in self._categories))
        if normalized not in allowed:
            raise WanzhenFeatureError(f"万珍殿不支持分类：{normalized or '<空>'}")
        page_number = _positive_int(page, "万珍殿页码", WanzhenFeatureError)
        try:
            vault = await self._assets.wanzhen(user_id)
        except SectAssetError as exc:
            raise WanzhenFeatureError(str(exc)) from exc
        entries = tuple(
            value
            for value in vault.entries
            if normalized == "全部" or value.category == normalized
        )
        page_count = max(1, ceil(len(entries) / self._page_limit))
        current = min(page_number, page_count)
        offset = (current - 1) * self._page_limit
        window = entries[offset : offset + self._page_limit]
        return WanzhenPage(
            normalized,
            current,
            page_count,
            len(entries),
            window,
            self._treasure_names(window),
        )

    def _treasure_names(self, entries: Sequence[SectAssetEntry]) -> dict[str, str]:
        """条目上的先天灵宝编号换成名字（给渲染层查表用；查不到就退回编号）。"""

        names: dict[str, str] = {}
        for entry in entries:
            identifier = str(getattr(entry, "treasure_id", "") or "").strip()
            if not identifier or identifier in names:
                continue
            try:
                names[identifier] = self._innate_treasure.resolve(identifier).name
            except (InnateTreasureError, KeyError, JsonDataError):
                names[identifier] = identifier
        return names

    def match_entry(
        self, entries: Sequence[SectAssetEntry], query: str
    ) -> SectAssetEntry | None:
        """把玩家写法在一批条目里换成唯一那一条；找不到或多条说不清返回 None。

        写法按《阵法说明》第五节的「字符类别即界限」：
        含 `:` 是整条**条目键**（原汁原味）；只有数字是**内容编号**；
        含中文是**名字写法**——`名称`、`品级前缀 名称`、`名称[灵宝名]`，`数字[名字]` 这种混写不认。
        万珍殿发放、宗门战锁阵都用这一份，别各写一套。
        """
        text = str(query or '').strip()
        if not text:
            return None
        if ':' in text:
            for entry in entries:
                if entry.entry_key == text:
                    return entry
            return None
        mode = 'id' if text.isdecimal() else ('name' if _has_cjk(text) else 'raw')
        if mode == 'raw':
            return None
        grade_hint = ''
        parts = text.split(None, 1)
        if len(parts) == 2 and not _has_cjk(parts[0]) and parts[0].endswith(('品', '阶')):
            grade_hint, text = parts[0], parts[1].strip()
        bare = ''
        if text.endswith(']') and '[' in text:
            head, _, bare = text[:-1].partition('[')
            head, bare = head.strip(), bare.strip()
            if head.isdecimal():
                return None
            text = head
        names = self._treasure_names(entries)
        matched = [
            entry
            for entry in entries
            if self._entry_hits(entry, text, mode, grade_hint, bare, names)
        ]
        if len(matched) == 1:
            return matched[0]
        if len(matched) > 1:
            raise WanzhenFeatureError(
                self._line(
                    "条目说不清",
                    "万珍殿里有{count}条「{name}」：{entries}。请补上品级（或灵宝名）再说一次。",
                    {
                        "count": len(matched),
                        "name": text,
                        "entries": "、".join(
                            entry.grade_name + entry.entry_key
                            for entry in matched[:4]
                        ),
                    },
                )
            )
        return None

    @staticmethod
    def _entry_hits(entry: SectAssetEntry, text: str, mode: str, grade_hint: str, bare: str, names: dict[str, str]) -> bool:
        """一条条目是否命中玩家写法。"""

        if mode == 'id':
            if str(getattr(entry, 'content_id', '')) != text:
                return False
        elif str(getattr(entry, 'name', '')) != text:
            return False
        if grade_hint and grade_hint not in str(getattr(entry, 'grade_name', '')):
            return False
        if bare:
            identifier = str(getattr(entry, 'treasure_id', '') or '')
            if not identifier or names.get(identifier, identifier) != bare:
                return False
        return True

    async def resolve_vault_entry(self, user_id: str, query: str) -> str:
        """万珍殿里把玩家写法换成条目键；认不出就**原样返回**，由核心按自己的话回绝。

        发放与宗门战锁阵共用这一份——它们看的都是本宗万珍殿。
        """
        try:
            vault = await self._assets.wanzhen(user_id)
        except SectAssetError as exc:
            # 未入宗之类的核心异常别让它冒到派发层；翻成本层的话，文案保持核心那句。
            raise WanzhenFeatureError(str(exc)) from exc
        entry = self.match_entry(vault.entries, query)
        return entry.entry_key if entry is not None else str(query or '').strip()

    async def own_products(self, user_id: str) -> tuple[WanzhenOwnProduct, ...]:
        """玩家自己持有的成品——只读台「我有什么可以捐」的事实来源。

        名称取自条目自带的 `name`（不再按类别逐个试取）；灵宝那两栏走核心的类型投影
        （`treasure_line`/`effect_text`），本包不另写一份能力摘要。
        """

        snapshot = await self._asset.snapshot(user_id)
        names = self._treasure_names(snapshot.entries)
        products: list[WanzhenOwnProduct] = []
        for entry in snapshot.entries:
            identifier = str(getattr(entry, "treasure_id", "") or "")
            treasure_name = names.get(identifier, identifier) if identifier else ""
            treasure_effect = ""
            if identifier:
                try:
                    treasure_effect = effect_text(
                        self._innate_treasure.resolve(identifier).effect
                    )
                except (InnateTreasureError, KeyError, JsonDataError):
                    treasure_effect = ""
            products.append(
                WanzhenOwnProduct(
                    category=str(getattr(entry, "category", "")),
                    subcategory=str(getattr(entry, "subcategory", "")),
                    content_id=str(getattr(entry, "content_id", "")),
                    entry_key=str(getattr(entry, "instance_key", "")),
                    grade_id=str(getattr(entry, "grade_id", "")),
                    quantity=int(getattr(entry, "quantity", 0) or 0),
                    name=str(getattr(entry, "name", "") or getattr(entry, "content_id", "")),
                    treasure_id=identifier,
                    treasure_name=treasure_name,
                    treasure_effect=treasure_effect,
                )
            )
        return tuple(products)

    async def resolve_formation_entry(
        self, user_id: str, wanted: str, qualifier: str = "", *, grade: str = "", treasure: str = ""
    ) -> str:
        """把玩家写的阵法换成他**个人阵藏**里的条目键。

        认不出或多条说不清，都用万珍殿展示数据里的话回绝（与页面同一套写法）。
        与 `resolve_vault_entry` 的区别只在看哪一份条目：这里是玩家自己的阵藏，
        那里是本宗万珍殿。
        """

        text = str(wanted or "").strip()
        entries = await self._asset.formation_entries(user_id)
        names = self._treasure_names(entries)
        matched = [
            entry
            for entry in entries
            if text in {str(entry.name), str(entry.content_id)}
            and self._ref_hits(entry, qualifier, grade, treasure, names)
        ]
        if not matched:
            raise WanzhenFeatureError(
                self._line("阵法找不到", "你的阵藏里没有「{name}」。", {"name": text})
            )
        if len(matched) > 1:
            raise WanzhenFeatureError(
                self._line(
                    "阵法说不清",
                    "阵藏里有{count}条「{name}」：{entries}。请补上品级（或灵宝名）再说一次。",
                    {
                        "count": len(matched),
                        "name": text,
                        "entries": "、".join(
                            self._formation_label(entry, names)
                            for entry in matched[:4]
                        ),
                    },
                )
            )
        return str(matched[0].instance_key)

    def _qualifier_hits(
        self, entry: AssetEntry, qualifier: str, names: Mapping[str, str]
    ) -> bool:
        """补的限定词（品级编号、品级名或灵宝名）是否与这条条目对得上。"""

        text = str(qualifier or "").strip()
        if not text:
            return True
        identifier = str(getattr(entry, "treasure_id", "") or "")
        words = {
            str(getattr(entry, "grade_id", "") or ""),
            str(getattr(entry, "grade_name", "") or ""),
            names.get(identifier, identifier) if identifier else "",
        }
        return any(word and word.startswith(text) for word in words)

    def _ref_hits(
        self,
        entry: AssetEntry,
        qualifier: str,
        grade: str,
        treasure: str,
        names: Mapping[str, str],
    ) -> bool:
        """统一语法给的三件套是否与这条条目对得上；两槽都空时退回旧的模糊限定词。"""

        if grade or treasure:
            return self._grade_hits(entry, grade) and self._treasure_hits(entry, treasure, names)
        return self._qualifier_hits(entry, qualifier, names)

    def _grade_hits(self, entry: AssetEntry, grade: str) -> bool:
        """品级槽：品级编号或品级名前缀对得上即可；空槽不设限。"""

        text = str(grade or "").strip()
        if not text:
            return True
        words = {
            str(getattr(entry, "grade_id", "") or ""),
            str(getattr(entry, "grade_name", "") or ""),
        }
        return any(word and word.startswith(text) for word in words)

    def _treasure_hits(self, entry: AssetEntry, treasure: str, names: Mapping[str, str]) -> bool:
        """灵宝槽：灵宝名或编号前缀对得上即可；空槽不设限；写了灵宝但条目没有就不算命中。"""

        text = str(treasure or "").strip()
        if not text:
            return True
        identifier = str(getattr(entry, "treasure_id", "") or "")
        if not identifier:
            return False
        return names.get(identifier, identifier).startswith(text) or identifier.startswith(text)

    def _formation_label(self, entry: AssetEntry, names: Mapping[str, str]) -> str:
        """「品级名称[灵宝名]」——回绝文案里摆候选用的写法（统一语法：连写不分隔）。"""

        grade = str(getattr(entry, "grade_name", "") or "")
        shown = str(getattr(entry, "name", "") or "")
        identifier = str(getattr(entry, "treasure_id", "") or "")
        if identifier:
            shown = shown + "[" + names.get(identifier, identifier) + "]"
        return (grade + shown).strip()

    async def donate(
        self,
        user_id: str,
        request_id: str,
        category: str,
        identifier: str,
        grade_or_key: str,
        quantity: int,
    ) -> WanzhenTransferResult:
        await self._require_write(user_id)
        content_id = self._resolve_content(category, identifier)
        if category == "阵法":
            content_id, grade_or_key, quantity = "", identifier, 1
        try:
            result = await self._assets.donate_product(
                user_id,
                request_id,
                category,
                content_id,
                grade_or_key,
                quantity,
            )
        except SectAssetError as exc:
            raise WanzhenFeatureError(str(exc)) from exc
        if result.entry is None:
            raise WanzhenFeatureError("万珍殿存入结果缺少条目")
        return WanzhenTransferResult("存入", result.entry)

    async def grant(
        self,
        user_id: str,
        request_id: str,
        target: str,
        entry_key: str,
        quantity: int,
    ) -> WanzhenTransferResult:
        await self._require_write(user_id)
        target_id, target_name = await self._resolve_member(user_id, target)
        try:
            result = await self._assets.grant_product(
                user_id, request_id, target_id, entry_key, quantity
            )
        except SectAssetError as exc:
            raise WanzhenFeatureError(str(exc)) from exc
        if result.entry is None:
            raise WanzhenFeatureError("万珍殿发放结果缺少条目")
        return WanzhenTransferResult("发放", result.entry, target_name)

    async def claim(
        self,
        user_id: str,
        request_id: str,
        entry_key: str,
        quantity: int,
    ) -> WanzhenTransferResult:
        """宗主/长老从万珍殿直接取一份到自己阵藏/纳戒。"""

        await self._require_write(user_id)
        profile = await self._character.profile(user_id)
        try:
            result = await self._assets.grant_product(
                user_id, request_id, user_id, entry_key, quantity
            )
        except SectAssetError as exc:
            raise WanzhenFeatureError(str(exc)) from exc
        if result.entry is None:
            raise WanzhenFeatureError("万珍殿领取结果缺少条目")
        return WanzhenTransferResult("领取", result.entry, profile.name)

    def _resolve_content(self, category: str, identifier: str) -> str:
        normalized_category = str(category or "").strip()
        query = str(identifier or "").strip()
        if normalized_category == "丹药":
            # 丹药不在基础物品目录里（那份只收灵植/灵矿/兽宝），它有自己的实体表。
            entities = self._data.entities("丹药")
            if query in entities:
                return query
            matches = tuple(
                content_id
                for content_id, value in entities.items()
                if str(value.get("名称") or "").strip() == query
            )
            if len(matches) != 1:
                raise WanzhenFeatureError(
                    self._line(
                        "丹药找不到",
                        f"纳戒里没有「{query}」这味丹药",
                        {"name": query},
                    )
                )
            return matches[0]
        if normalized_category == "阵法":
            return ""
        if normalized_category not in {"真意", "气机", "器律"}:
            raise WanzhenFeatureError(
                f"万珍殿不支持分类：{normalized_category or '<空>'}"
            )
        entities = self._data.entities(normalized_category)
        if query in entities:
            return query
        matches = tuple(
            content_id
            for content_id, value in entities.items()
            if str(value.get("名称") or "").strip() == query
        )
        if len(matches) != 1:
            raise WanzhenFeatureError(
                f"没有找到唯一{normalized_category}：{query or '<空>'}"
            )
        return matches[0]

    async def _resolve_member(self, user_id: str, query: str) -> tuple[str, str]:
        member = await self._sect.membership(user_id)
        if member is None:
            raise WanzhenFeatureError("尚未加入宗门")
        members = await self._sect.members(member.sect_id)
        profiles = await self._character.public_profiles(
            tuple(value.user_id for value in members)
        )
        normalized = str(query or "").strip()
        direct = next(
            (value for value in profiles if value.user_id == normalized), None
        )
        if direct is not None:
            return direct.user_id, direct.name
        matches = tuple(value for value in profiles if value.name == normalized)
        if len(matches) != 1:
            raise WanzhenFeatureError("没有找到唯一的本宗成员")
        return matches[0].user_id, matches[0].name

    async def _require_write(self, user_id: str) -> None:
        await self._require_cave(user_id)
        result = await self._player_state.authorize(user_id, self._guard_rule)
        if not result.allowed:
            raise WanzhenFeatureError(result.reason)

    async def _require_cave(self, user_id: str) -> None:
        member = await self._sect.membership(user_id)
        if member is None:
            raise WanzhenFeatureError("尚未加入宗门")
        sect = await self._sect.sect(member.sect_id)
        current = await self._location.current(user_id)
        if (
            sect is None
            or current.space_type != "芥子空间"
            or current.space_id != sect.space_id
        ):
            raise WanzhenFeatureError("只有在本宗芥子空间才能使用万珍殿")


__all__ = ["WanzhenFeature"]
