"""角色核心微服务的稳定公共契约。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from plugins.xiuxian.game.core.combat import CombatLoadout
from plugins.xiuxian.game.core.asset import AssetGrade
from plugins.xiuxian.game.core.database import StateMutation, StateSnapshot, DatabaseMutation
from plugins.xiuxian.game.core.growth import UnitResources
from plugins.xiuxian.game.core.medicine import PreparedBattleMedicine


class CharacterCreationError(RuntimeError):
    """角色创建无法完成。"""


class CharacterInputError(CharacterCreationError, ValueError):
    """创建输入不符合正式 JSON 规则。"""

    def __init__(self, message: str, *, reason: str = "", name_limits: tuple[int, int] = (0, 0)) -> None:
        super().__init__(message)
        self.reason = reason
        self.name_limits = name_limits


class CharacterAlreadyExistsError(CharacterCreationError):
    """该用户已经拥有角色。"""


class CharacterNotFoundError(RuntimeError):
    """该用户尚未创建人物。"""


class CharacterStateError(RuntimeError):
    """已经保存的角色资产不符合当前正式规则。"""


class WeaponRetentionError(CharacterStateError):
    """交割后持有的武器数量低于规则下限。"""

    def __init__(self, minimum: int) -> None:
        super().__init__(f"转赠后至少须保留{minimum}把武器")
        self.minimum = minimum


@dataclass(frozen=True)
class WeaponRecyclePlan:
    instance: StateSnapshot
    slot_change: StateMutation
    removal: StateMutation
    replacement_uid: str


class CharacterCultivationError(CharacterStateError, ValueError):
    """人物培养请求不符合当前人物、道藏或武器状态。"""

    def __init__(self, detail: str, *, reason: str = "") -> None:
        super().__init__(detail)
        self.reason = reason


class CharacterSpiritStoneInsufficientError(CharacterCultivationError):
    """扣除灵石所需的数量超过余额。"""

    def __init__(self, available: int, required: int) -> None:
        super().__init__(f"灵石不足:现有{available},需要{required}")
        self.available = available
        self.required = required


class CharacterMedicineSettingUnchangedError(CharacterCultivationError):
    """自动用药已经是请求的设置。"""


class CharacterRedemptionLimitError(CharacterCultivationError):
    """该兑换码的人物领取次数已经用尽。"""


@dataclass(frozen=True)
class CharacterStatus:
    initialized: bool
    role_name: str
    gender_count: int
    initial_item_count: int


@dataclass(frozen=True)
class CharacterCreateCommand:
    game_user_id: str
    request_id: str
    name: str
    gender: str
    birth_xy: tuple[int, int]
    #: 种族（天生那一层）：留空表示用人物.json 的 `创建.初始种族`（基准族人族）。
    race: str = ""
    #: 命名方式、原姓名或昵称、原性别选择、原种族；随机结果不作为请求意图。
    original_intent: tuple[str, str, str, str] | None = None


@dataclass(frozen=True)
class CharacterCreationResult:
    game_user_id: str
    name: str
    gender: str
    realm_id: str
    realm_name: str
    birth_xy: tuple[int, int]
    initial_items: tuple[tuple[str, str, str, int], ...]
    replayed: bool
    race: str = ""


@dataclass(frozen=True)
class EquippedContent:
    category: str
    slot: int
    content_id: str
    name: str
    grade: str = ""
    grade_name: str = ""


@dataclass(frozen=True)
class WeaponProfile:
    name: str
    level: int
    experience: int
    stage: str
    open_law_slots: int
    equipped_laws: tuple[EquippedContent, ...]
    content_id: str = ""
    uid: str = ""
    #: 当前武器的兵势数据（进场 0 阶，战斗内升到 9 阶）。
    bingshi: Mapping[str, object] = MappingProxyType({})


@dataclass(frozen=True)
class InventorySummary:
    stack_count: int
    total_quantity: int


@dataclass(frozen=True)
class CharacterPublicProfile:
    game_user_id: str
    name: str
    gender: str
    realm_id: str
    realm_name: str
    level: int


@dataclass(frozen=True)
class CharacterProfile:
    game_user_id: str
    name: str
    gender: str
    character_type: str
    realm_id: str
    realm_name: str
    level: int
    experience: int
    spirit_stones: int
    sect_contribution: int
    automatic_medicine: bool
    prepared_battle_medicine: PreparedBattleMedicine | None
    attributes: tuple[tuple[str, int | float], ...]
    resources: tuple[tuple[str, int | float], ...]
    cultivation_slots: tuple[tuple[str, int], ...]
    equipped_content: tuple[EquippedContent, ...]
    weapon: WeaponProfile
    inventory: InventorySummary
    five_elements: Mapping[str, float]
    #: 玩家 DNA（血脉核心拥有）；为空表示还没定过。
    dna: str = ""
    #: 种族（天生那一层）：人物面板与查看页据此显示。
    race: str = ""
    #: 寿元上限（年）：当前境界的寿元 × 种族的寿元系数。
    lifespan: int = 0
    #: 当前持有的全部武器实例；weapon 是当前装备。
    weapons: tuple[WeaponProfile, ...] = ()
    #: 累计年龄＝初始年龄＋修行日数，不按离线时间增长；面板年龄封顶当前寿元。
    #: 本人主动玩法成功当天最多计1日；被动受益、只读与维护不计。
    age: int = 0
    #: 一生修行累计是否已把寿元上限用满（＝寿元将尽）：换种族/换境界会改上限，这个标志跟着重算。
    #: 后果：玩家与道侣的**血脉失效、不得生育**；玩家的补救是传位，道侣的补救看夺元重置。
    lifespan_full: bool = False
    #: 常驻基础：创建 + 升级 + 突破 + 血脉固定 + 功法固定。
    #: 面板只读这一份；不包含技能额外基础、战斗百分比和战斗内 buff。
    standing_attributes: tuple[tuple[str, int | float], ...] = ()
    #: 当前战斗装载；只有来源引用，不存最终属性。
    loadout: CombatLoadout | None = None


@dataclass(frozen=True)
class CharacterIdentityPlan:
    """改人物身份（种族）的一次计划：换种族丹走这条路。

    只改 `种族` 这一个字段——卡池来源、寿元系数都是**按种族现算**的派生值，
    所以改完自动跟着换；寿元上限也随新种族重算，年龄由 `_clamp_age` 保证不越界。
    """

    before_race: str
    after_race: str
    mutation: StateMutation


@dataclass(frozen=True)
class CharacterFiveElementsPlan:
    """一次五行根性重掷的结果（洗根丹用）。

    repeated 记的是「掷出来跟原来一模一样、于是重掷了几次」——洗根的意义就是换个样子，
    所以撞回同一副时要继续掷；同一条请求重放走同一个随机种子，掷出的序列也一致。
    """

    before: Mapping[str, float]
    after: Mapping[str, float]
    repeated: int
    operation: StateMutation


@dataclass(frozen=True)
class CharacterRedemptionPlan:
    """一次兑换码交割的结果（人物侧那一半）。

    灵石与「已兑换码」**都在 character/main 这一个地址上**，所以必须合成一份变更：
    分两次计划会各带同一个 base version，放一条事务里会撞版本。纳戒那边地址不同，可以拼。
    """

    code_id: str
    times_before: int
    times_after: int
    stones_before: int
    stones_after: int
    operations: tuple[StateMutation, ...]


@dataclass(frozen=True)
class CharacterGrowthPlan:
    level_before: int
    level_after: int
    weapon_level_before: int
    weapon_level_after: int
    operations: tuple[StateMutation, ...]


@dataclass(frozen=True)
class CharacterAbsorptionPlan:
    experience_offered: int
    experience_accepted: int
    experience_discarded: int
    level_before: int
    level_after: int
    experience_after: int
    operation: StateMutation


@dataclass(frozen=True)
class CharacterRetreatPlan:
    experience_gained: int
    level_before: int
    level_after: int
    resources: UnitResources
    operation: StateMutation


@dataclass(frozen=True)
class CharacterAssemblyPlan:
    operations: tuple[StateMutation, ...]
    changed_slots: int


@dataclass(frozen=True)
class MedicineState:
    user: str
    snapshot: StateSnapshot
    character: dict[str, object]


@dataclass(frozen=True)
class WeaponBatchPlan:
    uids: tuple[str, ...]
    operations: tuple[StateMutation, ...]
    count: int


@dataclass(frozen=True)
class WeaponPurchasePlan:
    uid: str
    operations: tuple[StateMutation, ...]
    count: int


@dataclass(frozen=True)
class EquipSlots:
    snapshot: StateSnapshot
    cultivation: dict[str, object]
    slots: list[object | None]


@dataclass(frozen=True)
class EquipSource:
    name: str
    operation: StateMutation | None


@dataclass(frozen=True)
class EquipTarget:
    game_user_id: str
    category: str
    content_id: str
    grade: AssetGrade


@dataclass(frozen=True)
class CreationIntent:
    mode: str
    name: str
    gender: str
    race: str

    def values(self) -> tuple[str, str, str, str]:
        return self.mode, self.name, self.gender, self.race


@dataclass(frozen=True)
class CharacterEquipPlan:
    category: str
    slot: int
    content_id: str
    content_name: str
    grade_id: str
    replaced_content_id: str
    replaced_grade_id: str
    operation: StateMutation
    reserve_operation: StateMutation | None


@dataclass(frozen=True)
class CharacterSlotPlan:
    version: int
    operations: tuple[StateMutation, ...]
    cleared: int = 0


@dataclass(frozen=True)
class CharacterSpiritStonePlan:
    before: int
    after: int
    delta: int
    operations: tuple[StateMutation, ...]


@dataclass(frozen=True)
class CharacterContributionPlan:
    before: int
    after: int
    delta: int
    operation: StateMutation


@dataclass(frozen=True)
class CharacterBreakthroughPlan:
    realm_before: str
    realm_after: str
    realm_name_after: str
    medicine_id: str
    permanent_attributes: tuple[tuple[str, int | float], ...]
    operation: StateMutation


@dataclass(frozen=True)
class CharacterBreakthroughCorrectionPlan:
    target_realm: str
    source_medicine_id: str
    attributes: tuple[tuple[str, int | float], ...]
    operation: StateMutation


@dataclass(frozen=True)
class CharacterGenderPlan:
    gender_before: str
    gender_after: str
    operation: StateMutation
    dna_operation: StateMutation | None = None


@dataclass(frozen=True)
class CharacterSuccessionPlan:
    """传位时重置人物身份字段的一次计划；姓名不改。"""

    race_after: str
    gender_after: str
    operation: StateMutation


@dataclass(frozen=True)
class CharacterLawPlan:
    slot: int
    law_id: str
    law_name: str
    replaced_law_id: str
    operations: tuple[StateMutation, ...]
    weapon_uid: str


@dataclass(frozen=True)
class CharacterBattlePlan:
    health: float
    spirit: float
    spirit_stones_delta: int
    weapon_experience_gained: int
    operations: tuple[StateMutation, ...]
    soul: float


@dataclass(frozen=True)
class CharacterMedicineSettingPlan:
    enabled: bool
    operation: StateMutation


@dataclass(frozen=True)
class CharacterRecoveryPlan:
    resource: str
    before: float
    after: float
    recovered: float
    operation: StateMutation
    source_operations: tuple[DatabaseMutation, ...]
    secondary_resource: str = ""
    secondary_before: float = 0.0
    secondary_after: float = 0.0
    secondary_recovered: float = 0.0


@dataclass(frozen=True)
class CharacterBattleMedicinePlan:
    before: PreparedBattleMedicine | None
    after: PreparedBattleMedicine | None
    operation: StateMutation


@dataclass(frozen=True)
class CharacterBreakthroughPreview:
    """「能不能突破、下一境界是什么」的只读预览。

    口径与 `CharacterService.plan_breakthrough` 的校验逐条一致；不能突破时给原因。
    """

    realm_id: str
    realm_name: str
    level: int
    maximum_level: int
    next_realm_id: str = ""
    next_realm_name: str = ""
    can_breakthrough: bool = False
    reason: str = ""


__all__ = [
    "CharacterAbsorptionPlan",
    "CharacterAlreadyExistsError",
    "CharacterAssemblyPlan",
    "CharacterBattleMedicinePlan",
    "CharacterBattlePlan",
    "CharacterBreakthroughCorrectionPlan",
    "CharacterBreakthroughPlan",
    "CharacterBreakthroughPreview",
    "CharacterContributionPlan",
    "CharacterCreateCommand",
    "CharacterCreationError",
    "CharacterCreationResult",
    "CharacterCultivationError",
    "CharacterEquipPlan",
    "CharacterFiveElementsPlan",
    "CharacterGenderPlan",
    "CharacterGrowthPlan",
    "CharacterIdentityPlan",
    "CharacterInputError",
    "CharacterLawPlan",
    "CharacterMedicineSettingPlan",
    "CharacterNotFoundError",
    "CharacterProfile",
    "CharacterPublicProfile",
    "CharacterRecoveryPlan",
    "CharacterRedemptionPlan",
    "CharacterRetreatPlan",
    "CharacterSlotPlan",
    "CharacterSpiritStonePlan",
    "CharacterStateError",
    "CharacterStatus",
    "EquippedContent",
    "InventorySummary",
    "WeaponProfile",
]
