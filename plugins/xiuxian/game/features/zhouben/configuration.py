"""装载周本活动包并核验同一期内的引用。"""
from datetime import datetime, timedelta

from plugins.xiuxian.game.core.data import JsonDataError, JsonEntity, boolean, number, positive_int, strict_text

from .contracts import Challenge, WeeklyEvent


def _positive_number(value, label):
    result = float(number(value, label))
    if not 0 < result < float("inf"):
        raise JsonDataError(f"{label}必须为有限正数")
    return result


def load_event(data, asset, forging, roles, categories, growth_keys, record: JsonEntity) -> WeeklyEvent:
    def local(section, identifier):
        target = data.entity_record("周本" + section, identifier)
        if target.directory_owner != record.directory_owner:
            raise JsonDataError(f"{record.entity_id}引用了其他周本的{identifier}")
        return target.value

    raw = record.value
    boss = local("首领", raw["首领"])
    construction = local("构筑", boss["构筑"])
    build = tuple(
        (category, identifier, local(category, identifier))
        for category in categories for identifier in construction[category]
    )
    weapon = local("武器", construction["武器"])
    if set(boss["等级成长倍率"]) != set(growth_keys):
        raise JsonDataError(f"{boss['编号']}的等级成长倍率与修士属性不一致")
    for key, value in boss["等级成长倍率"].items():
        _positive_number(value, f"{boss['编号']}.{key}")
    _positive_number(boss["基础速度倍率"], "基础速度倍率")
    challenges = {}
    for row in raw["挑战档位"]:
        tier = row["阶级"]
        if tier not in roles or tier in challenges:
            raise JsonDataError(f"{record.entity_id}的挑战阶级未知或重复:{tier}")
        role = roles[tier]
        grade = asset.grade(row["功法真意品级"]).grade_id
        challenges[tier] = Challenge(
            tier, role["等级范围"][1], role, grade, forging.stage_by_name(row["武器器阶"]).name,
            positive_int(row["武器经验"], "武器经验"),
        )
    if not challenges:
        raise JsonDataError("周本至少须有一个挑战档位")
    drops = []
    pool = raw["胜场掉落"]
    for row in pool["候选"]:
        category = row["类别"]
        if category not in (*categories, "武器"):
            raise JsonDataError(f"非法周本奖励类别:{category}")
        item = local(category, row["编号"])
        drops.append((category, row["编号"], item["名称"], positive_int(row["权重"], "掉落权重")))
    count = positive_int(pool["每场抽取件数"], "每场抽取件数")
    if len({row[1] for row in drops}) != len(drops) or count > len(drops):
        raise JsonDataError("周本掉落候选重复或抽取数量超出候选数")
    days = positive_int(raw["开放天数"], "开放天数")
    opens = None
    if boolean(raw["启用"], "周本.启用"):
        try:
            opens = datetime.fromisoformat(strict_text(raw["开放时间"], "开放时间"))
            if opens.utcoffset() is None:
                raise ValueError("缺少时区")
        except ValueError as exc:
            raise JsonDataError(f"{record.entity_id}的开放时间须包含时区") from exc
    return WeeklyEvent(record.entity_id, raw["名称"], raw["说明"], boss, build,
                       weapon, challenges, opens, opens + timedelta(days=days) if opens else None,
                       tuple(drops), count)
