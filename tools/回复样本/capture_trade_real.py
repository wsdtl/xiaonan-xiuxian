import asyncio, pathlib, sqlite3, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from game.core.database import TransactionCommand
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "09-交易.md"
FENCE = chr(96) * 3


def render(result):
    lines = []
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
        actions = getattr(reply.message, "actions", ())
        for action in actions:
            lines.append("按钮：" + action.label)
    return "\n".join(lines)


async def main():
    services = await harness.build()
    await harness.ensure_character(services, "P:返工药", "返工药")
    await harness.ensure_character(services, "P:返工无商", "返工无商")
    await harness.ensure_character(services, "P:返工穷", "返工穷")
    balance = await services.core.asset.spirit_stone_balance("P:返工穷")
    if balance:
        plan = await services.core.asset.plan_spirit_stone_change("P:返工穷", -balance)
        await services.core.database.commit(
            TransactionCommand("P:返工穷", "返工清空灵石", "测试清空", plan.operations, {})
        )
    conn = sqlite3.connect(BASE / "测试库" / "game.db")
    conn.execute("UPDATE player_location SET x=51, y=35, version=version+1 WHERE user_id=?", ("P:返工药",))
    conn.execute("UPDATE player_location SET x=51, y=35, version=version+1 WHERE user_id=?", ("P:返工穷",))
    conn.execute("UPDATE player_location SET x=15, y=17, version=version+1 WHERE user_id=?", ("P:返工无商",))
    conn.commit(); conn.close()
    cases = (
        ("当地商城总览", "P:返工药", "当地商城"),
        ("本地商城别名", "P:返工药", "本地商城 真意"),
        ("本地无商城", "P:返工无商", "当地商城"),
        ("进入真意", "P:返工药", "当地商城 真意"),
        ("翻到第二页", "P:返工药", "当地商城 真意 2"),
        ("超过末页回退", "P:返工药", "当地商城 真意 99"),
        ("分类不存在", "P:返工药", "当地商城 不存在"),
        ("购买成功", "P:返工药", "购买 黄品玄龟守甲"),
        ("批量购买", "P:返工药", "购买 黄品玄龟守甲 2"),
        ("购买份数过量", "P:返工药", "购买 黄品玄龟守甲 999"),
        ("灵石不足", "P:返工穷", "购买 黄品玄龟守甲"),
        ("商品不存在", "P:返工药", "购买 不存在的货"),
        ("缺少商品", "P:返工药", "购买"),
        ("份数为零", "P:返工药", "购买 黄品玄龟守甲 0"),
    )
    lines = ["# 交易分支（线上库副本）", ""]
    for index, (label, uid, raw) in enumerate(cases, start=1):
        result = await harness.run(uid, raw)
        lines += ["## " + str(index) + ". " + label, "", "玩家：" + uid + "　命令：" + raw, "", FENCE + "text", render(result), FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())
