"""判据 数据-106｜真意双轴

域：数据
规则来源：真意是应式，不再用根级攻击/神识系数做判定
判什么：330 张真意都没有根级攻击/神识系数；仍然全部有监听。
不判什么：不判具体威力。
覆盖：见 COVERS。
反例：所有真意都是同一种系数，纯轴无法实现。
"""

COVERS = ("data/战斗/内容/真意/",)
ALWAYS = False


def test_intent_axes(data_service) -> None:
    rows = data_service.entities("真意")
    assert len(rows) == 330
    for content_id, value in rows.items():
        assert "攻击系数" not in value, content_id
        assert "神识系数" not in value, content_id
        if value.get("占位"):
            assert not value.get("能力"), content_id
