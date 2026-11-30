"""购买命令的物品与数量输入。"""

from collections.abc import Sequence
from dataclasses import dataclass

from plugins.xiuxian.game.item_reference import ItemRefError, parse_item_ref


def _split_quantity(parts: Sequence[str]) -> tuple[list[str], int]:
    """末尾的纯数字当数量；不写就是 1。"""

    words = [one for one in parts if one]
    if len(words) > 1 and words[-1].isdecimal():
        return words[:-1], int(words[-1])
    return words, 1


@dataclass(frozen=True)
class ParsedItem:
    item: str
    grade: str
    quantity: int


def parse_item_and_grade(parts: Sequence[str]) -> ParsedItem:
    """解成 (物品, 品级, 数量)。

    只接受 `<品级><物品> [数量]`；品级可以没有（物品名本身不写品级时）。
    """

    words, quantity = _split_quantity(parts)
    if len(words) != 1:
        raise ItemRefError("格式:<品级><物品> [数量],例:玄品枯海锁元 3")
    ref = parse_item_ref(words[0])
    return ParsedItem(ref.item, ref.grade, quantity)
