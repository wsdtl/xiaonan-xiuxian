"""判据 数据-110｜占位边界

域：数据
规则来源：已精修阿咸、丽雅、消炎、古月方、端木、休比、海问香；其余 48 套构筑保留占位
判什么：七套真实构筑无占位标记，其余 48 套明确标记为占位。
不判什么：不判占位构筑的战斗强度。
覆盖：见 COVERS。
反例：占位构筑被当成正式内容，或真实构筑被误标占位。
"""

COVERS = ("data/战斗/内容/构筑/",)
ALWAYS = False


def test_placeholder_boundary(data_service) -> None:
    builds = data_service.entities("构筑")
    assert len(builds) == 55
    real = {"600001", "600002", "600003", "600004", "600005", "600006", "600007"}
    for content_id, build in builds.items():
        if content_id in real:
            assert not build.get("占位"), content_id
        else:
            assert build.get("占位") is True, content_id
