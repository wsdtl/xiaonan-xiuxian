"""只读页面公共协议：统一 HTML/JSON 响应头与失败回执。

页面由各自 site.py 提供内容；消息格式由 presentation.py 管理。"""

from __future__ import annotations

#: 只读看板统一的基础响应头：不发缓存、按内容嗅探。
PAGE_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}

#: 基础内容安全策略：只允许同源脚本与样式。
PAGE_CSP = (
    "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
)

#: 舆图 / 百科 / 战报要把图片画在 canvas 或内联 data: 图片上，在基础策略上单独放宽 img-src。
PAGE_CSP_WITH_IMAGES = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
)


def page_headers(*, csp: str = PAGE_CSP) -> dict[str, str]:
    """看板页面的响应头：共用基础头 + 本页的 CSP 与来源限制。"""

    return {
        **PAGE_HEADERS,
        "Content-Security-Policy": csp,
        "Referrer-Policy": "no-referrer",
        "X-Frame-Options": "SAMEORIGIN",
    }


def failure(message: str, status: int = 400) -> object:
    """只读看板共用的失败回执：一条错误正文，状态码默认 400。"""

    from fastapi.responses import JSONResponse

    return JSONResponse({"error": message}, status_code=status, headers=PAGE_HEADERS)


def to_jsonable(value: object) -> object:
    """把核心结构转为可 JSON 序列化的普通对象。

    标量原样返回、映射转字典、序列转列表，dataclass 按字段展开，其他对象转字符串。
    """

    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if hasattr(value, "items"):
        return {str(key): to_jsonable(raw) for key, raw in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    fields = getattr(value, "__dataclass_fields__", None)
    if fields:
        return {name: to_jsonable(getattr(value, name)) for name in fields}
    return str(value)


__all__ = [
    "PAGE_CSP",
    "PAGE_CSP_WITH_IMAGES",
    "PAGE_HEADERS",
    "failure",
    "page_headers",
    "to_jsonable",
]
