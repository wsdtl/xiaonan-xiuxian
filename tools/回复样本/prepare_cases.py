import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from game.core.database import TransactionCommand


async def main():
    services = await harness.build()
    for uid, name in (
        ("P:返工甲", "返工甲"),
        ("P:返工乙", "返工乙"),
        ("P:返工丙", "返工丙"),
        ("P:返工丁", "返工丁"),
    ):
        await harness.ensure_character(services, uid, name)

    team = services.core.team
    try:
        await team.invite("P:返工丙", "P:返工丁", "返工队邀")
        await team.accept("P:返工丁", "返工队接")
        print("TEAM ok")
    except Exception as exc:
        print("TEAM", type(exc).__name__, exc)

    sect_a = await services.core.sect.create("P:返工甲", "返工建甲", "返工宗", (15, 17))
    sect_b = await services.core.sect.create("P:返工乙", "返工建乙", "对手宗", (15, 17))
    for sect_id, leader in ((sect_a.sect_id, "P:返工甲"), (sect_b.sect_id, "P:返工乙")):
        try:
            mutation = await services.core.sect_assets.plan_spirit_stone_change(sect_id, 100000)
            await services.core.database.commit(
                TransactionCommand(leader, "返工种子:" + sect_id, "返工种子", (mutation,), {})
            )
        except Exception as exc:
            print("SEED", sect_id, type(exc).__name__, exc)
    for leader in ("P:返工甲", "P:返工乙"):
        try:
            await services.core.sect.assemble(leader, "返工同行:" + leader)
        except Exception as exc:
            print("ASSEMBLE", leader, type(exc).__name__, exc)
    print("SECTS", sect_a.sect_id, sect_b.sect_id)
    print("READY")

asyncio.run(main())
