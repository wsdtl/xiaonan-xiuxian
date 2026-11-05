"""判据 角色-116｜建号

域：角色
规则来源：姓名可省略默认 QQ 昵称；重名加好看后缀；性别可显式随机
判什么：默认昵称、重名后缀、显式姓名冲突、随机性别与缺昵称失败。
不判什么：不判 QQ 昵称 API 的真实网络结果。
覆盖：见 COVERS。
反例：两个同昵称玩家得到同一个姓名，或随机性别写进 DNA 以外的状态。
"""
import asyncio
import uuid

import pytest

from game.features.chuangjian_renwu import InvalidCreateCharacterError

COVERS = ("game/features/chuangjian_renwu/", "game/core/character/")
ALWAYS = False


def test_default_name_suffix_and_random_gender(services) -> None:
    feature = services.features.chuangjian_renwu
    first = uuid.uuid4().hex
    second = uuid.uuid4().hex
    base = "青岚" + first[:4]
    one = asyncio.run(
        feature.create_from_text(
            f"create-{first}", f"req-{first}", "男", default_name=base
        )
    )
    two = asyncio.run(
        feature.create_from_text(
            f"create-{second}", f"req-{second}", "女", default_name=base
        )
    )
    assert one.name == base
    assert two.name == base + "·听雨"
    random_user = uuid.uuid4().hex
    random_result = asyncio.run(
        feature.create_from_text(
            f"random-{random_user}",
            f"random-{random_user}",
            "随机",
            default_name="随机甲" + random_user[:2],
        )
    )
    assert random_result.gender in {"男", "女"}


def test_explicit_duplicate_name_is_rejected(services) -> None:
    feature = services.features.chuangjian_renwu
    first = uuid.uuid4().hex
    name = "重名" + first[:4]
    asyncio.run(
        feature.create_from_text(
            f"dup-{first}", f"dup-{first}", "男", default_name=name
        )
    )
    other = uuid.uuid4().hex
    with pytest.raises(InvalidCreateCharacterError):
        asyncio.run(
            feature.create_from_text(
                f"dup-{other}",
                f"dup-{other}",
                f"{name} 男",
            )
        )


def test_missing_default_name_is_rejected(services) -> None:
    feature = services.features.chuangjian_renwu
    suffix = uuid.uuid4().hex
    with pytest.raises(InvalidCreateCharacterError):
        asyncio.run(
            feature.create_from_text(
                f"no-name-{suffix}", f"no-name-{suffix}", "男", default_name=""
            )
        )
