"""聚合本宗道藏并把借阅功法写入人物当前有效构筑。"""

from __future__ import annotations

from plugins.xiuxian.game.core.sect import SectMember, SectService

from collections.abc import Mapping, Sequence

from plugins.xiuxian.game.core.asset import AssetService, ItemRef, format_item_ref
from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    require_mapping,
    positive_int,
    strict_text,
    nonempty_text,
    sequence,
)
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    DatabaseMutation,
    SharedEntityMutation,
    SharedMemberMutation,
    IdempotencyConflictError,
    StateAddress,
    StateConflictError,
    StateMutation,
    TransactionCommand,
)
from plugins.xiuxian.game.core.growth import GrowthService

from .contracts import (
    SectBorrowPlan,
    SectBorrowResult,
    SectLibraryConflictError,
    SectLibraryError,
    SectLibraryMembershipError,
    SectLibraryStatus,
    SectLibraryView,
    SectTechnique,
    SectTechniqueLookupError,
)

#: 借阅失效条件：三条都要在规则里声明，且不得多写（规则与实现对得上才启动）。
INVALIDATION_CONDITIONS = ("退出宗门", "被逐出宗门", "宗门解散")


class SectLibraryService:
    """藏经阁只共享功法使用权，不改变个人道藏所有权。"""

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        sect: SectService,
        asset: AssetService,
        growth: GrowthService,
    ) -> None:
        self._data = data
        self._database = database
        self._sect = sect
        self._asset = asset
        self._growth = growth
        self._initialized = False

    def initialize(self) -> SectLibraryStatus:
        if self._initialized:
            raise RuntimeError("藏经阁核心已经初始化")
        rule = require_mapping(
            self._data.dataset("藏经阁借阅规则").get("藏经阁"), "宗门/藏经阁.json"
        )
        source = require_mapping(rule.get("来源"), "藏经阁.来源")
        borrow = require_mapping(rule.get("借阅"), "藏经阁.借阅")
        if source.get("类别") != "功法" or source.get("同编号处理") != "取最高品级":
            raise JsonDataError("藏经阁必须按功法编号聚合本宗最高品级")
        if borrow.get("所有权") != "不转移":
            raise JsonDataError("藏经阁借阅的所有权必须不转移")
        if (
            borrow.get("品级") != "借入时固定,来源变化不追溯"
            or borrow.get("提交校验") != "当前本宗最高品级"
        ):
            raise JsonDataError("藏经阁须在提交时核验本宗最高品级,成功后固定借入品级")
        if _invalidation_conditions(borrow.get("失效条件")) != INVALIDATION_CONDITIONS:
            raise JsonDataError(
                "藏经阁借阅的失效条件必须是退出宗门,被逐出宗门与宗门解散"
            )
        self._initialized = True
        return self.status()

    def status(self) -> SectLibraryStatus:
        return SectLibraryStatus(self._initialized)

    async def view(self, game_user_id: str) -> SectLibraryView:
        member = await self._member(game_user_id)
        return SectLibraryView(member.sect_id, await self._techniques(member.sect_id))

    async def resolve_technique(self, game_user_id: str, identifier: str) -> SectTechnique:
        """按与正式借阅一致的编号或名称查询本宗功法。"""
        view = await self.view(game_user_id)
        return self._resolve(view.techniques, identifier)

    async def replay_borrow(
        self, game_user_id: str, request_id: str, identifier: str, slot: int
    ) -> SectBorrowResult | None:
        """回放当前完整回执；原始查询与槽位必须一致，不重查当前宗门或品级。"""
        positive_int(slot, "功法槽位", error=SectLibraryError)
        query = strict_text(identifier, "功法编号或名称", error=SectLibraryError)
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is None:
            return None
        if committed.receipt.business_type != "藏经阁借阅":
            raise SectLibraryConflictError("请求编号已经用于其他操作", request_conflict=True)
        payload = committed.payload
        required = {
            "请求功法",
            "宗门编号",
            "功法编号",
            "功法名称",
            "品级",
            "品级名称",
            "槽位",
        }
        if set(payload) != required:
            raise SectLibraryError("藏经阁借阅回执字段不完整")
        if payload["请求功法"] != query or payload["槽位"] != slot:
            raise SectLibraryConflictError("请求编号已经用于不同的借阅参数", request_conflict=True)
        positive_int(payload["槽位"], "借阅回执.槽位", error=SectLibraryError)
        for key in required - {"槽位"}:
            strict_text(payload[key], f"借阅回执.{key}", error=SectLibraryError)
        return SectBorrowResult(
            slot,
            SectTechnique(
                payload["功法编号"],
                payload["功法名称"],
                payload["品级"],
                payload["品级名称"],
            ),
            True,
        )

    async def borrow_target(
        self, game_user_id: str, identifier: str, slot: int
    ) -> SectBorrowPlan:
        """固定本宗成员与所选功法所有权；提交时拒绝来源变化。"""
        positive_int(slot, "功法槽位", error=SectLibraryError)
        query = strict_text(identifier, "功法编号或名称", error=SectLibraryError)
        member = await self._member(game_user_id)
        sect = await self._database.get_shared_entity("宗门", member.sect_id)
        if sect is None:
            raise SectLibraryConflictError("宗门已经变化,请重试")
        members = await self._sect.members(member.sect_id)
        if member not in members:
            raise SectLibraryConflictError("宗门成员已经变化,请重试")
        technique = self._resolve(await self._techniques(member.sect_id), query)
        addresses = tuple(
            StateAddress(row.game_user_id, "cultivation_library",
                         format_item_ref(ItemRef(technique.content_id, grade.grade_id)))
            for row in members for grade in self._asset.grades()
        )
        snapshots = {
            (row.address.game_user_id, row.address.state_key): row
            for row in await self._database.get_many(addresses)
        }
        grades = []
        guards = [
            SharedEntityMutation(
                "宗门", member.sect_id, sect.value, sect.version, check_only=True
            )
        ]
        for row in members:
            guards.append(
                SharedMemberMutation(
                    "宗门",
                    row.game_user_id,
                    row.sect_id,
                    row.role,
                    row.join_order,
                    row.version,
                    check_only=True,
                )
            )
            for grade in self._asset.grades():
                key = format_item_ref(ItemRef(technique.content_id, grade.grade_id))
                source = snapshots.get((row.game_user_id, key))
                guards.append(StateMutation(
                    row.game_user_id, "cultivation_library", key,
                    source.value if source else None,
                    source.version if source else 0, check_only=True,
                ))
                if source is not None:
                    value = _require_mapping(source.value, "个人道藏")
                    if (set(value) != {"编号", "品级"}
                        or value["编号"] != technique.content_id
                        or value["品级"] != grade.grade_id):
                        raise SectLibraryError("功法所有权事实无效")
                    grades.append(grade)
        if (
            not grades
            or max(grades, key=lambda row: row.order).grade_id != technique.grade_id
        ):
            raise SectLibraryConflictError("来源功法品级已经变化,请重试")
        return SectBorrowPlan(member, technique, tuple(guards))

    async def commit_borrow(
        self,
        game_user_id: str,
        request_id: str,
        identifier: str,
        plan: SectBorrowPlan,
        slot: int,
        operations: Sequence[DatabaseMutation],
    ) -> SectBorrowResult:
        """一次提交借阅槽位、来源和准入守卫，回执保留当时品级。"""
        self._require_initialized()
        technique = plan.technique
        try:
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id,
                    request_id,
                    "藏经阁借阅",
                    (*operations, *plan.guards),
                    {
                        "请求功法": identifier.strip(),
                        "宗门编号": plan.member.sect_id,
                        "功法编号": technique.content_id,
                        "功法名称": technique.name,
                        "品级": technique.grade_id,
                        "品级名称": technique.grade_name,
                        "槽位": slot,
                    },
                )
            )
        except (StateConflictError, IdempotencyConflictError) as exc:
            replay = await self.replay_borrow(
                game_user_id, request_id, identifier, slot
            )
            if replay is not None:
                return replay
            raise SectLibraryConflictError(
                "人物,位置或宗门来源已经变化,请重试"
            ) from exc
        return SectBorrowResult(slot, technique, receipt.replayed)

    async def effective_cultivation(
        self, game_user_id: str, cultivation: Mapping[str, object]
    ) -> Mapping[str, object]:
        """宗门关系有效时保留借阅，否则只在读取视图中恢复原功法。"""

        self._require_initialized()
        value = dict(cultivation)
        techniques = list(_slots(value.get("功法"), "功法"))
        borrowed_slots = tuple(
            (index, borrowed)
            for index, raw in enumerate(techniques)
            if isinstance(raw, Mapping)
            and isinstance(borrowed := raw.get("藏经阁借阅"), Mapping)
        )
        if not borrowed_slots:
            return value
        member = await self._sect.membership(game_user_id)
        changed = False
        for index, borrowed in borrowed_slots:
            sect_id = str(borrowed.get("宗门编号") or "")
            if member is not None and member.sect_id == sect_id:
                continue
            techniques[index] = borrowed.get("原功法")
            changed = True
        if changed:
            value["功法"] = techniques
        return value

    async def _techniques(self, sect_id: str) -> tuple[SectTechnique, ...]:
        members = await self._sect.members(sect_id)
        highest: dict[str, str] = {}
        for member in members:
            snapshots = await self._database.list_for_user(
                member.game_user_id, state_type="cultivation_library"
            )
            for snapshot in snapshots:
                value = _require_mapping(snapshot.value, "个人道藏")
                content_id = str(value.get("编号") or "").strip()
                grade_id = str(value.get("品级") or "").strip()
                if not content_id or not grade_id:
                    raise SectLibraryError("个人道藏中的功法实例不完整")
                if content_id not in self._data.entities("功法"):
                    continue
                expected_key = format_item_ref(ItemRef(content_id, grade_id))
                if snapshot.address.state_key != expected_key:
                    raise SectLibraryError("个人道藏身份与编号,品级不一致")
                current = highest.get(content_id)
                if (
                    current is None
                    or self._asset.grade(grade_id).order
                    > self._asset.grade(current).order
                ):
                    highest[content_id] = grade_id
        return tuple(
            SectTechnique(
                content_id,
                str(self._data.entity("功法", content_id).get("名称") or content_id),
                grade_id,
                self._asset.grade(grade_id).name,
            )
            for content_id, grade_id in sorted(highest.items())
        )

    @staticmethod
    def _resolve(values: tuple[SectTechnique, ...], identifier: str) -> SectTechnique:
        query = str(identifier or "").strip()
        direct = next((value for value in values if value.content_id == query), None)
        if direct is not None:
            return direct
        matches = tuple(value for value in values if value.name == query)
        if len(matches) != 1:
            raise SectTechniqueLookupError(query, matches)
        return matches[0]

    async def _member(self, game_user_id: str) -> SectMember:
        self._require_initialized()
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise SectLibraryMembershipError("尚未加入宗门")
        return member

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("藏经阁核心尚未初始化")


def _require_mapping(value: object, label: str) -> Mapping[str, object]:
    return require_mapping(value, label, error=SectLibraryError)


def _invalidation_conditions(value: object) -> tuple[str, ...]:
    if (
        not isinstance(value, Sequence)
        or isinstance(value, (str, bytes))
        or not all(isinstance(item, str) for item in value)
    ):
        raise JsonDataError("藏经阁.借阅.失效条件必须是字符串数组")
    return tuple(value)


def _slots(value: object, label: str) -> tuple[object, ...]:
    return sequence(value, label, error=SectLibraryError)


__all__ = ["SectLibraryService"]
