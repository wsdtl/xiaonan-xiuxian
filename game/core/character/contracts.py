"""角色核心微服务的稳定公共契约。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from game.core.database import StateMutation
from game.core.growth.contracts import UnitResources
from game.core.medicine import PreparedBattleMedicine


class CharacterCreationError(RuntimeError):
    """角色创建无法完成。"""


class CharacterInputError(CharacterCreationError, ValueError):
    """创建输入不符合正式 JSON 规则。"""


class CharacterAlreadyExistsError(CharacterCreationError):
    """该用户已经拥有角色。"""


class CharacterNotFoundError(RuntimeError):
    """该用户尚未创建人物。"""


class CharacterStateError(RuntimeError):
    """已经保存的角色资产不符合当前正式规则。"""


class CharacterCultivationError(CharacterStateError, ValueError):
    """人物培养请求不符合当前人物、道藏或武器状态。"""


@dataclass(frozen=True)
class CharacterStatus:
    initialized: bool
    role_name: str
    gender_count: int
    initial_item_count: int


@dataclass(frozen=True)
class CharacterCreateCommand:
    user_id: str
    request_id: str
    name: str
    gender: str
    birth_xy: tuple[int, int]
    #: 种族（天生那一层）：留空表示用人物.json 的 `创建.初始种族`（基准族人族）。
    race: str = ""


@dataclass(frozen=True)
class CharacterCreationResult:
    user_id: str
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
    attack: int | float
    stage: str
    open_law_slots: int
    equipped_laws: tuple[EquippedContent, ...]
    content_id: str = ""
    uid: str = ""


@dataclass(frozen=True)
class InventorySummary:
    stack_count: int
    total_quantity: int


@dataclass(frozen=True)
class CharacterPublicProfile:
    user_id: str
    name: str
    gender: str
    realm_id: str
    realm_name: str
    level: int


@dataclass(frozen=True)
class YijingProfile:
    """意境：人物当前的意境方向与阶。

    状态里只存**编号**（如 630003）与阶，名称按编号从 `data/战斗/内容/意境/定义` 现取——
    编号不可改、名称可改（`data/基础/定义/编号.json` 的编号作用），所以名字不进存档。
    未开启时人物记录里是 `None`，人物面板整段不显示。
    """

    content_id: str
    name: str
    tier: int
    #: 道行：升阶用的点数，来自境界突破到头。只花不跌，0 表示还没花过。
    daoxing: int = 0
    #: 派生值：升下一阶要多少道行、还差多少（满阶时为 0）。面板与命令共用，不另存一份。
    next_cost: int = 0
    missing: int = 0

    #: 展示串：名称 + 中文阶 + 「阶」，中间不加分隔点（不尽长江意境三阶）。面板与装配台共用。
    DISPLAY_TIERS = ("一", "二", "三", "四", "五", "六", "七", "八", "九")

    @property
    def display(self) -> str:
        return f"{self.name}{self.DISPLAY_TIERS[self.tier - 1]}阶"


@dataclass(frozen=True)
class CharacterYijingPlan:
    """一次意境动作（给某一条路点一阶）的结果。

    状态里写「路」（编号 → 阶）与共享的「道行」；名称按编号现取，所以这里带编号不带名字。
    """

    content_id: str
    tier_before: int
    tier_after: int
    cost: int
    points_after: int
    mutation: StateMutation


@dataclass(frozen=True)
class CharacterYijingRefundPlan:
    """一次意境退点（坐忘）的结果：六条路练过的阶全部抹去，道行退回到**已发总额**。"""

    #: 退点前各路的阶（编号 → 阶，按编号排序）。
    tiers_before: tuple[tuple[str, int], ...]
    points_before: int
    points_after: int
    mutation: StateMutation


@dataclass(frozen=True)
class CharacterProfile:
    user_id: str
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
    #: 当前年龄：由状态里的「诞生」时间戳与「修行日数」推出来，钳在寿元上限之内。
    #: 口径：年龄会随修行日数推进而涨（每次落库 +1），上限不动——这就是寿命流失。
    age: int = 0
    #: 一生修行累计是否已把寿元上限用满（＝寿元将尽）：换种族/换境界会改上限，这个标志跟着重算。
    #: 后果：玩家与道侣的**血脉失效、不得生育**；玩家的补救是传位，道侣的补救看夺元重置。
    lifespan_full: bool = False
    #: 意境（战斗内的自身强化层）：**每条点过的路一条**，按编号排序；一条都没点过就是空元组，
    #: 人物面板与装配台整段不显示。六路共享同一份道行（见 YijingProfile.daoxing）。
    yijing: tuple[YijingProfile, ...] = ()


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
class CharacterTechniqueUpgradePlan:
    updated_slots: int
    operation: StateMutation | None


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


@dataclass(frozen=True)
class CharacterLawPlan:
    slot: int
    law_id: str
    law_name: str
    replaced_law_id: str
    operation: StateMutation


@dataclass(frozen=True)
class CharacterBattlePlan:
    health: float
    spirit: float
    spirit_stones_delta: int
    weapon_experience_gained: int
    operations: tuple[StateMutation, ...]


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
    "CharacterTechniqueUpgradePlan",
    "CharacterYijingPlan",
    "CharacterYijingRefundPlan",
    "EquippedContent",
    "InventorySummary",
    "WeaponProfile",
    "YijingProfile",
]
