"""模板占位符解析：把 `{字段}` 形式的模板拆成字段集合。

道侣结交与位置展示两个玩法都要校验「模板里能用哪些字段」，前缀的解析与格式
校验完全一样（不接受格式说明和转换），只有最后的「字段必须是什么」不同，
所以解析放这里，校验留给各自的调用方。

用法：

    template = strict_text(value, label)
    fields = template_fields(template, label)
    if fields != allowed:
        raise JsonDataError(...)
    return template
"""

from __future__ import annotations

from string import Formatter

from plugins.xiuxian.game.core.data import JsonDataError


def template_fields(template: str, label: str) -> set[str]:
    """取出模板里的占位字段名；带格式说明或转换符的直接判为无效模板。"""

    found: set[str] = set()
    try:
        for _, field_name, format_spec, conversion in Formatter().parse(template):
            if field_name is None:
                continue
            if not field_name or format_spec or conversion:
                raise ValueError
            found.add(field_name)
    except ValueError as exc:
        raise JsonDataError(f"{label}包含无效模板") from exc
    return found


__all__ = ["template_fields"]
