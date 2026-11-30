"""从角色核心的种族登记表派生种族图鉴。"""

from __future__ import annotations


from plugins.xiuxian.game.core.character import CharacterService
from plugins.xiuxian.game.core.data import JsonDataService

from .contracts import RaceEntry, RacePage, RaceOverview

class ZhongzuFeature:
    """基于角色核心登记表建立查询索引和分页。"""

    def __init__(self, data: JsonDataService, character: CharacterService) -> None:
        self._data = data
        self._character = character
        self._overview: RaceOverview | None = None
        self._by_number: dict[str, RaceEntry] = {}
        self._by_name: dict[str, RaceEntry] = {}
        self._page_limit: int = 0

    def initialize(self) -> RaceOverview:
        if self._overview is not None:
            raise RuntimeError("种族图鉴玩法微服务已经初始化")
        if not self._character.status().initialized:
            raise RuntimeError("角色核心微服务必须先于种族图鉴玩法启动")
        self._page_limit = self._data.page_limit()
        races = self._character.races()
        entries: list[RaceEntry] = []
        for name, entry in races.items():
            race = RaceEntry(
                number=str(entry.get("编号") or ""),
                name=name,
                lifespan=self._character.race_lifespan_factor(name),
            )
            entries.append(race)
            self._by_number[race.number] = race
            self._by_name[race.name] = race
        ordered = tuple(sorted(entries, key=lambda row: row.number))
        size = self._page_limit
        pages = [ordered[i : i + size] for i in range(0, len(ordered), size)]
        race_pages = tuple(RacePage(races=rows) for rows in pages)
        overview = RaceOverview(total=len(races), pages=race_pages)
        self._overview = overview
        return overview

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
