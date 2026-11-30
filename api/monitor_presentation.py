"""平台流水的 Markdown 和图片投影。"""

from __future__ import annotations

import html
import re
from pathlib import Path
from urllib.parse import quote, urlsplit

from launch.monitor import MonitorRecord
from launch.paths import current_static_dir, public_url, static_url

# Consume escaped opening punctuation before trying a link, and allow escapes in labels.
_LINK = re.compile(
    r"\\[^\n]|(!?)\[((?:\\[^\n]|[^\]\\\n])+)\]\((<[^<>\s]+>|[^<>)\s]+)\)"
)
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_LIST_ITEM = re.compile(r"^( *)(?:[-*+]|([0-9]{1,9})\.) (.+)$")
_QUOTE = re.compile(r"^ *> ?(.*)$")
_HARD_BREAK = re.compile(r" {2,}$|(?<!\\)(?:\\\\)*\\$")
_ESCAPE = re.compile(r"\\([\\`*{}\[\]()#+\-.!_>~|])")
_INLINE_TEXT = re.compile(
    _ESCAPE.pattern + r"|\*\*((?:\\[^\n]|[^*\\\n])+)\*\*"
)
_MAX_IMAGE_BYTES = 10 * 1024 * 1024


def safe_url(value: str, *, image: bool = False) -> str:
    if not value or "\\" in value or any(ord(char) < 33 for char in value):
        return ""
    if image:
        canonical = public_url("static") + "/"
        if value.startswith(canonical):
            value = "/static/" + value.removeprefix(canonical)
        return value if value.startswith("/static/") else ""
    if value.startswith("/") and not value.startswith("//"):
        return value
    try:
        parsed = urlsplit(value)
    except ValueError:
        return ""
    return value if parsed.scheme in {"http", "https"} and parsed.netloc else ""


def _inline(value: str, command_ids: frozenset[str]) -> str:
    def text(part: str) -> str:
        def render_token(token: re.Match[str]) -> str:
            escaped_char, bold = token.groups()
            if escaped_char is not None:
                return html.escape(escaped_char)
            return f"<strong>{html.escape(_ESCAPE.sub(r'\1', bold))}</strong>"

        chunks = []
        cursor = 0
        for token in _INLINE_TEXT.finditer(part):
            chunks.append(html.escape(part[cursor:token.start()]))
            chunks.append(render_token(token))
            cursor = token.end()
        chunks.append(html.escape(part[cursor:]))
        return "".join(chunks)

    chunks = []
    cursor = 0
    for token in _LINK.finditer(value):
        image, name, target = token.groups()
        if target is None:
            continue
        chunks.append(text(value[cursor:token.start()]))
        label = text(name)
        if target.startswith("<"):
            target = target[1:-1]
        action_id = target.removeprefix("webcmd://")
        if target.startswith("webcmd://") and action_id in command_ids and not image:
            chunks.append(
                f'<button type="button" data-action-id="{html.escape(action_id)}">{label}</button>'
            )
        elif source := safe_url(target, image=bool(image)):
            url = html.escape(source)
            if image:
                alt = html.escape(_ESCAPE.sub(r"\1", name))
                chunks.append(f'<img loading="lazy" src="{url}" alt="{alt}">')
            else:
                chunks.append(f'<a href="{url}" rel="noopener noreferrer" target="_blank">{label}</a>')
        else:
            chunks.append(label)
        cursor = token.end()
    chunks.append(text(value[cursor:]))
    return "".join(chunks)


def _blocks(lines: list[str], command_ids: frozenset[str], *, depth: int = 0) -> str:
    if depth >= 8:
        return "".join(f"<p>{_inline(line.strip(), command_ids)}</p>" for line in lines if line.strip())
    nodes = []
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if _QUOTE.match(lines[index]):
            quote_lines = []
            while index < len(lines) and (match := _QUOTE.match(lines[index])):
                quote_lines.append(match[1])
                index += 1
            nodes.append(f"<blockquote>{_blocks(quote_lines, command_ids, depth=depth + 1)}</blockquote>")
            continue
        if match := _LIST_ITEM.match(lines[index]):
            indent, number, _ = match.groups()
            ordered = number is not None
            tag = "ol" if ordered else "ul"
            expected = int(number) if ordered else 1
            start = f' start="{expected}"' if ordered and expected != 1 else ""
            items = []
            while index < len(lines) and (item := _LIST_ITEM.match(lines[index])):
                item_indent, number, label = item.groups()
                if item_indent != indent or (number is not None) != ordered:
                    break
                value = ""
                if ordered:
                    actual = int(number)
                    if actual != expected:
                        value = f' value="{actual}"'
                    expected = actual + 1
                index += 1
                children = []
                while index < len(lines) and lines[index].startswith(indent + "  ") and lines[index].strip():
                    children.append(lines[index][len(indent) + 2:])
                    index += 1
                nested = _blocks(children, command_ids, depth=depth + 1)
                items.append(f"<li{value}>{_inline(label, command_ids)}{nested}</li>")
            nodes.append(f"<{tag}{start}>{''.join(items)}</{tag}>")
            continue
        if match := _HEADING.match(line):
            tag = f"h{min(len(match[1]) + 2, 6)}"
            nodes.append(f"<{tag}>{_inline(match[2], command_ids)}</{tag}>")
        elif line:
            parts = []
            while _HARD_BREAK.search(lines[index]) and index + 1 < len(lines):
                following = lines[index + 1]
                if (
                    not following.strip()
                    or _QUOTE.match(following)
                    or _LIST_ITEM.match(following)
                    or _HEADING.match(following.strip())
                ):
                    break
                current = lines[index].rstrip(" ")
                if current == lines[index]:
                    current = current[:-1]
                parts.append(_inline(current.strip(), command_ids))
                index += 1
            parts.append(_inline(lines[index].strip(), command_ids))
            nodes.append(f"<p>{'<br>'.join(parts)}</p>")
        index += 1
    return "".join(nodes)


def markdown_html(record: MonitorRecord, command_ids: frozenset[str]) -> str:
    if record.message_type != "markdown":
        return ""
    return _blocks(record.content.splitlines(), command_ids)


def image_type(value: object) -> str:
    if not isinstance(value, bytes) or len(value) > _MAX_IMAGE_BYTES:
        return ""
    if value.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if value.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if value.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if value.startswith(b"RIFF") and value[8:12] == b"WEBP":
        return "image/webp"
    return ""


def image_url(record: MonitorRecord) -> str:
    image = record.image
    if image_type(image):
        return f"/admin/console/media/{record.flow_id}"
    if isinstance(image, Path):
        try:
            relative = image.resolve().relative_to(current_static_dir().resolve())
        except (OSError, ValueError):
            return ""
        return static_url(*(quote(part, safe="") for part in relative.parts))
    return safe_url(image, image=True) if isinstance(image, str) else ""
