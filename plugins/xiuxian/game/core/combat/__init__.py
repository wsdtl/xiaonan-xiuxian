"""核心公共微服务：战斗（装配序第 22 位）。

双份设定：本注释 + 文档/架构/战斗核心.md、系统架构.md。
战斗结算的唯一公共微服务。
"""

from .contracts import (
    BattleEvent,
)
from .contracts import (
    CombatantReportSpec,
)
from .contracts import (
    CombatantResult,
)
from .contracts import (
    CombatantSpec,
)
from .contracts import (
    CombatBuildRef,
)
from .contracts import CombatFieldResult
from .contracts import CombatFieldSpec
from .contracts import CombatFormationResult
from .contracts import CombatFormationSpec
from .contracts import CombatGroupSpec
from .contracts import CombatInjurySpec
from .contracts import CombatMedicineSpec
from .contracts import CombatMomentumSpec
from .contracts import (
    CombatReportSpec,
)
from .contracts import (
    CombatRequest,
)
from .contracts import (
    CombatResult,
)
from .contracts import (
    CombatStatus,
)
from .contracts import (
    CombatStatusSpec,
)
from .contracts import (
    StatusResult,
)
from .elements import generate_five_elements, root_elements
from .builds import BuildContractError
from .builds import load_build_contracts
from .builds import validate_build_templates, validate_builds
from .card_display import (
    ActionGaugeEffect, AddStatusEffect, AtomicChange, CardSection, DamageEffect,
    DisplayReference, DisplayTarget, DisplayValue, EffectDisplay, EffectHeading,
    EffectSequence, FormEffect, InlineEffectGroup, ListenerCondition, ListenerDisplay,
    NumericCondition, PassiveSkillDisplay, PayCostEffect, ProbabilityCondition,
    ResourceEffect, SkillDisplay, SkillSelection, StandingAbilityDisplay,
    StatusAttributeChange, StatusCondition, StatusSelection, SurvivalEffect,
    TargetSelection, TriggerSkillEffect, ValueAggregate, ValueCalculation, ValueRandom,
    ValueRead,
)
from .card_text import (
    card_display_sections, card_line, card_lines, card_view_text, effect_lines,
    environment_effects, environment_view, listener_display, listener_lines,
    listener_summary, medicine_listener_text, scale_display_fields, standing_ability_lines,
    weapon_text_lines,
)
from .display_text import event_phrase, is_base_attribute
from .events import ACTION_END, ACTION_SKIPPED, RECOVER_AFTER, RESOURCE_CHANGED, RESOURCE_SPEND_AFTER
from .response_chain import (
    MAX_CHAIN_LINKS,
    MergedResult,
    ResponseChain,
    ResponseChainError,
    ResponseEntry,
    ResponseWindow,
)
from .service import CombatService
from .service import prepare_weapon_momentum
from .attribute_pipeline import final_speed
from .attribute_pipeline import base_attribute_names
from .attribute_pipeline import growth_attribute_names
from .attribute_pipeline import treatment_multiplier
from .loadout import CombatLoadout, SlotRef
from .standing_base import StandingBaseSources
from .standing_base import technique_fixed_bonus
from .weapon_assembly import assemble_weapon_attack

__all__ = [
    "final_speed",
    "base_attribute_names",
    "growth_attribute_names",
    "treatment_multiplier",
    "CombatLoadout",
    "SlotRef",
    "StandingBaseSources",
    "technique_fixed_bonus",
    "BattleEvent",
    "BuildContractError",
    "CombatBuildRef",
    "CombatFieldResult",
    "CombatFieldSpec",
    "CombatFormationResult",
    "CombatFormationSpec",
    "CombatGroupSpec",
    "CombatInjurySpec",
    "CombatMedicineSpec",
    "CombatMomentumSpec",
    "CombatReportSpec",
    "CombatRequest",
    "CombatResult",
    "CombatService",
    "CombatStatus",
    "CombatStatusSpec",
    "CombatantReportSpec",
    "CombatantResult",
    "CombatantSpec",
    "MAX_CHAIN_LINKS",
    "MergedResult",
    "ResponseChain",
    "ResponseChainError",
    "ResponseEntry",
    "ResponseWindow",
    "StatusResult",
    "prepare_weapon_momentum",
    "generate_five_elements",
    "root_elements",
    "load_build_contracts",
    "card_display_sections",
    "card_lines",
    "card_view_text",
    "effect_lines",
    "event_phrase",
    "ACTION_END",
    "ACTION_SKIPPED",
    "RECOVER_AFTER",
    "RESOURCE_CHANGED",
    "RESOURCE_SPEND_AFTER",
    "listener_lines",
    "medicine_listener_text",
    "scale_display_fields",
    "standing_ability_lines",
    "weapon_text_lines",
    "ActionGaugeEffect",
    "AtomicChange",
    "AddStatusEffect",
    "DamageEffect",
    "PayCostEffect",
    "TriggerSkillEffect",
    "EffectDisplay",
    "EffectHeading",
    "EffectSequence",
    "FormEffect",
    "StatusAttributeChange",
    "SurvivalEffect",
    "InlineEffectGroup",
    "ResourceEffect",
    "CardSection",
    "PassiveSkillDisplay",
    "ListenerCondition",
    "NumericCondition",
    "DisplayReference",
    "DisplayTarget",
    "SkillSelection",
    "StatusSelection",
    "DisplayValue",
    "TargetSelection",
    "ValueAggregate",
    "ValueCalculation",
    "ValueRandom",
    "ValueRead",
    "ProbabilityCondition",
    "StatusCondition",
    "SkillDisplay",
    "StandingAbilityDisplay",
    "card_line",
    "ListenerDisplay",
    "environment_effects",
    "environment_view",
    "listener_display",
    "listener_summary",
    "is_base_attribute",
    "validate_build_templates",
    "validate_builds",
    "assemble_weapon_attack",
]
