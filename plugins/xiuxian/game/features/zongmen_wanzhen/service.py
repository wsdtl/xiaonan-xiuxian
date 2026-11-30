"""万珍殿查询、存入与宗主发放编排。"""

from __future__ import annotations

from collections.abc import Sequence

from collections.abc import Mapping
from math import ceil

from plugins.xiuxian.game.core.asset import AssetEntry, AssetService
from plugins.xiuxian.game.core.character import CharacterService
from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    nonempty_text,
    number_prefixes,
    positive_int,
)
from plugins.xiuxian.game.core.innate_treasure import (
    InnateTreasureError,
    InnateTreasureService,
)
from plugins.xiuxian.game.core.location import LocationService
from plugins.xiuxian.game.core.player_state import PlayerStateService
from plugins.xiuxian.game.core.sect import SectService
from plugins.xiuxian.game.core.sect_assets import (DonateProductRequest, GrantProductRequest, SectAssetEntry, SectAssetError, SectAssetService)

from plugins.xiuxian.game.features.presentation import (
    ItemRefError,
    parse_item_ref,
    project_dungeon_buttons,
    require_mapping,
)
from plugins.xiuxian.game.features.zongmen.service import require_cave

from .contracts import (
    WanzhenAction,
    WanzhenCandidate,
    WanzhenEntry,
    WanzhenFeatureError,
    WanzhenOwnProduct,
    WanzhenPage,
    WanzhenTransferResult,
)
from .failures import (
    CategoryInvalid, ClaimFormat, DonateFormat, EntryAmbiguous, FormationAmbiguous, FormationMissing, IssueFormat, ItemFormat, LawAmbiguous, MedicineMissing, MemberAmbiguous, NotMember, PageInvalid, QueryFormat, QuantityInvalid,
)
from plugins.xiuxian.game.core.sect_assets import SectAssetFailure


def _has_cjk(value: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in value)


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
        self._initialized = False
        self._buttons: tuple[Mapping[str, str], ...] = ()
        self._page_limit = 0
        self._guard_rule = ""
        self._categories: tuple[tuple[str, tuple[str, ...]], ...] = ()

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("万珍殿玩法已经初始化")
        if not self._assets.status().initialized:
            raise RuntimeError("宗门公共资产核心必须先于万珍殿玩法启动")
        rule = require_mapping(
            self._data.dataset("万珍殿存储规则").get("万珍殿"), "万珍殿规则"
        )
        storing = require_mapping(rule.get("存入"), "万珍殿.存入")
        distribution = require_mapping(rule.get("发放"), "万珍殿.发放")
        store_guard = nonempty_text(storing.get("状态守卫"), "万珍殿.存入.状态守卫")
        grant_guard = nonempty_text(
            distribution.get("状态守卫"), "万珍殿.发放.状态守卫"
        )
        if store_guard != grant_guard:
            raise JsonDataError("万珍殿存入和发放必须使用同一状态守卫")
        # 存入只收三类成品，声明写在数据里（`成品类别` 与 `存入.允许类别` 必须一致）。
        if list(storing.get("允许类别") or ()) != list(rule.get("成品类别") or ()):
            raise JsonDataError("万珍殿存入允许类别必须与成品类别一致")
        self._guard_rule = store_guard
        self._page_limit = self._data.page_limit()
        raw_categories = self._data.dataset("万珍殿分类").get("分类")
        if not isinstance(raw_categories, Sequence) or isinstance(
            raw_categories, (str, bytes)
        ):
            raise JsonDataError("万珍殿分类必须是字典列表")
        categories: list[tuple[str, tuple[str, ...]]] = []
        for raw_category in raw_categories:
            category_row = require_mapping(raw_category, "万珍殿分类[]")
            name = str(category_row.get("名称") or "").strip()
            if not name:
                raise JsonDataError("万珍殿分类名称与子类必须完整")
            if "前缀类别" in category_row:
                if "子类" in category_row:
                    raise JsonDataError(
                        f"万珍殿.{name }.子类与前缀类别不能同时写"
                    )
                source = str(category_row.get("前缀类别") or "").strip()
                if not source:
                    raise JsonDataError("万珍殿.前缀类别不能为空")
                sub = tuple(
                    row.subject
                    for row in number_prefixes(
                        self._data, source, wanzhen_listed=True
                    )
                )
            else:
                subcategories = category_row.get("子类")
                if not isinstance(subcategories, Sequence) or isinstance(
                    subcategories, (str, bytes)
                ):
                    raise JsonDataError("万珍殿分类名称与子类必须完整")
                sub = tuple(str(value or "").strip() for value in subcategories)
            if not sub or any(not value for value in sub):
                raise JsonDataError("万珍殿子类不能为空")
            categories.append((name, sub))
        self._categories = tuple(categories)
        self._buttons = project_dungeon_buttons(
            self._data.dataset("万珍殿页面按钮").get("按钮"), "万珍殿按钮"
        )
        self._initialized = True

    def categories(self) -> tuple[tuple[str, tuple[str, ...]], ...]:
        return self._categories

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
                button["条件"],
                button["命令"].format_map(variables),
                button["行为"],
                button["样式"],
            )
            for button in self._buttons
            if button["条件"] in conditions
        )

    async def enter(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> WanzhenEntry:
        """解析万珍殿根命令；分支与参数合规只由本玩法判定。"""

        raw = " ".join(str(raw_message or "").split())
        spec = {"命令": raw}
        if raw.split(" ", 1)[0] in {"捐入", "发放", "领取"}:
            try:
                replay = await self._assets.replay_transfer(game_user_id, request_id, spec)
            except SectAssetFailure:
                raise
            except SectAssetError as exc:
                raise WanzhenFeatureError(str(exc), reason=exc.reason) from exc
            if replay is not None:
                return WanzhenEntry("transferred", transfer=self._transfer_result(replay))
        head, _, rest = raw.partition(" ")
        try:
            if head == "捐入":
                return await self._enter_donate(game_user_id, request_id, rest, spec)
            if head == "发放":
                return await self._enter_grant(game_user_id, request_id, rest, spec)
            if head == "领取":
                return await self._enter_claim(game_user_id, request_id, rest, spec)
        except (WanzhenFeatureError, ItemRefError) as exc:
            if head in {"捐入", "发放", "领取"}:
                try:
                    replay = await self._assets.replay_transfer(game_user_id, request_id, spec)
                except SectAssetFailure:
                    raise
                except SectAssetError as replay_error:
                    raise WanzhenFeatureError(str(replay_error), reason=replay_error.reason) from replay_error
                if replay is not None:
                    return WanzhenEntry("transferred", transfer=self._transfer_result(replay))
            raise
        parts = raw.split()
        if len(parts) > 2:
            raise QueryFormat()
        category = parts[0] if parts else "全部"
        page = self._positive(parts[1], "万珍殿页码") if len(parts) == 2 else 1
        return WanzhenEntry("page", page=await self.page(game_user_id, category, page))

    async def _enter_donate(
        self, game_user_id: str, request_id: str, raw: str, spec: Mapping[str, object]
    ) -> WanzhenEntry:
        parts = str(raw or "").split()
        categories = {name for name, _sub in self._categories}
        if not parts or parts[0] not in categories:
            raise DonateFormat()
        category = parts[0]
        if category == "阵法" and len(parts) == 2:
            name_word = parts[1]
            try:
                ref = parse_item_ref(name_word)
            except ItemRefError:
                ref = None
            if ref is not None and ref.extra:
                identifier = await self._formation_key(game_user_id, name_word)
            elif ref is not None and (ref.grade or ref.treasure):
                identifier = await self._formation_key(
                    game_user_id, ref.item, grade=ref.grade, treasure=ref.treasure,
                )
            else:
                identifier = await self._formation_key(game_user_id, name_word)
            grade_or_key, quantity = identifier, 1
        elif category == "器律" and len(parts) == 3:
            identifier, grade_or_key = parts[1], ""
            quantity = self._positive(parts[2], "数量")
        elif category == "丹药" and len(parts) in {3, 4}:
            if len(parts) == 4:
                identifier, grade_or_key = parts[1], parts[2]
            else:
                ref = parse_item_ref(parts[1])
                identifier, grade_or_key = ref.item, ref.grade
            quantity = self._positive(parts[-1], "数量")
        else:
            raise DonateFormat()
        return WanzhenEntry(
            "transferred",
            transfer=await self.donate(
                game_user_id,
                request_id,
                category,
                identifier,
                grade_or_key,
                quantity,
                request_spec=spec,
            ),
        )

    async def _enter_grant(
        self, game_user_id: str, request_id: str, raw: str, spec: Mapping[str, object]
    ) -> WanzhenEntry:
        parts = str(raw or "").split()
        if len(parts) not in {2, 3}:
            raise IssueFormat()
        quantity = self._positive(parts[2], "数量") if len(parts) == 3 else 1
        entry_key = await self.resolve_vault_entry(game_user_id, parts[1])
        return WanzhenEntry(
            "transferred",
            transfer=await self.grant(
                game_user_id, request_id, parts[0], entry_key, quantity, request_spec=spec
            ),
        )

    async def _enter_claim(
        self, game_user_id: str, request_id: str, raw: str, spec: Mapping[str, object]
    ) -> WanzhenEntry:
        parts = str(raw or "").split()
        if len(parts) not in {1, 2}:
            raise ClaimFormat()
        quantity = self._positive(parts[1], "数量") if len(parts) == 2 else 1
        entry_key = await self.resolve_vault_entry(game_user_id, parts[0])
        return WanzhenEntry(
            "transferred",
            transfer=await self.claim(game_user_id, request_id, entry_key, quantity, request_spec=spec),
        )

    async def _formation_key(
        self, game_user_id: str, wanted: str, *, grade: str = "", treasure: str = ""
    ) -> str:
        return await self.resolve_formation_entry(
            game_user_id, str(wanted or "").strip(), grade=grade, treasure=treasure
        )

    def _positive(self, value: str, label: str) -> int:
        try:
            number = int(value) if value.isdecimal() else 0
        except ValueError:
            number = 0
        if number < 1:
            reason = "页码无效" if label == "万珍殿页码" else "数量无效"
            raise WanzhenFeatureError(reason=reason)
        return number

    async def page(
        self, game_user_id: str, category: str = "全部", page: int = 1
    ) -> WanzhenPage:
        await require_cave(
            self._sect,
            self._location,
            game_user_id,
            error=WanzhenFeatureError,
            facility="万珍殿",
            error_kinds=True,
        )
        normalized = str(category or "全部").strip()
        allowed = ("全部", *(name for name, _sub in self._categories))
        if normalized not in allowed:
            raise CategoryInvalid()
        page_number = positive_int(page, "万珍殿页码", WanzhenFeatureError)
        try:
            vault = await self._assets.wanzhen(game_user_id)
        except SectAssetFailure:
            raise
        except SectAssetFailure:
            raise
        except SectAssetError as exc:
            raise WanzhenFeatureError(str(exc), reason=exc.reason) from exc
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
            identifier = str(entry.treasure_id or "").strip()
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
        text = str(query or "").strip()
        if not text:
            return None
        exact = next((entry for entry in entries if entry.entry_key == text), None)
        if exact is not None:
            return exact
        if ":" in text:
            for entry in entries:
                if entry.entry_key == text:
                    return entry
            return None
        mode = "id" if text.isdecimal() else ("name" if _has_cjk(text) else "raw")
        if mode == "raw":
            return None
        grade_hint = ""
        parts = text.split(None, 1)
        if (
            len(parts) == 2
            and not _has_cjk(parts[0])
            and parts[0].endswith(("品", "阶"))
        ):
            grade_hint, text = parts[0], parts[1].strip()
        bare = ""
        if text.endswith("]") and "[" in text:
            head, _, bare = text[:-1].partition("[")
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
            raise EntryAmbiguous(
                text,
                len(matched),
                tuple(
                    WanzhenCandidate(entry.grade_name, entry.entry_key)
                    for entry in matched[:4]
                ),
            )
        return None

    @staticmethod
    def _entry_hits(
        entry: SectAssetEntry,
        text: str,
        mode: str,
        grade_hint: str,
        bare: str,
        names: dict[str, str],
    ) -> bool:
        """一条条目是否命中玩家写法。"""

        if mode == "id":
            if str(entry.content_id) != text:
                return False
        elif str(entry.name) != text:
            return False
        if grade_hint and grade_hint not in str(entry.grade_name):
            return False
        if bare:
            identifier = str(entry.treasure_id or "")
            if not identifier or names.get(identifier, identifier) != bare:
                return False
        return True

    async def resolve_vault_entry(self, game_user_id: str, query: str) -> str:
        """万珍殿里把玩家写法换成条目键；认不出就**原样返回**，由核心按自己的话回绝。

        发放与宗门战锁阵共用这一份——它们看的都是本宗万珍殿。
        """
        try:
            vault = await self._assets.wanzhen(game_user_id)
        except SectAssetFailure:
            raise
        except SectAssetError as exc:
            # 未入宗之类的核心异常别让它冒到派发层；翻成本层的话，文案保持核心那句。
            raise WanzhenFeatureError(str(exc), reason=exc.reason) from exc
        entry = self.match_entry(vault.entries, query)
        return entry.entry_key if entry is not None else str(query or "").strip()

    async def own_products(self, game_user_id: str) -> tuple[WanzhenOwnProduct, ...]:
        """查询玩家自己持有的成品及其灵宝效果。"""

        snapshot = await self._asset.snapshot(game_user_id)
        products: list[WanzhenOwnProduct] = []
        for entry in snapshot.entries:
            identifier = str(entry.treasure_id or "")
            treasure_name = identifier
            treasure_effect = None
            if identifier:
                try:
                    treasure = self._innate_treasure.resolve(identifier)
                except (InnateTreasureError, KeyError, JsonDataError):
                    pass
                else:
                    treasure_name = treasure.name
                    treasure_effect = treasure.effect
            products.append(
                WanzhenOwnProduct(
                    category=str(entry.category),
                    subcategory=str(entry.subcategory),
                    content_id=str(entry.content_id),
                    entry_key=str(entry.instance_key),
                    grade_id=str(entry.grade_id),
                    quantity=int(entry.quantity or 0),
                    name=str(
                        entry.name or entry.content_id
                    ),
                    treasure_id=identifier,
                    treasure_name=treasure_name,
                    treasure_effect=treasure_effect,
                )
            )
        return tuple(products)

    async def resolve_formation_entry(
        self, game_user_id: str, wanted: str, *, grade: str = "", treasure: str = ""
    ) -> str:
        """把玩家写的阵法换成他**个人阵藏**里的条目键。

        与万珍殿公共库存的查询分开。查无结果或存在多条时，返回可用于提示的事实。
        """

        text = str(wanted or "").strip()
        entries = await self._asset.formation_entries(game_user_id)
        exact = next((entry for entry in entries if entry.instance_key == text), None)
        if exact is not None:
            return exact.instance_key
        names = self._treasure_names(entries)
        matched = [
            entry
            for entry in entries
            if text in {str(entry.name), str(entry.content_id)}
            and self._ref_hits(entry, grade, treasure, names)
        ]
        if not matched:
            raise FormationMissing(text, 0, ())
        if len(matched) > 1:
            raise FormationAmbiguous(
                text,
                len(matched),
                tuple(
                    WanzhenCandidate(
                        entry.grade_name or "",
                        entry.name,
                        names.get(entry.treasure_id, entry.treasure_id) or "",
                    )
                    for entry in matched[:4]
                ),
            )
        return str(matched[0].instance_key)

    def _ref_hits(
        self,
        entry: AssetEntry,
        grade: str,
        treasure: str,
        names: Mapping[str, str],
    ) -> bool:
        """统一语法给的三件套是否与这条条目对得上。"""

        if grade or treasure:
            return self._grade_hits(entry, grade) and self._treasure_hits(
                entry, treasure, names
            )
        return True

    def _grade_hits(self, entry: AssetEntry, grade: str) -> bool:
        """品级槽：品级编号或品级名前缀对得上即可；空槽不设限。"""

        text = str(grade or "").strip()
        if not text:
            return True
        words = {
            str(entry.grade_id or ""),
            str(entry.grade_name or ""),
        }
        return any(word and word.startswith(text) for word in words)

    def _treasure_hits(
        self, entry: AssetEntry, treasure: str, names: Mapping[str, str]
    ) -> bool:
        """灵宝槽：灵宝名或编号前缀对得上即可；空槽不设限；写了灵宝但条目没有就不算命中。"""

        text = str(treasure or "").strip()
        if not text:
            return True
        identifier = str(entry.treasure_id or "")
        if not identifier:
            return False
        return names.get(identifier, identifier).startswith(
            text
        ) or identifier.startswith(text)

    @staticmethod
    def _transfer_result(result) -> WanzhenTransferResult:
        return WanzhenTransferResult(
            "存入" if result.action == "捐入" else result.action,
            result.entry, result.target_name, result.replayed,
        )

    async def donate(
        self, game_user_id: str, request_id: str, category: str,
        identifier: str, grade_or_key: str, quantity: int, *,
        request_spec: Mapping[str, object] | None = None,
    ) -> WanzhenTransferResult:
        spec = request_spec if request_spec is not None else {
            "操作": "捐入", "类别": category, "原查询": identifier,
            "品级或条目": grade_or_key, "数量": quantity,
        }
        try:
            replay = await self._assets.replay_transfer(game_user_id, request_id, spec)
            if replay is not None:
                return self._transfer_result(replay)
            if category == "阵法":
                content_id, grade_or_key = "", identifier
            else:
                content_id = self._resolve_content(category, identifier)
            result = await self._assets.donate_product(DonateProductRequest(
                game_user_id=game_user_id,
                request_id=request_id,
                category=category,
                content_id=content_id,
                grade_or_key=grade_or_key,
                quantity=quantity,
                request_spec=spec,
            ))
            return self._transfer_result(result)
        except (SectAssetError, WanzhenFeatureError) as exc:
            try:
                replay = await self._assets.replay_transfer(game_user_id, request_id, spec)
            except SectAssetFailure:
                raise
            except SectAssetError as replay_error:
                raise WanzhenFeatureError(str(replay_error), reason=replay_error.reason) from replay_error
            if replay is not None:
                return self._transfer_result(replay)
            if isinstance(exc, (SectAssetFailure, WanzhenFeatureError)):
                raise
            raise WanzhenFeatureError(str(exc), reason=exc.reason) from exc

    async def grant(
        self, game_user_id: str, request_id: str, target: str,
        entry_key: str, quantity: int, *,
        request_spec: Mapping[str, object] | None = None,
    ) -> WanzhenTransferResult:
        spec = request_spec if request_spec is not None else {
            "操作": "发放", "目标查询": target, "条目": entry_key, "数量": quantity,
        }
        try:
            replay = await self._assets.replay_transfer(game_user_id, request_id, spec)
            if replay is not None:
                return self._transfer_result(replay)
            target_user, _ = await self._resolve_member(game_user_id, target)
            result = await self._assets.grant_product(GrantProductRequest(
                game_user_id=game_user_id,
                request_id=request_id,
                target_user_id=target_user,
                entry_key=entry_key,
                quantity=quantity,
                request_spec=spec,
            ))
            return self._transfer_result(result)
        except (SectAssetError, WanzhenFeatureError) as exc:
            try:
                replay = await self._assets.replay_transfer(game_user_id, request_id, spec)
            except SectAssetFailure:
                raise
            except SectAssetError as replay_error:
                raise WanzhenFeatureError(str(replay_error), reason=replay_error.reason) from replay_error
            if replay is not None:
                return self._transfer_result(replay)
            if isinstance(exc, (SectAssetFailure, WanzhenFeatureError)):
                raise
            raise WanzhenFeatureError(str(exc), reason=exc.reason) from exc

    async def claim(
        self, game_user_id: str, request_id: str, entry_key: str, quantity: int, *,
        request_spec: Mapping[str, object] | None = None,
    ) -> WanzhenTransferResult:
        spec = request_spec if request_spec is not None else {
            "操作": "领取", "条目": entry_key, "数量": quantity,
        }
        try:
            replay = await self._assets.replay_transfer(game_user_id, request_id, spec)
            if replay is not None:
                return self._transfer_result(replay)
            result = await self._assets.grant_product(GrantProductRequest(
                game_user_id=game_user_id,
                request_id=request_id,
                target_user_id=game_user_id,
                entry_key=entry_key,
                quantity=quantity,
                action="领取",
                request_spec=spec,
            ))
            return self._transfer_result(result)
        except (SectAssetError, WanzhenFeatureError) as exc:
            try:
                replay = await self._assets.replay_transfer(game_user_id, request_id, spec)
            except SectAssetFailure:
                raise
            except SectAssetError as replay_error:
                raise WanzhenFeatureError(str(replay_error), reason=replay_error.reason) from replay_error
            if replay is not None:
                return self._transfer_result(replay)
            if isinstance(exc, (SectAssetFailure, WanzhenFeatureError)):
                raise
            raise WanzhenFeatureError(str(exc), reason=exc.reason) from exc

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
                raise MedicineMissing(query, 0, ())
            return matches[0]
        if normalized_category == "阵法":
            return ""
        if normalized_category != "器律":
            raise CategoryInvalid()
        entities = self._data.entities(normalized_category)
        if query in entities:
            return query
        matches = tuple(
            content_id
            for content_id, value in entities.items()
            if str(value.get("名称") or "").strip() == query
        )
        if len(matches) != 1:
            raise LawAmbiguous()
        return matches[0]

    async def _resolve_member(self, game_user_id: str, query: str) -> tuple[str, str]:
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise NotMember()
        members = await self._sect.members(member.sect_id)
        profiles = await self._character.public_profiles(
            tuple(value.game_user_id for value in members)
        )
        normalized = str(query or "").strip()
        direct = next(
            (value for value in profiles if value.game_user_id == normalized), None
        )
        if direct is not None:
            return direct.game_user_id, direct.name
        matches = tuple(value for value in profiles if value.name == normalized)
        if len(matches) != 1:
            raise MemberAmbiguous()
        return matches[0].game_user_id, matches[0].name


__all__ = ["WanzhenFeature"]
