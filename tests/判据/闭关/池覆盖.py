"""判据 闭关-103｜感悟池覆盖

域：闭关
规则来源：闭关感悟池是全部 330 张功法与 330 张真意
判什么：玩家全池成员数正好 330，且全部是 40/41 正式卡。
不判什么：不判随机抽取序列。
覆盖：见 COVERS。
反例：池里混进旧卡或只覆盖部分方向。
"""
COVERS = ("game/core/pool/", "game/core/retreat/", "data/战斗/内容/功法/", "data/战斗/内容/真意/")
ALWAYS = False


def test_insight_pool_covers_all_cards(data_service) -> None:
    for category, prefix in (("功法", "40"), ("真意", "41")):
        members = tuple(data_service.all_members(category))
        assert len(members) == 330
        assert len(set(members)) == 330
        assert all(member.startswith(prefix) for member in members)
