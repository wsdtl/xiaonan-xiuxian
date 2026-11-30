"""以用户编号或姓名选取唯一公开档案。"""

from __future__ import annotations

from collections.abc import Sequence

from .contracts import CharacterPublicProfile


def select_profile(
    profiles: Sequence[CharacterPublicProfile],
    query: str,
    *,
    error: type[Exception],
    missing: str,
    not_found: str,
    ambiguous: str,
) -> CharacterPublicProfile:
    """编号精确命中优先，姓名兜底；空目标、无命中与重名按调用方错误码拒绝。"""

    normalized = str(query or "").strip()
    if not normalized:
        raise error(missing)
    exact = next(
        (profile for profile in profiles if profile.game_user_id == normalized), None
    )
    if exact is not None:
        return exact
    matches = tuple(profile for profile in profiles if profile.name == normalized)
    if not matches:
        raise error(not_found)
    if len(matches) > 1:
        raise error(ambiguous)
    return matches[0]
