"""JSON 数据核心公共入口。

提供只读数据快照、实体查询、Schema 校验及字段读取。fields.py 统一校验正整数、非负整数、对象、文本、布尔、数值和数组。"""

from .contracts import JsonDataError
from .contracts import JsonDataStatus
from .contracts import JsonEntity
from .contracts import JsonValue
from .contracts import NumberPrefix
from .files import freeze_json
from .fields import boolean
from .fields import clean_number
from .fields import add_numbers
from .fields import fixed_attribute_bonus
from .fields import scale_map
from .fields import scale_number
from .fields import five_elements
from .fields import bounded_number, round_resource
from .fields import require_mapping
from .fields import nonempty_text
from .fields import nonnegative_int
from .fields import nonnegative_number
from .fields import normalize_key
from .fields import number
from .fields import positive_int
from .fields import positive_number
from .fields import ratio
from .fields import sequence
from .fields import speech
from .fields import strict_text
from .schema import ContractSet
from .schema import DefinitionSchemaValidator
from .schema import SchemaError
from .schema import SchemaValidator
from .service import JsonDataService
from .service import base_resource_names
from .service import materialize
from .service import number_prefixes
from .service import resource_cap_attribute
from .service import resource_cap_attributes
from .service import resource_caps
from .service import resource_definitions

__all__ = [
    "ContractSet",
    "DefinitionSchemaValidator",
    "JsonDataError",
    "JsonDataService",
    "JsonDataStatus",
    "JsonEntity",
    "JsonValue",
    "NumberPrefix",
    "SchemaError",
    "SchemaValidator",
    "base_resource_names",
    "boolean",
    "bounded_number",
    "round_resource",
    "add_numbers",
    "clean_number",
    "fixed_attribute_bonus",
    "scale_map",
    "scale_number",
    "five_elements",
    "freeze_json",
    "materialize",
    "nonempty_text",
    "nonnegative_int",
    "nonnegative_number",
    "normalize_key",
    "number",
    "number_prefixes",
    "positive_int",
    "positive_number",
    "ratio",
    "require_mapping",
    "resource_cap_attribute",
    "resource_cap_attributes",
    "resource_caps",
    "resource_definitions",
    "sequence",
    "speech",
    "strict_text",
]
