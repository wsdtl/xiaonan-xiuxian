"""所有游戏微服务共享的正式 JSON 数据入口。

双份设定：本注释 + 文档/架构/数据核心.md。
Python 只固定知道引导文件的位置和标准 JSON 语法。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from pathlib import Path
from threading import Lock
from types import MappingProxyType

from .contracts import JsonDataError, JsonDataStatus, JsonEntity, NumberPrefix
from .fields import boolean, positive_int, require_mapping, sequence, strict_text
from .files import JsonDataReader
from .loading import GameDataLoader, LoadedGameData

_LIMITED_SECTIONS = {"功法": "周本功法", "真意": "周本真意", "武器": "周本武器"}
_LIMITED_CATEGORIES = {section: category for category, section in _LIMITED_SECTIONS.items()}


def playable_category(section: str) -> str:
    """活动定义在玩家装备与资产中沿用同类物品的类别。"""
    return _LIMITED_CATEGORIES.get(section, section)


#: 玩家列表分页的唯一来源：`基础/定义/分页.json`（数据集 `分页规则`）。
PAGINATION_DATASET = "分页规则"
PAGINATION_DATA_NAME = "分页"
PAGINATION_FIELD = "每页上限"
PAGINATION_MAXIMUM = 50


class JsonDataService:
    """启动时加载全部正式 JSON，并在进程内提供只读数据快照。"""

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root).expanduser().resolve()
        self._load_lock = Lock()
        self._loaded: LoadedGameData | None = None

    @property
    def root(self) -> Path:
        return self._root

    def status(self) -> JsonDataStatus:
        loaded = self._loaded
        return JsonDataStatus(
            root=self._root,
            loaded=loaded is not None,
            document_count=len(loaded.catalog.documents) if loaded is not None else 0,
            content_document_count=(
                sum(document.scope == "内容" for document in loaded.catalog.documents)
                if loaded is not None
                else 0
            ),
            entity_count=loaded.entity_count if loaded is not None else 0,
            pool_count=loaded.pool_count if loaded is not None else 0,
        )

    def initialize(self) -> JsonDataStatus:
        """构建本进程唯一只读快照；数据更新通过重启服务生效。"""
        with self._load_lock:
            if self._loaded is not None:
                raise RuntimeError("正式 JSON 已加载;数据更新必须重启服务")

            loaded = GameDataLoader(JsonDataReader(self._root)).load()
            self._loaded = loaded
            return self.status()

    def dataset(self, name: str) -> Mapping[str, Any]:
        """按读取规则声明的数据集返回文件名到不可变正文的视图。"""

        dataset_name = str(name or "").strip()
        documents = self._require_loaded().catalog.dataset(dataset_name)
        return MappingProxyType(
            {document.descriptor.data_name: document.value for document in documents}
        )

    def page_limit(self) -> int:
        """根级分页上限：必须存在、是 1 到 50 的整数。"""

        definition = require_mapping(
            self.dataset(PAGINATION_DATASET).get(PAGINATION_DATA_NAME),
            "基础/定义/分页.json",
        )
        limit = positive_int(definition.get(PAGINATION_FIELD), "分页.每页上限")
        if limit > PAGINATION_MAXIMUM:
            raise JsonDataError(f"分页.每页上限不能超过{PAGINATION_MAXIMUM}")
        return limit

    def entity(self, section: str, entity_id: str) -> Mapping[str, Any]:
        """按类别和稳定身份取得一个不可变正式实体。"""

        section_name = str(section or "").strip()
        entity_id = str(entity_id or "").strip()
        loaded = self._require_loaded()
        values = loaded.entities.get(section_name)
        if values is None:
            raise JsonDataError(f"未知实体类别:{section_name or '<空>'}")
        value = values.get(entity_id)
        if value is None and section_name in _LIMITED_SECTIONS:
            value = loaded.entities.get(_LIMITED_SECTIONS[section_name], {}).get(entity_id)
        if value is None:
            raise JsonDataError(f"实体不存在:{section_name } {entity_id or '<空>'}")
        return value

    def entities(self, section: str) -> Mapping[str, Mapping[str, Any]]:
        """取得一个类别的身份去重不可变实体索引。"""

        section_name = str(section or "").strip()
        loaded = self._require_loaded()
        values = loaded.entities.get(section_name)
        if values is None:
            raise JsonDataError(f"未知实体类别:{section_name or '<空>'}")
        return values

    def playable_entities(self, category: str) -> Mapping[str, Mapping[str, Any]]:
        """供显式查装使用。常驻产出仍使用 entities 和各自的池。"""
        common = self.entities(category)
        limited = self._require_loaded().entities.get(_LIMITED_SECTIONS.get(category, ""))
        return MappingProxyType({**common, **limited}) if limited else common

    def entity_record(self, section: str, entity_id: str) -> JsonEntity:
        """取得实体类别、编号类别、源文件和不可变正文。"""

        section_name = str(section or "").strip()
        entity_id = str(entity_id or "").strip()
        all_records = self._require_loaded().entity_records
        records = all_records.get(section_name)
        if records is None:
            raise JsonDataError(f"未知实体类别:{section_name or '<空>'}")
        record = records.get(entity_id)
        if record is None and section_name in _LIMITED_SECTIONS:
            record = all_records.get(_LIMITED_SECTIONS[section_name], {}).get(entity_id)
        if record is None:
            raise JsonDataError(f"实体不存在:{section_name } {entity_id or '<空>'}")
        return record

    def numbered_entities(self) -> tuple[JsonEntity, ...]:
        """返回全部正式编号实体，不包含命名实体、资源池和运行时对象。"""

        loaded = self._require_loaded()
        values = [
            record
            for records in loaded.entity_records.values()
            for record in records.values()
            if record.number_category
        ]
        return tuple(sorted(values, key=lambda item: (item.entity_id, item.section)))

    def entity_fields(
        self,
        section: str,
        fields: Sequence[str],
    ) -> tuple[tuple[str, dict[str, Any]], ...]:
        """取得一个类别的指定实体字段，不复制完整实体正文。"""

        section_name = str(section or "").strip()
        field_names = _field_names(fields)
        loaded = self._require_loaded()
        values = loaded.entities.get(section_name)
        if values is None:
            raise JsonDataError(f"未知实体类别:{section_name or '<空>'}")
        return tuple(
            (entity_id, _select_fields(value, field_names))
            for entity_id, value in values.items()
        )

    def all_members(self, section: str) -> tuple[str, ...]:
        """返回一个实体类别的全池稳定身份，不需要额外全池 JSON。"""

        return self._require_loaded().all_members(section)

    def number_category_members(self, number_category: str) -> tuple[str, ...]:
        """返回一个编号类别的全部稳定身份，用于实体大类中的虚拟子池。"""

        return self._require_loaded().members_by_number_category(number_category)

    def pool_members(
        self,
        file_ids: Sequence[str],
        section: str,
        *,
        deduplicate: bool = True,
    ) -> tuple[str, ...]:
        """展开资源池，只返回稳定身份，不暴露实体正文。"""

        values = self._require_loaded().resolve_pool(
            tuple(file_ids),
            section,
            deduplicate=deduplicate,
        )
        return tuple(entity_id for entity_id, _ in values)

    def pool_section(self, file_id: str) -> str:
        """这个资源池文件属于哪个集合。

        **集合是池子自己声明的，不是调用方猜的**：`丹药池` 里的池子是丹药、`兽宝池`
        里的是基础物品。调用方硬写一个集合就会挑错池子（实测：把丹药池当基础物品抽，
        21 个地点的敌人一生成就报「资源池集合不匹配」，探索与讨伐整条进不去）。
        """

        loaded = self._require_loaded()
        pool = loaded.pool_definitions.get(str(file_id))
        if pool is not None:
            return pool.section
        document = loaded.catalog.content_file(str(file_id))
        pool = loaded.pool_definitions.get(document.file_id)
        if pool is None:
            raise JsonDataError(f"内容文件不是资源池:{document .relative_path }")
        return pool.section

    def pool_fields(
        self,
        file_ids: Sequence[str],
        section: str,
        fields: Sequence[str],
        *,
        deduplicate: bool = True,
    ) -> tuple[tuple[str, dict[str, Any]], ...]:
        """展开资源池，并仅复制调用方明确请求的实体字段。"""

        field_names = _field_names(fields)
        values = self._require_loaded().resolve_pool(
            tuple(file_ids),
            section,
            deduplicate=deduplicate,
        )
        return tuple(
            (entity_id, _select_fields(value, field_names))
            for entity_id, value in values
        )

    def document_paths(self) -> tuple[str, ...]:
        return tuple(
            document.relative_path
            for document in self._require_loaded().catalog.documents
        )

    def dataset_paths(self, name: str) -> Mapping[str, str]:
        """返回已装载数据集的名称与正式源路径。"""

        documents = self._require_loaded().catalog.dataset(name)
        return MappingProxyType(
            {document.descriptor.data_name: document.relative_path for document in documents}
        )

    def content_path(self, file_id: str) -> str:
        """按正式内容文件名查询已注册的相对路径。"""

        return self._require_loaded().catalog.content_file(file_id).relative_path

    def pools(self) -> Mapping[str, str]:
        """返回资源池文件到实体类别的只读索引，供审查和管理工具使用。"""

        loaded = self._require_loaded()
        return MappingProxyType(
            {file_id: pool.section for file_id, pool in loaded.pool_definitions.items()}
        )

    def directory_pool(self, dataset: str, directory: str) -> str:
        """按数据集的目录池模板构造目录池名，如 directory_pool("灵植", "丘陵") → "灵植-丘陵"。

        前缀不是调用方硬编码的，而是取读取规则里声明的「目录池」模板（组件.json）。
        """

        template = self._require_loaded().directory_pool_templates.get(str(dataset))
        if template is None:
            raise JsonDataError(f"数据集没有目录池模板:{dataset }")
        return template.replace("{目录}", str(directory))

    def build_card_sections(self) -> tuple[str, ...]:
        """构筑的内容类别（功法/真意），来自构筑契约的声明键，不在代码里写死。"""

        raw = self.dataset("战斗规则").get("构筑契约")
        if not isinstance(raw, Mapping) or not raw:
            raise JsonDataError("战斗规则必须声明非空构筑契约")
        return tuple(raw)

    def _require_loaded(self) -> LoadedGameData:
        if self._loaded is None:
            raise RuntimeError("JSON 数据微服务尚未加载")
        return self._loaded


def _field_names(fields: Sequence[str]) -> tuple[str, ...]:
    field_names = tuple(str(field or "").strip() for field in fields)
    if not field_names or any(not field for field in field_names):
        raise JsonDataError("实体字段不能为空")
    if len(field_names) != len(set(field_names)):
        raise JsonDataError("实体字段不能重复")
    return field_names


def _select_fields(
    value: Mapping[str, Any],
    fields: Sequence[str],
) -> Mapping[str, Any]:
    missing = tuple(field for field in fields if field not in value)
    if missing:
        raise JsonDataError("实体缺少请求字段:" + ",".join(missing))
    return MappingProxyType({field: value[field] for field in fields})


#: 资源表只有一个来源：`战斗/定义/资源.json`。下面两个字段名也只在这里读一次，
#: 改字段名时只改本文件，四个领域服务与人物面板跟着一起变。
RESOURCE_TABLE_PATH = "战斗/定义/资源.json"
_RESOURCE_BASE_FIELD = "基础资源"
_RESOURCE_CAP_FIELD = "上限属性"


def resource_definitions(data: JsonDataService) -> Mapping[str, Any]:
    """`战斗/定义/资源.json` 的资源表：资源名 → 资源定义。"""

    return require_mapping(
        data.dataset("战斗字段定义").get("资源"), RESOURCE_TABLE_PATH
    )


def base_resource_names(
    data: JsonDataService, error: type[Exception] = JsonDataError
) -> tuple[str, ...]:
    """基础资源集合：`战斗/定义/资源.json` 里 `基础资源` 为真的资源（护盾不算）。"""

    resources = resource_definitions(data)
    names = tuple(
        str(name)
        for name, raw in resources.items()
        if boolean(
            require_mapping(raw, f"资源.{name }").get(_RESOURCE_BASE_FIELD),
            f"资源.{name }.{_RESOURCE_BASE_FIELD}",
        )
    )
    if not names:
        raise error("资源.json 没有声明任何基础资源")
    return names


def resource_caps(data: JsonDataService) -> Mapping[str, str]:
    """资源到上限属性：`战斗/定义/资源.json` 的 `上限属性`。"""

    resources = resource_definitions(data)
    caps = {
        str(name): strict_text(
            require_mapping(raw, f"资源.{name }").get(_RESOURCE_CAP_FIELD),
            f"资源.{name }.{_RESOURCE_CAP_FIELD}",
        )
        for name, raw in resources.items()
    }
    if not caps:
        raise JsonDataError("资源.json 没有登记任何上限属性")
    return MappingProxyType(caps)


def resource_cap_attribute(definition: Mapping[str, Any]) -> str:
    """单个资源定义声明的上限属性名；没有就返回空串（该资源不画上限条）。"""

    return str(definition.get(_RESOURCE_CAP_FIELD) or "")


def resource_cap_attributes(resources: Mapping[str, Any]) -> tuple[str, ...]:
    """按资源表顺序列出每个资源声明的上限属性；未声明的给空串。"""

    return tuple(
        resource_cap_attribute(definition)
        for definition in resources.values()
        if isinstance(definition, Mapping)
    )


#: 编号前缀表只有一个来源：`基础/定义/编号.json`。丹药四分类的成员、展示顺序与
#: 万珍殿上架都从这里读；分页、万珍殿子类与纳戒小类不再抄名字清单。
NUMBER_TABLE_PATH = "基础/定义/编号.json"
_DISPLAY_ORDER_FIELD = "展示顺序"
_WANZHEN_LISTED_FIELD = "万珍殿上架"


def number_prefixes(
    data: JsonDataService,
    number_category: str | None = None,
    *,
    wanzhen_listed: bool | None = None,
) -> tuple[NumberPrefix, ...]:
    """编号前缀表：类别决定成员，展示顺序决定次序，万珍殿上架决定进不进万珍殿。

    传 `number_category` 时按 `展示顺序` 排序；这一类的每一行都必须写全两个标志，
    否则界面无从排序或筛选。不传时按文件顺序返回整表（其它编号类别不参与展示排序）。
    """

    definition = require_mapping(
        data.dataset("基础定义").get("编号"), NUMBER_TABLE_PATH
    )
    rows: list[NumberPrefix] = []
    prefixes: set[str] = set()
    for raw in sequence(definition.get("编号前缀"), "编号.编号前缀"):
        row = require_mapping(raw, "编号前缀[]")
        prefix = strict_text(row.get("前缀"), "编号前缀.前缀")
        if prefix in prefixes:
            raise JsonDataError(f"编号前缀重复:{prefix }")
        prefixes.add(prefix)
        order_value = row.get(_DISPLAY_ORDER_FIELD)
        listed_value = row.get(_WANZHEN_LISTED_FIELD)
        rows.append(
            NumberPrefix(
                prefix,
                strict_text(row.get("主体"), f"编号前缀 {prefix }.主体"),
                strict_text(row.get("类别"), f"编号前缀 {prefix }.类别"),
                None
                if order_value is None
                else positive_int(
                    order_value, f"编号前缀 {prefix }.{_DISPLAY_ORDER_FIELD}"
                ),
                None
                if listed_value is None
                else boolean(
                    listed_value, f"编号前缀 {prefix }.{_WANZHEN_LISTED_FIELD}"
                ),
            )
        )
    if number_category is None:
        if wanzhen_listed is not None:
            raise JsonDataError("按万珍殿上架筛选编号前缀时必须指定编号类别")
        return tuple(rows)
    selected = tuple(row for row in rows if row.category == number_category)
    if not selected:
        raise JsonDataError(f"编号前缀没有登记{number_category }分类")
    for row in selected:
        if row.display_order is None:
            raise JsonDataError(
                f"编号前缀 {row.prefix } 缺少{_DISPLAY_ORDER_FIELD}"
            )
        if row.wanzhen_listed is None:
            raise JsonDataError(
                f"编号前缀 {row.prefix } 缺少{_WANZHEN_LISTED_FIELD}"
            )
    orders = [row.display_order for row in selected]
    if len(set(orders)) != len(orders):
        raise JsonDataError(f"{number_category }编号前缀的{_DISPLAY_ORDER_FIELD}重复")
    ordered = tuple(
        sorted(selected, key=lambda row: row.display_order if row.display_order else 0)
    )
    if wanzhen_listed is None:
        return ordered
    return tuple(row for row in ordered if row.wanzhen_listed is wanzhen_listed)


def materialize(value: Any) -> Any:
    """把不可变 JSON 视图转换为领域服务自己的可变运行值。"""

    if isinstance(value, Mapping):
        return {str(key): materialize(raw) for key, raw in value.items()}
    if isinstance(value, tuple):
        return [materialize(item) for item in value]
    return value


__all__ = [
    "JsonDataService",
    "NumberPrefix",
    "base_resource_names",
    "materialize",
    "number_prefixes",
    "resource_cap_attribute",
    "resource_cap_attributes",
    "resource_caps",
    "resource_definitions",
]
