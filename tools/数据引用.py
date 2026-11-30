"""按正式编号、实体名称或地点名称查询源文件和数据引用。"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Mapping
from pathlib import Path

from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService, JsonEntity

DATA_ROOT = Path(__file__).resolve().parents[1] / "plugins" / "xiuxian" / "data"


def _show(label: str, rows: Iterable[str]) -> None:
    print(f"\n{label}")
    found = False
    for row in rows:
        print(f"- {row}")
        found = True
    if not found:
        print("- 无")


def _matched_entities(data: JsonDataService, query: str) -> tuple[JsonEntity, ...]:
    return tuple(
        record for record in data.numbered_entities()
        if query in (record.entity_id, record.value.get("名称"))
    )


def _pool_memberships(data: JsonDataService, entity: JsonEntity) -> tuple[str, ...]:
    return tuple(sorted(
        pool for pool, section in data.pools().items()
        if section == entity.section and entity.entity_id in data.pool_members((pool,), section)
    ))


def _pool_rows(data: JsonDataService, memberships: tuple[str, ...]) -> Iterable[str]:
    for pool in memberships:
        try:
            path = data.content_path(pool)
        except JsonDataError:
            yield f"{pool} · 由成员目录生成"
        else:
            yield f"{pool} · {path}"


def _recipes(data: JsonDataService, entity: JsonEntity) -> Iterable[str]:
    for medicine_id, medicine in sorted(data.entities("丹药").items()):
        for index, row in enumerate(medicine.get("材料", ())):
            if row.get("编号") == entity.entity_id:
                path = data.content_path(data.entity_record("丹药", medicine_id).source_file)
                yield f"{medicine_id} {medicine['名称']} · {path} $.材料[{index}]"


def _shelves(
    data: JsonDataService,
    entity: JsonEntity,
    memberships: tuple[str, ...],
    grades: Mapping[str, str],
) -> Iterable[str]:
    pools = data.pools()
    for shop, record in sorted(data.entities("地点商店").items()):
        for index, shelf in enumerate(record["货架"]):
            pool = shelf.get("池名")
            if pool:
                if pool in pools and pool not in memberships:
                    continue
                if pool not in pools and pool != entity.section:
                    continue
                via = f" · 池名 {pool}"
            elif (shelf.get("类别"), shelf.get("编号")) == (entity.section, entity.entity_id):
                via = ""
            else:
                continue
            grade_names = "、".join(grades[grade] for grade in shelf["品级"])
            path = data.content_path(data.entity_record("地点商店", shop).source_file)
            yield f"{shop} · {grade_names}{via} · {path} $.货架[{index}]"


def _show_entity(data: JsonDataService, entity: JsonEntity) -> None:
    print(f"{entity.entity_id} {entity.value['名称']} · {entity.section}")
    print(data.content_path(entity.source_file))
    grade_rows = data.dataset("基础定义")["品级"]
    grade_names = {row["编号"]: row["名称"] for row in grade_rows}
    if entity.section == "丹药":
        if entity.value.get("无品级"):
            print("品级 · 无品级")
        else:
            path = data.dataset_paths("基础定义")["品级"]
            print(f"品级定义 · {path} · {'、'.join(grade_names.values())}")
        lowest = min(grade_rows, key=lambda row: row["阶序"])["编号"]
        materials = []
        for row in entity.value.get("材料", ()):
            requirement = row.get("编号") or f"最低 {grade_names[row.get('最低品级') or lowest]}"
            materials.append(f"{row['类别']} {requirement} × {row['数量']}")
        _show("本丹方材料", materials)
    memberships = _pool_memberships(data, entity)
    _show("包含该实体的资源池", _pool_rows(data, memberships))
    _show("上架货架", _shelves(data, entity, memberships, grade_names))
    _show("指定该编号的丹方", _recipes(data, entity))


def _roads(data: JsonDataService, location: str) -> Iterable[str]:
    documents = data.dataset("道路")
    paths = data.dataset_paths("道路")
    for world in data.entities("世界").values():
        for road_type in world["道路"]:
            for index, road in enumerate(documents[road_type]):
                if location in (road["起点"], road["终点"]):
                    yield f"{road['起点']} → {road['终点']} · {paths[road_type]} $[{index}]"


def _show_location(data: JsonDataService, location: JsonEntity) -> None:
    name = location.entity_id
    print(f"{name} · 地点")
    print(data.content_path(location.source_file))
    path = data.dataset_paths("世界字段定义")["地点功能"]
    definitions = data.dataset("世界字段定义")["地点功能"]
    indexes = {definition["名称"]: index for index, definition in enumerate(definitions)}
    configurations = location.value.get("功能配置", {})
    functions = []
    for function in location.value["可用功能"]:
        config = f" · 地点文件 $.功能配置.{function}" if function in configurations else ""
        functions.append(f"{function} · {path} $[{indexes[function]}]{config}")
    _show("可用功能", functions)
    _show("相接道路", _roads(data, name))
    shops = data.entities("地点商店")
    if (shop := f"{name}商店") in shops:
        print(f"\n地点商店 · {data.content_path(data.entity_record('地点商店', shop).source_file)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("查询", help="例如 100005、小还丹或雨隐台")
    args = parser.parse_args()
    query = args.查询.strip()
    data = JsonDataService(DATA_ROOT)
    try:
        data.initialize()
        entities = _matched_entities(data, query)
        if query in data.entities("地点"):
            entities += (data.entity_record("地点", query),)
        if not entities:
            parser.exit(1, f"未找到正式编号、实体名称或地点名称：{query}\n")
        if len(entities) > 1:
            choices = "、".join(f"{row.entity_id}（{row.section}）" for row in entities)
            parser.exit(1, f"名称对应多个对象，请用编号查询：{choices}\n")
        entity = entities[0]
        if entity.section == "地点":
            _show_location(data, entity)
        else:
            _show_entity(data, entity)
    except JsonDataError as exc:
        parser.exit(1, f"正式数据读取失败：{exc}\n")


if __name__ == "__main__":
    main()
