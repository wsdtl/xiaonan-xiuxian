"""武器回收报价、确认和结算。"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from plugins.xiuxian.game.core.asset import AssetEntry, AssetService, AssetStateError
from plugins.xiuxian.game.core.character import (
    CharacterService, CharacterStateError, WeaponRecyclePlan, WeaponRetentionError,
)
from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService, positive_int, require_mapping
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    StateAddress,
    StateConflictError,
    StateMutation,
    TransactionCommand,
    replay_after_race,
)
from plugins.xiuxian.game.core.trade import TradeService
from ...core.service_base import InitializedService

_PREVIEW_STATE = "weapon_recycle_preview"
_PREVIEW_BUSINESS = "预览武器回收"
_SETTLEMENT = "武器回收"


class WeaponRecycleError(ValueError):
    """无法生成确认单或完成武器回收。"""


class TiandaoHuishouFeature(InitializedService):
    """编排单件武器回收，资产变更由所属核心规划。"""

    def __init__(
        self, data: JsonDataService, character: CharacterService, assets: AssetService,
        database: DatabaseService, trade: TradeService,
    ) -> None:
        super().__init__(
            "天道回收尚未初始化",
            "天道回收已经初始化",
        )
        self._data = data
        self._character = character
        self._assets = assets
        self._database = database
        self._trade = trade

    def initialize(self) -> None:
        self._require_uninitialized()
        rule = require_mapping(
            self._data.dataset("天道回收规则").get("武器回收"), "天道回收.武器回收",
        )
        self._rate = positive_int(rule.get("回收比例百分数"), "回收比例百分数")
        self._seconds = positive_int(rule.get("确认有效秒数"), "确认有效秒数")
        if self._rate >= 100:
            raise JsonDataError("武器回收比例须低于 100%")
        self._database.register_temporary(state_types=(_PREVIEW_STATE,), business_types=(_PREVIEW_BUSINESS,))
        self._initialized = True

    async def weapon_page(self, owner: str, page: int) -> tuple[int, tuple[AssetEntry, ...]]:
        if page < 1:
            raise WeaponRecycleError("请填写有效页码.")
        limit, total, entries = await self._assets.weapon_inventory_page(owner, page)
        pages = max(1, (total + limit - 1) // limit)
        if page > pages:
            raise WeaponRecycleError(f"武器列表只有{pages}页.")
        return pages, entries

    def _payout(self, content_id: str) -> int:
        item = self._data.entity("武器", content_id)
        reference = positive_int(item.get("参考价"), f"武器 {content_id} 参考价")
        payout = reference * self._rate // 100
        floor_price = self._trade.minimum_weapon_price(content_id)
        return min(payout, floor_price - 1) if floor_price is not None else payout

    async def _recycle_plan(self, owner: str, uid: str) -> WeaponRecyclePlan:
        try:
            return await self._character.plan_weapon_recycle(owner, uid)
        except WeaponRetentionError as exc:
            raise WeaponRecycleError(f"回收后至少须保留{exc.minimum}把武器.") from exc
        except CharacterStateError as exc:
            raise WeaponRecycleError("你未持有该武器实例.") from exc

    async def weapon_recycle_preview(self, owner: str, uid: str) -> Mapping[str, object]:
        plan = await self._recycle_plan(owner, uid)
        instance = plan.instance
        content_id = str(instance.value["编号"])
        item = self._data.entity("武器", content_id)
        payout = self._payout(content_id)
        if payout <= 0:
            raise WeaponRecycleError("该武器暂无可用回收报价.")

        replacement_name = ""
        if plan.replacement_uid:
            replacement = await self._database.get(StateAddress(owner, "weapon_instance", plan.replacement_uid))
            if replacement is None:
                raise WeaponRecycleError("武器库已变化,请重新预览.")
            replacement_name = str(
                replacement.value.get("名称") or self._data.entity("武器", replacement.value["编号"])["名称"]
            )
        confirmation = uuid4().hex
        expires = datetime.now(timezone.utc) + timedelta(seconds=self._seconds)
        old = await self._database.get(StateAddress(owner, _PREVIEW_STATE, "main"))
        value = {
            "确认码": confirmation,
            "武器": uid,
            "编号": content_id,
            "名称": str(instance.value.get("名称") or item["名称"]),
            "器阶": instance.value["器阶"],
            "等级": instance.value["等级"],
            "经验": instance.value["经验"],
            "器律": [self._data.entity("器律", law)["名称"] for law in instance.value.get("器律") or () if law],
            "替补武器": plan.replacement_uid,
            "替补名称": replacement_name,
            "灵石": payout,
            "武器版本": instance.version,
            "装备版本": plan.slot_change.expected_version,
            "截止": expires.isoformat(),
            "有效秒数": self._seconds,
        }
        try:
            await self._database.commit(TransactionCommand(
                owner, f"weapon-recycle-preview-{confirmation}", _PREVIEW_BUSINESS,
                (StateMutation(owner, _PREVIEW_STATE, "main", value, old.version if old else 0),),
                {},
            ))
        except StateConflictError as exc:
            raise WeaponRecycleError("确认单已变化,请重新预览.") from exc
        return value

    @replay_after_race(user_parameter="owner")
    async def weapon_recycle_confirm(self, owner: str, request_id: str, confirmation: str) -> Mapping[str, object]:
        committed = await self._database.committed_transaction(owner, request_id)
        if committed is not None:
            if (committed.receipt.business_type != _SETTLEMENT
                    or committed.payload.get("确认码") != confirmation):
                raise WeaponRecycleError("请求编号已用于不同操作.")
            return committed.payload

        preview = await self._database.get(StateAddress(owner, _PREVIEW_STATE, "main"))
        if preview is None or preview.value["确认码"] != confirmation:
            raise WeaponRecycleError("确认单已失效,请重新预览.")
        value = preview.value
        expires = datetime.fromisoformat(value["截止"])
        if datetime.now(timezone.utc) >= expires:
            raise WeaponRecycleError("确认单已过期,请重新预览.")

        plan = await self._recycle_plan(owner, value["武器"])
        if (plan.instance.version != value["武器版本"]
                or plan.slot_change.expected_version != value["装备版本"]
                or plan.replacement_uid != value["替补武器"]):
            raise WeaponRecycleError("武器库已变化,请重新预览.")
        if value["灵石"] != self._payout(value["编号"]):
            raise WeaponRecycleError("回收报价已变化,请重新预览.")
        try:
            reward = await self._assets.plan_spirit_stone_deposit(owner, value["灵石"])
            receipt = {field: value[field] for field in (
                "确认码", "武器", "编号", "名称", "器阶", "等级", "灵石", "替补武器", "替补名称",
            )}
            await self._database.commit(TransactionCommand(
                owner, request_id, _SETTLEMENT,
                (
                    plan.slot_change, plan.removal, *reward.operations,
                    # 完整正文守卫可识别普通临时清理后复用同一版本的新确认单。
                    StateMutation(owner, _PREVIEW_STATE, "main", value, preview.version, check_only=True),
                ),
                receipt, expires_at=expires,
            ))
        except AssetStateError as exc:
            raise WeaponRecycleError("灵石发放失败,请重新预览.") from exc
        except (StateConflictError, IdempotencyConflictError) as exc:
            raise WeaponRecycleError("确认单或资产已变化,请重新预览.") from exc
        return receipt
