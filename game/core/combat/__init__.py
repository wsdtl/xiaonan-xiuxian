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
from .elements import generate_five_elements
from .builds import BUILD_SECTIONS
from .builds import BuildContractError
from .builds import load_build_contracts
from .builds import validate_build_templates, validate_builds
from .card_text import render_body
from .card_text import render_listeners
from .card_text import render_status
from .presentation import VIEW_PARTS
from .response_chain import (
    MAX_CHAIN_LINKS,
    MergedResult,
    ResponseChain,
    ResponseChainError,
    ResponseEntry,
    ResponseWindow,
)
from .service import CombatService
from .service import expand_build_section
from .service import prepare_weapon_momentum

__all__ = [
    "BUILD_SECTIONS",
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
    "VIEW_PARTS",
    "expand_build_section",
    "prepare_weapon_momentum",
    "generate_five_elements",
    "load_build_contracts",
    "render_body",
    "render_listeners",
    "render_status",
    "validate_build_templates",
    "validate_builds",
]
