"""统一使用入口：只查档案、解析物品、转发端口。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace

from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    require_mapping,
    sequence,
    strict_text,
)
from plugins.xiuxian.game.core.item_catalog import ItemCatalogService, ItemNameAmbiguousError, ItemNotFoundError
from plugins.xiuxian.game.core.location import LocationService
from plugins.xiuxian.game.core.world import LocationQuery, WorldService

from plugins.xiuxian.game.features.presentation import parse_item_ref

from .failures import (
    AmbiguousItem, ExtraPosition, ExtraTarget, GradeMissing, InvalidGrade, InvalidSelection, InvalidSlot, InvalidTarget, MissingPosition, MissingTarget, NoLaw, NoMedicine, NoSlot, ResourceFull, UnsupportedCategory, UnknownItem, UseRequestConflict, UseSyntax, UseUnknown,
)
from .contracts import (
    UseChoiceError,
    UseEntry,
    UseError,
    UsePlan,
    UsePort,
    UseProfile,
    UseRedirect,
    UseRequest,
)

_MODES = {"执行", "重定向", "暂缓", "不可使用"}
_TARGETS = {"无", "人物或道侣"}
_POSITIONS = {"无", "人物修行槽", "武器孔"}


class UseGatewayFeature:
    """跨域使用路由；不拥有任何领域结算。"""

    def __init__(
        self,
        data: JsonDataService,
        items: ItemCatalogService,
        location: LocationService,
        world: WorldService,
        ports: Mapping[str, UsePort],
    ) -> None:
        self._data = data
        self._items = items
        self._location = location
        self._world = world
        self._ports = dict(ports)
        self._profiles: dict[str, dict[str, UseProfile]] = {}
        self._initialized = False

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("使用网关已经初始化")
        if not self._data.status().loaded:
            raise RuntimeError("JSON 数据微服务必须先于使用网关启动")
        if not self._items.status().initialized:
            raise RuntimeError("物品查询微服务必须先于使用网关启动")
        raw = self._data.dataset("使用规则")
        document = self._one_document(raw)
        rows = sequence(document.get("使用方式"), "使用规则.使用方式")
        grades = self._grade_values(document)
        profiles: dict[str, dict[str, UseProfile]] = {}
        for row in rows:
            value = require_mapping(row, "使用规则.使用方式[]")
            prefix = str(value.get("前缀") or "").strip()
            mode = str(value.get("方式") or "").strip()
            effect = str(value.get("效果") or "").strip()
            if len(prefix) != 2 or not prefix.isdecimal():
                raise JsonDataError(f"使用规则前缀必须是 2 位数字:{prefix }")
            group = profiles.setdefault(prefix, {})
            if effect in group:
                raise JsonDataError(f"使用规则效果重复:{prefix } {effect }")
            if mode not in _MODES:
                raise JsonDataError(f"使用规则方式不合法:{prefix } {mode }")
            if mode == "执行":
                profile = self._execute_profile(prefix, effect, value, grades)
            else:
                profile = self._redirect_profile(
                    prefix, effect, value, mode
                )
            if not effect and group:
                raise JsonDataError(f"使用规则同前缀必须用效果区分:{prefix }")
            if effect and "" in group:
                raise JsonDataError(f"使用规则同前缀不能用空效果混排:{prefix }")
            group[effect] = profile
        base = self._data.dataset("基础定义").get("编号")
        if not isinstance(base, Mapping):
            raise JsonDataError("基础定义缺少编号定义")
        expected = {
            str(row.get("前缀") or "").strip()
            for row in sequence(base.get("编号前缀"), "基础定义.编号前缀")
            if isinstance(row, Mapping)
        }
        missing = expected - set(profiles)
        extra = set(profiles) - expected
        if missing or extra:
            raise JsonDataError(
                "使用规则前缀与编号定义不一致:"
                f"缺 {sorted (missing )},多 {sorted (extra )}"
            )
        self._profiles = profiles
        self._initialized = True

    async def enter(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> UseEntry:
        """解析使用根命令，领域多实例选择转换为可执行候选。"""
        try:
            return await self._enter(game_user_id, request_id, raw_message)
        except UseChoiceError as exc:
            return UseEntry("branch", actions=exc.actions)

    async def _enter(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> UseEntry:
        parts = str(raw_message or "").split()
        if not parts:
            raise UseSyntax()
        if len(parts) > 3:
            raise UseSyntax()
        ref = parse_item_ref(parts[0])
        args = tuple(parts[1:])
        plan = await self.plan(
            UseRequest(
                game_user_id,
                request_id,
                ref.item,
                grade=ref.grade,
                treasure=ref.treasure,
                extra=ref.extra,
            )
        )
        if isinstance(plan, UseRedirect):
            return UseEntry("redirect", redirect=plan)
        options = plan.description.options
        target = ""
        position = 0
        if plan.profile.target != "无":
            first = args[0] if args else ""
            if first and any(option.target == first for option in options):
                target = first
                args = args[1:]
            elif first and not first.isdecimal():
                raise InvalidTarget(first)
            elif args or plan.profile.position == "无":
                target = plan.description.target_default
        if args:
            if plan.profile.position == "无":
                raise ExtraPosition()
            if len(args) != 1 or not args[0].isdecimal():
                raise InvalidSlot(args[0])
            try:
                position = int(args[0])
            except ValueError as exc:
                raise InvalidSlot(args[0]) from exc
        if not options:
            return UseEntry(
                "outcome",
                result=await self.execute(plan, target, position),
            )
        if plan.profile.target != "无" and plan.profile.position != "无":
            if not target:
                filtered = options
            else:
                filtered = tuple(
                    option for option in options if option.target == target
                )
            if not position:
                if len(filtered) == 1:
                    target = filtered[0].target
                    position = filtered[0].position
                else:
                    return UseEntry(
                        "branch",
                        commands=self._option_commands(
                            plan.description.display, filtered
                        ),
                    )
        elif plan.profile.position != "无":
            if not position:
                if len(options) == 1:
                    position = options[0].position
                else:
                    return UseEntry(
                        "branch",
                        commands=self._option_commands(
                            plan.description.display, options
                        ),
                    )
        elif plan.profile.target != "无":
            if not target:
                if len(options) == 1:
                    target = options[0].target
                else:
                    return UseEntry(
                        "branch",
                        commands=self._option_commands(
                            plan.description.display, options
                        ),
                    )
        return UseEntry(
            "outcome",
            result=await self.execute(plan, target, position),
        )

    def _option_commands(self, display: str, options: object) -> tuple[str, ...]:
        result = []
        for option in options:
            parts = [f"使用 {display }"]
            if option.target:
                parts.append(option.target)
            if option.position:
                parts.append(str(option.position))
            result.append(" ".join(parts))
        return tuple(result)

    async def plan(self, request: UseRequest) -> UsePlan | UseRedirect:
        self._require_initialized()
        try:
            detail = self._items.inspect_entity(request.item_id)
        except ItemNotFoundError as exc:
            raise UnknownItem(request.item_id) from exc
        except ItemNameAmbiguousError as exc:
            raise AmbiguousItem() from exc
        group = self._profiles.get(detail.item_id[:2])
        if not group:
            raise UnsupportedCategory(detail.name)
        profile = self._select_profile(group, detail)
        normalized = replace(request, item_id=detail.item_id, name=detail.name)
        if profile.mode != "执行":
            commands = list(profile.commands)
            if profile.location:
                current = await self._location.current(request.game_user_id)
                current_name = (
                    self._world.locate(LocationQuery(xy=current.xy)).location_name
                    if current.space_type == "地表" else ""
                )
                if current_name != profile.location:
                    commands.append(f"去 {profile.location}")
            return UseRedirect(profile.redirect_kind, tuple(commands))
        if profile.grade == "必填" and not normalized.grade.strip():
            raise GradeMissing()
        port = self._ports.get(profile.port)
        if port is None:
            raise UseUnknown()
        try:
            description = await port.describe(normalized)
        except UseError:
            raise
        except (ValueError, RuntimeError) as exc:
            raise UseUnknown() from exc
        return UsePlan(normalized, profile, description)

    async def execute(
        self, plan: UsePlan, target: str = "", position: int = 0
    ) -> object:
        self._require_initialized()
        profile = plan.profile
        if profile.mode != "执行":
            raise UseUnknown()
        selected_target = str(target or plan.request.target or "").strip()
        if profile.target == "无":
            if selected_target:
                raise ExtraTarget()
        else:
            if not selected_target:
                selected_target = plan.description.target_default
            if not selected_target:
                raise MissingTarget()
        selected_position = int(position or plan.request.position or 0)
        if profile.position == "无":
            if selected_position:
                raise ExtraPosition()
        else:
            if not selected_position:
                if plan.description.position_default:
                    selected_position = int(plan.description.position_default)
                else:
                    slots = {
                        option.position
                        for option in plan.description.options
                        if profile.target == "无" or option.target == selected_target
                    }
                    if len(slots) == 1:
                        selected_position = next(iter(slots))
            if not selected_position:
                raise MissingPosition()
        if plan.description.options:
            valid = any(
                option.target == (selected_target if profile.target != "无" else "")
                and option.position == selected_position
                for option in plan.description.options
            )
            if not valid:
                raise InvalidSelection()
        request = replace(
            plan.request,
            target=selected_target,
            position=selected_position,
        )
        port = self._ports.get(profile.port)
        if port is None:
            raise UseUnknown()
        try:
            result = await port.execute(request)
        except UseError:
            raise
        except (ValueError, RuntimeError) as exc:
            raise UseUnknown() from exc
        return result

    def _select_profile(
        self, group: Mapping[str, UseProfile], detail: object
    ) -> UseProfile:
        if len(group) == 1 and "" in group:
            return group[""]
        fields = getattr(detail, "fields", {})
        effect = ""
        if isinstance(fields, Mapping):
            raw = fields.get("效果")
            if isinstance(raw, Mapping):
                effect = str(raw.get("类型") or "").strip()
        profile = group.get(effect)
        if profile is None:
            raise UnsupportedCategory(detail.name)
        return profile

    @staticmethod
    def _grade_values(document: Mapping[str, object]) -> frozenset[str]:
        values = sequence(
            document.get("品级取值"), "使用规则.品级取值", allow_empty=False
        )
        return frozenset(
            strict_text(value, "使用规则.品级取值[]") for value in values
        )

    def _execute_profile(
        self,
        prefix: str,
        effect: str,
        value: Mapping[str, object],
        grades: frozenset[str],
    ) -> UseProfile:
        port = str(value.get("端口") or "").strip()
        target = str(value.get("目标") or "无").strip()
        target_default = str(value.get("目标默认") or "").strip()
        position = str(value.get("位置") or "无").strip()
        grade = str(value.get("品级") or "可选").strip()
        if port not in self._ports:
            raise JsonDataError(f"使用规则端口不存在:{prefix } {port }")
        if target not in _TARGETS:
            raise JsonDataError(f"使用规则目标不合法:{prefix } {target }")
        if position not in _POSITIONS:
            raise JsonDataError(f"使用规则位置不合法:{prefix } {position }")
        if grade not in grades:
            raise JsonDataError(f"使用规则品级不合法:{prefix } {grade }")
        return UseProfile(
            prefix=prefix,
            mode="执行",
            effect=effect,
            port=port,
            target=target,
            target_default=target_default,
            position=position,
            grade=grade,
        )

    def _redirect_profile(
        self,
        prefix: str,
        effect: str,
        value: Mapping[str, object],
        mode: str,
    ) -> UseProfile:
        kind = strict_text(value.get("跳转类型"), f"使用规则.{prefix}.跳转类型")
        location = str(value.get("地点") or "").strip()
        help_field = f"使用规则.{prefix}.帮助"
        commands = tuple(
            strict_text(command, f"{help_field}[]")
            for command in sequence(value.get("帮助") or (), help_field)
        )
        if mode in {"重定向", "暂缓"} and not commands:
            raise JsonDataError(f"使用规则重定向缺少帮助:{prefix }")
        return UseProfile(
            prefix=prefix,
            mode=mode,
            effect=effect,
            location=location,
            redirect_kind=kind,
            commands=commands,
        )

    @staticmethod
    def _one_document(raw: Mapping[str, object]) -> Mapping[str, object]:
        if "使用" in raw:
            return require_mapping(raw["使用"], "使用规则")
        if len(raw) == 1:
            return require_mapping(next(iter(raw.values())), "使用规则")
        raise JsonDataError("使用规则数据集必须有且只有一个文件")

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("使用网关尚未初始化")


__all__ = ["UseGatewayFeature"]
