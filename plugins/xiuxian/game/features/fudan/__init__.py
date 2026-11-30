"""人物与道侣服丹玩法微服务。"""

from .contracts import (
    AutoMedicineRequest,
    AutoMedicineResult,
    AutoMedicineSettingError,
    MedicineFeatureConflictError,
    MedicineFeatureError,
    MedicineUseRequest,
    MedicineUseResult,
)
from .service import MedicineFeature

from .failures import (
    MedicineFailure,
    MedicineUnknown,
)

__all__ = [
    "MedicineFailure",
    "MedicineUnknown",
    "AutoMedicineRequest",
    "AutoMedicineResult",
    "AutoMedicineSettingError",
    "MedicineFeature",
    "MedicineFeatureConflictError",
    "MedicineFeatureError",
    "MedicineUseRequest",
    "MedicineUseResult",
]
