"""稳定装配码：含功法、真意、武器的整套方案；只含稳定编号与品级，不含用户、范围和时间。

只支持当前形状（功法/真意/武器三类别），历史装配码不保留兼容层。
"""
import base64
import binascii
from collections.abc import Mapping, Sequence

from .contracts import AssemblyCodeError, Build

SECTIONS = ("功法", "真意", "武器")
WEAPON = "武器"
VERSION = 2
MAX_SLOTS = 64
MAX_CODE_LENGTH = 2048
_LIMITED_PREFIX = {"功法": "SK", "真意": "IN", WEAPON: "WP"}
# 六位数字编号占 1–999999。限定编号使用其后的取值区间，前缀由类别确定。
_LIMITED_BASE = 1_000_000


def _id_number(content_id: object, section: str) -> int:
    if isinstance(content_id, str) and len(content_id) == 6 and content_id.isascii():
        if content_id.isdigit() and int(content_id):
            return int(content_id)
        suffix = content_id[2:]
        if content_id.startswith(_LIMITED_PREFIX[section]) and suffix.isdigit() and int(suffix):
            return _LIMITED_BASE + int(suffix)
    raise AssemblyCodeError(f"{section}编号格式错误", reason="条目无效")


def _content_id(number: int, section: str) -> str:
    if number < _LIMITED_BASE:
        return f"{number:06d}"
    if _LIMITED_BASE < number < _LIMITED_BASE + 10_000:
        return f"{_LIMITED_PREFIX[section]}{number - _LIMITED_BASE:04d}"
    raise ValueError("content id")


def normalize(build: object) -> Build:
    if not isinstance(build, Mapping):
        raise AssemblyCodeError("方案必须是对象")
    if set(build) - {WEAPON} != set(SECTIONS) - {WEAPON}:
        raise AssemblyCodeError("方案须包含功法和真意,可选武器")
    result: Build = {}
    for section in SECTIONS:
        values = build.get(section, ())
        if not isinstance(values, (list, tuple)) or len(values) > MAX_SLOTS:
            raise AssemblyCodeError("装配槽位格式错误")
        if section == WEAPON and len(values) > 1:
            raise AssemblyCodeError("武器槽位最多一个")
        rows = []
        for entry in values:
            if entry is None:
                rows.append(None)
                continue
            if not isinstance(entry, Mapping):
                raise AssemblyCodeError("装配条目必须是对象")
            if section == WEAPON:
                if set(entry) != {"编号"}:
                    raise AssemblyCodeError("武器条目必须只有编号")
                _id_number(entry["编号"], section)
                rows.append({"编号": entry["编号"]})
                continue
            if set(entry) != {"编号", "品级"}:
                raise AssemblyCodeError("装配条目必须只有编号和品级")
            content_id = entry["编号"]
            _id_number(content_id, section)
            grade = entry["品级"]
            if (
                not isinstance(grade, str)
                or len(grade) != 2
                or not grade.isascii()
                or not grade.isdigit()
                or int(grade) == 0
            ):
                raise AssemblyCodeError("装配品级必须是两位编号")
            rows.append({"编号": content_id, "品级": grade})
        while rows and rows[-1] is None:
            rows.pop()
        result[section] = tuple(rows)
    return result


def _put(value: int, output: bytearray) -> None:
    while value >= 128:
        output.append((value & 127) | 128)
        value >>= 7
    output.append(value)


def encode(build: Mapping[str, Sequence[Mapping[str, str] | None]]) -> str:
    normalized = normalize(build)
    raw = bytearray([VERSION])
    for section in SECTIONS:
        entries = normalized[section]
        raw.append(len(entries))
        for entry in entries:
            _put(0 if entry is None else _id_number(entry["编号"], section), raw)
            if entry is not None and section != WEAPON:
                raw.append(int(entry["品级"]))
    raw.extend(binascii.crc_hqx(raw, 0xFFFF).to_bytes(2, "big"))
    return "ZP1." + base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _raw(text: str) -> bytes:
    """解出正文并校验长度与 CRC；任何结构问题都归为"损坏"。"""
    try:
        token = text[4:]
        raw = base64.b64decode(token + "=" * (-len(token) % 4), altchars=b"-_", validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AssemblyCodeError("装配码格式错误或损坏,请重新复制") from exc
    if len(raw) < 5 or binascii.crc_hqx(raw[:-2], 0xFFFF) != int.from_bytes(raw[-2:], "big"):
        raise AssemblyCodeError("装配码格式错误或损坏,请重新复制")
    return raw


def decode(value: str) -> Build:
    if not isinstance(value, str) or len(value) > MAX_CODE_LENGTH:
        raise AssemblyCodeError("装配码格式错误或过长")
    text = value.strip().rstrip("=")
    if not text.startswith("ZP1."):
        raise AssemblyCodeError("装配码版本不受支持,请重新导出", reason="版本不支持")
    raw = _raw(text)
    if raw[0] != VERSION:
        raise AssemblyCodeError("装配码版本不受支持,请重新导出", reason="版本不支持")
    try:
        position = 1
        result: Build = {}
        for section in SECTIONS:
            count = raw[position]
            position += 1
            if count > MAX_SLOTS:
                raise ValueError("count")
            entries = []
            for _ in range(count):
                number = 0
                for shift in (0, 7, 14):
                    part = raw[position]
                    position += 1
                    number |= (part & 127) << shift
                    if not part & 128:
                        break
                else:
                    raise ValueError("integer")
                if number == 0:
                    entries.append(None)
                elif section == WEAPON:
                    entries.append({"编号": _content_id(number, section)})
                else:
                    grade = f"{raw[position]:02d}"
                    position += 1
                    entries.append({"编号": _content_id(number, section), "品级": grade})
            result[section] = entries
        if position != len(raw) - 2:
            raise ValueError("length")
        normalized = normalize(result)
        if encode(normalized) != text:
            raise ValueError("noncanonical")
        return normalized
    except (ValueError, IndexError, OverflowError, AssemblyCodeError) as exc:
        raise AssemblyCodeError("装配码格式错误或损坏,请重新复制") from exc


__all__ = [
    "AssemblyCodeError",
    "SECTIONS",
    "WEAPON",
    "decode",
    "encode",
    "normalize",
]
