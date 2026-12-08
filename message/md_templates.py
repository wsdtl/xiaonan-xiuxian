"""组件 Markdown 模板：只渲染数据，不执行计算、动作或 Header。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import quote

from .contracts import ActionCall, RenderedTemplate, SendAction
from .raw import RawImage, RawMedia, RawText

_COMMENT_PATTERN = r"(?s:<!--.*?-->)"  # 普通注释：加载/校验时整体删除，不参与渲染
# 控制指令注释：<!--if:x--> / <!--ifnot:x--> / <!--for:x--> / <!--for:别名 in x--> / <!--with:x-->
# 无参数：<!--else--> / <!--endif--> / <!--endfor--> / <!--endwith-->
# 用 Markdown 注释包裹，编辑器预览时自动隐藏，只留下正文，做到「预览 ≈ 实际」。
_CONTROL_PATTERN = r"<!--[ \t]*(?P<control>(?:ifnot|if|for|with):[^<\n]*?|else|endif|endfor|endwith)[ \t]*-->"
_TEMPLATE_TOKEN = re.compile(
    _CONTROL_PATTERN
    + r"|\[(?P<label>(?:\\[^\n]|[^\]\\\n])*)\]\((?P<link><cmd(?:\+send)?:[^<>\n]*>|cmd(?:\+send)?:[^)\n]*)\)"
    + r"|\{\{[ \t]*(?P<tag>[^{}\n]+?)[ \t]*\}\}"
    + r"|(?P<comment>" + _COMMENT_PATTERN + r")"
)
_UNPARSED_MARKER = re.compile(r"\{\{|\}\}|\{%|%\}|<!--")
_HTML_COMMENT = re.compile(_COMMENT_PATTERN)
_NAME = re.compile(r"[^/\\\s.:][^/\\\s:]*")
_FIELD = r"(?:\.|[\w-]+(?:\.[\w-]+)*)"
_LINK_TAG = re.compile(rf"cmd(?P<send>\+send)?:(?P<field>{_FIELD})")
_LITERAL_LINK_TAG = re.compile(r"<cmd(?P<send>\+send)?:(?P<literal>[^<>\n]+)>")
_COMMAND_FIELD = re.compile(r"\{\{[ \t]*(" + _FIELD + r")[ \t]*\}\}")
_LOOP = re.compile(rf"(?:(?P<alias>[\w-]+)\s+in\s+)?(?P<field>{_FIELD})")



class MarkdownTemplateError(ValueError):
    """模板缺失/语法/数据错误。"""


def _name(value: object) -> str:
    text = str(value or "").strip()
    if not text or not _NAME.fullmatch(text):
        raise MarkdownTemplateError(f"非法模板标识：{value!r}")
    return text


def _missing_template(branch: str) -> MarkdownTemplate:
    """分支模板缺失时的兜底：返回带分支名的纯文本错误。"""

    return MarkdownTemplate(
        path=Path(branch),
        text="",
        body=f"分支 {branch} 的回复模板未找到。",
        kind="text",
    )


def markdown_literal(value: str) -> str:
    """转义来自业务字段的单行文本或链接标签。"""

    text = value.replace("\r", " ").replace("\n", " ")
    return re.sub(r"([\\*_{}\[\]<>$~|])", r"\\\1", text).replace(chr(96), "\\" + chr(96))


def _lookup(values: Mapping[str, Any], tag: _Tag) -> Any:
    path = tag.key
    if path == ".":
        return values.get(".", values)
    current: Any = values
    for part in path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            raise MarkdownTemplateError(f"模板缺少字段：{path}（{tag.source}）")
        current = current[part]
    return current


@dataclass
class _Tag:
    mode: str
    key: str
    body: list[str | _Tag]
    source: str
    alias: str = ""
    alternate: list[str | _Tag] | None = None
    filters: tuple[tuple[str, str], ...] = ()


#: 模板过滤器注册表：名字 -> 函数。函数签名 func(value, arg) -> str，
#: arg 是 `{{字段|过滤器:参数}}` 里冒号后的字面量（无参数时为空串）。
#: 过滤器是纯展示函数：只做格式化，不做计算、判断或字段查询。
FILTERS: dict[str, Any] = {}


def register_filter(name: str):
    """把函数注册成模板过滤器。"""

    def decorator(func):
        FILTERS[name] = func
        return func

    return decorator


def _numeric(value: object) -> float | None:
    """数值字段的规范化；非数字返回 None，由调用方决定原样输出。"""

    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip()
        try:
            return float(text)
        except ValueError:
            return None
    return None


@register_filter("千分位")
def _thousands(value: object, _arg: str = "") -> str:
    """数字千分位：123456 -> 1,234,567。"""

    number = _numeric(value)
    if number is None:
        return str(value)
    return f"{number:,.0f}" if float(number).is_integer() else f"{number:,}"


@register_filter("百分比")
def _percent(value: object, _arg: str = "") -> str:
    """百分比：数值按 0~100 约定，直接追加 %（85 -> 85%）。"""

    number = _numeric(value)
    if number is None:
        return str(value)
    return f"{number:g}%"


@register_filter("缩写")
def _abbreviate(value: object, _arg: str = "") -> str:
    """大数分级缩写：1.2万 / 3.4亿，不足一万原样输出。"""

    number = _numeric(value)
    if number is None:
        return str(value)
    if abs(number) >= 1e8:
        return f"{number / 1e8:.1f}亿"
    if abs(number) >= 1e4:
        return f"{number / 1e4:.1f}万"
    return f"{number:g}"


def _apply_filters(value: object, filters: tuple[tuple[str, str], ...]) -> str:
    """按顺序应用过滤器，输出字符串。"""

    result = value
    for name, arg in filters:
        result = FILTERS[name](result, arg)
    return str(result)


def _literal_segment(text: str, start: int, end: int, source: Path, first_line: int) -> str:
    marker = _UNPARSED_MARKER.search(text, start, end)
    if marker is not None:
        line = first_line + text.count("\n", 0, marker.start())
        reason = "模板注释未闭合" if marker.group() == "<!--" else "模板标签格式无效"
        raise MarkdownTemplateError(f"{reason}：{source.name} 第 {line} 行")
    return text[start:end]


def _standalone_control(text: str, start: int, end: int) -> tuple[int, int]:
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end < 0:
        line_end = len(text)
    if not text[line_start:start].strip() and not text[end:line_end].strip():
        return line_start, min(line_end + 1, len(text))
    return start, end


def _parse(
    text: str,
    sources: tuple[Path, ...],
    *,
    first_line: int = 1,
) -> list[str | _Tag]:
    root = _Tag("", "", [], "")
    stack = [root]
    end = 0
    source = sources[-1]
    for match in _TEMPLATE_TOKEN.finditer(text):
        start = match.start()
        next_end = match.end()
        control = match["control"]
        if control is not None:
            command, separator, argument = control.strip().partition(":")
            command = command.strip()
            argument = argument.strip() if separator else ""
        else:
            command, argument = "", ""
        is_control = control is not None
        if is_control:
            start, next_end = _standalone_control(text, start, next_end)
        parent = stack[-1]
        body = parent.body if parent.alternate is None else parent.alternate
        body.append(_literal_segment(text, end, start, source, first_line))
        end = next_end
        line = first_line + text.count("\n", 0, match.start())
        position = f"{source.name} 第 {line} 行"
        if match["link"] is not None:
            spec = match["link"].strip()
            target = _link_target(spec)
            if target is None or (
                (expression := target.groupdict().get("literal")) is not None
                and re.search(r"\{\{|\}\}|\{%|%\}", _COMMAND_FIELD.sub("", expression))
            ):
                raise MarkdownTemplateError(f"行内命令链接格式无效：{position}")
            label = _parse(match["label"], sources, first_line=line)
            body.append(_Tag("link", spec, label, position))
        elif is_control:
            if command in {"if", "ifnot", "for", "with"}:
                block = _block_tag(command, argument, position)
                body.append(block)
                stack.append(block)
            elif command == "else" and not argument and parent.mode in {"if", "if not"} and parent.alternate is None:
                parent.alternate = []
            elif command in {"endif", "endfor", "endwith"} and not argument:
                if command != "end" + parent.mode.split(" ", 1)[0] or len(stack) == 1:
                    raise MarkdownTemplateError(f"模板控制块不匹配：{command}（{position}）")
                stack.pop()
            else:
                raise MarkdownTemplateError(f"模板指令无效：{control}（{position}）")
        elif match["tag"] is not None:
            raw = match["tag"].strip()
            parts = [part.strip() for part in raw.split("|")]
            field = parts[0]
            if re.fullmatch(_FIELD, field) is None:
                raise MarkdownTemplateError(f"模板字段格式无效：{raw}（{position}）")
            filters = []
            for part in parts[1:]:
                if not part:
                    continue
                name, separator, arg = part.partition(":")
                name = name.strip()
                if name not in FILTERS:
                    raise MarkdownTemplateError(f"模板过滤器无效：{name}（{position}）")
                filters.append((name, arg.strip() if separator else ""))
            body.append(_Tag("", field, [], position, filters=tuple(filters)))
    if len(stack) != 1:
        block = stack[-1]
        raise MarkdownTemplateError(f"模板控制块未闭合：{block.key}（{block.source}）")
    root.body.append(_literal_segment(text, end, len(text), source, first_line))
    return root.body


def _block_tag(command: str, argument: str, position: str) -> _Tag:
    if command == "for" and (loop := _LOOP.fullmatch(argument)):
        return _Tag("for", loop["field"], [], position, loop["alias"] or "")
    if command == "ifnot":
        command = "if not"
    if command != "for" and re.fullmatch(_FIELD, argument):
        return _Tag(command, argument, [], position)
    raise MarkdownTemplateError(f"模板控制块格式无效：{command} {argument}（{position}）")


def _link_target(value: str) -> re.Match[str] | None:
    return _LINK_TAG.fullmatch(value) or _LITERAL_LINK_TAG.fullmatch(value)


def _render_link(node: _Tag, values: Mapping[str, Any]) -> str:
    spec = _link_target(node.key)
    assert spec is not None
    label = _render(node.body, values)

    def field_value(field: str) -> str:
        value = _lookup(values, _Tag("", field, [], node.source))
        if value is None:
            return ""
        if not isinstance(value, (str, int, float)):
            raise MarkdownTemplateError(f"行内命令类型无效：{field}（{node.source}）")
        return str(value)

    expression = spec.groupdict().get("literal")
    if expression is None:
        command = field_value(spec["field"])
    else:
        fields = {field: field_value(field) for field in _COMMAND_FIELD.findall(expression)}
        if any(not value.strip() for value in fields.values()):
            return label
        command = _COMMAND_FIELD.sub(lambda match: fields[match[1]], expression)
    if not command.strip():
        return label
    command = quote(command, safe="")
    enter = "true" if spec["send"] else "false"
    return f"[{label}](mqqapi://aio/inlinecmd?command={command}&enter={enter}&reply=false)"


def _render(nodes: list[str | _Tag], values: Mapping[str, Any]) -> str:
    chunks = []
    for node in nodes:
        if isinstance(node, str):
            chunks.append(node)
            continue
        if node.mode == "link":
            chunks.append(_render_link(node, values))
            continue
        value = _lookup(values, node)
        if not node.mode:
            chunks.append("" if value is None else _apply_filters(value, node.filters))
        elif node.mode in {"if", "if not"}:
            matched = bool(value) if node.mode == "if" else not value
            chunks.append(_render(node.body if matched else (node.alternate or []), values))
        elif node.mode == "for":
            if value is None:
                continue
            if not isinstance(value, (list, tuple)):
                raise MarkdownTemplateError(f"模板循环字段不是列表：{node.key}（{node.source}）")
            for item in value:
                if node.alias:
                    scope = {**values, node.alias: item}
                else:
                    scope = item if isinstance(item, Mapping) else {".": item}
                chunks.append(_render(node.body, scope))
        elif node.mode == "with" and value:
            if not isinstance(value, Mapping):
                raise MarkdownTemplateError(f"模板对象字段不是对象：{node.key}（{node.source}）")
            chunks.append(_render(node.body, value))
    return "".join(chunks)


def _frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """解析模板 frontmatter：顶层标量与 actions。"""

    nl = chr(10)
    if not text.startswith("---" + nl):
        return {}, text
    end = text.find(nl + "---" + nl, 4)
    if end < 0:
        return {}, text
    raw = text[4:end]
    unified_actions: list[dict[str, str]] = []
    meta: dict[str, Any] = {}
    in_actions = False
    current: dict[str, str] | None = None
    for line in raw.splitlines():
        stripped = line.strip()
        indent = len(line) - len(line.lstrip())
        if stripped == "actions:":
            in_actions = True
            current = None
            continue
        if not in_actions:
            key, separator, value = stripped.partition(":")
            if indent == 0 and separator and key.strip():
                meta[key.strip()] = value.strip().strip('"').strip("'")
            continue
        if indent == 2 and stripped.endswith(":"):
            current = {"id": stripped[:-1].strip().strip('"').strip("'")}
            unified_actions.append(current)
            continue
        if current is not None and indent >= 4:
            key, separator, value = stripped.partition(":")
            if separator and key.strip() and value.strip():
                current[key.strip()] = value.strip().strip('"').strip("'")
    body = text[end + len(nl + "---" + nl):]
    return {**meta, "actions": tuple(unified_actions)}, body


@dataclass(frozen=True)
class TemplateAction:
    """模板配置区声明的底部动作。"""

    id: str
    label: str
    command: str
    call: str = ""
    group: str = ""
    optional: bool = False
    place: str = "bottom"
    behavior: str = "send"
    style: str = "secondary"
    source: str = "template"
    when: str = "always"
    condition: str = ""
    unless: str = ""


def _value_actions(value: object, key: str) -> tuple[SendAction, ...]:
    if not isinstance(value, (list, tuple)):
        raise MarkdownTemplateError(f"模板动作 values 不是列表：{key}")
    result: list[SendAction] = []
    for item in value:
        if isinstance(item, SendAction):
            result.append(item)
            continue
        if not isinstance(item, Mapping):
            raise MarkdownTemplateError(f"模板动作 values 成员无效：{key}")
        if item.get("可用") is False:
            continue
        action_id = str(item.get("编号") or item.get("id") or "")
        label = str(item.get("标签") or item.get("label") or action_id)
        data = str(item.get("命令") or item.get("data") or item.get("command") or "")
        result.append(SendAction(
            action_id, label, data,
            behavior=str(item.get("行为") or item.get("behavior") or "callback"),
            style=str(item.get("样式") or item.get("style") or "secondary"),
            permission=str(item.get("权限") or item.get("permission") or "everyone"),
            specified_user_ids=tuple(item.get("指定用户") or item.get("specified_user_ids") or ()),
            reply=bool(item.get("回复") or item.get("reply") or False),
        ))
    return tuple(result)


@dataclass(frozen=True)
class MarkdownTemplate:
    """渲染一个分支及其同目录 Markdown 片段。"""

    path: Path
    text: str
    body: str = ""
    actions: tuple[TemplateAction, ...] = ()
    fallback_navigation: str = "auto"
    kind: str = "markdown"
    image: str = ""
    media: str = ""
    media_kind: str = "file"
    media_name: str = ""

    @classmethod
    def load(cls, path: Path | str) -> "MarkdownTemplate":
        file = Path(path)
        if file.suffix.lower() != ".md":
            raise MarkdownTemplateError("模板必须是 .md 文件")
        try:
            text = file.read_text(encoding="utf-8")
        except FileNotFoundError as exc:
            raise MarkdownTemplateError(f"模板不存在：{file}") from exc
        if not text.strip():
            raise MarkdownTemplateError(f"模板为空：{file}")
        if not _HTML_COMMENT.sub("", text).strip():
            raise MarkdownTemplateError(f"模板只有注释：{file}")
        meta, body = _frontmatter(text)
        fallback_navigation = meta.get("fallback_navigation", "auto")
        if fallback_navigation not in {"auto", "hidden"}:
            raise MarkdownTemplateError(f"模板 fallback_navigation 只能填写 auto 或 hidden：{file}")
        raw_actions = tuple(meta.get("actions", ()))
        actions = tuple(
            TemplateAction(
                id=str(item["id"]),
                label=str(item.get("label", item["id"])),
                command=str(item.get("command", "" if item.get("call") else item["id"])),
                call=str(item.get("call", "")),
                group=str(item.get("group", "")),
                optional=bool(item.get("optional")),
                place=str(item.get("place", "bottom")),
                behavior=str(item.get("behavior", "send")),
                style=str(item.get("style", "secondary")),
                source=str(item.get("source", "template")),
                when=str(item.get("when", "always")),
                condition=str(item.get("if", "")),
                unless=str(item.get("unless", "")),
            )
            for item in raw_actions
            if isinstance(item, dict) and item.get("id")
        )
        if any(action.place != "bottom" for action in actions):
            raise MarkdownTemplateError(f"模板动作 place 无效：{file}")
        if any(action.source not in {"template", "binding", "actions", "values"} for action in actions):
            raise MarkdownTemplateError(f"模板动作 source 无效：{file}")
        if any(action.when not in {"always", "no_actions", "has_actions", "exits"} for action in actions):
            raise MarkdownTemplateError(f"模板动作 when 无效：{file}")
        if any(action.source == "values" and not action.group for action in actions):
            raise MarkdownTemplateError(f"模板动作 values 缺少 group：{file}")
        ids = [action.id for action in actions]
        if len(set(ids)) != len(ids):
            raise MarkdownTemplateError(f"模板动作 ID 重复：{file}")
        kind = str(meta.get("kind", "markdown")).strip().lower()
        if kind not in {"markdown", "text", "image", "media"}:
            raise MarkdownTemplateError(f"模板 kind 无效：{file}")
        if kind in {"markdown", "text"} and not body.strip():
            raise MarkdownTemplateError(f"模板正文为空：{file}")
        image = str(meta.get("image", ""))
        media = str(meta.get("media", ""))
        media_kind = str(meta.get("media_kind", "file")).strip().lower()
        media_name = str(meta.get("name", ""))
        if kind == "image" and not image:
            raise MarkdownTemplateError(f"图片模板缺少 image：{file}")
        if kind == "media" and not media:
            raise MarkdownTemplateError(f"媒体模板缺少 media：{file}")
        if kind != "markdown" and actions:
            raise MarkdownTemplateError(f"基础消息模板不能声明 actions：{file}")
        return cls(
            path=file,
            text=text,
            body=body,
            actions=actions,
            fallback_navigation=fallback_navigation,
            kind=kind,
            image=image,
            media=media,
            media_kind=media_kind,
            media_name=media_name,
        )

    @property
    def _body_line(self) -> int:
        return 1 + self.text.count("\n", 0, len(self.text) - len(self.body))

    @cached_property
    def _nodes(self) -> list[str | _Tag]:
        return _parse(self.body, (self.path.resolve(),), first_line=self._body_line)

    def validate_syntax(self) -> None:
        """检查模板语法，无需提供展示字段。"""
        _ = self._nodes

    def render(self, values: Mapping[str, Any] | None = None) -> str:
        if values is None:
            values = {}
        elif not isinstance(values, Mapping):
            raise MarkdownTemplateError("模板数据必须是映射")
        return _render(self._nodes, values)

    def _render_field(self, value: str, values: Mapping[str, Any]) -> str:
        return _render(_parse(value, (self.path.resolve(),)), values).strip()

    def render_text(self, values: Mapping[str, Any] | None = None) -> str:
        return self.render(values)

    def render_image(self, values: Mapping[str, Any] | None = None) -> tuple[str, str]:
        values = values or {}
        return self._render_field(self.image, values), self.render_text(values)

    def render_media(
        self, values: Mapping[str, Any] | None = None
    ) -> tuple[str, str, str, str]:
        values = values or {}
        return (
            self._render_field(self.media, values),
            self.media_kind,
            self._render_field(self.media_name, values),
            self.render_text(values),
        )

    def render_message(
        self,
        values: Mapping[str, Any] | None = None,
        *,
        sources: Mapping[str, tuple[SendAction, ...]] | None = None,
        calls: Mapping[str, ActionCall] | None = None,
        use_exit_fallback: bool = False,
    ) -> RawImage | RawMedia | RawText | RenderedTemplate:
        """按模板的发送类型构造公共消息。"""
        if self.kind == "markdown":
            markdown, actions = self.render_document(
                values, sources=sources, calls=calls, use_exit_fallback=use_exit_fallback,
            )
            return RenderedTemplate(markdown, actions)
        if calls or (sources and any(sources.values())):
            raise MarkdownTemplateError(f"基础消息模板不接受动作：{self.path}")
        if self.kind == "text":
            return RawText(self.render_text(values))
        if self.kind == "image":
            image, caption = self.render_image(values)
            if not image:
                raise MarkdownTemplateError(f"图片路径为空：{self.path}")
            return RawImage(Path(image), caption)
        source, kind, name, caption = self.render_media(values)
        if not source:
            raise MarkdownTemplateError(f"媒体来源为空：{self.path}")
        return RawMedia(Path(source), kind, name, caption)

    def render_document(
        self,
        values: Mapping[str, Any] | None = None,
        *,
        sources: Mapping[str, tuple[SendAction, ...]] | None = None,
        calls: Mapping[str, ActionCall] | None = None,
        use_exit_fallback: bool = False,
    ) -> tuple[str, tuple[SendAction, ...]]:
        """渲染正文，并按模板声明组装动作与按钮。"""

        if values is None:
            values = {}
        elif not isinstance(values, Mapping):
            raise MarkdownTemplateError("模板数据必须是映射")
        if self.kind != "markdown":
            if self.actions:
                raise MarkdownTemplateError(f"基础消息模板不能声明 actions：{self.path.name}")
            return _render(self._nodes, values), ()
        actions = self._select_actions(values, sources or {}, calls or {}, use_exit_fallback)
        return _render(self._nodes, values), actions

    def _select_actions(
        self,
        values: Mapping[str, Any],
        sources: Mapping[str, tuple[SendAction, ...]],
        calls: Mapping[str, ActionCall],
        use_exit_fallback: bool,
    ) -> tuple[SendAction, ...]:
        # 先解析上下文动作，备用导航取决于实际生成的动作。
        context_actions = {
            index: self._render_action(action, values, sources, calls)
            for index, action in enumerate(self.actions)
            if action.when == "always" and (action.call or action.source in {"actions", "values"})
        }
        has_context = any(context_actions.values())
        exits_visible = self.fallback_navigation == "auto" and (not use_exit_fallback or not has_context)

        selected: list[SendAction] = []
        for index, action in enumerate(self.actions):
            if action.when == "exits" and not exits_visible:
                continue
            if action.when == "no_actions" and has_context:
                continue
            if action.when == "has_actions" and not has_context:
                continue
            if index in context_actions:
                selected.extend(context_actions[index])
            else:
                selected.extend(self._render_action(action, values, sources, calls))
        return tuple(selected)

    def _render_action(
        self,
        action: TemplateAction,
        values: Mapping[str, Any],
        sources: Mapping[str, tuple[SendAction, ...]],
        calls: Mapping[str, ActionCall],
    ) -> tuple[SendAction, ...]:
        if action.source in {"binding", "actions"}:
            return sources.get(action.source, ())
        if action.condition and not all(
            bool(_lookup(values, _Tag("", key, [], f"模板动作 {action.id}")))
            for key in action.condition.split()
        ):
            return ()
        if action.unless and any(
            bool(_lookup(values, _Tag("", key, [], f"模板动作 {action.id}")))
            for key in action.unless.split()
        ):
            return ()
        if action.source == "values":
            members = values.get(action.group)
            if members is not None:
                return _value_actions(members, action.group)
            if action.optional:
                return ()
            raise MarkdownTemplateError(f"模板动作 values 未提供：{action.group}")
        if action.call:
            call = calls.get(action.call)
            if call is None:
                if action.optional:
                    return ()
                raise MarkdownTemplateError(f"模板动作 call 未解析：{action.call}")
            label = self._render_field(action.label, values) or action.label
            return (SendAction(
                call.action_id,
                label,
                call.data,
                behavior=call.behavior,
                style=call.style,
                permission=call.permission,
                specified_user_ids=call.specified_user_ids,
                reply=call.reply,
            ),)
        command = self._render_field(action.command, values)
        if not command:
            raise MarkdownTemplateError(f"模板动作命令为空：{action.id}")
        label = self._render_field(action.label, values) or action.label
        return (SendAction(
            action.id,
            label,
            command,
            behavior=action.behavior,
            style=action.style,
        ),)


class PluginTemplates:
    """一个插件自己的回包模板目录，文件位于 <plugin_dir>/templates。

    模板按玩法域二级子目录收纳（如 `templates/查看与工具/查看/查看-失败.md`，
    对齐 `game/cmd` 的目录划分），这里在构造时全量扫描目录建「分支名 → 文件」
    索引。分支名只用文件名去 `.md` 后缀（`查看-失败.md` → `查看-失败`），父目录
    只作人工收纳、不参与匹配，因此各文件夹内的文件名不能重名。渲染按分支名查
    索引，查不到时返回一段带分支名的纯文本错误，而不是抛异常中断业务。
    """

    def __init__(self, plugin_dir: Path | str) -> None:
        self.directory = Path(plugin_dir).resolve() / "templates"
        self._index: dict[str, Path] = self._build_index()

    def _build_index(self) -> dict[str, Path]:
        index: dict[str, Path] = {}
        if not self.directory.is_dir():
            return index
        for path in self.directory.rglob("*.md"):
            branch = path.stem
            if branch in index:
                raise MarkdownTemplateError(f"分支名重复：{branch}（{path} 与 {index[branch]}）")
            index[branch] = path
        return index

    def path(self, branch: str) -> Path | None:
        return self._index.get(_name(branch))

    def load(self, branch: str) -> MarkdownTemplate:
        name = _name(branch)
        path = self._index.get(name)
        if path is None:
            return _missing_template(name)
        return MarkdownTemplate.load(path)

    def render_message(
        self,
        branch: str,
        values: Mapping[str, Any] | None = None,
        *,
        sources: Mapping[str, tuple[SendAction, ...]] | None = None,
        calls: Mapping[str, ActionCall] | None = None,
        use_exit_fallback: bool = False,
    ) -> RawImage | RawMedia | RawText | RenderedTemplate:
        return self.load(branch).render_message(
            values, sources=sources, calls=calls, use_exit_fallback=use_exit_fallback,
        )

    def validate_all(self) -> tuple[Path, ...]:
        """校验本插件的模板与片段，返回发布时需要复制的文件。"""
        paths = tuple(sorted(self.directory.rglob("*.md")))
        for path in paths:
            try:
                MarkdownTemplate.load(path).validate_syntax()
            except MarkdownTemplateError as exc:
                raise MarkdownTemplateError(f"{path}：{exc}") from exc
        return paths


__all__ = [
    "MarkdownTemplate",
    "MarkdownTemplateError",
    "PluginTemplates",
    "markdown_literal",
]
