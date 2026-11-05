"""判据 数据-106｜真意双轴

域：数据
规则来源：真意伤害按方向写攻击/神识双系数，允许纯物理或纯神魂
判什么：330 张真意每张系数非负；直接伤害型三种轴型都存在，功能型可以双零。
不判什么：不判具体威力。
覆盖：见 COVERS。
反例：所有真意都是同一种系数，纯轴无法实现。
"""

COVERS = ("data/战斗/内容/真意/",)
ALWAYS = False


def test_intent_axes(data_service) -> None:
    rows = data_service.entities("真意")
    assert len(rows) == 330
    patterns = set()
    for content_id, value in rows.items():
        attack = float(value["攻击系数"])
        soul = float(value["神识系数"])
        assert attack >= 0 and soul >= 0, content_id
        if attack + soul == 0:
            continue
        patterns.add((attack, soul))
    assert any(attack > 0 and soul == 0 for attack, soul in patterns)
    assert any(attack == 0 and soul > 0 for attack, soul in patterns)
    assert any(attack > 0 and soul > 0 for attack, soul in patterns)
