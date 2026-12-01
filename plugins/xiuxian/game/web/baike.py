"""百科页面：按编号前缀浏览全部已 ID 化的实体。

融合在「查看」组件里——不另立二级组件。页面走 `/baike`，数据走 `/baike/data`。

**事实全部来自玩法**（`features.chakan_wupin`）：总表、前缀计数、单条详情与引用图都由它给；
页面只做筛选、汇总与 JSON 编码，不碰任何核心服务。
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, JSONResponse

from plugins.xiuxian.game.app import current_game_services
from .pages import page_path

from .responses import PAGE_HEADERS, tool_page


router = APIRouter(prefix=page_path("baike"))


@router.get("", response_class=HTMLResponse, include_in_schema=False)
def baike_page(request: Request) -> HTMLResponse:
    return tool_page(request, "baike", "baike", stylesheet=True, layout="wide")

@router.get("/data", response_class=JSONResponse)
async def baike_data(prefix: str = "", q: str = "", id: str = "", subject: str = "") -> JSONResponse:
    """`id` 给详情；`q` 按编号或名称检索；`prefix` 给前缀条目；`subject` 给主体条目；都不带给前缀总表。"""

    feature = current_game_services().features.chakan_wupin
    wanted_id = id.strip()
    if wanted_id:
        return _detail(feature, wanted_id)
    catalog = feature.catalog()
    entries = [
        {
            "id": row.entity_id,
            "name": row.name,
            "source": row.source,
            "picture": row.picture,
            "group": row.group,
        }
        for row in catalog.entries
    ]
    query = q.strip()
    if query:
        picked = [e for e in entries if query in e["id"] or query == e["name"]]
        return JSONResponse({"mode": "search", "query": query, "entries": picked[:500]}, headers=PAGE_HEADERS)
    wanted = prefix.strip()
    if wanted:
        picked = [e for e in entries if e["id"].startswith(wanted)]
        return JSONResponse({"mode": "prefix", "prefix": wanted, "entries": picked}, headers=PAGE_HEADERS)
    wanted_subject = subject.strip()
    if wanted_subject:
        prefixes = [
            row.prefix for row in catalog.prefix_rows
            if str(row.subject) == wanted_subject
        ]
        picked = [
            e for e in entries
            if any(e["id"].startswith(prefix) for prefix in prefixes)
        ]
        return JSONResponse({"mode": "subject", "subject": wanted_subject, "entries": picked}, headers=PAGE_HEADERS)
    table = [
        {"prefix": row.prefix, "subject": row.subject, "category": row.category, "count": row.count}
        for row in catalog.prefix_rows
    ]
    return JSONResponse(
        {
            "mode": "overview",
            "prefixes": table,
            "total": len(entries),
            "prefix_count": len(table),
            "subjects": _group_rows(table),
        },
        headers=PAGE_HEADERS,
    )


def _detail(feature, entity_id: str) -> JSONResponse:
    """单条详情：事实来自玩法，页面只编码成 JSON。`fields` 是实体本身的数据（键为数据集字段名）。"""

    got = feature.detail(entity_id)
    if got is None:
        missing = "没有这个种族" if feature.is_race(entity_id) else "没有这个编号"
        return JSONResponse(
            {"mode": "detail", "id": entity_id, "error": missing},
            status_code=404,
            headers=PAGE_HEADERS,
        )
    body: dict[str, object] = {
        "mode": "detail",
        "id": got.entity_id,
        "name": got.name,
        "source": got.source,
    }
    if got.number_category:
        body["number_category"] = got.number_category
    body["fields"] = jsonable_encoder(got.fields)
    body["references"] = [
        {"field": ref.field, "id": ref.entity_id, "name": ref.name}
        for ref in got.references
    ]
    return JSONResponse(body, headers=PAGE_HEADERS)


def _group_rows(table: list[dict[str, object]]) -> list[dict[str, object]]:
    """按登记表的主体汇总条数与前缀数——**汇总只能由后台给**（static/说明.md 的硬规矩）。"""

    order: list[str] = []
    counted: dict[str, list[int]] = {}
    for row in table:
        group = str(row.get("subject") or "")
        if group not in counted:
            counted[group] = [0, 0]
            order.append(group)
        counted[group][0] += int(row.get("count") or 0)
        counted[group][1] += 1
    return [
        {"subject": group, "count": counted[group][0], "prefix_count": counted[group][1]}
        for group in order
    ]


__all__ = ["router"]
