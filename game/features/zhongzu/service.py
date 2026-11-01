"""从角色核心的种族登记表派生种族图鉴。"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from game.core.character import CharacterService
from game.core.combat import CombatService
from game.core.data import JsonDataError, JsonDataService

from .contracts import RaceEntry, RaceLineage, RaceOverview, ZhongzuCopy

#: 展示数据集三节的键，缺一个或多一个都拒绝启动（与其它展示数据集同一套做法）。
COPY_SECTIONS: tuple[tuple[str, set[str]], ...] = (
    ("总览", {"标题", "引言", "页码", "提示"}),
    ("详情", {"标题", "基础", "编号", "档次", "寿元", "天生规则", "本相代价", "规则分隔"}),
    ("错误", {"未找到", "未找到标题", "页码有误"}),
)

#: 风味句按**族系**取，种族名同名键是特例（人族用的就是这一手）。
FLAVOR_SECTION = "风味"


def _face(cards: Mapping[str, str], name: str, source: str) -> str:
    """一条天生规则的卡面：带 `{来源}` 的把方向填进去（方向由载体声明）。"""

    return cards.get(name, name).replace("{来源}", source)


def _flavor(copy: ZhongzuCopy, race: str, lineage: str) -> str:
    """风味句：先按种族名找特例，再退回族系。

    键写成 `f"{名}风味"` 是**故意的**：检查数据驱动.py 用 f-string 模板认动态键，
    纯占位符（`f"{lineage}"`）它认不出来，会被判成「没人读的文案」。
    """

    section = copy.text.get(FLAVOR_SECTION) or {}
    return str(section.get(f"{race}风味") or section.get(f"{lineage}风味") or "")


class ZhongzuFeature:
    """只编排角色核心已经查死的登记表与展示数据集里的文案，不算数值。"""

    def __init__(
        self, data: JsonDataService, character: CharacterService, combat: CombatService
    ) -> None:
        self._data = data
        self._character = character
        self._combat = combat
        self._overview: RaceOverview | None = None
        self._copy: ZhongzuCopy | None = None
        self._by_number: dict[str, RaceEntry] = {}
        self._by_name: dict[str, RaceEntry] = {}
        self._page_limit: int = 0

    def _load_cards(self) -> Mapping[str, str]:
        """规则层登记表的 `卡面`：本相/代价的文案只有这一处出处。"""

        rows = self._combat.rule_layer()
        return MappingProxyType({
            str(name): str((row or {}).get("卡面") or name)
            for name, row in rows.items()
        })

    def initialize(self) -> RaceOverview:
        if self._overview is not None:
            raise RuntimeError("种族图鉴玩法微服务已经初始化")
        if not self._character.status().initialized:
            raise RuntimeError("角色核心微服务必须先于种族图鉴玩法启动")
        self._copy = self._load_copy()
        paging = (self._data.dataset("种族分页") or {}).get("分页") or {}
        try:
            self._page_limit = int(paging.get("每页上限"))
        except (TypeError, ValueError) as exc:
            raise JsonDataError("种族.分页.每页上限必须是正整数") from exc
        if self._page_limit <= 0:
            raise JsonDataError("种族.分页.每页上限必须是正整数")
        cards = self._load_cards()
        races = self._character.races()
        grouped: dict[str, list[RaceEntry]] = {}
        for name, entry in races.items():
            used = tuple(
                (str(node.get("名称") or ""), str(node.get("来源") or ""))
                for node in entry.get("天生规则") or ()
                if isinstance(node, Mapping)
            )
            # 本相与代价由 `天生规则[]` 经规则层 `卡面` 合成——数据里不落库，就不会漂。
            faces = [_face(cards, name, source) for name, source in used]
            race = RaceEntry(
                number=str(entry.get("编号") or ""),
                name=name,
                lineage="",
                tiers=(),
                lifespan=float(str(entry.get("寿元系数") or 1.0)),
                benefits=tuple(faces[:-1]),
                cost=faces[-1] if faces else "",
                flavor=_flavor(self._copy, name, ""),
            )
            grouped.setdefault(race.lineage, []).append(race)
            self._by_number[race.number] = race
            self._by_name[race.name] = race
        # 一族系一页的时代过去了：现在按**固定条数**切页，页名就是该页的编号区间。
        all_entries = tuple(row for rows in grouped.values() for row in rows)
        ordered = tuple(sorted(all_entries, key=lambda row: row.number))
        size = self._page_limit
        pages = [ordered[i : i + size] for i in range(0, len(ordered), size)]
        lineages = tuple(
            RaceLineage(
                name=(rows[0].number + "–" + rows[-1].number) if len(rows) > 1 else rows[0].number,
                races=rows,
            )
            for rows in pages
        )
        overview = RaceOverview(total=len(races), lineages=lineages, tiers=())
        self._overview = overview
        return overview

    def _load_copy(self) -> ZhongzuCopy:
        raw = self._data.dataset("种族展示").get("文本")
        if not isinstance(raw, Mapping):
            raise JsonDataError("种族展示缺少文本.json")
        text = MappingProxyType(
            {
                str(section): MappingProxyType(
                    {
                        str(key): str(value).strip()
                        for key, value in values.items()
                        if isinstance(value, str) and value.strip()
                    }
                )
                for section, values in raw.items()
                if isinstance(values, Mapping)
            }
        )
        for section, keys in COPY_SECTIONS:
            if set(text.get(section, {})) != keys:
                raise JsonDataError(f"种族展示{section}字段不完整")
        return ZhongzuCopy(text)

    def copy(self) -> ZhongzuCopy:
        if self._copy is None:
            raise RuntimeError("种族图鉴玩法微服务尚未初始化")
        return self._copy

    def overview(self) -> RaceOverview:
        if self._overview is None:
            raise RuntimeError("种族图鉴玩法微服务尚未初始化")
        return self._overview

    def find(self, key: str) -> RaceEntry | None:
        """按编号或名字取一个种族；都不是登记过的键就返回空。"""

        text = str(key or "").strip()
        if text in self._by_number:
            return self._by_number[text]
        return self._by_name.get(text)


__all__ = ["ZhongzuFeature"]
