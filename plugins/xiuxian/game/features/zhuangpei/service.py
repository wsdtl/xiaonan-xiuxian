"""公开装配工具：候选范围只筛选资料，聊天导入才修改执行者资产。"""

import asyncio
from collections.abc import Mapping

from plugins.xiuxian.game.core.asset import AssetService, AssetStateError, CultivationOwnershipMissingError
from plugins.xiuxian.game.core.character import (
    CharacterService,
    CharacterNotFoundError,
    CharacterStateError,
)
from plugins.xiuxian.game.core.combat import CombatService, card_display_sections, card_lines
from plugins.xiuxian.game.core.data import JsonDataService, JsonDataError
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    TransactionCommand,
    StateConflictError,
    IdempotencyConflictError,
)
from plugins.xiuxian.game.core.visibility import VisibilityService
from plugins.xiuxian.game.core.player_state import PlayerStateService, PlayerStateError

from .codec import SECTIONS, WEAPON, decode, encode, normalize
from .contracts import AssemblyCodeError, Build, ZhuangpeiFeatureError, ZhuangpeiResult
from .failures import (
    AssemblyRequestConflict, CategoryInvalid, CodeInvalid, DuplicateEntry, EntryInvalid,
    EntryMissing, GradeInvalid, ImportFormat, ImportUnknown, NotCreated, NotPublic,
    ReadUnknown, SlotExceeded, StateChanged,
)

IMPORT = "装配台整套导入"


class ZhuangpeiFeature:
    def __init__(
        self,
        data: JsonDataService,
        asset: AssetService,
        character: CharacterService,
        database: DatabaseService,
        player_state: PlayerStateService,
        combat: CombatService,
        web_public: VisibilityService,
    ) -> None:
        self._data = data
        self._asset = asset
        self._character = character
        self._database = database
        self._player_state = player_state
        self._combat = combat
        self._web_public = web_public
        #: 同一个 (人物, 请求编号) 的导入在进程内串行，见 import_code 的说明。
        self._import_locks: dict[tuple[str, str], list] = {}

    async def scopes(self) -> list[dict[str, str]]:
        public = await self._web_public.scopes()
        return [
            {"id": "all", "name": "全池"},
            *(
                {"id": "user:" + scope.game_user_id, "name": scope.name}
                for scope in public
            ),
        ]

    async def page(self, scope: str = "all") -> dict:
        scopes = await self.scopes()
        if scope not in {value["id"] for value in scopes}:
            raise NotPublic()
        limits = self._character.assembly_limits()
        build: Build = {section: () for section in SECTIONS}
        entries: dict[tuple[str, str, str], dict] = {}
        if scope == "all":
            for section in SECTIONS:
                if section == WEAPON:
                    for content_id in self._data.entities(section):
                        entries[(section, content_id, "")] = self._entry(
                            section, content_id, ""
                        )
                    continue
                grades = tuple(value.grade_id for value in self._asset.grades())
                for content_id in self._data.entities(section):
                    for grade in grades:
                        entries[(section, content_id, grade)] = self._entry(
                            section, content_id, grade
                        )
        else:
            game_user_id = scope.removeprefix("user:")
            try:
                profile = await self._character.profile(game_user_id)
            except CharacterNotFoundError as exc:
                raise NotPublic() from exc
            limits = dict(profile.cultivation_slots)
            build = self._profile_build(profile)
            snapshot = await self._asset.snapshot(game_user_id)
            for entry in snapshot.entries:
                section = entry.subcategory
                if section in SECTIONS:
                    key = (section, entry.content_id, entry.grade_id)
                    if section == WEAPON:
                        if key not in entries:
                            entries[key] = self._entry(*key)
                            entries[key]["quantity"] = 0
                        item = entries[key]
                        item["quantity"] += entry.quantity
                        item["weapon_stage"] = entry.stage if item["quantity"] == 1 else ""
                        continue
                    item = self._entry(*key)
                    item["quantity"] = entry.quantity
                    entries[(section, entry.content_id, entry.grade_id)] = item
                    # 已装配的内容可能已无库存，但仍属于本人的当前清单。
            for entry in profile.equipped_content:
                key = (entry.category, entry.content_id, entry.grade)
                if key not in entries:
                    entries[key] = self._entry(*key)
                    entries[key]["quantity"] = 0
                entries[key]["equipped"].append(entry.slot)
            weapon_id = profile.weapon.content_id
            if weapon_id:
                key = (WEAPON, weapon_id, "")
                if key not in entries:
                    entries[key] = self._entry(*key)
                entries[key]["weapon_stage"] = profile.weapon.stage
                entries[key]["equipped"].append(1)
            if not await self._web_public.is_public(game_user_id):
                raise NotPublic()
        limits[WEAPON] = 1
        return {
            "scopes": scopes,
            "scope": scope,
            "limits": limits,
            "sections": list(SECTIONS),
            "entries": list(entries.values()),
            "current": build,
        }

    def _entry(self, section: str, content_id: str, grade: str) -> dict:
        try:
            value = self._data.entity(section, content_id)
            grade_name = self._asset.grade(grade).name if grade else ""
        except (JsonDataError, AssetStateError) as exc:
            raise EntryInvalid() from exc
        return {
            "section": section,
            "id": content_id,
            "grade": grade,
            "name": str(value["名称"]),
            "grade_name": grade_name,
            "description": str(value["说明"]),
            "weapon_stage": str(value.get("器阶") or ""),
            "quantity": None,
            "equipped": [],
        }

    def _profile_build(self, profile) -> Build:
        build = {
            section: [None] * count for section, count in profile.cultivation_slots
        }
        for entry in profile.equipped_content:
            build[entry.category][entry.slot - 1] = {
                "编号": entry.content_id,
                "品级": entry.grade,
            }
        weapon_id = profile.weapon.content_id
        build[WEAPON] = [{"编号": weapon_id}] if weapon_id else []
        return normalize(build)

    def scheme(self, build: object) -> dict:
        normalized, entries = self._scheme(build)
        return {
            "build": normalized,
            "code": encode(normalized),
            "entries": entries,
        }

    def _scheme(self, build: object) -> tuple[Build, list[dict[str, str | int]]]:
        normalized = normalize(build)
        limits = self._character.assembly_limits()
        rows = []
        for section, entries in normalized.items():
            if section == WEAPON:
                for entry in entries:
                    if entry is None:
                        continue
                    item = self._entry(section, entry["编号"], "")
                    rows.append({
                        "分类": section,
                        "槽位": 1,
                        "名称": item["name"],
                        "品级": item["grade_name"],
                        "器阶": item["weapon_stage"],
                    })
                continue
            if len(entries) > limits[section]:
                raise SlotExceeded()
            seen = set()
            for slot, entry in enumerate(entries, start=1):
                if entry is None:
                    continue
                item = self._entry(section, entry["编号"], entry["品级"])
                if entry["编号"] in seen:
                    raise DuplicateEntry()
                seen.add(entry["编号"])
                rows.append({
                    "分类": section,
                    "槽位": slot,
                    "名称": item["name"],
                    "品级": item["grade_name"],
                    "器阶": item["weapon_stage"],
                })
        return normalized, rows

    def open_code(self, code: str) -> dict:
        return self.scheme(decode(code))

    def detail(self, section: str, content_id: str, grade: str = "") -> dict:
        """一份内容的详情。

        **品级是实例级事实**（`data/基础/定义/编号.json` 的「编号不承载品级」），
        所以详情必须把它接进来显示：同一个编号在不同品级下是两份东西。
        品级只影响整门内容一层的威力倍率，**不改写卡面里的逐个数字**
        （见 `data/基础/定义/说明.md`「不得遍历所有数字进行无差别缩放」）。
        """

        if section not in SECTIONS:
            raise CategoryInvalid()
        try:
            value = self._data.entity(section, content_id)
        except JsonDataError as exc:
            raise EntryMissing() from exc
        sections = card_display_sections(value, self._data.dataset("战斗规则")["行动"]["公共控制"])
        try:
            rank = self._asset.grade(grade) if grade else None
        except AssetStateError as exc:
            raise GradeInvalid() from exc
        return {
            "name": value["名称"],
            "grade": grade,
            "grade_name": rank.name if rank else "",
            "grade_multiplier": rank.ability_multiplier if rank else None,
            "card_sections": sections,
        }

    def content_page(self, section: str, content_id: str, grade: str = "") -> dict:
        detail = self.detail(section, content_id, grade)
        lines = card_lines(detail.pop("card_sections"), show_observer=False)
        multiplier = detail.pop("grade_multiplier")
        return {
            **detail,
            "lines": lines,
            "grade_multiplier": float(multiplier) if multiplier is not None else None,
        }

    async def current(self, game_user_id: str) -> ZhuangpeiResult:
        try:
            profile = await self._character.profile(game_user_id)
            normalized, entries = self._scheme(self._profile_build(profile))
        except CharacterNotFoundError as exc:
            raise NotCreated() from exc
        except (CharacterStateError, AssetStateError, JsonDataError) as exc:
            raise ReadUnknown() from exc
        return ZhuangpeiResult(encode(normalized), self._entries(entries))

    async def import_from_text(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> ZhuangpeiResult:
        parts = str(raw_message or "").split()
        if len(parts) != 1:
            raise ImportFormat()
        return await self.import_code(game_user_id, request_id, parts[0])

    async def import_code(
        self, game_user_id: str, request_id: str, code: str
    ) -> ZhuangpeiResult:
        # 同一个 (人物, 请求编号) 的两次并发导入必须串行：先到的落库之后，后到的才查得到回执。
        # 第二个请求必须核对第一笔回执，避免按已经变化的装配重新提交。
        key = (game_user_id, request_id)
        entry = self._import_locks.get(key)
        if entry is None:
            entry = self._import_locks[key] = [asyncio.Lock(), 0]
        entry[1] += 1
        try:
            async with entry[0]:
                return await self._import_once(game_user_id, request_id, code)
        finally:
            # 引用计数归零才回收：排队者手里那把锁不能被新请求换成另一把。
            entry[1] -= 1
            if entry[1] <= 0:
                self._import_locks.pop(key, None)

    async def _import_once(
        self, game_user_id: str, request_id: str, code: str
    ) -> ZhuangpeiResult:
        # 先解析固定协议，再查回执；已经成功的请求不因库存消耗或目录变化重做。
        try:
            build = decode(code)
        except AssemblyCodeError as exc:
            raise CodeInvalid(str(exc), reason=exc.reason) from exc
        canonical = encode(build)
        replay = await self._replay(game_user_id, request_id, IMPORT, canonical)
        if replay is not None:
            return self._result(replay, replayed=True)
        try:
            guards = await self._player_state.plan_guard(game_user_id, "空闲或活动中")
            _, entries = self._scheme(build)
            plan = await self._character.plan_assembly(game_user_id, build)
            payload = {
                "码": canonical,
                "装配条目": list(self._entries(entries)),
                "变更槽位": plan.changed_slots,
            }
            await self._database.commit(
                TransactionCommand(
                    game_user_id,
                    request_id,
                    IMPORT,
                    (*guards, *plan.operations),
                    payload,
                )
            )
        except (StateConflictError, IdempotencyConflictError) as exc:
            replay = await self._replay(game_user_id, request_id, IMPORT, canonical)
            if replay is not None:
                return self._result(replay, replayed=True)
            if isinstance(exc, IdempotencyConflictError):
                raise AssemblyRequestConflict(
                    "人物或道藏已经变化,请重新导入", reason="请求冲突",
                ) from exc
            raise StateChanged() from exc
        except (
            AssetStateError,
            CharacterStateError,
            CharacterNotFoundError,
            JsonDataError,
            PlayerStateError,
        ) as exc:
            replay = await self._replay(game_user_id, request_id, IMPORT, canonical)
            if replay is not None:
                return self._result(replay, replayed=True)
            if isinstance(exc, CultivationOwnershipMissingError):
                reason = "未持有"
            elif isinstance(exc, CharacterNotFoundError):
                reason = "未创建"
            elif isinstance(exc, PlayerStateError):
                reason = "状态限制"
            else:
                reason = ""
            raise ZhuangpeiFeatureError(str(exc), reason=reason) from exc
        return self._result(payload, replayed=False)

    async def _replay(
        self, game_user_id: str, request_id: str, kind: str, code: str | None = None
    ) -> Mapping | None:
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is None:
            return None
        if committed.receipt.business_type != kind or (
            code is not None and committed.payload.get("码") != code
        ):
            raise AssemblyRequestConflict()
        return committed.payload

    def _result(self, payload: Mapping, *, replayed: bool) -> ZhuangpeiResult:
        return ZhuangpeiResult(
            str(payload["码"]),
            self._entries(payload.get("装配条目", ())),
            replayed,
            tuple(payload.get("明细", ())),
        )

    @staticmethod
    def _entries(rows) -> tuple[dict[str, str | int], ...]:
        return tuple(
            {field: row[field] for field in ("分类", "槽位", "名称", "品级")}
            for row in rows
        )
