"""判据 数据-115｜实体字段

域：数据
规则来源：每个正式实体只允许当前契约字段，旧字段不能静默残留
判什么：主要实体的所有键都在白名单内。
不判什么：不判字段值。
覆盖：见 COVERS。
反例：丹药重新长出药引，或武器重新长出攻击字段。
"""
COVERS = ("data/物品/", "data/角色/", "data/战斗/", "data/玩法/修行/先天灵宝/")
ALWAYS = False

WHITELIST = {
    "武器": {"编号", "名称", "说明", "图片", "攻魂系数", "六项非基础", "参考价", "兵势"},
    "种族": {"编号", "名称", "说明", "寿元系数", "武器适配"},
    "道侣": {"编号", "名称", "说明", "种族", "性别", "等级", "构筑", "结交", "武器"},
    "构筑": {"编号", "名称", "说明", "武器", "建议种族", "功法", "真意", "占位"},
    "功法": {"编号", "名称", "说明", "方向", "基础属性", "属性构成", "权重", "能力", "功法类型"},
    "真意": {"编号", "名称", "说明", "方向", "参考价", "属性构成", "攻击系数", "神识系数", "权重", "能力"},
    "器律": {"编号", "名称", "说明", "器阶", "参考价", "属性构成", "材料", "能力"},
    "丹药": {"编号", "名称", "说明", "权重", "参考价", "材料", "使用效果", "强度", "无品级"},
    "先天灵宝": {"编号", "名称", "说明", "权柄", "规则介入"},
    "阵法": {"编号", "名称", "说明", "地形", "参考价", "基准当量", "基础", "宏观监测", "检测", "阵核", "阵法核心"},
    "战场环境": {"编号", "名称", "说明", "阶段"},
    "敌人": {"编号", "名称", "说明", "性别", "种族", "等级", "角色规则", "属性覆盖", "每级成长", "攻魂系数", "构筑", "武器", "掉落", "交锋所得", "权重"},
    "基础物品": {"编号", "名称", "说明", "权重", "参考价"},
    "境界": {"编号", "名称", "说明", "等级下限", "等级上限", "下一境界", "寿元"},
    "地点": {"说明", "坐标", "可用功能", "功能配置", "修士数量区间", "修士阶级区间", "灵兽数量区间", "灵兽阶级区间", "设施"},
    "伤势": {"编号", "名称", "说明", "来源类别", "匹配", "匹配优先级", "匹配状态", "触发", "触发优先级", "叠加", "治疗", "战斗状态", "境界"},
}


def test_companion_weapon_names_match_definitions(data_service) -> None:
    weapons = data_service.entities("武器")
    for companion_id, companion in data_service.entities("道侣").items():
        weapon = companion.get("武器") or {}
        weapon_id = str(weapon.get("编号") or "")
        assert weapon_id in weapons, companion_id
        assert weapon.get("名称") == weapons[weapon_id]["名称"], companion_id


def test_entities_only_use_current_fields(data_service) -> None:
    for section, allowed in WHITELIST.items():
        rows = data_service.entities(section)
        assert rows, section
        for content_id, value in rows.items():
            unknown = set(value) - allowed
            assert not unknown, (section, content_id, sorted(unknown))
            assert "药引" not in value, content_id
            assert "辅材" not in value, content_id
