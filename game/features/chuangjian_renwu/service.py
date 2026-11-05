"""创建人物流程编排。"""

from __future__ import annotations

import random
import re
from collections.abc import Mapping, Sequence

from game.core.character import (
    CharacterAlreadyExistsError,
    CharacterCreateCommand,
    CharacterInputError,
    CharacterService,
)
from game.core.data import JsonDataError, JsonDataService
from game.core.world import LocationQuery, WorldService

from .contracts import (
    CharacterExistsError,
    CreateCharacterFormatError,
    CreateCharacterRequest,
    CreateCharacterResult,
    InvalidCreateCharacterError,
)


class CreateCharacterFeature:
    """解析出生地并把创建请求交给角色核心服务。"""

    def __init__(
        self,
        data: JsonDataService,
        world: WorldService,
        character: CharacterService,
    ) -> None:
        self._data = data
        self._world = world
        self._character = character
        self._birthplace = ""
        self._grade_names: dict[str, str] = {}
        self._gender_values: tuple[str, ...] = ()
        self._name_rule: Mapping[str, object] = {}
        self._name_suffixes: tuple[str, ...] = ()
        self._random = random.SystemRandom()

    def initialize(self) -> str:
        role_rule = self._data.dataset("角色规则").get("人物")
        if not isinstance(role_rule, Mapping):
            raise JsonDataError("角色规则缺少人物.json")
        creation = role_rule.get("创建")
        if not isinstance(creation, Mapping):
            raise JsonDataError("人物.json 缺少创建规则")
        gender_rule = self._data.dataset("角色定义").get("性别")
        if not isinstance(gender_rule, Mapping):
            raise JsonDataError("角色定义缺少性别.json")
        self._gender_values = tuple(
            str(value).strip()
            for value in gender_rule.get("取值") or ()
            if str(value).strip()
        )
        if not self._gender_values:
            raise JsonDataError("性别取值不能为空")
        name_rule = creation.get("姓名")
        if not isinstance(name_rule, Mapping):
            raise JsonDataError("人物.json.创建缺少姓名规则")
        self._name_rule = name_rule
        self._name_suffixes = tuple(
            str(value).strip()
            for value in name_rule.get("重名后缀") or ()
            if str(value).strip()
        )
        if not self._name_suffixes:
            raise JsonDataError("姓名重名后缀不能为空")
        source = creation.get("初始出生地")
        if not isinstance(source, Mapping):
            raise JsonDataError("人物.json.创建缺少初始出生地")
        section = str(source.get("数据集") or "").strip()
        entity_id = str(source.get("实体") or "").strip()
        field = str(source.get("字段") or "").strip()
        entity = self._data.entity(section, entity_id)
        birthplace = str(entity.get(field) or "").strip()
        if not birthplace:
            raise JsonDataError("人物初始出生地引用没有得到地点名")
        self._world.locate(LocationQuery(location_name=birthplace))
        self._birthplace = birthplace
        grades = self._data.dataset("基础定义").get("品级")
        if not isinstance(grades, Sequence) or isinstance(grades, (str, bytes)):
            raise JsonDataError("基础定义缺少品级.json")
        self._grade_names = {
            str(item.get("编号") or "").strip(): str(item.get("名称") or "").strip()
            for item in grades
            if isinstance(item, Mapping)
        }
        return birthplace

    async def create_from_text(
        self,
        game_user_id: str,
        request_id: str,
        raw_message: str,
        *,
        default_name: str = "",
    ) -> CreateCharacterResult:
        """解析创建人物根命令；昵称只在姓名缺省时使用。"""

        parts = str(raw_message or "").split()
        if not parts:
            raise CreateCharacterFormatError("创建人物写法")
        name = ""
        gender = ""
        race = ""
        if len(parts) == 1:
            if parts[0] not in (*self._gender_values, "随机"):
                raise CreateCharacterFormatError("创建人物写法")
            gender = parts[0]
        elif len(parts) == 2:
            if parts[1] in (*self._gender_values, "随机"):
                name, gender = parts[0], parts[1]
            elif parts[0] in (*self._gender_values, "随机"):
                gender, race = parts[0], parts[1]
            else:
                raise CreateCharacterFormatError("创建人物写法")
        elif len(parts) == 3:
            name, gender, race = parts
        else:
            raise CreateCharacterFormatError("创建人物写法")
        if gender == "随机":
            gender = self._random.choice(self._gender_values)
        if gender not in self._gender_values:
            raise InvalidCreateCharacterError("性别只能填写男、女或随机")
        if not name:
            name = self._clean_nickname(default_name)
            if not name:
                raise InvalidCreateCharacterError("无法读取昵称，请填写姓名")
            name = await self._unique_default_name(name)
        return await self.create(
            CreateCharacterRequest(
                game_user_id=game_user_id,
                request_id=request_id,
                name=name,
                gender=gender,
                race=race,
            )
        )

    def _clean_nickname(self, raw: str) -> str:
        maximum = int(self._name_rule.get("最长长度") or 12)
        value = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", str(raw or ""))
        value = value[:maximum]
        if len(value) < 2:
            return ""
        return value

    async def _unique_default_name(self, base: str) -> str:
        maximum = int(self._name_rule.get("最长长度") or 12)
        candidate = base[:maximum]
        if await self._character.find_by_name(candidate) is None:
            return candidate
        for suffix in self._name_suffixes:
            tail = "·" + suffix
            prefix = base[: max(1, maximum - len(tail))]
            candidate = prefix + tail
            if len(candidate) < 2:
                continue
            if await self._character.find_by_name(candidate) is None:
                return candidate
        serial = 2
        while serial < 10000:
            tail = f"·{serial }"
            prefix = base[: max(1, maximum - len(tail))]
            candidate = prefix + tail
            if await self._character.find_by_name(candidate) is None:
                return candidate
            serial += 1
        raise InvalidCreateCharacterError("姓名后缀已经用尽")

    async def create(self, request: CreateCharacterRequest) -> CreateCharacterResult:
        if not self._birthplace:
            raise RuntimeError("创建人物玩法微服务尚未初始化")
        location = self._world.locate(LocationQuery(location_name=self._birthplace))
        try:
            created = await self._character.create(
                CharacterCreateCommand(
                    game_user_id=request.game_user_id,
                    request_id=request.request_id,
                    name=request.name,
                    gender=request.gender,
                    birth_xy=location.xy,
                    race=request.race,
                )
            )
        except CharacterInputError as exc:
            raise InvalidCreateCharacterError(str(exc)) from exc
        except CharacterAlreadyExistsError as exc:
            raise CharacterExistsError(str(exc)) from exc
        item_names = tuple(
            (
                str(self._data.entity(dataset, item_id).get("名称") or item_id),
                self._grade_names.get(grade, grade),
                quantity,
            )
            for dataset, item_id, grade, quantity in created.initial_items
        )
        return CreateCharacterResult(
            game_user_id=created.game_user_id,
            name=created.name,
            gender=created.gender,
            realm_id=created.realm_id,
            realm_name=created.realm_name,
            location_name=location.location_name,
            xy=location.xy,
            region=location.region,
            terrain=location.terrain,
            altitude=location.altitude,
            initial_items=item_names,
            replayed=created.replayed,
            race=created.race,
            altitude_unit=self._world.altitude_unit,
        )


__all__ = ["CreateCharacterFeature"]
