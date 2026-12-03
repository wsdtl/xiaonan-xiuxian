"""战斗运行期模型。

JSON 定义规则，Python 只保存一次战斗中实际发生的状态与结算上下文。
"""

from __future__ import annotations

import copy
import random
import weakref
from collections.abc import Callable, Iterable, Mapping, Sequence
import dataclasses
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, NamedTuple

from plugins.xiuxian.game.core.data import round_resource
from plugins.xiuxian.game.core.formation import FormationNodeRules

from .elements import default_five_elements
from .loadout import CombatLoadout

if TYPE_CHECKING:
    from .damage import DamageEngine
    from .engine import BattleEngine

from .attribute_pipeline import AttributeParts, final_base_attribute, final_nonbase, final_speed
from .contracts import BattleEvent, CombatMedicineSpec, CombatMomentumSpec
from .derivation import DerivationRule
from .effective import EffectiveLimits
from .fixed_rules import FixedDamageRule, TargetPriority

#: 不可变标量。容器里只有这些值时，重建容器与深拷贝**语义完全一致**（标量不可变，
#: 不存在别名风险），所以能省掉整棵树的递归。见 `copy_value`。
ATOMIC_TYPES = frozenset({str, int, float, bool, bytes, type(None)})


def copy_value(value: Any) -> Any:
    """`copy.deepcopy` 的快路径：全原子容器直接重建，其余原样退回深拷贝。

    战斗中绝大多数的拷贝对象是「键是字符串、值是标量」的字典（事件事实、状态记录），
    深拷贝这类字典要走上百次 `_deepcopy_*` 调用，而结果与 `dict(value)` 一模一样。
    只要出现一个容器值就退回深拷贝，所以调用方拿到的隔离强度不变。
    """

    kind = type(value)
    if kind is dict:
        for key, item in value.items():
            if type(key) is not str or type(item) not in ATOMIC_TYPES:
                return copy.deepcopy(value)
        return dict(value)
    if kind is list:
        for item in value:
            if type(item) not in ATOMIC_TYPES:
                return copy.deepcopy(value)
        return list(value)
    if kind is tuple:
        for item in value:
            if type(item) not in ATOMIC_TYPES:
                return copy.deepcopy(value)
                # 元组不可变：深拷贝对全原子元组本来也返回同一个对象。
        return value
    return copy.deepcopy(value)


def copy_definition(value: Any) -> Any:
    """卡面定义（JSON 树）的深拷贝快路径：递归重建容器，标量原样带走。

    装配一条技能时要给**每一位参战者**各留一份定义，否则两个人共用同一棵定义树。
    这份定义整棵只由 `dict` / `list` / `tuple` / 标量构成——装配期实测 10,323 棵、
    174,803 个节点里只有这六种类型，**零别名、零环**——所以递归重建的结果与
    `copy.deepcopy` 逐值相等。一轮讨伐的装配期要给这 10,323 棵各拷一份：真 `deepcopy`
    花 124.9 ms（占那趟整条命令的 11.4%），本函数只要 38.8 ms。

    三处与深拷贝的差异，都按「不冒险」处理：

    * 键也过一遍本函数：`deepcopy` 连键一起拷，键同样是字符串或全原子元组，
      过一遍的结果与它逐字相同；
    * `tuple` 沿用 `copy.deepcopy` 的判据——重建后每一项都还是原对象就返回原元组
      （元组不可变，深拷贝本来也这么省）；
    * 六类之外的任何容器或对象（集合、自定义类型）**原样退回** `copy.deepcopy`，
      调用方拿到的隔离强度不变。真出了环，递归会当场 `RecursionError` 炸出来，
      不会静默串味。
    """

    kind = type(value)
    if kind is dict:
        return {
            (key if type(key) in ATOMIC_TYPES else copy_definition(key)): (
                item if type(item) in ATOMIC_TYPES else copy_definition(item)
            )
            for key, item in value.items()
        }
    if kind is list:
        return [
            item if type(item) in ATOMIC_TYPES else copy_definition(item)
            for item in value
        ]
    if kind is tuple:
        rebuilt = [
            item if type(item) in ATOMIC_TYPES else copy_definition(item)
            for item in value
        ]
        for original, copied in zip(value, rebuilt):
            if original is not copied:
                return tuple(rebuilt)
        return value
    if kind in ATOMIC_TYPES:
        return value
    return copy.deepcopy(value)


def compile_definition_copy(value: Any) -> Callable[[], object]:
    """冻结 JSON 定义的复制计划；每次只重建可变容器。"""
    if type(value) is dict and all(type(key) is str for key in value):
        nested = [
            (key, compile_definition_copy(item))
            for key, item in value.items()
            if type(item) not in ATOMIC_TYPES
        ]
        base = dict(value)
        if not nested:
            return base.copy

        def clone_dict() -> object:
            result = base.copy()
            for key, clone in nested:
                result[key] = clone()
            return result

        return clone_dict
    if type(value) in (list, tuple):
        if all(type(item) in ATOMIC_TYPES for item in value):
            return value.copy if type(value) is list else lambda: value
        children = tuple(compile_definition_copy(item) for item in value)
        if type(value) is list:
            return lambda: [clone() for clone in children]

        def clone_tuple() -> object:
            result = tuple(clone() for clone in children)
            return value if all(a is b for a, b in zip(result, value)) else result

        return clone_tuple
    if type(value) in ATOMIC_TYPES:
        return lambda: value
    return lambda: copy.deepcopy(value)


def same_definition(left: object, right: object) -> bool:
    """缓存命中要保留类型：1、1.0 和 True 的普通相等不足以证明定义相同。"""
    if left is right:
        return True
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return left.keys() == right.keys() and all(
            same_definition(value, right[key]) for key, value in left.items()
        )
    if type(left) in (list, tuple):
        return len(left) == len(right) and all(
            same_definition(a, b) for a, b in zip(left, right)
        )
    return type(left) in ATOMIC_TYPES and left == right


def record_values(
    recorded: frozenset[str] | None,
    facts: Mapping[str, Any],
    *,
    build_instance: str = "",
    damage_segment: str = "",
) -> dict[str, Any]:
    """按登记表筛出**要进日志**的事实，再按需深拷（见 `copy_value`）。

    日志只记重要的动作与数据：名单在 `展示/战报.json` 的 `标准化.记录事实`，由战斗核心
    在启动时接线（`BattleEngine.recorded_facts`）。不在名单上的键（引擎记账、掷点过程、
    伤害链的中间值）**在记录这一刻就丢掉**——它们既不进事件、也不进战报与落库记录。
    筛选发生在拷贝之前，所以顺带省掉拷贝。名单为 `None` 时不筛（没接线时照旧全记）。
    """

    if recorded is None:
        kept = copy_value(facts)
    else:
        kept = {key: value for key, value in facts.items() if key in recorded}
    # 构筑归属只写进记录，避免给窗口条件引入新的可读事实。
    if build_instance and (recorded is None or "构筑实例" in recorded):
        kept["构筑实例"] = build_instance
    if damage_segment and (recorded is None or "伤害段" in recorded):
        kept["伤害段"] = damage_segment
    if recorded is None:
        return kept
    # kept 已经是新字典，标量事实不必再分配一次；嵌套值仍整体深拷，
    # 保留别名与环的隔离语义。
    for key, value in kept.items():
        if type(key) is not str or type(value) not in ATOMIC_TYPES:
            return copy.deepcopy(kept)
    return kept


@dataclass(frozen=True)
class CombatCatalog:
    attributes: Mapping[str, Mapping[str, Any]]
    abilities: Mapping[str, Mapping[str, Any]]
    events: Mapping[str, Mapping[str, Any]]
    resources: Mapping[str, Any]
    damage_rules: Mapping[str, Any]
    action_rules: Mapping[str, Any]
    timing: Mapping[str, Any]
    environments: Mapping[str, Mapping[str, Any]]
    environment_rules: Mapping[str, Any]
    five_elements: Mapping[str, Any]
    formation_rules: FormationNodeRules
    #: 地形战斗节奏（由 `data/世界/规则/地形通行.json` 的可通行地形派生）：
    #: 地形 → 输出倍率百分比；无名之地按进度加。
    terrain_pace: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    #: 六项基础属性（`人物.json.基础属性` 的键序，含速度）。
    base_attributes: tuple[str, ...] = ()
    #: 吃成长值百分比的那几项（`修士修炼.基础属性` 的 `机制 = 每级` 项）。
    growth_attributes: tuple[str, ...] = ()
    #: 节点解析缓存：`id(节点) -> RuleNode`（见 `parse_node`）。装配期节点不换，按身份缓存安全。
    _node_cache: dict[int, RuleNode] = dataclasses.field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    @classmethod
    def from_mapping(
        cls,
        value: Mapping[str, Any] | None,
    ) -> CombatCatalog:
        source = value or {}
        raw_events = source.get("事件") or {}
        if not isinstance(raw_events, Mapping):
            raise TypeError("战斗事件必须使用事件契约对象")
        events = {str(key): dict(definition) for key, definition in raw_events.items()}
        return cls(
            attributes=dict(source.get("属性") or {}),
            abilities=dict(source.get("原子能力") or {}),
            events=events,
            resources=dict(source.get("资源") or {}),
            damage_rules=dict(source.get("伤害规则") or {}),
            action_rules=dict(source.get("行动规则") or {}),
            timing=dict(source.get("时序") or {}),
            environments=dict(source.get("战场环境") or {}),
            environment_rules=dict(source.get("环境规则") or {}),
            five_elements=dict(source.get("五行") or {}),
            formation_rules=source["阵法规则"],
            terrain_pace=dict(source.get("地形节奏") or {}),
            base_attributes=tuple(str(value) for value in source.get("基础属性") or ()),
            growth_attributes=tuple(
                str(value) for value in source.get("成长基础属性") or ()
            ),
        )

    def opens_result_window(self, ability: str) -> bool:
        """原子定义里的结果窗口标记；未声明按不开处理。"""

        definition = self.abilities.get(str(ability)) or {}
        response = dict(definition.get("响应") or {})
        return bool(response.get("开结果窗口", False))

    def require_event(self, key: str) -> Mapping[str, Any]:
        try:
            return self.events[str(key)]
        except KeyError as exc:
            raise ValueError(f"战斗核心未登记事件:{key }") from exc

    def terrain_percent(self, terrain: str) -> float | None:
        """这场仗所在**地形**的战斗节奏（百分比）；没登记过这条地形就返回空。"""

        name = str(terrain or "").strip()
        if not name:
            return None
        for row in self.terrain_pace.get("地形") or ():
            if str(row.get("地形") or "") == name:
                return float(row.get("输出倍率") or 100)
        return None

    def formless_percent(self, level: int) -> float:
        """**无名之地**（没特殊地势 / 场地没登记）的战斗节奏：随进度加。

        倍率 = `基础倍率` + 等级 × `每级加成`——等级越高出手越决，仗打得越快。
        """

        rule = self.terrain_pace.get("无相地势") or {}
        base = float(rule.get("基础倍率") or 100)
        per_level = float(rule.get("每级加成") or 0)
        return base + max(0, int(level)) * per_level

    def parse_node(self, value: Mapping[str, Any]) -> RuleNode:
        """把一个能力节点解析成 `RuleNode`（按对象身份记忆化）。

        同一个节点在一场仗里会被反复执行（监听一次触发一次），而解析只是查一次登记表；
        节点对象来自装配期的深拷贝、一场仗里不换，所以按 `id` 缓存是安全的——判据里
        `parse_node` 的调用量是十几万次，这一层缓存省掉其中绝大部分。
        """

        cached = self._node_cache.get(id(value))
        if cached is not None and cached.values is value:
            return cached
        ability = str(value.get("能力") or "")
        try:
            definition = self.abilities[ability]
        except KeyError as exc:
            raise ValueError(f"战斗核心未登记原子能力:{ability or '<空>'}") from exc
        node = RuleNode(
            ability=ability,
            executor=str(definition.get("执行器") or ""),
            category=str(definition.get("类别") or ""),
            values=value,
        )
        # 目录比单场战斗长寿；节点来自每场装配，不能永久强引用历次所有卡面。
        # 战斗上下文已有自己的执行缓存，这里只保留有界的解析缓存。
        if len(self._node_cache) >= 8192:
            self._node_cache.clear()
        self._node_cache[id(value)] = node
        return node


@dataclass(frozen=True)
class RuleNode:
    ability: str
    executor: str
    category: str
    values: Mapping[str, Any]


def _shallow_clone(value: Any) -> Any:
    """`copy.copy` 的快路径：新建同类型实例，再把 `__dict__` 逐键搬过去。

    与 `copy.copy` 的通用路（`__reduce_ex__` → `copyreg.__newobj__` → `_reconstruct`）**逐键等价**：
    同样是「新对象 + 原样搬同一批字段对象」，区别只是不走那 5~6 层分派。战斗里状态与技能在
    回滚的**取快照与还原两侧**逐对象浅拷，实测同一批 52,066 个对象上 2111.9 → 810.8 ns（2.6×），
    逐键比对（连字段值的对象身份一起比）**差异 0**。

    作为 `__copy__` 直接挂在类上（`__copy__ = _shallow_clone`）：`copy.copy` 取到的是函数本身，
    `copier(x)` 一次调用就到位，不再多绕一层方法。
    """

    clone = value.__class__.__new__(value.__class__)
    clone.__dict__.update(value.__dict__)
    return clone


class ModifierMap(dict):
    """属性修正表；公开的字典写法仍可用，写入自动作废订阅者索引。"""

    def __init__(self, values: Mapping[str, Any] | None = ()) -> None:
        super().__init__(values)
        self.subscribers = {}

    def invalidate(self) -> None:
        for reference in tuple(self.subscribers.values()):
            collection = reference()
            if collection is not None:
                collection.modifier_index = None

    def __setitem__(self, key: str, value: Any) -> None:
        self.invalidate()
        super().__setitem__(key, value)

    def __delitem__(self, key: str) -> None:
        self.invalidate()
        super().__delitem__(key)

    def clear(self) -> None:
        self.invalidate()
        super().clear()

    def update(self, *args: object, **kwargs: object) -> None:
        self.invalidate()
        super().update(*args, **kwargs)

    def pop(self, *args: object) -> object:
        self.invalidate()
        return super().pop(*args)

    def popitem(self) -> tuple[object, object]:
        self.invalidate()
        return super().popitem()

    def setdefault(self, key: str, default: Any = None) -> object:
        self.invalidate()
        return super().setdefault(key, default)

    def __ior__(self, value: Any) -> ModifierMap:
        self.update(value)
        return self

    def __deepcopy__(self, memo: dict[int, Any]) -> ModifierMap:
        result = ModifierMap()
        memo[id(self)] = result
        result.update(copy.deepcopy(dict(self), memo))
        return result


class StatusList(list):
    """状态列表的属性倒排索引，保留顺序及列表增删接口。"""

    def __init__(self, values: Iterable[StatusState] = ()) -> None:
        super().__init__(values)
        self.modifier_index = None

    def modifiers_for(self, key: str) -> Sequence[StatusState]:
        if self.modifier_index is None:
            self.build_indexes()
        return self.modifier_index.get(key, ())

    def named(self, name: str | None) -> Sequence[StatusState]:
        if self.modifier_index is None:
            self.build_indexes()
        return self.name_index.get(name, ())

    def build_indexes(self) -> None:
        index = self.modifier_index
        if index is None:
            index = {}
            names = {}
            reference = weakref.ref(self)
            for status in self:
                status.subscribe_modifiers(id(self), reference)
                names.setdefault(status.name, []).append(status)
                for attribute in status.modifiers:
                    index.setdefault(attribute, []).append(status)
            self.name_index = names
            self.modifier_index = index

    def __setitem__(
        self, key: int | slice, value: StatusState | Iterable[StatusState]
    ) -> None:
        self.modifier_index = None
        super().__setitem__(key, value)

    def __delitem__(self, key: int | slice) -> None:
        self.modifier_index = None
        super().__delitem__(key)

    def append(self, value: StatusState) -> None:
        super().append(value)
        if self.modifier_index is not None:
            value.subscribe_modifiers(id(self), weakref.ref(self))
            self.name_index.setdefault(value.name, []).append(value)
            for attribute in value.modifiers:
                self.modifier_index.setdefault(attribute, []).append(value)

    def extend(self, values: Iterable[StatusState]) -> None:
        self.modifier_index = None
        super().extend(values)

    def insert(self, index: int, value: StatusState) -> None:
        self.modifier_index = None
        super().insert(index, value)

    def pop(self, index: int = -1) -> StatusState:
        self.modifier_index = None
        return super().pop(index)

    def remove(self, value: StatusState) -> None:
        self.modifier_index = None
        super().remove(value)

    def clear(self) -> None:
        self.modifier_index = None
        super().clear()

    def reverse(self) -> None:
        self.modifier_index = None
        super().reverse()

    def sort(self, *args: object, **kwargs: object) -> None:
        self.modifier_index = None
        super().sort(*args, **kwargs)

    def __iadd__(self, values: Iterable[StatusState]) -> StatusList:
        self.extend(values)
        return self

    def __imul__(self, count: int) -> StatusList:
        self.modifier_index = None
        super().__imul__(count)
        return self

    def __deepcopy__(self, memo: dict[int, Any]) -> StatusList:
        result = StatusList()
        memo[id(self)] = result
        result.extend(copy.deepcopy(value, memo) for value in self)
        return result


class SnapshotState:
    """为事务保存浅层字段状态；赋值自动失效，不要求执行器额外打脏标记。"""

    __slots__ = ("_snapshot_cache",)

    def __setattr__(self, name: str, value: Any) -> None:
        object.__setattr__(self, "_snapshot_cache", None)
        object.__setattr__(self, name, value)

    def __delattr__(self, name: str | None) -> None:
        object.__setattr__(self, "_snapshot_cache", None)
        object.__delattr__(self, name)

    def __deepcopy__(self, memo: dict[int, Any]) -> SnapshotState:
        # 快照与索引订阅只属于原实例；不能经由 deepcopy 串到另一个战场。
        result = type(self).__new__(type(self))
        memo[id(self)] = result
        result.__dict__.update(copy.deepcopy(self.__dict__, memo))
        for base in type(self).__mro__:
            slots = base.__dict__.get("__slots__", ())
            for name in (slots,) if isinstance(slots, str) else slots:
                if name not in {
                    "__dict__",
                    "__weakref__",
                    "_snapshot_cache",
                    "_modifier_subscribers",
                } and hasattr(self, name):
                    object.__setattr__(
                        result, name, copy.deepcopy(getattr(self, name), memo)
                    )
        return result

    def snapshot_state(self) -> tuple[type[SnapshotState], dict[str, object]]:
        cached = getattr(self, "_snapshot_cache", None)
        if cached is None:
            cached = (type(self), dict(self.__dict__))
            object.__setattr__(self, "_snapshot_cache", cached)
        return cached


@dataclass
class StatusState(SnapshotState):
    __slots__ = ("_modifier_subscribers", "__dict__", "__weakref__")

    def __setattr__(self, name: str, value: Any) -> None:
        if name in {"modifiers", "name"}:
            for reference in tuple(getattr(self, "_modifier_subscribers", {}).values()):
                collection = reference()
                if collection is not None:
                    collection.modifier_index = None
            if name != "name" and not isinstance(value, ModifierMap):
                value = ModifierMap(value)
        super().__setattr__(name, value)

    def subscribe_modifiers(
        self, key: int, reference: weakref.ReferenceType[StatusList]
    ) -> None:
        subscribers = getattr(self, "_modifier_subscribers", None)
        if subscribers is None:
            subscribers = {}
            object.__setattr__(self, "_modifier_subscribers", subscribers)
        subscribers[key] = reference
        self.modifiers.subscribers[key] = reference

    name: str
    category: str = "中性"
    remaining_turns: int = 1
    source: str = ""
    source_name: str = ""
    source_ability: str = ""
    build_instance: str = ""
    modifiers: dict[str, float] = dataclasses.field(default_factory=dict)
    percentage_modifiers: dict[str, float] = dataclasses.field(default_factory=dict)
    stacks: int = 1
    max_stacks: int = 1
    duration_unit: str = "状态承受者行动"
    action_limits: tuple[str, ...] = ()
    listeners: tuple[Mapping[str, Any], ...] = ()
    values: dict[str, Any] = dataclasses.field(default_factory=dict)
    expire_with_source: bool = False
    is_control: bool = False
    control_base_hit: float = 100.0
    control_type: str = ""
    repeat_mode: str = "刷新持续"
    stack_scope: str = "同名共享"
    allow_cross_build: bool = False

    #: 浅拷走快路径（见 `_shallow_clone`）：回滚时逐个状态要拷，通用路太贵。
    __copy__ = _shallow_clone

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> StatusState:
        allowed = {
            "名称",
            "类别",
            "剩余行动",
            "来源",
            "来源名称",
            "来源能力",
            "构筑实例",
            "属性",
            "效果",
            "层数",
            "层数上限",
            "持续单位",
            "行动限制",
            "监听",
            "记录",
            "来源退场时移除",
            "叠加范围",
            "重复方式",
            "允许跨构筑",
            "是否控制",
            "控制基础命中率",
            "控制类型",
        }
        unknown = set(value) - allowed
        if unknown:
            raise ValueError(
                "状态存在未知字段:" + ",".join(sorted(str(item) for item in unknown))
            )
        fields = dict(
            name=str(value.get("名称") or value.get("控制类型") or "").strip(),
            category=str(value.get("类别") or "中性").strip(),
            remaining_turns=max(0, int(value.get("剩余行动", 1) or 0)),
            source=str(value.get("来源") or "").strip(),
            source_name=str(value.get("来源名称") or "").strip(),
            source_ability=str(value.get("来源能力") or "").strip(),
            build_instance=str(value.get("构筑实例") or "").strip(),
            modifiers={
                str(k): float(v) for k, v in dict(value.get("属性") or {}).items()
            },
            percentage_modifiers={
                str(k): float(v)
                for k, v in dict(value.get("效果") or {}).items()
            },
            stacks=max(1, int(value.get("层数") or 1)),
            max_stacks=max(1, int(value.get("层数上限") or 1)),
            duration_unit=str(value.get("持续单位") or "状态承受者行动"),
            action_limits=tuple(str(item) for item in value.get("行动限制") or ()),
            listeners=tuple(copy_value(item) for item in value.get("监听") or ()),
            values=copy_value(dict(value.get("记录") or {})),
            expire_with_source=bool(value.get("来源退场时移除", False)),
            is_control=bool(value.get("是否控制", False)) or bool(value.get("行动限制")) or bool(value.get("控制类型")),
            control_base_hit=float(value.get("控制基础命中率", 100)),
            control_type=str(value.get("控制类型") or ""),
            repeat_mode=str(value.get("重复方式") or "刷新持续"),
            stack_scope=str(value.get("叠加范围") or "同名共享"),
            allow_cross_build=bool(value.get("允许跨构筑", False)),
        )

        if cls is not StatusState:
            return cls(**fields)
        fields["modifiers"] = ModifierMap(fields["modifiers"])
        status = cls.__new__(cls)
        status.__dict__.update(fields)
        return status

    def to_dict(self) -> dict[str, Any]:
        result = {
            "名称": self.name,
            "类别": self.category,
            "剩余行动": self.remaining_turns,
            "来源": self.source,
            "来源名称": self.source_name,
            "来源能力": self.source_ability,
            "构筑实例": self.build_instance,
            "属性": dict(self.modifiers),
            "效果": dict(self.percentage_modifiers),
            "层数": self.stacks,
            "层数上限": self.max_stacks,
            "持续单位": self.duration_unit,
            "行动限制": list(self.action_limits),
            "监听": copy_value(list(self.listeners)),
            "记录": copy_value(self.values),
            "来源退场时移除": self.expire_with_source,
            "是否控制": self.is_control,
            "控制基础命中率": self.control_base_hit,
            "控制类型": self.control_type,
            "重复方式": self.repeat_mode,
            "叠加范围": self.stack_scope,
            "允许跨构筑": self.allow_cross_build,
        }
        if self.control_type and self.name == self.control_type:
            result.pop("名称", None)
        return result


@dataclass
class Skill(SnapshotState):
    key: str
    name: str
    born_order: int = 0
    release_order: int = 1
    source_id: str = ""
    source_category: str = "功法"
    build_instance: str = ""
    ability_order: int = 0
    multiplier: float = 1.0
    spirit_cost: float = 0.0
    #: 群体技能的每目标代价；由卡面声明期望群体目标数，不自动猜目标。
    per_target_spirit_cost: float = 0.0
    group_target_count: int = 1
    cooldown_actions: int = 0
    #: 主动行为自身作为链节时的响应ID；0 表示尚未分配（普通攻击走固定位）。
    response_id: int = 0
    #: 极版主动不入链，直接结算且结果不开窗。
    extreme: bool = False
    effects: tuple[Mapping[str, Any], ...] = ()
    tags: tuple[str, ...] = ()
    costs: tuple[Mapping[str, Any], ...] = ()
    disabled: bool = False
    uses: int = 0
    use_limit: int = 0
    cooldown_group: str = ""
    source_skill: str = ""
    temporary_changes: dict[str, Any] = dataclasses.field(default_factory=dict)
    element_composition: Mapping[str, float] = dataclasses.field(
        default_factory=lambda: {"无相": 100}
    )
    #: 是否进入主动技能轮询；应对功法只由触发技能施放，不抢行动位。
    polling: bool = True

    #: 浅拷走快路径（见 `_shallow_clone`）：回滚时逐个技能要拷，通用路太贵。
    __copy__ = _shallow_clone

    def clone(self, *, key: str, name: str | None = None) -> Skill:
        value = copy_skill(self)
        value.key = key
        value.name = name or self.name
        value.source_skill = self.key
        value.uses = 0
        return value


def copy_skill(skill: Skill) -> Skill:
    """技能对象的结构拷贝。

    `copy.deepcopy` 会把**整棵效果定义**再拷一遍，但效果定义是只读的卡面数据：
    运行时改写技能走的是「整个字段换掉」（见 `_ability_modify_skill`），从不就地改
    元组里的字典。所以这里只复制真会被就地改的三张字典（行级规则 / 临时变化 /
    属性构成），标量与元组共享。实测这样与深拷贝逐事件一致，省掉战斗里最贵的一段拷贝。
    """

    cloned = copy.copy(skill)
    cloned.temporary_changes = dict(skill.temporary_changes)
    cloned.element_composition = dict(skill.element_composition)
    return cloned


def copy_skills(skills: list[Skill]) -> list[Skill]:
    """技能列表的结构拷贝：列表本身新建，每个技能见 `copy_skill`。"""

    return [copy_skill(skill) for skill in skills]


class RuntimeExtensions:
    """为有固定热字段的运行模型保留扩展属性字典。"""


@dataclass(slots=True)
class RuntimeInjury:
    """战斗内的长期伤势快照；与普通状态分层。"""

    name: str
    category: str
    duration_unit: str
    remaining_actions: int
    modifiers: dict[str, float] = dataclasses.field(default_factory=dict)
    action_limits: tuple[str, ...] = ()
    source: str = ""
    source_name: str = ""
    metadata: tuple[tuple[str, str | int | float], ...] = ()
    stacks: int = 1
    max_stacks: int = 1


@dataclass(slots=True)
class Fighter(RuntimeExtensions):
    id: str
    name: str
    attributes: dict[str, float]
    health: float
    spirit: float
    soul: float = 0.0
    limits: EffectiveLimits | None = None
    shield: float = 0.0
    statuses: list[StatusState] = dataclasses.field(default_factory=list)
    momentum: CombatMomentumSpec | None = None
    injuries: list[RuntimeInjury] = dataclasses.field(default_factory=list)
    skills: list[Skill] = dataclasses.field(default_factory=list)
    passives: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    cooldowns: dict[str, int] = dataclasses.field(default_factory=dict)
    #: 每次落下或改写冷却推进版本；同值改写也不能被本行动重复扣时。
    cooldown_versions: dict[str, int] = dataclasses.field(default_factory=dict)
    inventory: dict[str, int] = dataclasses.field(default_factory=dict)
    inventory_owner_id: str = ""
    auto_medicine: bool = False
    medicine_threshold: float = 0.3
    medicine_multiplier: float = 1.0
    consumed_items: dict[str, int] = dataclasses.field(default_factory=dict)
    skill_cursor: int = 0
    current_skill: str = ""
    level: int = 1
    combatant_type: str = "修士"
    attack_ratio: float = 1.0
    soul_ratio: float = 0.0
    side: int = 0
    owner_id: str = ""
    controller_id: str = ""
    combat_group_id: str = ""
    group_role: str = "主战者"
    # 双份设定：本注释 + 文档/设计/战斗形态与监听边界.md。
    # 形态是：Fighter.form / form_modifiers / form_remaining / base_form_skills。
    #: 形态剩余行动：>0 时到点自动回「本相」，0 表示不自动回。
    form_remaining: int = 0
    form_switches: int = 0
    form: str = "本相"
    forms: dict[str, Mapping[str, Any]] = dataclasses.field(default_factory=dict)
    form_modifiers: dict[str, float] = dataclasses.field(default_factory=dict)
    base_form_skills: list[Skill] | None = None
    tags: set[str] = dataclasses.field(default_factory=set)
    tactic: list[Mapping[str, Any]] = dataclasses.field(default_factory=list)
    battle_profile: dict[str, Any] = dataclasses.field(default_factory=dict)
    gender: str = ""
    active: bool = True
    can_act: bool = True
    counts_for_victory: bool = True
    five_elements: dict[str, float] = dataclasses.field(default_factory=dict)
    team_synergy: dict[str, int] = dataclasses.field(default_factory=dict)
    #: 上一轮行动加进去的血脉量：重算时先减掉，避免叠加。
    bloodline_applied: dict[str, float] = dataclasses.field(default_factory=dict)
    #: 血脉是否失效（寿元将尽）：为真则这一场不加血脉那一份。
    bloodline_disabled: bool = False
    #: 等级成长那一份（属性 → 增量）＋放大它的百分比之和；重算时先减旧再加新。
    growth_base: Mapping[str, float] = dataclasses.field(default_factory=dict)
    #: 吃成长值百分比的基础属性（`修士修炼.基础属性.机制 = 每级`）；速度走独立公式。
    growth_attributes: frozenset[str] = dataclasses.field(default_factory=frozenset)
    growth_amplifier: float = 1.0
    growth_applied: dict[str, float] = dataclasses.field(default_factory=dict)
    derivation_base: dict[str, float] = dataclasses.field(default_factory=dict)
    derivation_rules: tuple[DerivationRule, ...] = ()
    #: 百分比派生：先作用于基础/非基础值，再进入攻击/神识派生。
    derived_percentages: dict[str, float] = dataclasses.field(default_factory=dict)
    fixed_damage_rules: tuple[FixedDamageRule, ...] = ()
    bloodline_percentages: Mapping[str, float] = dataclasses.field(default_factory=dict)
    bloodline_awaken_percentages: Mapping[str, float] = dataclasses.field(default_factory=dict)
    ignore_shield: bool = False
    initial_resources: dict[str, float] = dataclasses.field(default_factory=dict)
    initial_max: dict[str, float] = dataclasses.field(default_factory=dict)
    target_priority: TargetPriority | None = None
    #: 血脉的 DNA（12 位）：从参战者快照带进来，供「行动开始按气血重算血脉」用。
    dna: str = ""

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "statuses" and not isinstance(value, StatusList):
            value = StatusList(value)
        object.__setattr__(self, name, value)

    def value(self, key: str, default: float = 0.0, *, apply_limit: bool = True) -> float:
        """最终属性：唯一公式入口 attribute_pipeline。

        双份公式：本注释 + 文档/设计/角色与成长.md 第八节、
        文档/架构/槽与派生边界.md。
        基础/速度/非基础分别调用同一个模块，禁止在 Fighter 里另写一套百分比。
        状态.属性是战斗额外基础，在百分比之后加；效果按百分点。
        """
        flat_modifier = 0.0
        status_percentage = 0.0
        for status in self.statuses:
            modifier = status.modifiers.get(key)
            if modifier:
                stacks = status.stacks
                flat_modifier += modifier * (stacks if stacks > 1 else 1)
            percentage = status.percentage_modifiers.get(key)
            if percentage:
                stacks = status.stacks
                status_percentage += percentage * (stacks if stacks > 1 else 1)
        for injury in self.injuries:
            modifier = injury.modifiers.get(key)
            if modifier:
                stacks = injury.stacks
                flat_modifier += modifier * (stacks if stacks > 1 else 1)
        total_percentage = float(
            self.derived_percentages.get(str(key), 0.0)
        ) + status_percentage
        if key == "速度":
            result = final_speed(
                float(self.attributes.get(key, default)),
                total_percentage,
                flat_modifier,
            )
        elif key in self.growth_attributes:
            growth = float(self.growth_base.get(key, 0.0))
            creation = float(self.attributes.get(key, default)) - growth
            result = final_base_attribute(
                key,
                AttributeParts(creation=creation, growth=growth, extra=flat_modifier),
                total_percentage,
            )
        else:
            result = final_nonbase(
                float(self.attributes.get(key, default)) + flat_modifier,
                total_percentage,
            )
        if apply_limit and self.limits is not None:
            limit = self.limits.limit(key)
            if limit is not None:
                result = limit.apply(result)
        return result if type(result) is float else float(result)

    @property
    def alive(self) -> bool:
        #: 所有单位都有血气与神魂两条命线，任一条归零即死。
        #: 构筑可以只强化其中一条，但没人能忽略另一条。
        if not self.active or self.health <= 0:
            return False
        return self.soul > 0

    @property
    def health_max(self) -> float:
        return round_resource(max(1.0, self.value("血气上限", 1.0)))

    @property
    def spirit_max(self) -> float:
        return round_resource(max(0.0, self.value("精神上限", 0.0)))

    @property
    def shield_max(self) -> float:
        return round_resource(max(0.0, self.health_max * self.value("护盾上限", 0.0) / 100.0))

    @property
    def soul_max(self) -> float:
        return round_resource(max(0.0, self.value("神魂上限", 0.0)))


def attribute_ratio(
    fighter: Fighter,
    attribute: str,
    definitions: Mapping[str, Mapping[str, Any]] | None = None,
    default: float | None = None,
) -> float:
    """读一个效果的**比值**：`100` → `1.0`。

    基准就是 `属性.json` 里这个属性自己的 `默认值`——那才是「不增不减」的值，
    `口径` 说明它怎么被用：

    | 口径 | 基准 | 读法 |
    | --- | --- | --- |
    | 加成 | 100 | `×比值`（伤害/治疗/护盾/受疗/受盾/普攻威力/技能威力/护盾强度） |
    | 倍率 | 自身 | `×比值`（暴击伤害 150 = ×1.5、连击伤害 100 = ×1.0） |
    | 概率 | 0 | 百分点相抵（命中率是 100 = 必中，所以它自己那条写 100） |
    | 减免 | 0 | `- 比值`（伤害减免、格挡减伤、韧性、冷却缩减、精神消耗修正） |
    | 比率 | 0 | 直接当比率（比例穿透） |

    所以调用点**不该**再自己写 `1 + …` / `1 - …`：那是把基准又抄了一遍。
    只有「基准不是属性自己的默认值」时才传 `default`（如今只剩命中率要传伤害规则里的
    基础命中率）。
    """

    # 属性定义来自启动期加载的只读目录；此函数只读取“默认值”，无需在每次
    # 效果结算时复制整份定义字典。
    definition = (definitions or {}).get(attribute) or {}
    baseline = float(definition.get("默认值", 0.0))
    if default is not None:
        baseline = float(default) * 100.0
    if attribute not in fighter.attributes and not any(
        attribute in status.modifiers for status in fighter.statuses
    ):
        value = baseline
    else:
        value = fighter.value(attribute, baseline)
        # 「加成」口径：正数线性（+200% 是 ×3），负数走分母衰减（-200% 是 ×1/3），
        # 永远减不完。其余口径（倍率、概率、减免、比率）保持线性不变。
    shape = str(definition.get("口径") or "")
    if shape == "加成" and baseline == 100.0:
        delta = (value - baseline) / baseline
        if delta >= 0.0:
            return 1.0 + delta
        return 1.0 / (1.0 - delta)
    if shape == "概率":
        # 概率没有负数：减到 0 以下一律当 0。
        return max(0.0, value / 100.0)
    if shape == "倍率":
        # 倍率没有下限以外的限制：不设上限，最低 ×1（不减反伤）。
        return max(1.0, value / 100.0)
    return value / 100.0


class ListenerEntry(NamedTuple):
    """一次战斗内已编译的监听声明与名额键。"""

    sort_key: tuple[Any, ...]
    owner: Fighter
    source_ability: str
    build_instance: str
    node: Mapping[str, Any]
    element_composition: Mapping[str, float]
    conditions: Sequence[Mapping[str, Any]]
    action_limit: int
    battle_limit: int
    effects: Sequence[Mapping[str, Any]]
    deterministic: bool
    activation_key: tuple[str, str]
    chain_limit: int
    source_chain_limit: int
    source_category: str
    technique_type: str
    power_multiplier: float


ListenerCandidate = tuple[int, ListenerEntry]


@dataclass(slots=True)
class EventFrame(RuntimeExtensions):
    kind: str
    source: Fighter
    target: Fighter
    facts: dict[str, Any] = dataclasses.field(default_factory=dict)
    tags: set[str] = dataclasses.field(default_factory=set)
    cancelled: bool = False
    transformed_kind: str = ""
    original_kind: str = ""

    def __post_init__(self) -> None:
        if not self.original_kind:
            self.original_kind = self.kind

    @property
    def amount(self) -> float:
        """事件当前数值。

        **默认值参数是立即求值的**：写成 `facts.get("当前数值", facts.get("实际数值", 0.0))`
        时，哪怕「当前数值」就在（绝大多数事件都在），内层那次 `get` 也白算一遍。所以这里先
        只查一次，缺了才去查「实际数值」。末尾那次 `float()` 同理——值本来就是 `float` 时不必
        再走一遍构造。

        实测（同一批真实帧交替三轮）：**223.8 → 151.7 ns · 1.475×**，逐次返回值与类型**全等**
        （23,887 / 23,887）。
        """

        try:
            value = self.facts["当前数值"]
        except KeyError:
            value = self.facts.get("实际数值", 0.0)
        return value if type(value) is float else float(value or 0.0)


@dataclass
class ActionIntent:
    actor_id: str
    action: str
    target_combatant_id: str
    skill_key: str = ""
    cancelled: bool = False


@dataclass(frozen=True)
class RuntimeCombatantSnapshot:
    id: str
    name: str
    attributes: Mapping[str, float]
    level: int = 1
    combatant_type: str = "修士"
    attack_ratio: float = 1.0
    soul_ratio: float = 0.0
    techniques: tuple[Mapping[str, Any], ...] = ()
    loadout: CombatLoadout | None = None
    health: float | None = None
    spirit: float | None = None
    soul: float | None = None
    shield: float = 0.0
    statuses: tuple[Mapping[str, Any], ...] = ()
    momentum: CombatMomentumSpec | None = None
    injuries: tuple[Mapping[str, Any], ...] = ()
    cooldowns: Mapping[str, int] = dataclasses.field(default_factory=dict)
    inventory: Mapping[str, int] = dataclasses.field(default_factory=dict)
    inventory_owner_id: str = ""
    auto_medicine: bool = False
    medicine_threshold: float = 0.3
    medicine_multiplier: float = 1.0
    skill_cursor: int = 0
    owner_id: str = ""
    controller_id: str = ""
    combat_group_id: str = ""
    group_role: str = "主战者"
    form: str = "本相"
    forms: Mapping[str, Mapping[str, Any]] = dataclasses.field(default_factory=dict)
    #: 计不计胜负（讨伐属从不计）。
    counts_for_victory: bool = True
    #: 血脉的 DNA（12 位）：随快照进战斗。
    dna: str = ""
    #: 血脉是否失效（寿元将尽）。
    bloodline_disabled: bool = False
    #: 等级成长那一份（属性 → 增量），与放大它的百分比之和。
    growth_base: Mapping[str, float] = dataclasses.field(default_factory=dict)
    growth_percentages: Mapping[str, float] = dataclasses.field(default_factory=dict)
    growth_amplifier: float = 1.0

    tags: tuple[str, ...] = ()
    tactic: tuple[Mapping[str, Any], ...] = ()
    battle_profile: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    gender: str = ""
    five_elements: Mapping[str, float] = dataclasses.field(
        default_factory=default_five_elements
    )

    content_id: str = ""


@dataclass(frozen=True)
class PreparedFieldStage:
    name: str
    threshold: float
    entry_abilities: tuple[Mapping[str, Any], ...]
    passive_abilities: tuple[Mapping[str, Any], ...]


@dataclass(frozen=True)
class PreparedCombatField:
    environment_id: str
    name: str
    scene: str
    origin: str
    xy: tuple[int, int] | None
    altitude: int | None
    terrain: str
    stages: tuple[PreparedFieldStage, ...]


@dataclass(frozen=True)
class PreparedFormation:
    formation_id: str
    name: str
    grade: str
    side: int
    position: int
    capacity: float
    impact: float
    nodes: int
    transmission: float
    abilities: tuple[Mapping[str, Any], ...] = ()
    rotation: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    target_policy: str = "随机"
    owner_group: str = ""
    #: 战场内唯一的阵法实例编号；模板编号仍是 formation_id。
    instance_id: str = ""


@dataclass
class RuntimeFormation:
    definition: PreparedFormation
    remaining_capacity: float
    next_rotation: int
    rotations: int = 0
    collapsed: bool = False
    target_policy: str = ""

    @property
    def side(self) -> int:
        return self.definition.side

    @property
    def active(self) -> bool:
        return not self.collapsed and self.remaining_capacity > 0


@dataclass
class RuntimeCombatField:
    definition: PreparedCombatField
    source: Fighter
    health_basis: float
    accumulated_damage: float = 0.0
    stage_index: int = 0

    @property
    def stage(self) -> PreparedFieldStage:
        return self.definition.stages[self.stage_index]

    @property
    def damage_ratio(self) -> float:
        if self.health_basis <= 0:
            return 0.0
        return self.accumulated_damage / self.health_basis


@dataclass(slots=True)
class BattleContext(RuntimeExtensions):
    rng: random.Random
    left: Fighter
    right: Fighter
    medicine_definitions: dict[str, CombatMedicineSpec]
    medicine_selection_strategy: str = ""
    field: RuntimeCombatField | None = None
    formations: list[RuntimeFormation] = dataclasses.field(default_factory=list)
    left_team: list[Fighter] = dataclasses.field(default_factory=list)
    right_team: list[Fighter] = dataclasses.field(default_factory=list)
    events: list[BattleEvent] = dataclasses.field(default_factory=list)
    #: 结算实际派发并记录的事件总数；可大于 ``len(events)``，因为战报模式会
    #: 按数据目录跳过仅供内部流程使用的事件对象构建。
    event_count: int = 0
    #: None 表示保留全部；否则是战报模式要从事件轨迹中省略的展示隐藏类型。
    event_capture_filter: frozenset[str] | None = None
    event_capture_zero_change_kinds: frozenset[str] = frozenset()
    action_number: int = 0
    #: 玩家回合序号；一个回合可含多次主动行为。
    turn_number: int = 0
    engine: BattleEngine | None = None
    damage: DamageEngine | None = dataclasses.field(default=None, kw_only=True, repr=False)
    #: 键是（修士 id, 词条, 监听声明）；键长不固定，所以用变长元组。
    #: 追加攻击也往这里记账，它用的是（来源 id, "追加攻击"）。
    trigger_counts: dict[tuple[str, ...], int] = dataclasses.field(default_factory=dict)
    # 高频辅助监听的“持有者行动间隔”预算；按持有者下一次主行动前清理。
    support_window: dict[tuple[str, ...], int] = dataclasses.field(default_factory=dict)
    battle_trigger_counts: dict[tuple[str, ...], int] = dataclasses.field(
        default_factory=dict
    )
    #: 监听刚耗尽触发名额时递增；供候选表复用“仍可触发”的筛选结果。
    listener_budget_version: int = 0
    chain_serial: int = 0
    chain_active: bool = False
    #: 当前顶层原子执行批次收集到的结果；同一事件多个开窗原子合并成一个事件。
    _atom_batch_key: str = ""
    _atom_batch_depth: int = 0
    _atom_batch_results: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    _atom_batch_events: list[str] = dataclasses.field(default_factory=list)
    #: 已闭合、等待链运行时消费的合并结果事件。
    pending_results: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    #: 当前正在结算的链；各链节按最新状态重判，控制不取消整链。
    current_chain: Any = None
    #: 极版直接结算期间关闭结果窗口。
    suppress_result_windows: bool = False
    #: 极应对排队到当前行动链结束后链外执行。
    pending_extreme_responses: list = dataclasses.field(default_factory=list)
    #: 当前根链跨窗口共享的发动计数；随根上下文绑定与恢复。
    response_chain_counts: dict[tuple[str, ...], int] = dataclasses.field(
        default_factory=dict
    )
    #: 当前正在结算的响应条目；写入事件事实，供战报回放同ID随机顺序。
    #: 当前技能初始目标的身份/阵营；显式结算时选敌我不依赖此锚点。
    current_target_anchor: tuple[str, int] | None = None
    current_response_id: int = 0
    current_response_entry: str = ""
    #: 本次响应窗口排序后的条目ID顺序；同ID随机后的实际顺序。
    current_response_order: str = ""
    #: 主动链已收集某个前置事件响应时，该事件本身不再重复开事件链。
    suppress_pre_chain_kind: str = ""
    #: 当前正在结算的链节状态快照；由 ResponseChain.resolve 的钩子写入。
    current_chain_state: Mapping[str, object] = dataclasses.field(default_factory=dict)
    #: 根链序号与当前根链编号；窗口链共享根编号，新根链重新分配。
    chain_root_serial: int = 0
    current_root_chain_id: int = 0
    #: 根链分组：同一根下的主动/事件/结果/应对窗口链。
    root_chains: dict[int, object] = dataclasses.field(default_factory=dict)
    #: 当前正在结算的窗口名：主动/事件/结果/应对。
    current_chain_window: str = ""
    #: 最近一次链节不可结算的具体原因；供战报解释。
    skip_reason: str = ""
    #: 未进入响应链的候选诊断；有上限，避免刷爆战报。
    trigger_misses: list = dataclasses.field(default_factory=list)
    response_chain_source_counts: dict[tuple[tuple[str, ...], str], int] = (
        dataclasses.field(default_factory=dict)
    )
    #: 每次全场主行动的响应预算；按行动号重置。
    response_count: int = 0
    response_turn: int = -1
    response_limit: int = 99
    #: 结果窗口消费重入保护；链内响应再产生结果时沿用外层循环。
    result_drain_depth: int = 0
    battle_rule_serial: int = 0
    event_depth: int = 0
    ability_depth: int = 0
    triggered_skill_depth: int = 0
    action_progress: dict[str, float] = dataclasses.field(default_factory=dict)
    formation_values: dict[str, float] = dataclasses.field(default_factory=dict)
    #: 行动延后量（累积器模型里「推条」没有对应状态，用它记「还要等几轮才继续推进」）。
    action_delay: dict[str, float] = dataclasses.field(default_factory=dict)
    #: 行动开始时的检查点；只有带「撤销行动」的单位存活时才存。
    action_checkpoint: dict[str, Any] | None = None
    cancel_action_pending: bool = False
    #: 本场是否已经用过撤销行动；不随检查点回滚。
    cancel_action_used: bool = False
    ability_counters: dict[tuple[str, str, str], float] = dataclasses.field(
        default_factory=dict
    )
    current_ability: str = ""
    current_build_instance: str = ""
    current_element_composition: dict[str, float] = dataclasses.field(
        default_factory=lambda: {"无相": 100}
    )
    trigger_stack: set[tuple[str, str]] = dataclasses.field(default_factory=set)
    event_stack: list[EventFrame] = dataclasses.field(default_factory=list)
    records: dict[tuple[str, str], list[Any]] = dataclasses.field(default_factory=dict)
    relations: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    battle_rules: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    saved_results: dict[str, Any] = dataclasses.field(default_factory=dict)
    #: 目标分支已选好的目标；只对分支写入的 selector 对象生效，避免处理器二次摇随机。
    target_override: tuple[Mapping[str, Any], tuple[Fighter, ...]] | None = None
    last_result: dict[str, Any] = dataclasses.field(default_factory=dict)
    effect_history: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    action_intent: ActionIntent | None = None
    judgement_overrides: dict[str, list[dict[str, Any]]] = dataclasses.field(
        default_factory=dict
    )
    #: 已播报过倒下的单位；同一单位一次生命只发一次「死亡后」。
    dead_reported: set[str] = dataclasses.field(default_factory=set)
    deaths_by_fighter: dict[str, int] = dataclasses.field(default_factory=dict)
    kills_by_side: dict[int, int] = dataclasses.field(default_factory=dict)
    # Runtime indexes are derived state. They are rebuilt when a transaction
    # restores team membership.
    fighters_by_id: dict[str, Fighter] = dataclasses.field(
        default_factory=dict, init=False
    )
    fighter_order: dict[str, int] = dataclasses.field(default_factory=dict, init=False)
    listener_fighter_order: dict[str, tuple[int, int]] = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    _fighters_cache: tuple[Fighter, ...] = dataclasses.field(
        default_factory=tuple, init=False, repr=False
    )
    listener_index: dict[str, tuple[ListenerEntry, ...]] = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    #: 监听分桶：`事件 → (观察角色, 阵营关系) → 持有者 → [(位次, 监听条目)]`。
    #: 派发时按「阵营关系」把候选收到当事人身上，再按位次合并——顺序与 `listener_index` 逐条一致。
    listener_buckets: dict = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    listener_roles: dict = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    #: 监听表里**纯静态段**（修士被动）的编译结果：`持有者编号 → (被动表, 参与者位次, 事件 → 条目)`。
    #: 内容只由装配期的被动表与参与者位次决定，所以一场里重编 30~60 遍的那部分可以直接回放
    #: （见 `AbilityRuntime._passive_listener_entries`）。
    listener_passive_cache: dict = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    listener_passive_index: (
        tuple[tuple[str, Mapping[str, tuple], tuple, tuple[int, int]], ...] | None
    ) = dataclasses.field(default=None, init=False, repr=False)
    listener_index_dirty: bool = dataclasses.field(default=True, init=False, repr=False)
    #: `_listeners_for` 的**候选表缓存**：`"table"` 存当时那份监听表对象，其余键是
    #: `(事件种类, 来源 id, 承受者 id, 行动者 id, 响应等级)`，值是 `(三个当事人, 候选表)`（命中时逐个核身份）。
    #: 重编后只保留成员关系与监听顺序均未变的事件候选，首次命中再刷新版本。
    listener_candidate_cache: dict = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    listener_membership: tuple = dataclasses.field(
        default_factory=tuple, init=False, repr=False
    )
    #: `_dispatch_event` 的**节点字段缓存**：键是 `id(节点)`，值是
    #: `(节点, 条件, 每次全场主行动最多触发, 每场战斗最多触发, 效果)`——命中时再核 `节点 is 原节点`，
    #: 所以 `id` 被复用也不会误用。这三样只是节点的**纯函数**，而同一个节点在这条事件的每个
    #: 候补、以及整场战斗的多次派发上会被反复问；与 `CombatCatalog._node_cache` 同一手法、
    #: 同一前提（节点在装配期冻结、一场里不换）。**加新的「每候选都要读的节点字段」时，
    #: 一并加进这个元组的末尾**（读处按位置解包，见 `_dispatch_event`）。
    node_field_cache: dict = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    #: `_conditions_allow` 的**条件执行器缓存**：键 `id(条件序列)`，值 `(条件序列, 执行器元组)`。
    #: 条件序列来自装配期冻结的内容，执行器只是它的**纯函数**，整批算一次与逐条现问等价。
    #: ⚠️ **调用方可能拿到 `context=None`**：没有战斗现场时也要问一遍条件；
    #: 所以读这张表的代码**必须先判空**，没有 context 就退回逐条现算（见 `_conditions_allow`）。
    condition_executor_cache: dict = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    #: `_execute_mechanism` 的**效果节点解析缓存**：键 `id(效果节点)`，值是 `RuleNode`——
    #: 命中时核 `node.values is 原节点`。执行器只是节点的**纯函数**（`parse_node` 自己就按身份
    #: 缓存），这里省掉的是**纯调用开销**（实测 13,259 次调用里 11,001 次命中、现场 10.9 ms）。
    #: 节点来自装配期冻结的内容；交给处理器的仍是 `dict(effect)` 副本，缓存不碰那份副本。
    ability_node_cache: dict = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    #: 效果节点对应的执行器函数缓存；与节点缓存使用同一对象身份护栏。
    ability_handler_cache: dict = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    #: 高频效果执行器的静态字段缓存，按节点对象身份核验。
    ability_static_cache: dict = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    #: 按标量属性配比复用规范化构成，不强引用临时效果节点。
    element_composition_cache: dict = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    element_multiplier_cache: dict[str, float] = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    target_selector_cache: dict = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    definition_copy_cache: dict = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    status_definition_cache: dict = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    #: 监听表的**版本号**：每次真重建（`_compiled_listeners` 换掉 `listener_index` 对象）就 +1。
    #: 候选表缓存里那份「按关系判定筛过」的候选表带的就是这个号；派发循环逐候选比一次，
    #: 号一变就退回逐条判定——因为**判定要读 `owner.side`**，而换阵营会重排位次、换表。
    listener_table_version: int = dataclasses.field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        if not self.left_team:
            self.left_team = [self.left]
        if not self.right_team:
            self.right_team = [self.right]
        for fighter in self.left_team:
            fighter.side = 0
        for fighter in self.right_team:
            fighter.side = 1
        self.rebuild_indexes()

    def rebuild_indexes(self) -> None:
        """Rebuild derived indexes after structural state restoration."""

        self._fighters_cache = (*self.left_team, *self.right_team)
        self.fighters_by_id = {fighter.id: fighter for fighter in self._fighters_cache}
        self.fighter_order = {
            fighter.id: index for index, fighter in enumerate(self._fighters_cache)
        }
        # 与全局位次同序；一方队伍长度变化时，另一方的键保持不变。
        self.listener_fighter_order = {
            fighter.id: (side, index)
            for side, team in enumerate((self.left_team, self.right_team))
            for index, fighter in enumerate(team)
        }
        # 立即使当前派发的关系判定失效，但保留旧表供惰性重编逐项比对。
        # 回滚后的成员和监听若完全没变，可以复用对应事件的候选；入场、
        # 换阵营或监听变化仍由 _compiled_listeners 的成员/条目核对淘汰。
        self.mark_listener_index_dirty()

    def mark_listener_index_dirty(self) -> None:
        """结构动了：监听表要重编，**顺手把「已筛」戳的版本号也推一格**。

        `listener_table_version` 是候选表缓存里那份「已按关系判定筛过」的表的有效期。换阵营
        （或入场 / 状态进出 / 回滚）会改 `owner.side`，而判定正是读它，所以这类信号必须
        **当场**自增——`_compiled_listeners` 那趟重建是**懒**的，而派发循环会在这趟重建发生
        之前就拿版本号比一次；只在重建处自增的话，同一趟循环中途换阵营会被误判成「没换」，
        于是跳过本该重做的判定。宁可多作废（只慢不错）。
        """

        self.listener_index_dirty = True
        self.listener_table_version += 1

    @property
    def fighters(self) -> tuple[Fighter, ...]:
        return self._fighters_cache

    @property
    def both_sides_alive(self) -> bool:
        return any(
            value.alive and value.counts_for_victory for value in self.left_team
        ) and any(value.alive and value.counts_for_victory for value in self.right_team)

    def side_index(self, fighter: Fighter) -> int:
        if fighter not in self.fighters:
            raise ValueError("参战者不属于当前战斗")
        return fighter.side

    def allies_of(
        self, fighter: Fighter, *, alive: bool | None = True
    ) -> list[Fighter]:
        values = self.left_team if fighter.side == 0 else self.right_team
        return [value for value in values if alive is None or value.alive is alive]

    def enemies_of(
        self, fighter: Fighter, *, alive: bool | None = True
    ) -> list[Fighter]:
        values = self.right_team if fighter.side == 0 else self.left_team
        return [value for value in values if alive is None or value.alive is alive]

    def consume_response_budget(self) -> bool:
        """占用一次响应预算；行动号变化时重置。"""

        if self.response_turn != self.turn_number:
            self.response_turn = self.turn_number
            self.response_count = 0
        if self.response_count >= self.response_limit:
            return False
        self.response_count += 1
        return True

    def isolate_result_batch(self) -> tuple[int, str, list, list]:
        """暂存外层结果批次，让一次独立效果拥有自己的结果窗口。"""

        saved = (
            self._atom_batch_depth,
            self._atom_batch_key,
            self._atom_batch_results,
            self._atom_batch_events,
        )
        self._atom_batch_depth = 0
        self._atom_batch_key = ""
        self._atom_batch_results = []
        self._atom_batch_events = []
        return saved

    def restore_result_batch(self, saved: tuple[int, str, list, list]) -> None:
        (
            self._atom_batch_depth,
            self._atom_batch_key,
            self._atom_batch_results,
            self._atom_batch_events,
        ) = saved

    def begin_result_batch(self, event_key: str) -> None:
        """开始一个顶层原子事件的结果收集；嵌套原子不另开事件。"""

        if self._atom_batch_depth == 0:
            self._atom_batch_key = str(event_key)
            self._atom_batch_results = []
            self._atom_batch_events = []
        self._atom_batch_depth += 1

    def record_event_kind(self, kind: str) -> None:
        if self._atom_batch_depth > 0:
            self._atom_batch_events.append(str(kind))

    def atom_event_kinds(self) -> tuple[str, ...]:
        return tuple(self._atom_batch_events)

    def record_atom_result(self, result: Mapping[str, Any]) -> None:
        if self._atom_batch_depth > 0:
            self._atom_batch_results.append(dict(result))

    def end_result_batch(self) -> dict[str, Any] | None:
        """闭合当前批次；没有可观察结果时返回 None。"""

        if self._atom_batch_depth <= 0:
            return None
        self._atom_batch_depth -= 1
        if self._atom_batch_depth:
            return None
        results = tuple(self._atom_batch_results)
        events = tuple(self._atom_batch_events)
        key = self._atom_batch_key
        self._atom_batch_key = ""
        self._atom_batch_results = []
        self._atom_batch_events = []
        if not results:
            return None
        return {"事件": key, "事件类型": events, "结果": results,
                **({"链根": self.current_root_chain_id} if self.current_root_chain_id else {})}

    def opponent_of(self, fighter: Fighter) -> Fighter:
        candidates = self.enemies_of(fighter)
        if not candidates:
            raise ValueError("对方阵营已无存活参战者")
        return candidates[0] if len(candidates) == 1 else self.rng.choice(candidates)

    def fighter_by_id(self, fighter_id: str) -> Fighter | None:
        return self.fighters_by_id.get(str(fighter_id))

    @staticmethod
    def report_resource_limits(fighter: Fighter) -> dict[str, float]:
        return {
            "战报血气上限": fighter.health_max,
            "战报神魂上限": fighter.soul_max,
            "战报精神上限": fighter.spirit_max,
            "战报护盾容量": fighter.shield_max,
        }

    @staticmethod
    def report_statuses(fighter: Fighter) -> list[dict[str, Any]]:
        """记录当刻可展示的状态列表；同名不同来源的实例保持独立。"""
        values = []
        for status in fighter.statuses:
            name = status.name or status.control_type
            record = {"名称": name, "类别": status.category,
                      "层数": status.stacks, "剩余行动": status.remaining_turns,
                      "持续单位": status.duration_unit, "是否控制": status.is_control,
                      "控制类型": status.control_type}
            if status.control_type and name == status.control_type:
                record.pop("名称", None)
            values.append(record)
        return values

    def event(
        self,
        kind: str,
        source: Fighter,
        target: Fighter,
        text: str,
        amount: float = 0.0,
        *,
        values: Mapping[str, Any] | None = None,
        tags: tuple[str, ...] = (),
        ability: str = "",
        dispatch: bool = True,
    ) -> EventFrame | None:
        record_index = len(self.events) if kind.endswith("后") else None
        event_values = dict(values or {})
        if kind in {"添加状态后", "移除状态后", "状态层数变化后", "行动结束"}:
            event_values["战报状态"] = self.report_statuses(target if kind != "行动结束" else source)
        if self.current_root_chain_id:
            event_values.setdefault("根链", self.current_root_chain_id)
            event_values.setdefault("链根", self.current_root_chain_id)
        event_values.setdefault("当前数值", float(amount))
        frame = None
        if dispatch and self.engine is not None:
            frame = self.engine._dispatch_event(
                self,
                kind=kind,
                source=source,
                target=target,
                amount=float(amount),
                values=event_values,
                tags=tuple(tags),
                record=False,
            )
            event_values = dict(frame.facts)
            target = frame.target
            kind = frame.transformed_kind or frame.kind
            # 第二处记录口（战场形成 / 阵法 / 地势这些由引擎直接派发的事件）：与
            # `mechanics._dispatch_event` 走同一份筛选，不然这些事件会带着整本账进日志。
        if kind == "行动结束":
            event_values["战报状态"] = self.report_statuses(source)
        if kind in {"添加状态后", "移除状态后", "状态层数变化后", "形态切换后", "行动结束"}:
            event_values.update(self.report_resource_limits(source if kind == "行动结束" else target))
        recorded = self.engine.recorded_facts if self.engine is not None else None
        self.event_count += 1
        if self.event_capture_filter is None or kind not in self.event_capture_filter:
            self.events.insert(
                len(self.events) if record_index is None else record_index,
                BattleEvent(
                    self.action_number,
                    kind,
                    source.name,
                    target.name,
                    text,
                    float(
                        event_values.get(
                            "实际数值", event_values.get("当前数值", amount)
                        ) or 0
                    ),
                    record_values(
                        recorded, event_values, build_instance=self.current_build_instance
                    ),
                    tuple(tags),
                    ability,
                    source.id,
                    target.id,
                )
            )
        return frame
