"""判据 角色-152｜血脉性别

域：角色
规则来源：实例性别是 DNA 的输入，G6 奇偶只能服从性别
判什么：随机 DNA、灵兽/敌人实例、道侣 DNA 的 G6 都与实例性别一致。
不判什么：不判血脉命中概率。
覆盖：见 COVERS。
反例：灵兽数据写女，实例却因随机 G6 变成男。
"""

import asyncio
import uuid

from game.core.bloodline import dna_matches_gender
from game.core.character.contracts import CharacterCreateCommand

COVERS = ("game/core/bloodline/", "game/core/enemy/", "game/features/hunpei/")
ALWAYS = False


def test_random_dna_follows_gender(services) -> None:
    for gender in ("男", "女"):
        for _ in range(40):
            dna = services.core.bloodline.random_dna(gender)
            assert dna_matches_gender(dna, gender), (gender, dna)


def test_enemy_instances_use_data_gender(services) -> None:
    data = services.core.data
    definitions = data.entities("敌人")
    for index, pool in enumerate(("登堂灵兽", "登堂修士")):
        instances = services.core.enemy.generate(
            pool_names=(pool,),
            count=3,
            seed=100 + index,
            instance_prefix=f"gender-audit-{index }",
        )
        for instance in instances:
            raw = definitions[instance.combatant.content_id]
            gender = str(raw["性别"])
            assert instance.combatant.gender == gender, (instance.name, gender)
            assert dna_matches_gender(instance.combatant.dna, gender), instance.name


def test_companion_dna_uses_companion_gender(services) -> None:
    definition = services.core.companion.definition("500001")
    dna = asyncio.run(services.features.hunpei.companion_dna("500001"))
    assert dna_matches_gender(dna, definition.gender), (definition.gender, dna)


def test_succession_resets_identity_and_keeps_name(services) -> None:
    suffix = uuid.uuid4().hex
    game_user_id = f"succession-{suffix }"
    name = "传位测试"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, f"create-{suffix }", name, "男", (15, 17), "人族"
            )
        )
    )
    races = tuple(services.core.character.races())
    target_race = next(race for race in races if race != "人族")
    plan = asyncio.run(
        services.core.character.plan_succession(
            game_user_id, gender="女", race=target_race
        )
    )
    value = dict(plan.operation.value)
    assert value["姓名"] == name
    assert value["性别"] == "女"
    assert value["种族"] == target_race
    assert value["修行日数"] == 0
    assert value["诞生"]
