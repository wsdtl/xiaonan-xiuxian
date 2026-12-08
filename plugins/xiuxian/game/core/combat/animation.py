"""把原始战报投影成前端动画契约（game.battle_animation v1）。

只读原始 report，不读文本展示包；文本模式与动画模式共用同一份战报。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from math import isfinite
from typing import Any

from .catalog import BattleReportCatalog
from .events import (
    ACTION_START,
    ACTION_END,
    ACTION_INTENT_CHANGED,
    BATTLE_START,
    BATTLE_END,
    BATTLEFIELD_FORMED,
    FORMATION_DEPLOYED,
    FORMATION_ROTATED,
    FORMATION_STRIKE,
    FORMATION_COLLAPSED,
    TERRAIN_DAMAGED,
    TERRAIN_CHANGED,
    FORM_SWITCHED,
    SKILL_BEFORE,
    SKILL_AFTER,
    NORMAL_ATTACK_BEFORE,
    NORMAL_ATTACK_AFTER,
    FOLLOWUP_ATTACK_BEFORE,
    FOLLOWUP_ATTACK_AFTER,
    PILL_BEFORE,
    PILL_AFTER,
    STATUS_ADDED,
    STATUS_ADD_FAILED,
    STATUS_REMOVED,
    STATUS_STACK_CHANGED,
    DAMAGE_AFTER,
    FATAL_DAMAGE,
    DEATH_AFTER,
    KILL_AFTER,
    CRIT_AFTER,
    BLOCK_AFTER,
    SHIELD_ABSORBED,
    SHIELD_BROKEN,
    RESOURCE_CHANGED,
    RESOURCE_SPEND_AFTER,
    RESOURCE_RECOVER_AFTER,
    RECOVER_AFTER,
    SHIELD_GAIN_AFTER,
    REVIVE_AFTER,
    SKILL_COOLDOWN_CHANGED,
    SKILL_COOLDOWN_READY,
    MOMENTUM_CHANGED,
    BATTLE_LOG_CHANGED,
    RESPONSE_SKIPPED,
    EVENT_CONVERTED,
    ACTION_GAUGE_CHANGED,
    SKILL_FAILED,
    DODGE_AFTER,
    ASSOCIATION_CHANGED,
    BATTLE_RULE_CHANGED,
    ACTION_SKIPPED,
    SKILL_CHANGED,
    TERRAIN_BEFORE_CHANGE,
    RESPONSE_FIRED,
    STANCE_FIRED,
)
from .foundation import RESOURCE_FIELDS

_STATUS_CATEGORIES = {"正面", "负面", "控制", "中性"}


def _require_number(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool) or value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _integer(value: Any, default: int = 0) -> int:
    if isinstance(value, bool) or value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _display_text(value: Any, default: str = "") -> str:
    return str(value) if value is not None else default


def _result_side(report: Mapping[str, Any]) -> str:
    code = _display_text((report.get("result") or {}).get("code"), "draw")
    return {"victory": "left", "defeat": "right"}.get(code, "draw")


#: 玩家视图不显示的事件，但引擎必须照旧记录。
#:
#: **不要把这些加进 `战报.json` 的「紧凑隐藏类型」**：那一项同时是引擎的事件捕获过滤，
#: 加进去等于让引擎丢掉轨迹（`终局收尾边界` 判据就是这么被搞红的）。
#: 这里只挡展示，不动结算。
_QUIET_KINDS = frozenset(
    {
        # 同一笔伤害的中间环节，信息已并进「造成伤害后」那一句
        CRIT_AFTER,
        SHIELD_ABSORBED,
        SHIELD_BROKEN,
        FATAL_DAMAGE,
        DEATH_AFTER,
        KILL_AFTER,
        # 正常冷却推进是内部计数器，只有拉条/缩减才值得写（暂未细分）
        SKILL_COOLDOWN_CHANGED,
        SKILL_COOLDOWN_READY,
        # 施法的耗神已并进「耗费N点精神施展[X]」，这条是同一动作的副作用记录
        RESOURCE_SPEND_AFTER,
        # 兵势/武器计量的内部记账：涨层逐条 +1/-1 是纯噪音，玩家只关心
        # 「攒满兵势→触发追加段」这个结果，而追加段靠「造成伤害后」的
        # 「伤害名称/伤害形式」表达，不靠这些计量事件。前端动画也没有
        # 对应的事件 type，只在展示层挡掉，引擎照旧记录。
        BATTLE_LOG_CHANGED,
        MOMENTUM_CHANGED,
        # 引擎的「上限保护」记账：能力链/结果窗口/极应对队列/触发技能嵌套
        # 到顶后跳过剩余。玩家读不出任何战斗事实（「响应跳过」只有内部原因串），
        # 与「技能冷却推进」同性质——挡展示，引擎照旧记录。
        RESPONSE_SKIPPED,
        # 引擎把「资源到手之前」的三种事件（恢复前/获得护盾前/资源恢复前）互相
        # 转化，只改结算方向、不改玩家看到的战斗事实；「恢复前 转化为 资源恢复前」
        # 对玩家毫无信息量，纯内部记账。
        EVENT_CONVERTED,
        # 引擎改行动意图（换目标、取消）的内部记录，字段值是「目标/取消」这类
        # 引擎内部词，玩家读不出战斗事实。
        ACTION_INTENT_CHANGED,
    }
)

#: 报出来等于没报的值：零、否、原始倍率。没发生的事不占版面。
_NOISE_DISPLAYS = frozenset({"0", "0.0", "否", "1 倍", "0%", ""})

#: 带「实际伤害」的事件都以结果为句；这几个是伤害结算的中间环节与终局判定。
_DAMAGE_KINDS = frozenset(
    {
        DAMAGE_AFTER, CRIT_AFTER, BLOCK_AFTER, SHIELD_ABSORBED, SHIELD_BROKEN,
        FATAL_DAMAGE, DEATH_AFTER, KILL_AFTER,
    }
)


def _details(event: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for item in event.get("details") or ():
        if isinstance(item, Mapping) and item.get("label"):
            result[str(item["label"])] = item.get("value")
    return result


def _event_ref(value: Any, formations: Mapping[str, str]) -> str:
    raw = _display_text(value)
    if raw.startswith("阵法:"):
        number = raw.split(":", 1)[1]
        return formations.get(number, f"formation:{number }")
    if raw.startswith("战场环境:"):
        return "environment"
    return raw or "system"


def _unit_ref(value: Any) -> str:
    return _display_text(value) or "system"


def _resource_key(value: Any) -> str:
    return RESOURCE_FIELDS.get(_display_text(value), "health")


def _status_category(value: Any) -> str:
    category = _display_text(value, "中性")
    return category if category in _STATUS_CATEGORIES else "中性"


def _status_snapshot(raw: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "name": str(raw.get("名称") or raw.get("控制类型") or "未知状态"),
        "category": "控制" if raw.get("是否控制") or raw.get("控制类型") else _status_category(raw["类别"]),
        "stacks": max(1, int(raw["层数"])),
        "duration": max(0, int(raw["剩余行动"])),
    }


def _unit(participant: Mapping[str, Any]) -> dict[str, Any]:
    resources = {
        str(value.get("id")): dict(value)
        for value in participant.get("resources") or ()
        if isinstance(value, Mapping)
    }
    initial = dict(participant["initial_resources"])
    initial_max = participant.get("initial_max")
    if initial_max is None:
        initial_max = {key: row.get("maximum", 0.0) for key, row in resources.items()}
    health_max, soul_max, spirit_max, shield_max = (
        _require_number(initial_max.get(key), 0.0)
        for key in ("health", "soul", "spirit", "shield")
    )
    start_health = float(initial["health"])
    start_soul = float(initial["soul"])
    start_spirit = float(initial["spirit"])
    start_shield = float(initial["shield"])
    statuses = [
        {"name": str(item["name"]), "category": _status_category(item["category"]),
         "stacks": max(1, int(item["stacks"])), "duration": max(0, int(item["turns"]))}
        for item in participant["initial_statuses"]
    ]
    raw_id = _display_text(participant.get("id"))
    name = _display_text(participant.get("name"), raw_id)
    kind = (
        "player"
        if raw_id.startswith("player:")
        else "companion" if raw_id.startswith("companion:") else "other"
    )
    qq = ""
    if kind == "player":
        qq = raw_id.split(":", 1)[1]
    elif kind == "companion":
        parts = raw_id.split(":", 2)
        qq = parts[1] if len(parts) > 1 else ""
    avatar_text = qq[:1] if kind == "player" and qq else (name[:1] or "?")
    content_id = _display_text(participant.get("content_id"))
    combatant_type = _display_text(participant.get("combatant_type"))
    if kind == "player":
        avatar_kind = "player"
    elif kind == "companion":
        avatar_kind = "companion"
    elif raw_id.startswith("boss:") or any(
        marker in combatant_type for marker in ("首领", "Boss", "boss", "妖王")
    ):
        avatar_kind = "boss"
    else:
        avatar_kind = "enemy" if kind == "other" else "other"
    avatar_asset = _display_text(participant.get("avatar_asset"))
    if not avatar_asset and avatar_kind == "boss" and content_id:
        avatar_asset = f"boss/{content_id }.webp"
    avatar_mode = (
        "qq"
        if avatar_kind == "player" and qq
        else "asset" if avatar_asset else "generated"
    )
    avatar_seed = f"{raw_id }:{content_id }:{name }"
    # 速度：从 participant 的 attributes 列表取「速度」绝对值，供前端行动条排序/前瞻展示。
    speed = 0.0
    for attr in participant.get("attributes") or ():
        if isinstance(attr, Mapping) and attr.get("key") == "速度":
            speed = _require_number(attr.get("value"), 0.0)
            break
    return {
        "id": raw_id,
        "name": name,
        "content_id": content_id,
        "kind": kind,
        "qq": qq,
        "avatar_text": avatar_text,
        "avatar_mode": avatar_mode,
        "avatar_kind": avatar_kind,
        "avatar_seed": avatar_seed,
        "avatar_asset": avatar_asset,
        "group": _display_text(participant.get("combat_group_id")),
        "side": (
            participant.get("side")
            if participant.get("side") in {"left", "right"}
            else (
                "left" if _require_number(participant.get("side"), 0) == 0 else "right"
            )
        ),
        "level": max(1, _integer(participant.get("level"), 1)),
        "color": _display_text(participant.get("color")),
        "max": {
            "health": max(0.0, health_max),
            "soul": max(0.0, soul_max),
            "spirit": max(0.0, spirit_max),
            "shield": max(0.0, shield_max),
        },
        "start": {
            "health": max(0.0, start_health),
            "soul": max(0.0, start_soul),
            "spirit": max(0.0, start_spirit),
            "shield": max(0.0, start_shield),
        },
        "statuses": statuses,
        "alive": bool(start_health > 0 and start_soul > 0),
        "outcome": _display_text(participant.get("outcome")),
        "speed": speed,
    }


def _formations(
    report: Mapping[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    rows: list[dict[str, Any]] = []
    require_mapping: dict[str, str] = {}
    for raw in report.get("formations") or ():
        if not isinstance(raw, Mapping):
            continue
        number = _display_text(raw.get("id"))
        ref = f"formation:{number }"
        require_mapping[number] = ref
        rows.append(
            {
                "id": ref,
                "template_id": _display_text(raw.get("template_id"), number),
                "side": _display_text(raw.get("side"), "left"),
                "name": _display_text(raw.get("name"), number),
                "grade": _display_text(raw.get("grade")),
                "owner_group": _display_text(raw.get("owner_group")),
                "capacity": _require_number(raw.get("capacity"), 0.0),
                "start_capacity": _require_number(raw.get("capacity"), 0.0),
                "impact": _require_number(raw.get("impact"), 0.0),
                "nodes": _integer(raw.get("nodes"), 0),
                "position": _integer(raw.get("position"), 0),
                "collapsed": bool(raw.get("collapsed")),
            }
        )
    return rows, require_mapping


def _environment(report: Mapping[str, Any]) -> dict[str, Any] | None:
    field = report.get("field")
    if not isinstance(field, Mapping):
        return None
    changes = [
        value
        for value in field.get("stage_changes") or ()
        if isinstance(value, Mapping)
    ]
    stages: list[dict[str, Any]] = []
    for change in changes:
        name = _display_text(change.get("to"))
        if name and all(value.get("name") != name for value in stages):
            stages.append(
                {
                    "name": name,
                    "damage_ratio": _require_number(change.get("damage_ratio"), 0.0),
                }
            )
    stage = _display_text(field.get("stage_name"))
    if changes:
        first = _display_text(changes[0].get("from"))
        if first and all(value.get("name") != first for value in stages):
            stages.insert(0, {"name": first, "damage_ratio": 0.0})
    if stage and all(value.get("name") != stage for value in stages):
        stages.append(
            {
                "name": stage,
                "damage_ratio": _require_number(field.get("damage_ratio"), 0.0),
            }
        )
    initial_stage = _display_text(changes[0].get("from")) if changes else stage
    return {
        "id": f"environment:{_display_text (field .get ('environment_id'))}",
        "name": _display_text(field.get("name")),
        "scene": _display_text(field.get("scene")),
        "stage": stage,
        "initial_stage": initial_stage,
        "initial_damage_ratio": 0.0,
        "stage_index": _integer(field.get("stage_index"), 0),
        "health_basis": _require_number(field.get("health_basis"), 0.0),
        "accumulated_damage": _require_number(field.get("accumulated_damage"), 0.0),
        "damage_ratio": _require_number(field.get("damage_ratio"), 0.0),
        "stages": stages,
    }


def _event_text(event: Mapping[str, Any], values: Mapping[str, Any]) -> str:
    """一条事件的人话。

    伤害类直接给结果句（谁打谁、多少、什么资源），不堆字段——一次普攻原来要报
    21 个「字段：值」，玩家读不出一句完整的因果。其余事件按事实清单补在括号里，
    跳过零值与「否」这类默认值：没发生的事不值得占一行。
    """
    kind = _display_text(event.get("kind"))
    text = _display_text(event.get("text"))
    displays = {
        str(item["label"]): item.get("display", item.get("value", ""))
        for item in event.get("details") or ()
        if isinstance(item, Mapping) and item.get("label")
    }
    #: 施法、普攻这类事件原来只写时机名（「技能施放前」），没有主谓宾。
    #: 句式照游戏王卡面：施动者在先，受动者用「对…」提到动词前。
    if kind in (SKILL_BEFORE, SKILL_AFTER, NORMAL_ATTACK_BEFORE, NORMAL_ATTACK_AFTER):
        actor = _display_text((event.get("source") or {}).get("name"))
        skill = _display_text(displays.get("技能"))
        target = _display_text((event.get("target") or {}).get("name"))
        aimed = f"对{target}" if target and target != actor else ""
        cost = str(displays.get("精神消耗") or "")
        if kind.startswith("技能"):
            if kind.endswith("前"):
                # 耗神和施展是同一个动作，原来拆成「消耗14点精神」+「施展[X]」两行，
                # 中间没有任何战斗信息，纯噪音；合成一句。
                paid = f"耗费{cost}点精神" if cost and cost not in _NOISE_DISPLAYS else ""
                body = f"{actor}{paid}{aimed}施展[{skill}]" if skill else f"{actor}{paid}{aimed}施展技能"
            else:
                # 「完成[X]」不带来任何信息，只会把一次施法拆成两行；不写。
                return ""
        else:
            body = f"{actor}{aimed}普通攻击" if kind.endswith("前") else ""
        return body
    #: 资源消耗/恢复：原来报「资源：精神；变化前数值：320；变化后数值：318」，
    #: 玩家只关心「谁、扣了多少、哪项」。
    #: 「恢复后」是回血/回魂用的恢复事件名（`恢复后事件` 默认「资源恢复后」，
    #: 治疗类会指定成「恢复后」），与「资源恢复后」同义，一并走这句。
    if kind in (RESOURCE_SPEND_AFTER, RESOURCE_RECOVER_AFTER, RECOVER_AFTER):
        actor = _display_text((event.get("source") or {}).get("name"))
        resource = _display_text(displays.get("资源"))
        amount = str(displays.get("实际数值") or "")
        if not amount or amount in _NOISE_DISPLAYS:
            return ""  # 没实际变化就没有可说的
        verb = "消耗" if kind == RESOURCE_SPEND_AFTER else "恢复"
        text = f"{actor}{verb}{amount}点{resource}"
        # 回血吃五行克制时，把打折的因果补上（火被水克 → 效果64%），
        # 否则玩家只看到回血量却不知道被克制砍了一刀。
        relation = _display_text(displays.get("五行关系"))
        ratio = str(displays.get("五行倍率") or "")
        if relation and ratio and ratio not in _NOISE_DISPLAYS and ratio != "100%":
            text += f"（{relation}，效果{ratio}）"
        return text
    #: 获得护盾 / 施加状态：原来把资源、层数、持续单位全平铺，读不出主谓宾。
    if kind == SHIELD_GAIN_AFTER:
        actor = _display_text((event.get("source") or {}).get("name"))
        amount = str(displays.get("实际数值") or "")
        if amount and amount not in _NOISE_DISPLAYS:
            return f"{actor}获得{amount}点护盾"
    if kind in (STATUS_ADDED, STATUS_ADD_FAILED):
        actor = _display_text((event.get("source") or {}).get("name"))
        target = _display_text((event.get("target") or {}).get("name"))
        status = _display_text(displays.get("状态"))
        if kind == STATUS_ADD_FAILED:
            reason = _display_text(displays.get("原因"))
            return f"{actor}对{target}施加[{status}]失败({reason})" if reason \
                else f"{actor}对{target}施加[{status}]失败"
        if status:
            stacks = str(displays.get("状态层数") or "")
            remain = str(displays.get("剩余行动") or "")
            notes = []
            if stacks and stacks not in _NOISE_DISPLAYS:
                notes.append(f"{stacks}层")
            if remain and remain not in _NOISE_DISPLAYS:
                notes.append(f"持续{remain}次行动")
            tail = f"({','.join(notes)})" if notes else ""
            return f"{actor}对{target}施加[{status}]{tail}"
    if kind == STATUS_REMOVED:
        actor = _display_text((event.get("source") or {}).get("name"))
        status = _display_text(displays.get("状态"))
        if status:
            return f"{actor}身上的[{status}]结束"
    #: 「行动条变化后」原来把「行动条操作：提前；变化前数值：96；变化后数值：100」
    #: 全平铺，玩家读不出是谁的行动条往哪动。只说「提前/延后」，精确数值留给动画条。
    if kind == ACTION_GAUGE_CHANGED:
        actor = _display_text((event.get("source") or {}).get("name"))
        target = _display_text((event.get("target") or {}).get("name"))
        operation = _display_text(displays.get("行动条操作"))
        if not operation:
            return ""
        # 提前/延后是「谁的行动条被谁操作」，源与目标可能不同人（时停推敌方、提前自身）。
        subject = target if target and target != actor else actor
        return f"{subject}行动条{operation}"
    #: 「技能施放失败后」原来把「技能：X；原因：精神不足」平铺，读不出谁对谁施法失败。
    if kind == SKILL_FAILED:
        actor = _display_text((event.get("source") or {}).get("name"))
        skill = _display_text(displays.get("技能"))
        reason = _display_text(displays.get("原因"))
        body = f"{actor}施展[{skill}]失败" if skill else f"{actor}施法失败"
        return f"{body}（{reason}）" if reason and reason not in _NOISE_DISPLAYS else body
    #: 「闪避后」原来只有类型名，读不出谁躲了谁。闪避是命中的反面，源是攻击方、目标是躲开的一方。
    if kind == DODGE_AFTER:
        actor = _display_text((event.get("source") or {}).get("name"))
        target = _display_text((event.get("target") or {}).get("name"))
        return f"{target}闪避了{actor}的攻击" if target and actor else "攻击被闪避"
    #: 「复活后」原来把「实际数值/复活恢复总量」平铺，读不出谁复活、回了多少。
    #: 复活恢复总量 = 血气+神魂+精神 三者的净恢复和，是玩家最关心的那个数。
    if kind == REVIVE_AFTER:
        actor = _display_text((event.get("target") or {}).get("name"))
        total = str(displays.get("复活恢复总量") or "")
        if not total or total in _NOISE_DISPLAYS:
            total = str(displays.get("实际数值") or "")
        if total and total not in _NOISE_DISPLAYS:
            return f"{actor}复活，恢复{total}点气血"
        return f"{actor}复活" if actor else "复活"
    #: 「形态切换后」原来把「原形态/形态」平铺，读不出谁变成了什么。
    if kind == FORM_SWITCHED:
        actor = _display_text((event.get("target") or {}).get("name"))
        form = _display_text(displays.get("形态"))
        return f"{actor}切换为[{form}]" if form else f"{actor}切换形态"
    #: 「关联变化后」原来把「关联/方式」平铺，读不出谁跟谁建立了什么关系。
    #: 方式值域是「建立/解除」，一方是 source、另一方是 target。
    if kind == ASSOCIATION_CHANGED:
        actor = _display_text((event.get("source") or {}).get("name"))
        target = _display_text((event.get("target") or {}).get("name"))
        relation = _display_text(displays.get("关联"))
        mode = _display_text(displays.get("方式"))
        verb = "解除" if mode == "解除" else "建立"
        return f"{actor}与{target}的[{relation}]{verb}"
    #: 「战场规则变化后」原来把「规则/方式」平铺。规则是全局效果（禁疗、抑盾这类），
    #: 源与目标都是发动者自己，主语归给「战场」，方式值域是「添加/移除/来源退场移除」。
    if kind == BATTLE_RULE_CHANGED:
        rule = _display_text(displays.get("规则"))
        mode = _display_text(displays.get("方式"))
        verb = "移除" if mode in ("移除", "来源退场移除") else "生效"
        return f"战场规则[{rule}]{verb}" if rule else ""
    #: 「行动跳过后」引擎已写「XX未能行动」（被控制/受限），text 直接可用；
    #: 兜底会把「行动者/行动类型」这类内部编号平铺，这里只用 text。
    if kind == ACTION_SKIPPED:
        actor = _display_text((event.get("source") or {}).get("name"))
        if text and text != kind:
            return text
        return f"{actor}未能行动" if actor else ""
    #: 「使用丹药后」引擎已写「XX服用丹药恢复血气」，但「丹药编号/恢复明细」会
    #: 被兜底平铺出内部编号。这里只用引擎的 text，不拼明细（恢复量已在 text 里）。
    if kind == PILL_AFTER:
        if text and text != kind:
            return text
        actor = _display_text((event.get("source") or {}).get("name"))
        return f"{actor}服用丹药"
    #: 「追加攻击后」与「普通攻击后」同性质：「追加攻击前」已说「XX对YY追加攻击」，
    #: 这一条是同一动作的副作用记录（实际数值），不带来新信息。
    if kind == FOLLOWUP_ATTACK_AFTER:
        return ""
    #: 「技能变化后」原来把「技能/字段/变化前/变化后」平铺。字段值是「冷却/精神消耗/
    #: 禁用」这类技能属性，改成「谁的哪个技能哪个属性变了」。
    if kind == SKILL_CHANGED:
        actor = _display_text((event.get("source") or {}).get("name"))
        skill = _display_text(displays.get("技能"))
        field = _display_text(displays.get("字段"))
        if skill and field:
            return f"{actor}[{skill}]{field}变化"
        return ""
    #: 阵法四类事件原来把「阵法编号：0:玩家编组:1:530002:0:1」这类内部复合 ID 平铺，
    #: 玩家读不出哪座阵在做什么。source.name / target.name 已经是干净阵法名，直接取用。
    if kind == FORMATION_DEPLOYED:
        name = _display_text((event.get("source") or {}).get("name")) or _display_text(displays.get("阵法名称"))
        return f"{name}展开" if name else ""
    if kind == FORMATION_ROTATED:
        name = _display_text((event.get("source") or {}).get("name")) or _display_text(displays.get("阵法名称"))
        turn = str(displays.get("轮转次数") or displays.get("累计轮转") or "")
        if name and turn and turn not in _NOISE_DISPLAYS:
            return f"{name}完成第{turn}次轮转"
        return f"{name}轮转" if name else ""
    if kind == FORMATION_STRIKE:
        name = _display_text((event.get("source") or {}).get("name")) or _display_text(displays.get("阵法名称"))
        target = _display_text((event.get("target") or {}).get("name"))
        amount = str(displays.get("实际数值") or "")
        hit = displays.get("是否命中阵法") == "是"
        if not name:
            return ""
        # 命中阵法是「阵打阵」削承载，命中单位才是真实伤害；只报伤害数字，承载不报。
        if hit:
            return f"{name}冲击{target}" if target else f"{name}冲击"
        if amount and amount not in _NOISE_DISPLAYS:
            return f"{name}冲击{target}，造成{amount}点伤害"
        return f"{name}冲击{target}" if target else f"{name}冲击"
    if kind == FORMATION_COLLAPSED:
        name = _display_text((event.get("source") or {}).get("name")) or _display_text(displays.get("阵法名称"))
        return f"{name}崩解" if name else ""
    #: 环境四类事件：地势承伤后是「累计承伤」内部计数，玩家只关心阶段何时推进，
    #: 而阶段推进靠「地势变化后」的 environment_stage 表达，承伤计数纯噪音不写。
    if kind == BATTLEFIELD_FORMED:
        scene = _display_text((event.get("source") or {}).get("name")) or _display_text(displays.get("场景"))
        return f"{scene}形成" if scene else ""
    if kind == TERRAIN_BEFORE_CHANGE:
        return ""  # 预告句，与「地势变化后」重复，不占一行
    if kind == TERRAIN_DAMAGED:
        # environment_charge 是结构化前端事件，必须带 text；不报内部累计数字，
        # 只说环境在积蓄，阶段推进交给「地势变化后」表达。
        scene = _display_text((event.get("source") or {}).get("name"))
        return f"{scene}积蓄战斗余波" if scene else "战场环境积蓄余波"
    if kind == TERRAIN_CHANGED:
        stage = _display_text(displays.get("新阶段"))
        if stage:
            # 新阶段形如「熔岩谷·渐盛」，拆出场景名与阶段本名，拼成「熔岩谷进入[渐盛]」。
            if "·" in stage:
                scene, short = stage.split("·", 1)
                return f"{scene}进入[{short}]"
            return f"进入[{stage}]"
        return ""
    #: 「状态层数变化后」原来把「状态/变化前/变化后」平铺，读不出谁的哪个状态叠了几层。
    if kind == STATUS_STACK_CHANGED:
        target = _display_text((event.get("target") or {}).get("name"))
        status = _display_text(displays.get("状态"))
        before = str(displays.get("变化前数值") or "")
        after = str(displays.get("变化后数值") or "")
        if target and status and before and after:
            return f"{target}[{status}]层数{before}→{after}"
        return ""
    #: 「应对发动后」是反击的起因——少了这句，「试炼者普通攻击」和「回血/加状态」
    #: 之间就没有因果。`应对` 字段由引擎填入来源卡名（如「回气再战」），
    #: `text` 字段由引擎用 card_text 解释出效果摘要（「这张卡发动时做了什么」），
    #: 拼成「XX发动[卡名],摘要」——摘要非空时附上，空（text==kind）则只写卡名。
    if kind == RESPONSE_FIRED:
        actor = _display_text((event.get("source") or {}).get("name"))
        card = _display_text(displays.get("应对"))
        if card:
            summary = "" if text == kind else f",{text}"
            return f"{actor}发动[{card}]{summary}"
        return f"{actor}发动应对"
    #: 「应式发动后」与「应对发动后」同源：都是监听事件触发的响应能力，区别只在
    #: 入链方式（应对另开根链、应式插入当前链）与代价（应对带精神/冷却、应式不带）。
    #: 战报展示同样需要「谁发动了哪个应式」的因果主语，写成「XX发动[卡名]」。
    if kind == STANCE_FIRED:
        actor = _display_text((event.get("source") or {}).get("name"))
        card = _display_text(displays.get("应式"))
        if card:
            summary = "" if text == kind else f",{text}"
            return f"{actor}发动[{card}]{summary}"
        return f"{actor}发动应式"
    #: 构筑计量（焚诀蓄势、护体已用这类）原来从不进事件流，施法后一片空白。
    #: 引擎现在记了，这里写成玩家能读的：谁的哪个计量变成了几。
    if kind in (MOMENTUM_CHANGED, BATTLE_LOG_CHANGED):
        actor = _display_text((event.get("source") or {}).get("name"))
        name = _display_text(displays.get("计量") or displays.get("记录名称"))
        before = str(displays.get("变化前数值") or "")
        after = str(displays.get("变化后数值") or "")
        if name:
            # 计量是内部状态条，写成「由0变为1」像在念日志；用 +N/-N 表示它动了，
            # 读者不必知道 0 和 1 分别代表什么，也知道「有个东西被点亮/用掉了」。
            try:
                delta = float(after) - float(before)
            except (TypeError, ValueError):
                delta = 0.0
            step = f"{delta:g}"
            if delta > 0:
                return f"{actor}[{name}]+{step}"
            if delta < 0:
                return f"{actor}[{name}]{step}"
    if kind in _DAMAGE_KINDS:
        amount = str(displays.get("实际伤害") or "")
        if amount and amount not in _NOISE_DISPLAYS:
            source = _display_text((event.get("source") or {}).get("name"))
            target = _display_text((event.get("target") or {}).get("name"))
            resource = _display_text(displays.get("资源")) or "气血"
            form = _display_text(displays.get("伤害形式"))
            # 暴击/护盾吸收/未命中原本各发一条事件，同一笔伤害要报三遍；
            # 收进这一句，事件流里那几条就不再单独出现。
            marks: list[str] = []
            if displays.get("暴击") == "是":
                ratio = _display_text(displays.get("暴击倍率")).replace(" ", "")
                marks.append(f"暴击{ratio}" if ratio and ratio != "1倍" else "暴击")
            if displays.get("格挡") == "是":
                marks.append("被格挡")
            shield = str(displays.get("护盾伤害") or "")
            if shield and shield not in _NOISE_DISPLAYS:
                marks.append(f"护盾吸收{shield}")
            if form and form != "直接":
                marks.append(form)
            # 「受到致命伤害」与「造成伤害后」是同一笔，合成一句并标出来。
            if kind == FATAL_DAMAGE or str(displays.get("伤害后血气") or "") == "0":
                marks.insert(0, "致命")
            suffix = f"({','.join(marks)})" if marks else ""
            head = "" if kind == DAMAGE_AFTER else f"{kind}:"
            # 持续伤害（灼烧一类）的施加者与被伤害者是同一人，写成
            # 「试炼者对试炼者造成伤害」像是自己打自己；改写成承受句，
            # 并带上「伤害段」里的状态名，否则读不出是谁在扣血。
            if source == target:
                segment = _display_text(displays.get("伤害段"))
                tag = f"[{segment}]" if segment else ""
                return f"{source}受到{tag}{amount}点{resource}伤害"
            return f"{head}{source}对{target}造成{amount}点{resource}伤害{suffix}"
    segment = _display_text(values.get("伤害段"))
    if not text or text == kind:
        title = _display_text(event.get("kind_label"), kind)
        if segment:
            ability = _display_text(event.get("ability"))
            title = " · ".join(value for value in (ability, segment) if value)
        names = [_display_text((event.get("source") or {}).get("name")),
                 title, _display_text((event.get("target") or {}).get("name"))]
        # 自身事件（消耗、加状态）源和目标是同一个人，写两遍读起来像对话；
        # 只留一次，用空格分隔，别让人以为是「甲对乙做了什么」。
        if len(names) == 3 and names[0] and names[0] == names[2]:
            text = f"{names[0]} {title}"
        else:
            text = " · ".join(value for value in names if value)
    details = [f"{item['label']}：{item.get('display', item.get('value', ''))}"
               for item in event.get("details") or ()
               if isinstance(item, Mapping) and item.get("label")
               and not item.get("internal")
               and str(item.get("display", item.get("value", ""))) not in _NOISE_DISPLAYS]
    return text + ("（" + "；".join(details) + "）" if details else "")


def _event_metadata(item: dict[str, Any], event: Mapping[str, Any]) -> None:
    values = _details(event)
    item.update(source_seq=_integer(event.get("sequence")),
                kind=_display_text(event.get("kind")), text=_event_text(event, values))
    for key, field in (("根链", "root_chain"), ("链窗口", "chain_window"),
                       ("链窗口编号", "chain_window_id"), ("父链窗口编号", "parent_chain_window_id"),
                       ("链节", "chain_link"), ("响应ID", "response_id"), ("响应条目", "response_entry")):
        if key in values:
            item[field] = values[key]
    if item.get("type") in {"status_add", "status_remove", "status_stack", "status_sync"} and "战报状态" not in values:
        raise ValueError("状态事件缺少完整状态快照")
    if item.get("type") in {"status_add", "status_remove", "status_stack", "status_sync", "resource_limits"}:
        for key, resource in (
            ("战报血气上限", "health"), ("战报神魂上限", "soul"),
            ("战报精神上限", "spirit"), ("战报护盾容量", "shield"),
        ):
            limit = values.get(key)
            if type(limit) not in (int, float) or not isfinite(limit):
                raise ValueError(f"战报资源上限缺失或无效:{item['kind']}.{key}")
            item[f"{resource}_max"] = limit
    if "战报状态" in values:
        item["statuses_after"] = [status for raw in values["战报状态"]
                                  if (status := _status_snapshot(raw)) is not None]
        if item.get("type") == "status_add":
            current = next((status for status in item["statuses_after"]
                            if status["name"] == item.get("name")), None)
            if current is not None:
                item["category"] = current["category"]


def _animation_kind(events: Sequence[dict[str, Any]], actor: str) -> str:
    damages = [event for event in events if event["type"] == "damage"]
    misses = [event for event in events if event["type"] == "miss"]
    heals = [event for event in events if event["type"] == "heal"]
    shields = [event for event in events if event["type"] == "shield"]
    statuses = [event for event in events if event["type"] == "status_add"]
    if damages:
        if len({event["target"] for event in damages}) > 1:
            return "aoe"
        if len(damages) > 1:
            return "combo"
        if any(event["target"] == actor for event in heals):
            return "drain"
        return "attack"
    if misses:
        miss_targets = {event.get("target") for event in misses if event.get("target")}
        if len(miss_targets) > 1:
            return "aoe"
        return "attack"
    if heals:
        return "heal"
    if shields:
        return "shield"
    if any(event.get("category") == "控制" for event in statuses):
        return "control"
    if any(
        event.get("target") == actor and event.get("category") == "正面"
        for event in statuses
    ):
        return "buff"
    if any(
        event.get("target") != actor and event.get("category") == "负面"
        for event in statuses
    ):
        return "debuff"
    return "other"


def build_animation_view(
    report: Mapping[str, Any], catalog: BattleReportCatalog
) -> dict[str, Any]:
    """从原始 report 生成一份整场动画 JSON。"""

    units = [
        _unit(value)
        for value in report.get("participants") or ()
        if isinstance(value, Mapping)
    ]
    formations, formation_map = _formations(report)
    environment = _environment(report)
    formation_left = {value["id"]: value["start_capacity"] for value in formations}
    raw_pacing = catalog.animation_config.get("节奏")
    if not isinstance(raw_pacing, Mapping):
        raise ValueError("战报动画缺少[节奏]配置")
    paced = {}
    for key in ("行动", "事件", "多段", "收尾"):
        value = raw_pacing.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ValueError(f"战报动画节奏.{key}必须是正整数")
        paced[key] = value

    timeline: list[dict[str, Any]] = [
        {
            "t": 0,
            "seq": 0,
            "turn": 0,
            "type": "battle_start",
            "text": catalog.kind_label(BATTLE_START),
        }
    ]
    seq = 1
    last_t = 0

    def push(event: dict[str, Any]) -> None:
        nonlocal seq, last_t
        event["seq"] = seq
        seq += 1
        timeline.append(event)
        last_t = max(last_t, _integer(event.get("t"), 0))

    grouped: dict[int, list[Mapping[str, Any]]] = {}
    for event in report.get("events") or ():
        if isinstance(event, Mapping):
            grouped.setdefault(_integer(event.get("turn"), 0), []).append(event)

    for turn in sorted(grouped):
        turn_events = grouped[turn]
        action_t = 200 if turn == 0 else max(last_t + paced["行动"], 200)
        mapped: list[dict[str, Any]] = []

        # 行动开始与真正出招分开投影：被跳过的行动仍然轮到了当前单位。
        turn_actor = ""

        # 开场的阵法/环境事件先走，再让行动落在它们后面。
        for event_index, event in enumerate(turn_events):
            kind = _display_text(event.get("kind"))
            values = _details(event)
            target_combatant_id = _display_text((event.get("target") or {}).get("id"))
            item: dict[str, Any] | None = None
            if kind == FORMATION_DEPLOYED:
                number = _display_text(values.get("阵法编号"))
                item = {
                    "t": 0,
                    "turn": turn,
                    "type": "formation_cast",
                    "formation": formation_map.get(number, f"formation:{number }"),
                }
            elif kind == FORMATION_ROTATED:
                number = _display_text(values.get("阵法编号"))
                item = {
                    "t": 0,
                    "turn": turn,
                    "type": "formation_turn",
                    "formation": formation_map.get(number, f"formation:{number }"),
                    "rotation": _integer(values.get("轮转次数", values.get("累计轮转")), 0),
                }
            elif kind == FORMATION_STRIKE:
                number = _display_text(values.get("阵法编号"))
                hit_formation = bool(values.get("是否命中阵法"))
                ref = formation_map.get(number, f"formation:{number }")
                target_ref = (
                    formation_map.get(
                        target_combatant_id[3:],
                        f"formation:{target_combatant_id [3 :]}",
                    )
                    if target_combatant_id.startswith("阵法:")
                    else _event_ref(target_combatant_id, formation_map)
                )
                if hit_formation and target_ref in formation_left:
                    before = _require_number(values.get("冲击前承载"), formation_left[target_ref])
                    after = _require_number(
                        values.get("冲击后承载"),
                        max(0.0, before - _require_number(values.get("实际数值"), 0.0)),
                    )
                    formation_left[target_ref] = after
                    item = {
                        "t": 0,
                        "turn": turn,
                        "type": "formation_impact",
                        "source": ref,
                        "target": target_ref,
                        "value": _require_number(values.get("实际数值"), 0.0),
                        "hit_formation": True,
                        "before": before,
                        "after": after,
                    }
                elif not hit_formation:
                    item = {
                        "t": 0,
                        "turn": turn,
                        "type": "formation_impact",
                        "source": ref,
                        "target": _event_ref(target_combatant_id, formation_map),
                        "value": _require_number(values.get("实际数值"), 0.0),
                        "hit_formation": False,
                        "resource": "health",
                        "before": _require_number(values.get("伤害前血气"), 0.0),
                        "after": _require_number(values.get("伤害后血气"), 0.0),
                        "soul_before": _require_number(values.get("伤害前神魂"), 0.0),
                        "soul_after": _require_number(values.get("伤害后神魂"), 0.0),
                    }
            elif kind == FORMATION_COLLAPSED:
                number = _display_text(values.get("阵法编号"))
                item = {
                    "t": 0,
                    "turn": turn,
                    "type": "formation_break",
                    "formation": formation_map.get(number, f"formation:{number }"),
                }
            elif kind == TERRAIN_DAMAGED:
                item = {
                    "t": 0,
                    "turn": turn,
                    "type": "environment_charge",
                    "value": _require_number(values.get("本次承伤"), 0.0),
                    "accumulated": _require_number(values.get("累计承伤"), 0.0),
                    "ratio": _require_number(values.get("承伤比例"), 0.0),
                    "stage": _display_text(values.get("阶段")),
                }
            elif kind == TERRAIN_CHANGED:
                item = {
                    "t": 0,
                    "turn": turn,
                    "type": "environment_stage",
                    "from": _display_text(values.get("原阶段")),
                    "to": _display_text(values.get("新阶段")),
                    "accumulated": _require_number(values.get("累计承伤"), 0.0),
                    "damage_ratio": _require_number(values.get("承伤比例"), 0.0),
                }
            if item is not None:
                _event_metadata(item, event)
                item["_order"] = event_index
                item["t"] = max(last_t + 1, 100 if turn == 0 else action_t)
                mapped.append(item)

        for event_index, event in enumerate(turn_events):
            kind = _display_text(event.get("kind"))
            values = _details(event)
            source = _event_ref((event.get("source") or {}).get("id"), formation_map)
            target = _event_ref((event.get("target") or {}).get("id"), formation_map)
            item = None
            action_kinds = {SKILL_BEFORE, NORMAL_ATTACK_BEFORE, FOLLOWUP_ATTACK_BEFORE}
            if kind == ACTION_START:
                turn_actor = source
                item = {"t": 0, "turn": turn, "type": "turn_start", "actor": source,
                        "queue": event.get("queue") or []}
            elif kind in action_kinds or kind == PILL_BEFORE:
                skill = _display_text(values.get("技能")) or {
                    NORMAL_ATTACK_BEFORE: "普通攻击",
                    FOLLOWUP_ATTACK_BEFORE: "追加攻击",
                    PILL_BEFORE: "服用丹药"}.get(kind, _display_text(event.get("ability")))
                entry = _display_text(values.get("响应条目"))
                main_action = source == turn_actor and (
                    (kind in {SKILL_BEFORE, NORMAL_ATTACK_BEFORE} and entry.startswith("主动:"))
                    or (kind == NORMAL_ATTACK_BEFORE and not entry)
                )
                item = {"t": action_t, "turn": turn, "type": "action",
                        "actor": source, "skill": skill, "main_action": main_action,
                        "targets": [target] if target != "system" else [],
                        "animation": "item" if kind == PILL_BEFORE else ""}
            elif kind == DAMAGE_AFTER:
                soul = _require_number(values.get("神魂伤害"), 0.0)
                health = _require_number(values.get("血气伤害"), 0.0)
                resource = (
                    "soul"
                    if soul > 0 or ("伤害前神魂" in values and health <= 0)
                    else "health"
                )
                shield = _require_number(values.get("护盾伤害"), 0.0)
                value = soul if resource == "soul" else health
                if value <= 0:
                    value = max(
                        0.0, _require_number(values.get("实际伤害"), 0.0) - shield
                    )
                if value <= 0 and shield <= 0:
                    continue
                item = {
                    "t": 0,
                    "turn": turn,
                    "type": "damage",
                    "source": source,
                    "target": target,
                    "resource": resource,
                    "value": value,
                    "shield_absorbed": shield,
                    "crit": bool(values.get("暴击")),
                    "blocked": bool(values.get("格挡")),
                    "overkill": _require_number(values.get("过量伤害"), 0.0),
                }
                before_key = "伤害前神魂" if resource == "soul" else "伤害前血气"
                after_key = "伤害后神魂" if resource == "soul" else "伤害后血气"
                if before_key in values:
                    item["before"] = _require_number(values.get(before_key), 0.0)
                if after_key in values:
                    item["after"] = _require_number(values.get(after_key), 0.0)
            elif kind == DODGE_AFTER:
                item = {
                    "t": 0,
                    "turn": turn,
                    "type": "miss",
                    "source": source,
                    "target": target,
                }
            elif kind in {RECOVER_AFTER, RESOURCE_RECOVER_AFTER, REVIVE_AFTER, SHIELD_GAIN_AFTER}:
                resource = _resource_key(values.get("资源"))
                value = _require_number(values.get("实际数值"), 0.0)
                if kind == REVIVE_AFTER:
                    item = {
                        "t": 0,
                        "turn": turn,
                        "type": "revive",
                        "source": source,
                        "target": target,
                        "resource": "health",
                        "value": value,
                        "soul": _require_number(values.get("神魂实际数值"), 0.0),
                        "spirit": _require_number(values.get("精神实际数值"), 0.0),
                    }
                elif resource == "shield" or kind == SHIELD_GAIN_AFTER:
                    item = {
                        "t": 0,
                        "turn": turn,
                        "type": "shield",
                        "source": source,
                        "target": target,
                        "value": value,
                    }
                else:
                    item = {
                        "t": 0,
                        "turn": turn,
                        "type": "heal",
                        "source": source,
                        "target": target,
                        "resource": resource,
                        "value": value,
                    }
                if "变化前数值" in values:
                    item["before"] = _require_number(values.get("变化前数值"), 0.0)
                if "变化后数值" in values:
                    item["after"] = _require_number(values.get("变化后数值"), 0.0)
            elif kind == RESOURCE_CHANGED and {"设置", "转移资源"}.intersection(event.get("tags") or ()):
                resource = _resource_key(values.get("资源"))
                before = _require_number(values.get("变化前数值"), 0.0)
                after = _require_number(values.get("变化后数值"), 0.0)
                item = {"t": 0, "turn": turn, "type": "resource", "target": target,
                        "resource": resource, "delta": after - before,
                        "before": before, "after": after}
            elif kind == RESOURCE_SPEND_AFTER:
                resource = _resource_key(values.get("资源"))
                value = _require_number(values.get("实际数值"), 0.0)
                item = {
                    "t": 0,
                    "turn": turn,
                    "type": "resource",
                    "target": target,
                    "resource": resource,
                    "delta": -value,
                    "before": _require_number(values.get("变化前数值"), 0.0),
                    "after": _require_number(values.get("变化后数值"), 0.0),
                }
            elif kind == STATUS_ADDED:
                name = _display_text(values.get("状态"))
                if name:
                    item = {
                        "t": 0,
                        "turn": turn,
                        "type": "status_add",
                        "source": source,
                        "target": target,
                        "name": name,
                        "category": _status_category(values.get("状态类别")),
                        "stacks": max(1, _integer(values.get("状态层数"), 1)),
                        "duration": max(0, _integer(values.get("剩余行动"), 0)),
                    }
            elif kind == STATUS_REMOVED:
                name = _display_text(values.get("状态"))
                if name:
                    item = {
                        "t": 0,
                        "turn": turn,
                        "type": "status_remove",
                        "target": target,
                        "name": name,
                        "reason": _display_text(values.get("原因")),
                    }
            elif kind == STATUS_STACK_CHANGED:
                name = _display_text(values.get("状态"))
                if name:
                    item = {
                        "t": 0,
                        "turn": turn,
                        "type": "status_stack",
                        "target": target,
                        "name": name,
                        "stacks": max(0, _integer(values.get("变化后数值"), 0)),
                        "delta": _require_number(values.get("变化后数值"), 0.0)
                        - _require_number(values.get("变化前数值"), 0.0),
                    }
            elif kind == DEATH_AFTER:
                item = {"t": 0, "turn": turn, "type": "unit_down", "target": target}
            elif kind == BATTLE_END:
                item = {
                    "t": 0,
                    "turn": turn,
                    "type": "battle_end",
                    "winner": _result_side(report),
                }
            if item is None and kind == FORM_SWITCHED:
                item = {"t": 0, "turn": turn, "type": "resource_limits", "target": target}
            # 应对/应式触发：从 notice 兜底提出来，映射成带类型的 reaction 事件，
            # 前端据此弹「应对」分色大字 / 「应式」轻量提示，不再与普通文本混在一起。
            if item is None and kind == RESPONSE_FIRED:
                item = {"t": 0, "turn": turn, "type": "reaction", "ability_kind": "应对",
                        "source": source, "target": target,
                        "skill": _display_text(values.get("应对")),
                        "extreme": bool(values.get("极") == "是"),
                        "deferred": bool(values.get("挂起") == "是")}
            if item is None and kind == STANCE_FIRED:
                item = {"t": 0, "turn": turn, "type": "reaction", "ability_kind": "应式",
                        "source": source, "target": target,
                        "skill": _display_text(values.get("应式")),
                        "extreme": bool(values.get("极") == "是"),
                        "sealed": bool(values.get("封链") == "是")}
            if item is None and kind == ACTION_END:
                item = {"t": 0, "turn": turn, "type": "status_sync", "target": source}
            if item is None and event.get("compact_visible", True) and kind != BATTLE_START and kind not in {
                FORMATION_DEPLOYED, FORMATION_ROTATED, FORMATION_STRIKE, FORMATION_COLLAPSED,
                TERRAIN_DAMAGED, TERRAIN_CHANGED}:
                item = {"t": 0, "turn": turn, "type": "notice", "source": source,
                        "target": target, "category": _display_text(event.get("category"))}
            if item is not None:
                _event_metadata(item, event)
                if kind == BATTLE_END:
                    item["text"] = {"draw": "战斗未分胜负", "left": "左方取胜", "right": "右方取胜"}[item["winner"]]
                elif kind == ACTION_END:
                    item["text"] = ""
                # 拼不出人话的通知（零消耗、纯内部记账）不占一行。
                if item.get("type") == "notice" and not item.get("text"):
                    continue
                # 安静类型只挡展示，引擎照旧记录。
                if kind in _QUIET_KINDS:
                    continue
                item["_order"] = event_index
                item["t"] = max(last_t + paced["事件"], action_t + paced["事件"])
                mapped.append(item)

        # 两条投影分支按原事件序号合并；保留响应与主行为的实际顺序。
        mapped.sort(key=lambda item: item.pop("_order", -1))
        start_index = next((index for index, item in enumerate(mapped) if item["type"] == "turn_start"), len(mapped))
        for index, item in enumerate(mapped):
            if item["type"] == "action" and not item["animation"]:
                following = mapped[index + 1:]
                stop = next((i for i, value in enumerate(following) if value["type"] == "action"), len(following))
                item["animation"] = _animation_kind(following[:stop], item["actor"])
        # 给前置演出一个共享时段。大阵容仍保留每条事实和原序号。
        lead_in = (paced["行动"] + 2 * paced["多段"]) if start_index else 0
        first_t = action_t + paced["事件"] if turn == 0 else action_t
        for index, item in enumerate(mapped):
            gap = paced["多段"] if index else 1
            if index < start_index:
                # 超出预算时允许同一毫秒承载多条事件，播放仍按 seq 应用。
                item["t"] = min(max(last_t + gap, first_t), first_t + index * lead_in // start_index)
            else:
                item["t"] = max(last_t + gap, first_t)
            push(item)

    duration = max(last_t + paced["收尾"], 1000)
    title = _display_text(report.get("headline"))
    if len(units) > 4:
        left_groups = {
            unit.get("group") or unit["id"] for unit in units if unit["side"] == "left"
        }
        right_groups = {
            unit.get("group") or unit["id"] for unit in units if unit["side"] == "right"
        }
        if (
            left_groups
            and right_groups
            and (len(left_groups) < sum(1 for unit in units if unit["side"] == "left"))
        ):
            title = f"{len (left_groups )} 单位 对 {len (right_groups )} 单位"
        else:
            left_count = sum(1 for unit in units if unit["side"] == "left")
            right_count = sum(1 for unit in units if unit["side"] == "right")
            title = f"{left_count } 对 {right_count }"
    for event in timeline:
        if event["type"] == "status_sync":
            continue
        if not str(event.get("text") or "").strip():
            raise ValueError(f"战报事件缺少后台文本:{event.get('type')}")
    return {
        "schema": catalog.animation_schema,
        "version": catalog.animation_version,
        "battle": {
            "title": title,
            "scene": _display_text(report.get("scene")),
            "result": _result_side(report),
            "actions": _integer((report.get("result") or {}).get("actions"), 0),
            "duration": duration,
        },
        "labels": {
            "results": dict(catalog.result_labels),
            "actions": dict(catalog.action_labels),
            "resources": {key: str(value["label"]) for key, value in catalog.resources.items()},
        },
        "environment": environment,
        "formations": formations,
        "units": units,
        "events": timeline,
    }


__all__ = ["build_animation_view"]
