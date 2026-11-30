"""DNA：12 位 = 6 组。G1~G5 是血脉匹配的维度，G6 是手动位（奇偶记性别）。

孩子的 DNA 逐组各按自己的算法算：五组各自有规律 + 部分随机，且必须保持每组 0~99 均匀。
实测（每组各 20 万次）：均值 49.5，标准差 28.7~29.1（均匀分布的理论值是 28.87）。

G6 的奇偶映射到 data/角色/定义/性别.json 里显式写出的「奇偶」两项，不按「取值」位次推断。
本模块不自己找数据路径；性别定义由持有数据服务的调用方注入（见 configure_sexes）。
"""

from __future__ import annotations

import random

from .gender import GenderDefinition
from .rules import GROUPS, format_dna, parse_dna

#: 每组的上限（0~99）。
GROUP_MAX = 100

#: 单组扰动的幅度上限。
WOBBLE = 3

#: 性别定义（含 G6 奇偶映射）；由数据层注入，不在代码里硬写。
_GENDERS: GenderDefinition | None = None


def configure_sexes(definition: GenderDefinition) -> GenderDefinition:
    """注入数据里的性别定义：取值、父方/母方与 G6 奇偶映射。

    由持有 JsonDataService 的调用方在初始化时调用；DNA 模块不自己发明数据路径。
    """

    global _GENDERS
    _GENDERS = definition
    return definition


def _resolve_genders(definition: GenderDefinition | None) -> GenderDefinition:
    if definition is not None:
        return definition
    if _GENDERS is None:
        raise ValueError("DNA 性别定义尚未由数据配置")
    return _GENDERS


def _one(randomizer: random.Random) -> int:
    return randomizer.randrange(GROUP_MAX)


def _cross(a: int, b: int, flip: bool, randomizer: random.Random) -> int:
    """交叉取位：父十+母个，或母十+父个；再给个位一点扰动。"""

    a_ten, a_one = divmod(a, 10)
    b_ten, b_one = divmod(b, 10)
    left, right = (a_ten, b_one) if not flip else (b_ten, a_one)
    value = left * 10 + right
    if randomizer.random() < 0.15:
        value += randomizer.randint(-WOBBLE, WOBBLE)
    return value % GROUP_MAX


def _merge_g1(father: int, mother: int, randomizer: random.Random) -> int:
    """十位加十位、个位加个位；10% 概率再抖 ±3。"""

    f_ten, f_one = divmod(father, 10)
    m_ten, m_one = divmod(mother, 10)
    value = ((f_ten + m_ten) % 10) * 10 + ((f_one + m_one) % 10)
    if randomizer.random() < 0.10:
        value += randomizer.randint(-WOBBLE, WOBBLE)
    return value % GROUP_MAX


def _merge_g3(father: int, mother: int, randomizer: random.Random) -> int:
    """差的个位当十位、和的个位当个位；8% 概率翻个位。"""

    value = (abs(father - mother) % 10) * 10 + ((father + mother) % 10)
    if randomizer.random() < 0.08:
        value += randomizer.choice((-1, 1))
    return value % GROUP_MAX


def _merge_g4(father: int, mother: int, randomizer: random.Random) -> int:
    """相乘取后两位，再加 0~9。"""

    return (father * mother + randomizer.randrange(10)) % GROUP_MAX


def breed(
    father: str,
    mother: str,
    gender: str,
    randomizer: random.Random | None = None,
    *,
    genders: GenderDefinition | None = None,
) -> str:
    """父母各出 12 位，逐组算一个新 DNA；G6 不参与算式，记新生儿自己的性别。"""

    rng = randomizer or random.SystemRandom()
    f = parse_dna(father)
    m = parse_dna(mother)
    child = [
        _merge_g1(f[0], m[0], rng),
        _cross(f[1], m[1], rng.random() < 0.5, rng),
        _merge_g3(f[2], m[2], rng),
        _merge_g4(f[3], m[3], rng),
        _cross(f[4], m[4], False, rng),
        _gender_slot(gender, rng, genders),
    ]
    return format_dna(child)


def gender_of_dna(
    dna: str, genders: GenderDefinition | None = None
) -> str:
    """DNA 的 G6 奇偶按数据里的显式映射决定性别。"""

    groups = parse_dna(dna)
    return _resolve_genders(genders).by_parity(groups[-1])


def dna_matches_gender(
    dna: str, gender: str, genders: GenderDefinition | None = None
) -> bool:
    """DNA 是否与指定性别一致。"""

    return gender_of_dna(dna, genders) == str(gender or "").strip()


def _gender_slot(
    gender: str,
    randomizer: random.Random,
    genders: GenderDefinition | None = None,
) -> int:
    """G6 手动位：按显式奇偶映射取奇/偶；性别必须先确定。"""

    odd = _resolve_genders(genders).uses_odd_slot(gender)
    value = randomizer.randrange(GROUP_MAX)
    if (value % 2 == 1) != odd:
        value += 1
    return value % GROUP_MAX


def random_dna(
    gender: str,
    randomizer: random.Random | None = None,
    *,
    genders: GenderDefinition | None = None,
) -> str:
    """实例化随机：6 组各自 0~99，G6 按性别取奇/偶。"""

    rng = randomizer or random.SystemRandom()
    groups = [_one(rng) for _ in range(GROUPS - 1)]
    groups.append(_gender_slot(gender, rng, genders))
    return format_dna(groups)
