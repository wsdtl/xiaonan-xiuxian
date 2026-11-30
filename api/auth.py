"""平台鉴权核心：主人列表、共享密码、进程内 session 与登录限速。

只依赖 launch 的配置读取和身份端口，不依赖游戏层或辅助路由。
主人列表严格只接受 JSON 数组；空列表、非法配置、未配置密码一律失败关闭。
"""

from __future__ import annotations

import hmac
import json
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from launch.adapter import identity as identity_port
from launch.config import config

OWNER_CONFIG_KEY = "OWNER_INTERNAL_ID"
PASSWORD_CONFIG_KEY = "WEB_CONSOLE_PASSWORD"

#: 统一 session cookie：全站路径，12 小时。
SESSION_COOKIE_NAME = "xiaonan_session"
SESSION_TTL_SECONDS = 12 * 60 * 60
CSRF_HEADER_NAME = "X-CSRF-Token"

#: 登录失败限速：同一来源 10 分钟内最多 8 次失败。
LOGIN_WINDOW_SECONDS = 10 * 60
LOGIN_MAX_FAILURES = 8

#: QQ 号只按 5–12 位数字识别；其余项按 internal_id 处理。
QQ_PATTERN = re.compile(r"^\d{5,12}$")
OWNER_INTERNAL_PATTERN = re.compile(r"^[23456789abcdefghjkmnpqrstuvwxyz]{4}$")


class OwnerConfigError(ValueError):
    """OWNER_INTERNAL_ID 不是合法 JSON 数组。"""


@dataclass(frozen=True)
class PlatformSession:
    """一次主人登录的进程内会话。"""

    session_id: str
    csrf_token: str
    username: str
    internal_id: str
    created_at: float
    expires_at: float

    @property
    def expires_at_iso(self) -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.expires_at))


def parse_owner_entries(raw: str | None = None) -> tuple[str, ...]:
    """解析 OWNER_INTERNAL_ID；只接受 JSON 数组，不做单值兼容。

    空字符串与 [] 都表示空列表（登录失败关闭）。非数组、解析失败直接
    抛 OwnerConfigError，让调用方按“未配置”处理，而不是猜一个默认主人。
    """

    if raw is None:
        raw = config.get(OWNER_CONFIG_KEY, "")
    text = str(raw or "").strip()
    if not text:
        return ()
    try:
        value = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise OwnerConfigError(
            'OWNER_INTERNAL_ID 必须是 JSON 数组, 例如 ["222e", "3456967675"]'
        ) from exc
    if not isinstance(value, list):
        raise OwnerConfigError(
            'OWNER_INTERNAL_ID 必须是 JSON 数组, 例如 ["222e", "3456967675"]'
        )

    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        if isinstance(item, bool):
            continue
        if isinstance(item, (str, int)):
            entry = str(item).strip().strip("'\"")
        else:
            continue
        if not entry or entry in seen:
            continue
        # 配置项只允许合法 internal_id 或 QQ 号；非法项静默丢弃，避免
        # 把昵称、openid 或手滑的字符串当成主人。
        if not QQ_PATTERN.fullmatch(entry) and not OWNER_INTERNAL_PATTERN.fullmatch(entry):
            continue
        seen.add(entry)
        result.append(entry)
    return tuple(result)


def resolve_account_internal_id(*, identifier: str) -> str:
    """QQ 号 -> internal_id 的唯一入口；测试可替换本函数。"""

    return str(
        identity_port.resolve_account_internal_id(identifier=str(identifier or ""))
        or ""
    ).strip()


def resolve_account_qq(*, internal_id: str) -> str:
    """internal_id -> 当前 QQ；用于确认配置的 QQ 仍是该账号当前绑定。"""

    return str(
        identity_port.resolve_account_qq(internal_id=str(internal_id or "")) or ""
    ).strip()


def owner_accounts(entries: tuple[str, ...] | None = None) -> dict[str, str]:
    """登录名 -> internal_id。

    QQ 项经 launch.adapter.identity.resolve_account_internal_id 解析，再核对
    账号当前 QQ 仍是配置值；解析不到或不一致都跳过（失败关闭）。
    internal_id 项原样保留。列表内全部平等，不设首位特权。
    """

    if entries is None:
        entries = parse_owner_entries()
    result: dict[str, str] = {}
    for entry in entries:
        if QQ_PATTERN.fullmatch(entry):
            try:
                internal_id = resolve_account_internal_id(identifier=entry)
            except Exception:  # noqa: BLE001 - 身份端口失败必须失败关闭
                continue
            internal_id = str(internal_id or "").strip()
            if not internal_id or not OWNER_INTERNAL_PATTERN.fullmatch(internal_id):
                continue
            if resolve_account_qq(internal_id=internal_id) != entry:
                continue
            result[entry] = internal_id
        elif OWNER_INTERNAL_PATTERN.fullmatch(entry):
            result[entry] = entry
    return result


def owner_internal_ids(entries: tuple[str, ...] | None = None) -> tuple[str, ...]:
    """主人 internal_id 去重列表；顺序只用于稳定展示，不赋予权限差异。"""

    seen: set[str] = set()
    result: list[str] = []
    for internal_id in owner_accounts(entries).values():
        if internal_id in seen:
            continue
        seen.add(internal_id)
        result.append(internal_id)
    return tuple(result)


def console_password() -> str:
    """WEB_CONSOLE_PASSWORD；未配置时为空。"""

    return str(config.get(PASSWORD_CONFIG_KEY, "") or "").strip()


class PlatformAuth:
    """进程内会话与登录限速。

    会话不落库：重启即失效，避免把网页登录凭据写进玩家存档或运行库。
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._sessions: dict[str, PlatformSession] = {}
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    @property
    def password(self) -> str:
        return console_password()

    @property
    def configured(self) -> bool:
        """密码存在且至少有一个可解析的主人才算启用登录。"""

        if not self.password:
            return False
        try:
            return bool(owner_accounts())
        except OwnerConfigError:
            return False

    def login_disabled_reason(self) -> str:
        """给登录页展示的禁用原因；不泄露具体配置值。"""

        if not self.password:
            return "未配置 WEB_CONSOLE_PASSWORD"
        try:
            if not owner_accounts():
                return "OWNER_INTERNAL_ID 为空或没有可解析的主人"
        except OwnerConfigError:
            return "OWNER_INTERNAL_ID 不是合法 JSON 数组"
        return ""

    def login(
        self, username: str, password: str, *, source: str = "unknown"
    ) -> PlatformSession | None:
        """校验主人用户名与共享密码；成功返回新 session。"""

        username = str(username or "")
        password = str(password or "")
        source_key = _source_key(source)

        with self._lock:
            self._purge_expired_locked()
            if not self.configured:
                return None
            if self._is_rate_limited_locked(source_key):
                return None

            try:
                accounts = owner_accounts()
            except OwnerConfigError:
                return None

            # 用户名必须精确等于主人列表项；不做 internal_id 反查兜底。
            matched_internal = ""
            for name, internal_id in accounts.items():
                if hmac.compare_digest(username.encode("utf-8"), name.encode("utf-8")):
                    matched_internal = internal_id
                    break
            password_ok = hmac.compare_digest(
                password.encode("utf-8"), self.password.encode("utf-8")
            )
            if not matched_internal or not password_ok:
                self._record_failure_locked(source_key)
                return None

            self._failures.pop(source_key, None)
            now = time.time()
            session = PlatformSession(
                session_id=secrets.token_urlsafe(32),
                csrf_token=secrets.token_urlsafe(32),
                username=username,
                internal_id=matched_internal,
                created_at=now,
                expires_at=now + SESSION_TTL_SECONDS,
            )
            self._sessions[session.session_id] = session
            return session

    def require(self, session_id: str) -> PlatformSession | None:
        """按 cookie 取仍有主人权限的未过期会话。"""

        with self._lock:
            self._purge_expired_locked()
            key = str(session_id or "")
            session = self._sessions.get(key)
            if session is None:
                return None
            try:
                entries = parse_owner_entries()
                if self.password and session.username in entries:
                    account = owner_accounts((session.username,))
                    if account.get(session.username) == session.internal_id:
                        return session
            except OwnerConfigError:
                pass
            self._sessions.pop(key, None)
            return None

    def verify_csrf(self, session: PlatformSession, token: str) -> bool:
        return hmac.compare_digest(
            str(session.csrf_token or "").encode("utf-8"),
            str(token or "").encode("utf-8"),
        )

    def logout(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(str(session_id or ""), None)

    def is_rate_limited(self, source: str = "unknown") -> bool:
        with self._lock:
            return self._is_rate_limited_locked(_source_key(source))

    def reset(self) -> None:
        """测试与重装配用：清空会话和失败计数。"""

        with self._lock:
            self._sessions.clear()
            self._failures.clear()

    def _is_rate_limited_locked(self, source_key: str) -> bool:
        failures = self._failures[source_key]
        cutoff = time.time() - LOGIN_WINDOW_SECONDS
        while failures and failures[0] < cutoff:
            failures.popleft()
        return len(failures) >= LOGIN_MAX_FAILURES

    def _record_failure_locked(self, source_key: str) -> None:
        failures = self._failures[source_key]
        failures.append(time.time())
        cutoff = time.time() - LOGIN_WINDOW_SECONDS
        while failures and failures[0] < cutoff:
            failures.popleft()

    def _purge_expired_locked(self) -> None:
        now = time.time()
        for session_id, session in tuple(self._sessions.items()):
            if session.expires_at <= now:
                self._sessions.pop(session_id, None)


def _source_key(source: object) -> str:
    return str(source or "unknown")[:128] or "unknown"


#: 进程内单例；路由与依赖共用同一个会话表。
service = PlatformAuth()
auth_service = service


def session_payload(session: PlatformSession) -> dict[str, object]:
    """统一的会话 JSON；登录与 /api/session 共用同一形状。"""

    return {
        "authenticated": True,
        "owner": True,
        "username": session.username,
        "internal_id": session.internal_id,
        "csrf_token": session.csrf_token,
        "expires_at": session.expires_at,
        "ttl": SESSION_TTL_SECONDS,
    }


__all__ = [
    "CSRF_HEADER_NAME",
    "LOGIN_MAX_FAILURES",
    "LOGIN_WINDOW_SECONDS",
    "OWNER_CONFIG_KEY",
    "OwnerConfigError",
    "PASSWORD_CONFIG_KEY",
    "PlatformAuth",
    "PlatformSession",
    "QQ_PATTERN",
    "SESSION_COOKIE_NAME",
    "SESSION_TTL_SECONDS",
    "auth_service",
    "console_password",
    "owner_accounts",
    "owner_internal_ids",
    "parse_owner_entries",
    "resolve_account_internal_id",
    "service",
    "session_payload",
]
