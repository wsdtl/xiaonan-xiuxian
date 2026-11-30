"""血脉核心微服务：规则、DNA 生成与匹配。"""

from .dna import breed, dna_matches_gender, gender_of_dna, random_dna
from .gender import GenderDefinition
from .rules import (
    Bloodline,
    BloodlineRules,
    GROUPS,
    awaken_multiplier,
    format_dna,
    load_bloodline_rules,
    matched,
    parse_dna,
)
from .service import BloodlineService, BloodlineStatus

__all__ = [
    "Bloodline",
    "BloodlineRules",
    "BloodlineService",
    "BloodlineStatus",
    "GenderDefinition",
    "GROUPS",
    "awaken_multiplier",
    "breed",
    "dna_matches_gender",
    "format_dna",
    "gender_of_dna",
    "load_bloodline_rules",
    "matched",
    "parse_dna",
    "random_dna",
]
