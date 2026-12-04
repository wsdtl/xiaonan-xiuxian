"""把只读容器摊成普通 dict / list。

正式 JSON 快照里的对象是 `mappingproxy`，直接喂给 `json.dumps` 会报
`Object of type mappingproxy is not JSON serializable`。网页看板输出和
指纹比对都要这一步，所以放这里，不各写一份。

用法：

    from plugins.xiuxian.game.core.plain import plain

    json.dumps(plain(item_detail.fields), ensure_ascii=False)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence


def plain(value: object) -> object:
    """递归摊平：`Mapping` → `dict`，非字符串的 `Sequence` → `list`，其余原样。"""

    if isinstance(value, Mapping):
        return {str(key): plain(item) for key, item in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return [plain(item) for item in value]
    return value


__all__ = ["plain"]
