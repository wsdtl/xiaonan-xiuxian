"""正式 JSON 数据核心微服务。

除正式数据快照外，本包还公开字段契约（schema）的通用校验引擎：各领域服务
用它校验自己拥有的 JSON 是否符合已声明的字段契约，避免各自手写一遍类型与
引用检查。契约的书写约定见 `data/schema编写规范.md`。

`fields.py` 是同一职责的更小一层：取单个字段时确认形状（正整数 / 非负整数 /
对象 / 非空文本 / 严格文本 / 布尔 / 数值 / 数组）。这些判定原先在服务里各抄一份，
共 146 处。
"""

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
