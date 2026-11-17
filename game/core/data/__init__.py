"""JSON 数据核心公共入口。

提供只读数据快照、实体查询、Schema 校验及字段读取。fields.py 统一校验正整数、非负整数、对象、文本、布尔、数值和数组。"""

from .contracts import JsonDataError
from .contracts import JsonDataStatus
from .contracts import JsonEntity
from .contracts import JsonValue
from .files import freeze_json
from .fields import boolean
from .fields import bounded_number
from .fields import require_mapping
from .fields import nonempty_text
from .fields import nonnegative_int
from .fields import number
from .fields import positive_int
from .fields import sequence
from .fields import speech
from .fields import strict_text
from .schema import ContractSet
from .schema import DefinitionSchemaValidator
from .schema import SchemaError
from .schema import SchemaValidator
from .service import JsonDataService
from .service import materialize

__all__ = [
    "ContractSet",
    "DefinitionSchemaValidator",
    "JsonDataError",
    "JsonDataService",
    "JsonDataStatus",
    "JsonEntity",
    "JsonValue",
    "SchemaError",
    "SchemaValidator",
    "boolean",
    "bounded_number",
    "freeze_json",
    "mapping",
    "materialize",
    "nonempty_text",
    "nonnegative_int",
    "number",
    "positive_int",
    "sequence",
    "speech",
    "strict_text",
]
