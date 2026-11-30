"""公开装配台：候选范围、装配码与导入编排。"""

from .codec import AssemblyCodeError, decode, encode
from .contracts import ZhuangpeiFeatureError, ZhuangpeiResult
from .service import ZhuangpeiFeature

from .failures import AssemblyFailure, AssemblyRequestConflict, CodeInvalid, EntryInvalid, ImportFormat, ImportUnknown, NotCreated, ReadUnknown

__all__ = [
    "AssemblyFailure",
    "AssemblyRequestConflict",
    "CodeInvalid",
    "EntryInvalid",
    "ImportFormat",
    "ImportUnknown",
    "NotCreated",
    "ReadUnknown",
"AssemblyCodeError", "ZhuangpeiFeature", "ZhuangpeiFeatureError", "ZhuangpeiResult", "decode", "encode"]
