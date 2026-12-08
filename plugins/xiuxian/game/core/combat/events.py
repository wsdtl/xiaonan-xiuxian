"""战斗事件名的代码侧唯一引用点。

事件名的权威全集在数据侧 `数据/战斗/定义/事件.json`，运行时经
`CombatCatalog.events` 读取。本模块不重抄事件名，而是把它们声明为具名常量，
供引擎派发侧（`context.event(ACTION_START, ...)`）与消费判断侧（`kind == ACTION_START`）
统一引用，避免各处手写字符串字面量。

漂移防护：启动期用 `all_event_names()` 与 `CombatCatalog.events` 的键集对账，
代码常量和数据事件名不一致就当场报错（见 `service.py` 的启动装配）。
"""

from __future__ import annotations

# 战场与阵法
BATTLEFIELD_FORMED = "战场形成"
FORMATION_DEPLOYED = "阵法展开"
FORMATION_ROTATED = "阵法轮转后"
FORMATION_STRIKE = "阵法冲击后"
FORMATION_COLLAPSED = "阵法崩解后"

# 地势与环境
TERRAIN_DAMAGED = "地势承伤后"
TERRAIN_BEFORE_CHANGE = "地势变化前"
TERRAIN_CHANGED = "地势变化后"

# 战斗生命周期
BATTLE_START = "战斗开始"
BATTLE_END = "战斗结束"
BATTLE_RULE_CHANGED = "战场规则变化后"

# 行动
ACTION_DECISION_BEFORE = "行动决策前"
ACTION_DECISION_AFTER = "行动决策后"
ACTION_INTENT_CHANGED = "行动意图变化后"
ACTION_START = "行动开始"
ACTION_SKIPPED = "行动跳过后"
ACTION_END = "行动结束"
ACTION_UNDONE = "行动撤销"

# 出手（普攻 / 追加 / 技能）
NORMAL_ATTACK_BEFORE = "普通攻击前"
NORMAL_ATTACK_AFTER = "普通攻击后"
FOLLOWUP_ATTACK_BEFORE = "追加攻击前"
FOLLOWUP_ATTACK_AFTER = "追加攻击后"
SKILL_BEFORE = "技能施放前"
SKILL_AFTER = "技能施放后"
RESPONSE_FIRED = "应对发动后"
STANCE_FIRED = "应式发动后"
SKILL_FAILED = "技能施放失败后"

# 丹药与技能冷却
PILL_BEFORE = "使用丹药前"
PILL_AFTER = "使用丹药后"
SKILL_CHANGED = "技能变化后"
SKILL_COOLDOWN_CHANGED = "技能冷却变化后"
SKILL_COOLDOWN_READY = "技能冷却完成后"

# 命中 / 暴击 / 格挡
HIT_BEFORE = "命中判定前"
HIT_AFTER = "命中后"
DODGE_AFTER = "闪避后"
CRIT_BEFORE = "暴击判定前"
CRIT_AFTER = "暴击后"
BLOCK_BEFORE = "格挡判定前"
BLOCK_AFTER = "格挡后"

# 伤害
DAMAGE_BEFORE = "造成伤害前"
DAMAGE_AFTER = "造成伤害后"
DAMAGE_TAKEN = "受到伤害后"
SHIELD_ABSORBED = "护盾吸收后"
SHIELD_BROKEN = "护盾破碎后"

# 恢复与资源
RECOVER_BEFORE = "恢复前"
RECOVER_AFTER = "恢复后"
SHIELD_GAIN_BEFORE = "获得护盾前"
SHIELD_GAIN_AFTER = "获得护盾后"
RESOURCE_SPEND_BEFORE = "资源消耗前"
RESOURCE_SPEND_AFTER = "资源消耗后"
RESOURCE_RECOVER_BEFORE = "资源恢复前"
RESOURCE_RECOVER_AFTER = "资源恢复后"
RESOURCE_CHANGED = "资源变化后"

# 状态
STATUS_ADD_BEFORE = "添加状态前"
STATUS_ADDED = "添加状态后"
STATUS_ADD_FAILED = "添加状态失败后"
STATUS_STACK_CHANGED = "状态层数变化后"
STATUS_REMOVE_BEFORE = "移除状态前"
STATUS_REMOVED = "移除状态后"

# 生死
FATAL_DAMAGE = "受到致命伤害"
DEATH_AFTER = "死亡后"
KILL_AFTER = "击杀后"
REVIVE_AFTER = "复活后"

# 形态与行动条
FORM_SWITCHED = "形态切换后"
ACTION_GAUGE_CHANGED = "行动条变化后"
ASSOCIATION_CHANGED = "关联变化后"

# 响应与事件链
RESPONSE_SKIPPED = "响应跳过"
EVENT_CONVERTED = "事件转化后"

# 构筑计量与战斗记录
MOMENTUM_MAXED = "构筑计量满阶"
MOMENTUM_CHANGED = "构筑计量变化后"
BATTLE_LOG_CHANGED = "战斗记录变化后"


def all_event_names() -> frozenset[str]:
    """代码侧声明的全部事件名，与 `事件.json` 的键一一对应。"""

    return frozenset(
        {
            BATTLEFIELD_FORMED,
            FORMATION_DEPLOYED,
            FORMATION_ROTATED,
            FORMATION_STRIKE,
            FORMATION_COLLAPSED,
            TERRAIN_DAMAGED,
            TERRAIN_BEFORE_CHANGE,
            TERRAIN_CHANGED,
            BATTLE_START,
            BATTLE_END,
            BATTLE_RULE_CHANGED,
            ACTION_DECISION_BEFORE,
            ACTION_DECISION_AFTER,
            ACTION_INTENT_CHANGED,
            ACTION_START,
            ACTION_SKIPPED,
            ACTION_END,
            ACTION_UNDONE,
            NORMAL_ATTACK_BEFORE,
            NORMAL_ATTACK_AFTER,
            FOLLOWUP_ATTACK_BEFORE,
            FOLLOWUP_ATTACK_AFTER,
            SKILL_BEFORE,
            SKILL_AFTER,
            RESPONSE_FIRED,
            STANCE_FIRED,
            SKILL_FAILED,
            PILL_BEFORE,
            PILL_AFTER,
            SKILL_CHANGED,
            SKILL_COOLDOWN_CHANGED,
            SKILL_COOLDOWN_READY,
            HIT_BEFORE,
            HIT_AFTER,
            DODGE_AFTER,
            CRIT_BEFORE,
            CRIT_AFTER,
            BLOCK_BEFORE,
            BLOCK_AFTER,
            DAMAGE_BEFORE,
            DAMAGE_AFTER,
            DAMAGE_TAKEN,
            SHIELD_ABSORBED,
            SHIELD_BROKEN,
            RECOVER_BEFORE,
            RECOVER_AFTER,
            SHIELD_GAIN_BEFORE,
            SHIELD_GAIN_AFTER,
            RESOURCE_SPEND_BEFORE,
            RESOURCE_SPEND_AFTER,
            RESOURCE_RECOVER_BEFORE,
            RESOURCE_RECOVER_AFTER,
            RESOURCE_CHANGED,
            STATUS_ADD_BEFORE,
            STATUS_ADDED,
            STATUS_ADD_FAILED,
            STATUS_STACK_CHANGED,
            STATUS_REMOVE_BEFORE,
            STATUS_REMOVED,
            FATAL_DAMAGE,
            DEATH_AFTER,
            KILL_AFTER,
            REVIVE_AFTER,
            FORM_SWITCHED,
            ACTION_GAUGE_CHANGED,
            ASSOCIATION_CHANGED,
            RESPONSE_SKIPPED,
            EVENT_CONVERTED,
            MOMENTUM_MAXED,
            MOMENTUM_CHANGED,
            BATTLE_LOG_CHANGED,
        }
    )


__all__ = [
    "all_event_names",
    "BATTLEFIELD_FORMED",
    "FORMATION_DEPLOYED",
    "FORMATION_ROTATED",
    "FORMATION_STRIKE",
    "FORMATION_COLLAPSED",
    "TERRAIN_DAMAGED",
    "TERRAIN_BEFORE_CHANGE",
    "TERRAIN_CHANGED",
    "BATTLE_START",
    "BATTLE_END",
    "BATTLE_RULE_CHANGED",
    "ACTION_DECISION_BEFORE",
    "ACTION_DECISION_AFTER",
    "ACTION_INTENT_CHANGED",
    "ACTION_START",
    "ACTION_SKIPPED",
    "ACTION_END",
    "ACTION_UNDONE",
    "NORMAL_ATTACK_BEFORE",
    "NORMAL_ATTACK_AFTER",
    "FOLLOWUP_ATTACK_BEFORE",
    "FOLLOWUP_ATTACK_AFTER",
    "SKILL_BEFORE",
    "SKILL_AFTER",
    "RESPONSE_FIRED",
    "STANCE_FIRED",
    "SKILL_FAILED",
    "PILL_BEFORE",
    "PILL_AFTER",
    "SKILL_CHANGED",
    "SKILL_COOLDOWN_CHANGED",
    "SKILL_COOLDOWN_READY",
    "HIT_BEFORE",
    "HIT_AFTER",
    "DODGE_AFTER",
    "CRIT_BEFORE",
    "CRIT_AFTER",
    "BLOCK_BEFORE",
    "BLOCK_AFTER",
    "DAMAGE_BEFORE",
    "DAMAGE_AFTER",
    "DAMAGE_TAKEN",
    "SHIELD_ABSORBED",
    "SHIELD_BROKEN",
    "RECOVER_BEFORE",
    "RECOVER_AFTER",
    "SHIELD_GAIN_BEFORE",
    "SHIELD_GAIN_AFTER",
    "RESOURCE_SPEND_BEFORE",
    "RESOURCE_SPEND_AFTER",
    "RESOURCE_RECOVER_BEFORE",
    "RESOURCE_RECOVER_AFTER",
    "RESOURCE_CHANGED",
    "STATUS_ADD_BEFORE",
    "STATUS_ADDED",
    "STATUS_ADD_FAILED",
    "STATUS_STACK_CHANGED",
    "STATUS_REMOVE_BEFORE",
    "STATUS_REMOVED",
    "FATAL_DAMAGE",
    "DEATH_AFTER",
    "KILL_AFTER",
    "REVIVE_AFTER",
    "FORM_SWITCHED",
    "ACTION_GAUGE_CHANGED",
    "ASSOCIATION_CHANGED",
    "RESPONSE_SKIPPED",
    "EVENT_CONVERTED",
    "MOMENTUM_MAXED",
    "MOMENTUM_CHANGED",
    "BATTLE_LOG_CHANGED",
]
