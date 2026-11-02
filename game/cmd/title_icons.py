"""标题级图标语义表。

卡片标题统一按“这张卡在讲什么”配图标，而不是沿用组件私有的旧图标。
错误卡固定 📌；动态地名、分页标题按前缀归并；未知标题保留原图标。
"""

from __future__ import annotations

ERROR_ICON = "game.pin_doc"

EXACT: dict[str, str] = {
    # 人物、身份、关系
    "人物": "game.role",
    "身份": "game.role",
    "成员": "game.role",
    "切磋邀约": "game.role",
    "本地修士": "game.role",
    "修士": "game.role",
    "来往用户": "game.role",
    "同行修士": "game.role",
    "当前队伍": "game.role",
    "当前宗门同行": "game.role",
    "队伍": "game.role",
    "宗门成员": "game.role",
    "当前执掌": "game.role",
    "人物志": "game.role",
    "对阵": "game.swords",
    "道侣": "game.heart",
    "同行道侣": "game.heart",
    # 地点、地图、行路
    "位置": "game.pin",
    "所在之地": "game.pin",
    "地点": "game.pin",
    "出生地": "game.pin",
    "宗门园区": "game.pin",
    "丹室": "game.pin",
    "炉前": "game.pin",
    "阵台": "game.pin",
    "铜雀台": "game.pin",
    "溪隐台": "game.pin",
    "赤岩坊": "game.pin",
    "丹霞城": "game.pin",
    "山河": "game.map",
    "当前位面地图": "game.map",
    "行路": "game.boot",
    "当前位置": "game.compass",
    "去向": "game.compass",
    # 状态
    "状态": "game.seed",
    "托管状态": "game.seed",
    "闭关状态": "game.seed",
    "探险状态": "game.seed",
    "当前": "game.seed",
    "仅本人": "game.role",
    "切磋状态": "game.swords",
    "宗门状态": "game.castle",
    "组队状态": "game.flag",
    # 战斗、战报
    "战斗": "game.swords",
    "宗门战": "game.swords",
    "战报": "game.scroll",
    "个人战报": "game.scroll",
    "组队战报": "game.scroll",
    "切磋战报": "game.scroll",
    "最近未过期战报，个人、组队、宗门组队每类最多 5 份。": "game.scroll",
    # 奖励、所得、物资
    "收入纳戒": "game.bag",
    "本轮所得": "game.bag",
    "队伍所得": "game.bag",
    "队伍消耗": "game.bag",
    "本人已采": "game.bag",
    "交易完成": "game.bag",
    "所得": "game.bag",
    "采集": "game.herb",
    "初始物资": "game.gift",
    "新手礼包": "game.gift",
    "全部": "game.bag",
    "纳戒": "game.bag",
    "总览": "game.box",
    "生产": "game.gear",
    "自动用药": "game.seed",
    # 材料、消耗
    "所需材料": "game.material",
    "尚缺材料": "game.material",
    "尚缺药材": "game.material",
    "仍缺材料": "game.material",
    "消耗": "game.material",
    # 炼丹、炼器、炼阵
    "可炼丹药": "game.pill",
    "丹效": "game.pill",
    "本命武器": "game.dagger",
    "可选器阶": "game.dagger",
    "阵法": "game.blue_diamond",
    "可炼阵法": "game.blue_diamond",
    # 修行
    "根性": "game.leaf",
    "意境": "game.swirl",
    "功法感悟": "game.manual",
    "修行构筑": "game.gear",
    "天生规则": "game.manual",
    "突破": "game.spark",
    "突破状态": "game.spark",
    "升阶": "game.box",
    "升阶方案": "game.box",
    # 血脉、伤势、灵宝
    "血脉": "game.dna",
    "种族": "game.dna",
    "伤势": "game.blood_drop",
    "当前伤势": "game.blood_drop",
    "影响": "game.blood_drop",
    "灵宝": "game.amulet",
    "灵宝谱": "game.amulet",
    # 宗门
    "宗门": "game.castle",
    "宗门进境": "game.castle",
    "归元观": "game.pin",
    "太素坊": "game.pin",
    "藏经阁": "game.book",
    # 时间
    "完成轮次": "game.hourglass",
    "最多轮次": "game.hourglass",
    "下次触发": "game.hourglass",
    "最晚到期": "game.hourglass",
    "有效时间": "game.hourglass",
    # 资源、槽位
    "资源": "game.gem",
    "灵石": "game.coin",
    "属性": "game.swords",
    "槽位": "game.blue_diamond",
    # 说明
    "写法": "game.manual",
    "格式": "game.manual",
    "说明": "game.manual",
    # 成功、完成
    "完成": "game.success",
    "总结": "game.success",
    "创建": "game.success",
    "结果": "game.success",
    "探险总结": "game.success",
    "提前结束": "game.hourglass",
    "两条归流": "game.spark",
    "同行": "game.heart",
    "分类": "game.book",
    "查看与工具": "game.book",
    "修行": "game.book",
    "行动": "game.book",
    "查看": "game.book",
    "公开开关": "game.gear",
    "网页资源": "game.gear",
    "网页工具": "game.tools",
}

PREFIXES: tuple[tuple[str, str], ...] = (
    ("人物 · ", "game.role"),
    ("道侣 · ", "game.heart"),
    ("行路", "game.boot"),
    ("意境", "game.swirl"),
    ("盾客", "game.role"),
    ("州 · ", "game.pin"),
    ("丹霞城", "game.pin"),
    ("血脉 · ", "game.dna"),
    ("炼丹", "game.pill"),
    ("炼器", "game.dagger"),
    ("炼阵", "game.blue_diamond"),
    ("可炼", "game.box"),
    ("清单 · ", "game.material"),
)

KEYWORDS: tuple[tuple[str, str], ...] = (
    ("战报", "game.scroll"),
    ("材料", "game.material"),
    ("药材", "game.material"),
    ("灵宝", "game.amulet"),
    ("山河", "game.map"),
    ("地图", "game.map"),
    ("伤势", "game.blood_drop"),
    ("血脉", "game.dna"),
    ("族谱", "game.dna"),
    ("种族", "game.dna"),
    ("宗门", "game.castle"),
    ("阵", "game.blue_diamond"),
    ("丹", "game.pill"),
    ("器", "game.dagger"),
    ("武器", "game.dagger"),
    ("位置", "game.pin"),
    ("地点", "game.pin"),
    ("园区", "game.pin"),
    ("州", "game.pin"),
    ("城", "game.pin"),
    ("坊", "game.pin"),
    ("台", "game.pin"),
    ("观", "game.pin"),
    ("阁", "game.pin"),
    ("道侣", "game.heart"),
    ("人物", "game.role"),
    ("身份", "game.role"),
    ("成员", "game.role"),
    ("修士", "game.role"),
    ("用户", "game.role"),
    ("切磋", "game.swords"),
    ("战斗", "game.swords"),
    ("状态", "game.seed"),
    ("当前", "game.seed"),
    ("托管", "game.seed"),
    ("所得", "game.bag"),
    ("纳戒", "game.bag"),
    ("物资", "game.bag"),
    ("商品", "game.bag"),
    ("采集", "game.herb"),
    ("轮次", "game.hourglass"),
    ("触发", "game.hourglass"),
    ("到期", "game.hourglass"),
    ("时间", "game.hourglass"),
    ("写法", "game.manual"),
    ("格式", "game.manual"),
    ("说明", "game.manual"),
    ("规则", "game.manual"),
    ("突破", "game.spark"),
    ("升阶", "game.box"),
    ("资源", "game.gem"),
    ("灵石", "game.coin"),
)


def resolve_title_icon(title: str, current: str) -> str:
    """按标题返回图标 key；错误卡固定 pin，未知标题沿用原 key。"""

    text = str(title or "").strip()
    if text.startswith("命令状态"):
        return ERROR_ICON
    if not text:
        return current
    lookup = text.split("：", 1)[0].split(":", 1)[0].strip()
    exact = EXACT.get(lookup)
    if exact is not None:
        return exact
    for prefix, icon in PREFIXES:
        if lookup.startswith(prefix):
            return icon
    for keyword, icon in KEYWORDS:
        if keyword in lookup:
            return icon
    return current


__all__ = ["ERROR_ICON", "EXACT", "PREFIXES", "resolve_title_icon"]
