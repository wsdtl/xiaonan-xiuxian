"""切磋命令使用的领域入口。"""

from plugins.xiuxian.game.core.character import CharacterService
from plugins.xiuxian.game.core.duel.failures import TargetMissing
from plugins.xiuxian.game.core.duel import (
    DuelChallenge,
    DuelError,
    DuelResult,
    DuelService,
    DuelStartCommand,
)


class DuelFeature:
    def __init__(
        self, duel: DuelService, character: CharacterService
    ) -> None:
        self._duel = duel
        self._character = character

    async def resolve_target(self, game_user_id: str, query: str) -> str:
        return await self._duel.resolve_target(game_user_id, query)

    async def target_name(self, target_user_id: str) -> str:
        profiles = await self._character.public_profiles((target_user_id,))
        if not profiles:
            raise TargetMissing()
        return profiles[0].name

    async def start(self, command: DuelStartCommand) -> DuelChallenge:
        return await self._duel.start(command)

    async def accept(self, game_user_id: str, request_id: str) -> DuelResult:
        return await self._duel.accept(game_user_id, request_id)

    async def reject(self, game_user_id: str, request_id: str) -> None:
        await self._duel.reject(game_user_id, request_id)

    async def withdraw(self, game_user_id: str, request_id: str) -> DuelChallenge:
        return await self._duel.withdraw(game_user_id, request_id)
