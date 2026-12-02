"""稳定装配码：含功法、真意、武器的整套方案；只含稳定编号与品级，不含用户、范围和时间。

版本：
- v1：只有功法、真意两个类别（历史装配码）。
- v2：功法、真意、武器三个类别；武器是尾部可选 section（缺省即不含武器，保持 roundtrip 键集合不变）。
"""
import base64
import binascii
from collections.abc import Mapping, Sequence

from .contracts import AssemblyCodeError, Build

SECTIONS = ("功法", "真意", "武器")
#: 有品级的修行类别；武器走器阶、没有品级。
CARD_SECTIONS = ("功法", "真意")
WEAPON = "武器"
#: v1 装配码里的类别（没有武器）。
LEGACY_SECTIONS = ("功法", "真意")
VERSION = 2
MAX_SLOTS = 64
MAX_CODE_LENGTH = 2048


def _validate_id(content_id: object, label: str) -> str:
    if (
        not isinstance(content_id, str)
        or len(content_id) != 6
        or not content_id.isascii()
        or not content_id.isdigit()
        or int(content_id) == 0
    ):
        raise AssemblyCodeError(f"{label }必须是六位数字")
    return content_id


def normalize(build: object) -> Build:
    if not isinstance(build, Mapping):
        raise AssemblyCodeError("方案必须是对象")
    if not {"功法", "真意"} <= set(build):
        raise AssemblyCodeError("方案必须包含功法和真意")
    result: Build = {}
    for section in SECTIONS:
        if section not in build:
            continue
        values = build[section]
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
                rows.append({"编号": _validate_id(entry["编号"], "武器编号")})
                continue
            if set(entry) != {"编号", "品级"}:
                raise AssemblyCodeError("装配条目必须只有编号和品级")
            content_id = _validate_id(entry["编号"], "装配编号")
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


def _frame_card(output: bytearray, entries: Sequence) -> None:
    output.append(len(entries))
    for entry in entries:
        _put(0 if entry is None else int(entry["编号"]), output)
        if entry is not None:
            output.append(int(entry["品级"]))


def _frame_weapon(output: bytearray, entries: Sequence) -> None:
    output.append(len(entries))
    for entry in entries:
        _put(0 if entry is None else int(entry["编号"]), output)


def encode(build: Mapping[str, Sequence[Mapping[str, str] | None]]) -> str:
    normalized = normalize(build)
    raw = bytearray([VERSION])
    for section in CARD_SECTIONS:
        _frame_card(raw, normalized.get(section, ()))
    if WEAPON in normalized:
        _frame_weapon(raw, normalized[WEAPON])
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


def _decode_cards(raw: bytes, position: int) -> tuple[int, Build]:
    """读功法 + 真意两个有品级类别；返回 (新 position, 部分结果)。"""
    result: Build = {}
    for section in CARD_SECTIONS:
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
                continue
            grade = f"{raw[position]:02d}"
            position += 1
            entries.append({"编号": f"{number:06d}", "品级": grade})
        result[section] = entries
    return position, result


def _decode_weapon(raw: bytes, position: int) -> tuple[int, list]:
    """读尾部武器类别（无品级）；返回 (新 position, 武器条目)。"""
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
        else:
            entries.append({"编号": f"{number:06d}"})
    return position, entries


def decode(value: str) -> Build:
    if not isinstance(value, str) or len(value) > MAX_CODE_LENGTH:
        raise AssemblyCodeError("装配码格式错误或过长")
    text = value.strip().rstrip("=")
    if not text.startswith("ZP1."):
        raise AssemblyCodeError("装配码版本不受支持,请重新导出", reason="版本不支持")
    raw = _raw(text)
    version = raw[0]
    if version not in {1, VERSION}:
        raise AssemblyCodeError("装配码版本不受支持,请重新导出", reason="版本不支持")
    try:
        position, result = _decode_cards(raw, 1)
        if position < len(raw) - 2:
            position, result[WEAPON] = _decode_weapon(raw, position)
        if position != len(raw) - 2:
            raise ValueError("length")
        normalized = normalize(result)
        canonical_raw = bytearray([version])
        for section in CARD_SECTIONS:
            _frame_card(canonical_raw, normalized.get(section, ()))
        if WEAPON in normalized:
            _frame_weapon(canonical_raw, normalized[WEAPON])
        canonical_raw.extend(binascii.crc_hqx(canonical_raw, 0xFFFF).to_bytes(2, "big"))
        canonical = "ZP1." + base64.urlsafe_b64encode(canonical_raw).decode("ascii").rstrip("=")
        if canonical != text:
            raise ValueError("noncanonical")
        return normalized
    except (ValueError, IndexError, OverflowError, AssemblyCodeError) as exc:
        raise AssemblyCodeError("装配码格式错误或损坏,请重新复制") from exc


__all__ = [
    "AssemblyCodeError",
    "CARD_SECTIONS",
    "SECTIONS",
    "WEAPON",
    "decode",
    "encode",
    "normalize",
]
