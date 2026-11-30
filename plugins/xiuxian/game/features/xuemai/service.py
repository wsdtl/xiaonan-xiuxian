"""血脉（族谱）的事务编排。"""

from __future__ import annotations

from plugins.xiuxian.game.core.database import replay_after_race

from collections.abc import Mapping

from plugins.xiuxian.game.core.bloodline import BloodlineService
from plugins.xiuxian.game.core.character import CharacterNotFoundError, CharacterService, CharacterStateError
from plugins.xiuxian.game.core.database import DatabaseService, TransactionCommand, StateConflictError, IdempotencyConflictError
from plugins.xiuxian.game.core.player_state import PlayerStateService, PlayerStateError
from plugins.xiuxian.game.core.data import JsonDataError, strict_text

from .failures import (
    NewbornAmbiguous, NewbornMissing, NotCreated, SuccessionRequestConflict, SuccessionStateChanged, SuccessionStateLimited, SuccessionUnknown,
)
from .contracts import (
    GenealogyEntry,
    GenealogyQueryError,
    GenealogyView,
    SuccessionResult,
    XuemaiError,
)


class XuemaiFeature:
    """组合核心服务完成血脉族谱，不持有第二份状态。"""

    def __init__(
        self,
        character: CharacterService,
        database: DatabaseService,
        bloodline: BloodlineService,
        player_state: PlayerStateService,
    ) -> None:
        self._character = character
        self._database = database
        self._bloodline = bloodline
        self._player_state = player_state
        self._initialized = False

    def initialize(self) -> None:
        """校验依赖核心已启动。"""

        if self._initialized:
            raise RuntimeError("血脉玩法微服务已经初始化")
        for ready, label in (
            (self._bloodline.status().initialized, "血脉核心"),
            (self._character.status().initialized, "角色核心"),
            (self._database.status().initialized, "数据库核心"),
        ):
            if not ready:
                raise RuntimeError(f"{label }必须先于血脉玩法启动")
        self._initialized = True

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("血脉玩法微服务尚未初始化")

    def _entry(self, raw: Mapping[str, object]) -> GenealogyEntry:
        return GenealogyEntry(
            code=str(raw.get("编号") or ""),
            blood_name=str(raw.get("族谱名") or ""),
            player_name=str(raw.get("玩家名") or ""),
            sex=str(raw.get("性别") or ""),
            race=str(raw.get("种族") or ""),
            generation=int(raw.get("代次") or 0),
            father_code=str(raw.get("父编号") or ""),
            mother_code=str(raw.get("母编号") or ""),
            dna=str(raw.get("DNA") or ""),
            retired=bool(raw.get("已传位")),
        )

    async def genealogy(self, game_user_id: str, query: str = "") -> GenealogyView:
        """读某人的族谱。只增不改：读到的就是记录当时的事实。"""

        self._require_initialized()
        try:
            await self._character.profile(game_user_id)
            _, value = await self._bloodline.genealogy_state(game_user_id)
        except CharacterNotFoundError as exc:
            raise GenealogyQueryError(reason="未创建") from exc
        except (CharacterStateError, JsonDataError) as exc:
            raise GenealogyQueryError() from exc
        entries = [self._entry(raw) for raw in value["族谱"]]
        if query:
            needle = query.strip()
            entries = [
                entry
                for entry in entries
                if needle in entry.blood_name
                or needle in entry.player_name
                or needle == entry.code
            ]
        return GenealogyView(
            self_code=value["当前壳"],
            generation=value["代次"],
            entries=tuple(entries),
        )

    @replay_after_race()
    async def succession(self, game_user_id: str, child: str, request_id: str) -> SuccessionResult:
        """换壳保留出生事实，顶层累计传承代次；回放原事务目标。"""
        self._require_initialized()
        identifier = strict_text(request_id, "传位请求编号", error=XuemaiError)
        target = strict_text(child, "传位目标", error=GenealogyQueryError)
        committed = await self._database.committed_transaction(game_user_id, identifier)
        if committed is not None:
            if committed.receipt.business_type != "血脉传位" or committed.payload.get("请求目标") != target:
                raise SuccessionRequestConflict()
            return self._succession_result(committed.payload)
        try:
            guards = await self._player_state.plan_guard(game_user_id, "自主空闲或休息且可行动")
            snapshot, value = await self._bloodline.genealogy_state(game_user_id)
            profile = await self._character.profile(game_user_id)
            own_dna = await self._bloodline.dna_guard(game_user_id, profile.gender)
            rows = value["族谱"]
            picked = [row for row in rows if not row["已传位"] and row["编号"] != value["当前壳"]
                      and target in (row["编号"], row["族谱名"])]
            if not picked:
                raise NewbornMissing()
            if len(picked) > 1:
                raise NewbornAmbiguous()
            child_row = picked[0]
            retired_code = value["当前壳"]
            current = next((row for row in rows if row["编号"] == retired_code), None)
            if current is not None:
                current["已传位"] = True
            else:
                rows.append({"编号": retired_code, "族谱名": profile.name, "玩家名": profile.name,
                    "性别": profile.gender, "种族": profile.race, "代次": value["代次"],
                    "父编号": "", "母编号": "", "DNA": own_dna.value["DNA"], "已传位": True})
            child_row["玩家名"] = profile.name
            value["代次"] += 1
            value["胎次"] = 0
            value["当前壳"] = child_row["编号"]
            character_plan = await self._character.plan_succession(game_user_id, gender=child_row["性别"], race=child_row["种族"])
            character_guard = next(operation for operation in guards if operation.state_type == "character")
            if character_guard.expected_version != character_plan.operation.expected_version:
                raise SuccessionStateChanged()
            dna_operation = await self._bloodline.dna_mutation(game_user_id, child_row["DNA"])
            if dna_operation.expected_version != own_dna.expected_version:
                raise SuccessionStateChanged()
            payload = {"请求目标": target, "代次": value["代次"], "旧壳": retired_code,
                "旧名": profile.name, "新壳": child_row["编号"], "新名": profile.name,
                "新性别": child_row["性别"], "新种族": child_row["种族"], "DNA": child_row["DNA"]}
            await self._database.commit(TransactionCommand(game_user_id, identifier, "血脉传位", (
                character_plan.operation,
                self._bloodline.genealogy_mutation(game_user_id, value, snapshot.version if snapshot else 0),
                dna_operation, *(operation for operation in guards if operation.state_type != "character")), payload))
        except StateConflictError as exc:
            raise SuccessionStateChanged() from exc
        except IdempotencyConflictError as exc:
            raise SuccessionRequestConflict() from exc
        except PlayerStateError as exc:
            raise SuccessionStateLimited() from exc
        except CharacterNotFoundError as exc:
            raise NotCreated() from exc
        except (CharacterStateError, JsonDataError) as exc:
            raise SuccessionUnknown() from exc
        return self._succession_result(payload)

    def _succession_result(self, payload: Mapping[str, object]) -> SuccessionResult:
        required = {"请求目标", "DNA", "新壳", "旧壳", "旧名", "新名", "新性别", "新种族", "代次"}
        if not required.issubset(payload):
            raise XuemaiError("传位回执字段不完整")
        return SuccessionResult(payload["旧壳"], payload["旧名"], payload["新壳"], payload["新名"],
            payload["新性别"], payload["新种族"], payload["代次"], payload["DNA"], self._bloodline.bloodlines(payload["DNA"]))
