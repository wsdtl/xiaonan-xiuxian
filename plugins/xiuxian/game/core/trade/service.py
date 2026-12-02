"""地点通用货架与购买事务。

双份设定：本注释 + 文档/规范/启动装载与Schema.md 第 26 条。
交易货架价格省略时读商品参考价再乘价格系数，不用类别基础价格。
"""

from __future__ import annotations

from plugins.xiuxian.game.core.database import replay_after_race

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import ceil

from plugins.xiuxian.game.core.asset import AssetService, AssetStateError, InventoryAdjustment
from plugins.xiuxian.game.core.character import (
    CharacterCultivationError,
    CharacterService,
    CharacterSpiritStoneInsufficientError,
    CharacterStateError,
)
from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    nonempty_text,
    require_mapping,
    nonnegative_int,
    positive_int,
)
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    LocationMutation,
    StateConflictError,
    TransactionCommand,
)
from plugins.xiuxian.game.core.location import LocationService, PlayerLocation
from plugins.xiuxian.game.core.world import LocationQuery, WorldService

from plugins.xiuxian.game.core.pagination import page_window
from .pricing import plan_trade_cost, reference_unit_price
from .contracts import (
    TradeCategorySummary,
    TradeConflictError,
    TradeError,
    TradeOverview,
    TradePage,
    TradeProduct,
    TradePurchaseCommand,
    TradePurchaseResult,
    TradeStatus,
)
from .failures import (
    CategoryMissing, GradeInvalid, PageInvalid, ProductMissing, QuantityInvalid, ShopUnavailable, StonesInsufficient, TradeRequestConflict, TradeStateChanged, TradeUnknown,
)


@dataclass(frozen=True)
class _Listing:
    category: str
    content_id: str
    name: str
    grade_ids: tuple[str, ...]
    prices: Mapping[str, int]
    delivery: str


@dataclass(frozen=True)
class _Store:
    location_name: str
    listings: tuple[_Listing, ...]


class TradeService:
    """解释地点通用货架，并原子交换人物灵石与商品。"""

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        world: WorldService,
        location: LocationService,
        character: CharacterService,
        asset: AssetService,
    ) -> None:
        self._data = data
        self._database = database
        self._world = world
        self._location = location
        self._character = character
        self._asset = asset
        self._initialized = False
        self._stores: dict[str, _Store] = {}
        self._currency = ""
        self._maximum_quantity = 0
        self._page_size = 0

    def initialize(self) -> TradeStatus:
        if self._initialized:
            raise RuntimeError("地点交易核心已经初始化")
        for ready, label in (
            (self._data.status().loaded, "JSON数据"),
            (self._database.status().initialized, "数据库核心"),
            (self._world.status().initialized, "世界核心"),
            (self._location.status().initialized, "位置核心"),
            (self._character.status().initialized, "角色核心"),
            (self._asset.status().initialized, "资产核心"),
        ):
            if not ready:
                raise RuntimeError(f"{label }必须先于地点交易核心启动")
        rules = require_mapping(
            self._data.dataset("交易规则").get("商店"),
            "玩法/行动/交易/规则/商店.json",
        )
        if rules.get("货币") != "灵石":
            raise JsonDataError("商店交易必须使用灵石")
        self._currency = rules["货币"]
        self._maximum_quantity = positive_int(
            rules.get("购买数量上限"), "交易.购买数量上限"
        )
        self._page_size = self._data.page_limit()

        shops = self._data.entities("地点商店")
        for file_id, value in shops.items():
            if not file_id.endswith("商店"):
                raise JsonDataError(f"地点商店文件名必须以商店结尾:{file_id }")
            location_name = file_id.removesuffix("商店")
            row = require_mapping(value, f"地点商店.{file_id }")
            unknown = set(row) - {"货架"}
            if unknown:
                raise JsonDataError(
                    f"地点商店 {location_name } 存在未知字段:{','.join (sorted (unknown ))}"
                )
            raw_shelves = row.get("货架")
            if not isinstance(raw_shelves, Sequence) or isinstance(
                raw_shelves, (str, bytes)
            ):
                raise JsonDataError(f"地点商店 {location_name }.货架必须是数组")
            listings: list[_Listing] = []
            seen: set[tuple[str, str]] = set()
            for index, raw in enumerate(raw_shelves):
                listings.extend(
                    self._load_shelf(
                        location_name,
                        index,
                        require_mapping(
                            raw, f"地点商店.{location_name }.货架[{index }]"
                        ),
                        seen,
                    )
                )
            if not listings:
                raise JsonDataError(f"地点商店 {location_name }.货架不能为空")
            self._stores[location_name] = _Store(location_name, tuple(listings))

        trading_locations = {
            value.name
            for value in self._world.map_view().locations
            if "交易" in value.available_functions
        }
        if trading_locations != set(self._stores):
            missing = sorted(trading_locations - set(self._stores))
            extra = sorted(set(self._stores) - trading_locations)
            raise JsonDataError(
                f"交易地点与商店文件不一致:缺少{missing or '无'},多余{extra or '无'}"
            )
        self._initialized = True
        return self.status()

    def status(self) -> TradeStatus:
        return TradeStatus(
            self._initialized,
            len(self._stores),
            self._maximum_quantity,
        )

    def minimum_weapon_price(self, content_id: str) -> int | None:
        """返回所有已加载货架上同编号武器的最低灵石售价。"""
        self._require_initialized()
        return min(
            (price for store in self._stores.values() for listing in store.listings
             if listing.category == "武器" and listing.content_id == content_id
             for price in listing.prices.values()),
            default=None,
        )

    async def overview(self, game_user_id: str) -> TradeOverview:
        store = await self._current_store(game_user_id)
        profile = await self._character.profile(game_user_id)
        counts: dict[str, int] = {}
        for listing in store.listings:
            counts[listing.category] = counts.get(listing.category, 0) + len(
                listing.grade_ids
            )
        return TradeOverview(
            store.location_name,
            profile.spirit_stones,
            tuple(
                TradeCategorySummary(category, count)
                for category, count in counts.items()
            ),
            self._currency,
        )

    async def page(self, game_user_id: str, category: str, page: int = 1) -> TradePage:
        normalized_category = str(category or "").strip()
        if not normalized_category:
            raise ShopUnavailable()
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise PageInvalid()
        store = await self._current_store(game_user_id)
        products = self._products(store, normalized_category)
        if not products:
            raise CategoryMissing(normalized_category)
        window = page_window(len(products), page, self._page_size, clamp=True)
        return TradePage(
            store.location_name,
            normalized_category,
            window.current,
            window.page_count,
            window.page_size,
            window.total,
            products[window.start : window.stop],
        )

    @replay_after_race("command")
    async def purchase(self, command: TradePurchaseCommand) -> TradePurchaseResult:
        game_user_id = _require_text(command.game_user_id, "game_user_id")
        request_id = _require_text(command.request_id, "request_id")
        identifier = _require_text(command.identifier, "购买内容")
        if (
            isinstance(command.quantity, bool)
            or not isinstance(command.quantity, int)
            or not 1 <= command.quantity <= self._maximum_quantity
        ):
            raise QuantityInvalid(self._maximum_quantity)
        try:
            grade_id = self._asset.grade(command.grade_id).grade_id
        except AssetStateError as exc:
            raise GradeInvalid() from exc
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is not None:
            if committed.receipt.business_type != "购买商品":
                raise TradeRequestConflict()
            return self._replayed_result(
                identifier, grade_id, command.quantity, committed.payload
            )

        location = await self._location.current(game_user_id)
        store = await self._current_store(game_user_id, location=location)
        location_guard = LocationMutation(
            game_user_id, location.xy, location.version, location.space_type,
            location.space_id, check_only=True,
        )
        matches = tuple(
            product
            for listing in store.listings
            for product in self._products_for_listing(listing)
            if product.grade_id == grade_id
            and (product.content_id == identifier or product.name == identifier)
        )
        if len(matches) != 1:
            raise ProductMissing(identifier)
        product = matches[0]
        cost = plan_trade_cost(product.unit_price, command.quantity)
        total_price = cost.total_price
        try:
            currency = await self._character.plan_spirit_stone_change(
                game_user_id, delta=-total_price
            )
        except CharacterSpiritStoneInsufficientError as exc:
            raise StonesInsufficient(exc.available, exc.required) from exc
        except (AssetStateError, CharacterCultivationError, CharacterStateError, JsonDataError) as exc:
            raise TradeUnknown() from exc
        if product.category == "武器":
            try:
                weapon_plan = await self._character.plan_weapon_batch(
                    game_user_id, ((product.content_id, "凡器", 1),) * command.quantity
                )
                after = weapon_plan.count
                receipt = await self._database.commit(
                    TransactionCommand(
                        game_user_id,
                        request_id,
                        "购买商品",
                        (*currency.operations, location_guard, *weapon_plan.operations),
                        {
                            "地点": store.location_name,
                            "请求标识": identifier,
                            "请求品级": grade_id,
                            "类别": product.category,
                            "编号": product.content_id,
                            "品级": product.grade_id,
                            "数量": command.quantity,
                            "单价": product.unit_price,
                            "总价": total_price,
                            "剩余灵石": currency.after,
                            "存入位置": "武器库",
                            "存入后数量": after,
                        },
                    )
                )
            except StateConflictError as exc:
                raise TradeStateChanged() from exc
            except IdempotencyConflictError as exc:
                raise TradeRequestConflict() from exc
            except (
                AssetStateError,
                CharacterCultivationError,
                CharacterStateError,
                JsonDataError,
            ) as exc:
                raise TradeUnknown() from exc
            return TradePurchaseResult(
                store.location_name,
                product,
                command.quantity,
                total_price,
                currency.after,
                after,
                receipt.replayed,
                delivery_before=max(0, after - command.quantity),
            )
        try:
            delivery_plan = await self._delivery_plan(
                game_user_id, product, command.quantity
            )
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id,
                    request_id,
                    "购买商品",
                    currency.operations + (location_guard, delivery_plan.operation,),
                    {
                        "地点": store.location_name,
                        "请求标识": identifier,
                        "请求品级": grade_id,
                        "类别": product.category,
                        "编号": product.content_id,
                        "品级": product.grade_id,
                        "数量": command.quantity,
                        "单价": product.unit_price,
                        "总价": total_price,
                        "剩余灵石": currency.after,
                        "存入位置": product.delivery,
                        "存入后数量": delivery_plan.after,
                    },
                )
            )
        except StateConflictError as exc:
            raise TradeStateChanged() from exc
        except IdempotencyConflictError as exc:
            raise TradeRequestConflict() from exc
        except (AssetStateError, CharacterCultivationError, JsonDataError) as exc:
            raise TradeUnknown() from exc
        return TradePurchaseResult(
            store.location_name,
            product,
            command.quantity,
            total_price,
            currency.after,
            delivery_plan.after,
            receipt.replayed,
            delivery_before=max(0, delivery_plan.after - command.quantity),
        )

    def _load_shelf(
        self,
        location_name: str,
        index: int,
        row: Mapping[str, object],
        seen: set[tuple[str, str]],
    ) -> tuple[_Listing, ...]:
        label = f"地点商店.{location_name }.货架[{index }]"
        unknown = set(row) - {"池名", "类别", "编号", "品级", "价格"}
        if unknown:
            raise JsonDataError(
                f"{label } 存在未知字段:{','.join (sorted (unknown ))}"
            )
        grade_ids = _positive_grade_ids(self._asset, row.get("品级"), f"{label }.品级")
        raw_price = row.get("价格")
        by_reference = raw_price is None or raw_price == "参考价"
        prices = {} if by_reference else _prices(raw_price, grade_ids, f"{label }.价格")
        pool = row.get("池名")
        category_value = row.get("类别")
        content_value = row.get("编号")
        if (pool is None) == (category_value is None):
            raise JsonDataError(f"{label } 必须且只能写 池 或 类别")
        if pool is not None:
            if content_value is not None:
                raise JsonDataError(f"{label }.池名 不能同时写 编号")
            category, members = self._pool_members(str(pool))
            if not members:
                raise JsonDataError(f"{label }.池名 为空:{pool }")
            delivery = _delivery_for(category)
            return tuple(
                self._listing(
                    category,
                    content_id,
                    grade_ids,
                    (
                        self._reference_prices(category, content_id, grade_ids, label)
                        if by_reference
                        else prices
                    ),
                    delivery,
                    seen,
                    label,
                )
                for content_id in members
            )
        category = _require_text(category_value, f"{label }.类别")
        content_id = _require_text(content_value, f"{label }.编号")
        delivery = _delivery_for(category)
        return (
            self._listing(
                category,
                content_id,
                grade_ids,
                (
                    self._reference_prices(category, content_id, grade_ids, label)
                    if by_reference
                    else prices
                ),
                delivery,
                seen,
                label,
            ),
        )

    def _listing(
        self,
        category: str,
        content_id: str,
        grade_ids: tuple[str, ...],
        prices: Mapping[str, int],
        delivery: str,
        seen: set[tuple[str, str]],
        label: str,
    ) -> _Listing:
        try:
            raw = self._data.entity(category, content_id)
        except JsonDataError as exc:
            raise JsonDataError(
                f"{label } 引用不存在的商品:{category }/{content_id }"
            ) from exc
        name = _require_text(raw.get("名称"), f"{label }.商品名称")
        for grade_id in grade_ids:
            key = (category, content_id + ":" + grade_id)
            if key in seen:
                raise JsonDataError(
                    f"{label } 重复上架:{category }/{content_id }/{grade_id }"
                )
            seen.add(key)
        return _Listing(category, content_id, name, grade_ids, prices, delivery)

    def _reference_prices(
        self,
        category: str,
        content_id: str,
        grade_ids: tuple[str, ...],
        label: str,
    ) -> Mapping[str, int]:
        try:
            raw = self._data.entity(category, content_id)
        except JsonDataError as exc:
            raise JsonDataError(
                f"{label } 引用不存在的商品:{category }/{content_id }"
            ) from exc
        reference = raw.get("参考价")
        if (
            isinstance(reference, bool)
            or not isinstance(reference, int)
            or reference <= 0
        ):
            raise JsonDataError(
                f"{label } 商品没有正数参考价:{category }/{content_id }"
            )
        return {
            grade_id: reference_unit_price(
                reference, self._asset.grade(grade_id).price_multiplier
            )
            for grade_id in grade_ids
        }

    def _pool_members(self, pool: str) -> tuple[str, tuple[str, ...]]:
        name = str(pool or "").strip()
        if not name:
            raise JsonDataError("货架池不能为空")
        if name in self._data.pools():
            section = self._data.pool_section(name)
            return section, tuple(sorted(self._data.pool_members((name,), section)))
        return name, tuple(sorted(self._data.all_members(name)))

    def _products(self, store: _Store, category: str) -> tuple[TradeProduct, ...]:
        result: list[TradeProduct] = []
        for listing in store.listings:
            if listing.category == category:
                result.extend(self._products_for_listing(listing))
        return tuple(
            sorted(result, key=lambda value: (value.content_id, value.grade_id))
        )

    def _products_for_listing(self, listing: _Listing) -> tuple[TradeProduct, ...]:
        return tuple(
            TradeProduct(
                listing.category,
                listing.content_id,
                listing.name,
                grade_id,
                self._asset.grade(grade_id).name,
                listing.prices[grade_id],
                listing.delivery,
                str(self._data.entity(listing.category, listing.content_id).get("图片") or ""),
            )
            for grade_id in listing.grade_ids
        )

    async def _delivery_plan(
        self, game_user_id: str, product: TradeProduct, quantity: int
    ) -> "_DeliveryPlan":
        if product.delivery == "纳戒":
            plan = await self._asset.plan_inventory_changes(
                game_user_id,
                (InventoryAdjustment(product.content_id, product.grade_id, quantity),),
            )
            change = next(
                item
                for item in plan.changes
                if item.item_id == product.content_id
                and item.grade.grade_id == product.grade_id
            )
            return _DeliveryPlan(plan.operations[0], change.after_quantity)
        if product.delivery == "器藏":
            plan = await self._asset.plan_law_reserve_acquisition(
                game_user_id, product.content_id, quantity
            )
            return _DeliveryPlan(plan.operation, plan.quantity_after)
        plan = await self._asset.plan_formation_reserve_acquisition(
            game_user_id, product.content_id, product.grade_id
        )
        return _DeliveryPlan(plan.operation, plan.quantity_after)

    def _replayed_result(
        self,
        identifier: str,
        grade_id: str,
        quantity: int,
        payload: Mapping[str, object],
    ) -> TradePurchaseResult:
        try:
            if (
                _require_text(payload.get("请求标识"), "交易事务.请求标识")
                != identifier
                or _require_text(payload.get("请求品级"), "交易事务.请求品级")
                != grade_id
                or positive_int(payload.get("数量"), "交易事务.数量") != quantity
            ):
                raise TradeConflictError("交易请求与已提交事务不一致", code="request_conflict")
            location_name = _require_text(payload.get("地点"), "交易事务.地点")
            category = _require_text(payload.get("类别"), "交易事务.类别")
            content_id = _require_text(payload.get("编号"), "交易事务.编号")
            grade = self._asset.grade(
                _require_text(payload.get("品级"), "交易事务.品级")
            )
            if grade.grade_id != grade_id:
                raise ValueError("交易事务品级不一致")
            name = _require_text(
                self._data.entity(category, content_id).get("名称"),
                "交易事务.商品名称",
            )
            unit_price = positive_int(payload.get("单价"), "交易事务.单价")
            total_price = positive_int(payload.get("总价"), "交易事务.总价")
            if total_price != unit_price * quantity:
                raise ValueError("交易事务总价不一致")
            spirit_stones_after = nonnegative_int(
                payload.get("剩余灵石"), "交易事务.剩余灵石"
            )
            delivery = _require_text(payload.get("存入位置"), "交易事务.存入位置")
            delivery_after = nonnegative_int(
                payload.get("存入后数量"), "交易事务.存入后数量"
            )
        except (AssetStateError, JsonDataError, TypeError, ValueError) as exc:
            raise TradeConflictError("已提交交易事务无法还原") from exc
        return TradePurchaseResult(
            location_name,
            TradeProduct(
                category,
                content_id,
                name,
                grade.grade_id,
                grade.name,
                unit_price,
                delivery,
                str(self._data.entity(category, content_id).get("图片") or ""),
            ),
            quantity,
            total_price,
            spirit_stones_after,
            delivery_after,
            True,
            delivery_before=max(0, delivery_after - quantity),
        )

    async def _current_store(
        self, game_user_id: str, *, location: PlayerLocation | None = None
    ) -> _Store:
        self._require_initialized()
        current = location if location is not None else await self._location.current(
            _require_text(game_user_id, "game_user_id")
        )
        if current.space_type != "地表":
            raise TradeError("当前位置没有交易功能", code="shop_unavailable")
        location = self._world.locate(LocationQuery(xy=current.xy))
        if not location.location_name or "交易" not in location.available_functions:
            raise TradeError("当前位置没有交易功能", code="shop_unavailable")
        try:
            return self._stores[location.location_name]
        except KeyError as exc:
            raise TradeError("当前位置缺少正式商店货架") from exc

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("地点交易核心尚未初始化")


@dataclass(frozen=True)
class _DeliveryPlan:
    operation: object
    after: int


def _delivery_for(category: str) -> str:
    """商品类别决定存入位置，不再由货架重复声明。"""

    if category == "武器":
        return "武器库"
    if category == "器律":
        return "器藏"
    if category == "阵法":
        return "阵藏"
    return "纳戒"


def _prices(value: object, grade_ids: tuple[str, ...], label: str) -> Mapping[str, int]:
    raw = require_mapping(value, label)
    if set(raw) != set(grade_ids):
        raise JsonDataError(f"{label } 必须为每个品级写价格,且不能多写")
    return {
        grade_id: positive_int(raw.get(grade_id), f"{label }.{grade_id }")
        for grade_id in grade_ids
    }


def _positive_grade_ids(
    asset: AssetService, value: object, label: str
) -> tuple[str, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise JsonDataError(f"{label }必须是字符串数组")
    result = tuple(str(item).strip() for item in value)
    if (
        not result
        or any(not item for item in result)
        or len(result) != len(set(result))
    ):
        raise JsonDataError(f"{label }不能为空,重复或包含空值")
    for grade_id in result:
        asset.grade(grade_id)
    return result


def _require_text(value: object, label: str) -> str:
    return nonempty_text(value, label, error=JsonDataError)


__all__ = ["TradeService"]
