"""宗门玩法共用的只读档案和空间准入查询。"""

from plugins.xiuxian.game.core.character import CharacterPublicProfile, CharacterService
from plugins.xiuxian.game.core.location import LocationService
from plugins.xiuxian.game.core.sect import SectService


async def load_profiles(
    character: CharacterService,
    user_ids: tuple[str, ...],
    error: type[Exception],
) -> tuple[CharacterPublicProfile, ...]:
    """批量读取公开档案；数量对不上说明宗门成员已经变化。"""

    profiles = await character.public_profiles(user_ids)
    if len(profiles) != len(user_ids):
        raise error("sect_changed")
    return profiles


async def require_cave(
    sect: SectService,
    location: LocationService,
    game_user_id: str,
    *,
    error: type[Exception],
) -> None:
    """要求已入宗且当前位于本宗芥子空间。"""

    member = await sect.membership(game_user_id)
    if member is None:
        raise error(kind="未入宗门")
    current_sect = await sect.sect(member.sect_id)
    current = await location.current(game_user_id)
    if (
        current_sect is None
        or current.space_type != "芥子空间"
        or current.space_id != current_sect.space_id
    ):
        raise error(kind="园区限制")
