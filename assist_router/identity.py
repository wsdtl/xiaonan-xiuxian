"""内部身份核心：internal_id / QQ / openid / 群成员 / 冲突口。

identity_accounts.nickname 是平台（QQ）昵称，不写游戏角色名；
辅助路由独立于游戏，游戏人物名由 game 侧维护。

只负责身份与绑定，不依赖游戏业务、不依赖 NapCat。
数据库沿用辅助路由库；迁移时随绑定库一起备份。
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

#: 31 个不易混淆字符：0-9+a-z 去掉 0、1、i、l、o。
ID_ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"
ID_WIDTH = 4


def encode_id(value: int, width: int = ID_WIDTH) -> str:
    """把非负整数编码成固定宽度的 31 进制字符串。"""
    if value < 0:
        raise ValueError("ID 序号不能为负数")
    chars = []
    base = len(ID_ALPHABET)
    for _ in range(width):
        chars.append(ID_ALPHABET[value % base])
        value //= base
    if value:
        raise ValueError("ID 序号超出固定宽度")
    return "".join(reversed(chars))


class IdentityStore:
    """身份库。一个 openid 只对应一个 internal_id。"""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._connection: sqlite3.Connection | None = None

    def open(self) -> None:
        with self._lock:
            if self._connection is not None:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(
                self.path,
                timeout=15,
                check_same_thread=False,
            )
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS identity_sequence (
                    name TEXT PRIMARY KEY,
                    value INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS identity_accounts (
                    internal_id TEXT PRIMARY KEY,
                    qq_uin TEXT UNIQUE,
                    openid TEXT NOT NULL UNIQUE,
                    nickname TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS identity_groups (
                    group_id TEXT PRIMARY KEY,
                    qq_group_id TEXT UNIQUE,
                    group_openid TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS identity_group_members (
                    group_openid TEXT NOT NULL,
                    openid TEXT NOT NULL,
                    internal_id TEXT NOT NULL,
                    joined_at REAL NOT NULL,
                    PRIMARY KEY (group_openid, openid)
                );

                CREATE TABLE IF NOT EXISTS routing_conflict (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    official_bot_key TEXT NOT NULL DEFAULT '',
                    openid TEXT NOT NULL DEFAULT '',
                    group_openid TEXT NOT NULL DEFAULT '',
                    existing_internal_id TEXT NOT NULL DEFAULT '',
                    incoming_internal_id TEXT NOT NULL DEFAULT '',
                    detail TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'open'
                );

                CREATE INDEX IF NOT EXISTS identity_accounts_qq
                    ON identity_accounts(qq_uin);
                CREATE INDEX IF NOT EXISTS identity_members_user
                    ON identity_group_members(internal_id);
                CREATE UNIQUE INDEX IF NOT EXISTS identity_members_account_unique
                    ON identity_group_members(group_openid, internal_id);
                CREATE INDEX IF NOT EXISTS routing_conflict_status
                    ON routing_conflict(status, created_at);
                """
            )
            self._connection = connection

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    def _require(self) -> sqlite3.Connection:
        if self._connection is None:
            self.open()
        assert self._connection is not None
        return self._connection

    def _next_id(self, connection: sqlite3.Connection, name: str) -> str:
        row = connection.execute(
            "SELECT value FROM identity_sequence WHERE name = ?", (name,)
        ).fetchone()
        if row is None:
            value = 0
            connection.execute(
                "INSERT INTO identity_sequence(name, value) VALUES (?, ?)",
                (name, value + 1),
            )
        else:
            value = int(row["value"])
            connection.execute(
                "UPDATE identity_sequence SET value = ? WHERE name = ?",
                (value + 1, name),
            )
        return encode_id(value)

    def ensure_account(self, openid: str, nickname: str = "") -> dict[str, Any] | None:
        """按 openid 取账号；nickname 只存平台昵称，不存游戏人物名。"""
        openid = str(openid or "").strip()
        if not openid:
            return None
        now = time.time()
        nickname = " ".join(str(nickname or "").split())[:80]
        with self._lock:
            connection = self._require()
            try:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    "SELECT * FROM identity_accounts WHERE openid = ?", (openid,)
                ).fetchone()
                if row is not None:
                    if nickname and nickname != row["nickname"]:
                        connection.execute(
                            "UPDATE identity_accounts SET nickname = ?, updated_at = ? "
                            "WHERE internal_id = ?",
                            (nickname, now, row["internal_id"]),
                        )
                    connection.commit()
                    return dict(row) | {"nickname": nickname or row["nickname"]}
                internal_id = self._next_id(connection, "account")
                connection.execute(
                    "INSERT INTO identity_accounts"
                    "(internal_id, qq_uin, openid, nickname, created_at, updated_at) "
                    "VALUES (?, NULL, ?, ?, ?, ?)",
                    (internal_id, openid, nickname, now, now),
                )
                connection.commit()
                return {
                    "internal_id": internal_id,
                    "qq_uin": None,
                    "openid": openid,
                    "nickname": nickname,
                }
            except Exception:
                connection.rollback()
                raise

    def ensure_group(self, group_openid: str, name: str = "") -> dict[str, Any] | None:
        group_openid = str(group_openid or "").strip()
        if not group_openid:
            return None
        now = time.time()
        name = " ".join(str(name or "").split())[:80]
        with self._lock:
            connection = self._require()
            try:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    "SELECT * FROM identity_groups WHERE group_openid = ?",
                    (group_openid,),
                ).fetchone()
                if row is not None:
                    if name and name != row["name"]:
                        connection.execute(
                            "UPDATE identity_groups SET name = ?, updated_at = ? "
                            "WHERE group_id = ?",
                            (name, now, row["group_id"]),
                        )
                    connection.commit()
                    return dict(row) | {"name": name or row["name"]}
                group_id = self._next_id(connection, "group")
                connection.execute(
                    "INSERT INTO identity_groups"
                    "(group_id, qq_group_id, group_openid, name, created_at, updated_at) "
                    "VALUES (?, NULL, ?, ?, ?, ?)",
                    (group_id, group_openid, name, now, now),
                )
                connection.commit()
                return {
                    "group_id": group_id,
                    "qq_group_id": None,
                    "group_openid": group_openid,
                    "name": name,
                }
            except Exception:
                connection.rollback()
                raise

    def rebind_openid(self, internal_id: str, new_openid: str) -> dict[str, Any]:
        """人工把账号迁移到新 openid；群成员行同步更新，冲突不覆盖。"""
        new_openid = str(new_openid or "").strip()
        if not new_openid:
            return {"ok": False, "reason": "empty_openid"}
        now = time.time()
        with self._lock:
            connection = self._require()
            try:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    "SELECT openid FROM identity_accounts WHERE internal_id = ?",
                    (internal_id,),
                ).fetchone()
                if row is None:
                    connection.rollback()
                    return {"ok": False, "reason": "account_not_found"}
                other = connection.execute(
                    "SELECT internal_id FROM identity_accounts WHERE openid = ?",
                    (new_openid,),
                ).fetchone()
                if other is not None and other["internal_id"] != internal_id:
                    self._insert_conflict(
                        connection,
                        kind="openid_other_account",
                        openid=new_openid,
                        existing_internal_id=other["internal_id"],
                        incoming_internal_id=internal_id,
                        detail="新 openid 已属于其他账号",
                    )
                    connection.commit()
                    return {"ok": False, "reason": "openid_other_account"}
                old_openid = str(row["openid"])
                connection.execute(
                    "UPDATE identity_accounts SET openid = ?, updated_at = ? "
                    "WHERE internal_id = ?",
                    (new_openid, now, internal_id),
                )
                connection.execute(
                    "UPDATE identity_group_members SET openid = ? "
                    "WHERE internal_id = ? AND openid = ?",
                    (new_openid, internal_id, old_openid),
                )
                connection.commit()
                return {"ok": True, "old_openid": old_openid}
            except sqlite3.IntegrityError:
                connection.rollback()
                return {"ok": False, "reason": "unique_conflict"}
            except Exception:
                connection.rollback()
                raise

    def join_group(self, group_openid: str, openid: str, internal_id: str) -> bool:
        """记录群成员；同一群同一 openid 不覆盖到别的账号。"""
        now = time.time()
        with self._lock:
            connection = self._require()
            try:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    "SELECT internal_id FROM identity_group_members "
                    "WHERE group_openid = ? AND openid = ?",
                    (group_openid, openid),
                ).fetchone()
                if row is not None and row["internal_id"] != internal_id:
                    self._insert_conflict(
                        connection,
                        kind="group_member_other_account",
                        group_openid=group_openid,
                        openid=openid,
                        existing_internal_id=row["internal_id"],
                        incoming_internal_id=internal_id,
                        detail="同一群 openid 已属于其他 internal_id",
                    )
                    connection.commit()
                    return False
                same_account = connection.execute(
                    "SELECT openid FROM identity_group_members "
                    "WHERE group_openid = ? AND internal_id = ?",
                    (group_openid, internal_id),
                ).fetchone()
                if same_account is not None and same_account["openid"] != openid:
                    self._insert_conflict(
                        connection,
                        kind="group_member_openid_mismatch",
                        group_openid=group_openid,
                        openid=openid,
                        existing_internal_id=internal_id,
                        incoming_internal_id=internal_id,
                        detail="同一群同一账号已有另一个 openid",
                    )
                    connection.commit()
                    return False
                connection.execute(
                    "INSERT OR IGNORE INTO identity_group_members"
                    "(group_openid, openid, internal_id, joined_at) VALUES (?, ?, ?, ?)",
                    (group_openid, openid, internal_id, now),
                )
                connection.commit()
                return True
            except Exception:
                connection.rollback()
                raise

    def account_by_openid(self, openid: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._require().execute(
                "SELECT * FROM identity_accounts WHERE openid = ?", (openid,)
            ).fetchone()
            return dict(row) if row else None

    def account_by_id(self, internal_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._require().execute(
                "SELECT * FROM identity_accounts WHERE internal_id = ?",
                (internal_id,),
            ).fetchone()
            return dict(row) if row else None

    def account_qq(self, internal_id: str) -> str:
        """internal_id -> 当前 QQ 号；只读。"""

        account = self.account_by_id(internal_id)
        return str(account.get("qq_uin") or "") if account else ""

    def account_by_qq(self, qq_uin: str) -> dict[str, Any] | None:
        qq_uin = str(qq_uin or "").strip()
        if not qq_uin:
            return None
        with self._lock:
            row = self._require().execute(
                "SELECT * FROM identity_accounts WHERE qq_uin = ?", (qq_uin,)
            ).fetchone()
            return dict(row) if row else None

    def group_by_openid(self, group_openid: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._require().execute(
                "SELECT * FROM identity_groups WHERE group_openid = ?",
                (group_openid,),
            ).fetchone()
            return dict(row) if row else None

    def display_profile(
        self, openid: str, group_openid: str = ""
    ) -> dict[str, Any]:
        """消息头展示资料：群聊=群代码+用户代码，私聊=用户代码。

        这是读接口：账号/群不存在时返回空资料，不替调用方建号。
        """

        openid = str(openid or "").strip()
        group_openid = str(group_openid or "").strip()
        account = self.account_by_openid(openid) if openid else None
        if account is None:
            return {
                "internal_id": "",
                "display_code": "",
                "user_bound": False,
                "group_bound": False,
                "user_code": "",
                "group_code": "",
                "qq_uin": "",
                "qq_group_id": "",
                "group_id": "",
            }
        internal_id = str(account["internal_id"])
        qq_uin = str(account.get("qq_uin") or "")
        group = self.group_by_openid(group_openid) if group_openid else None
        group_id = str(group.get("group_id") or "") if group else ""
        qq_group_id = str(group.get("qq_group_id") or "") if group else ""
        return {
            "internal_id": internal_id,
            "display_code": f"{group_id}{internal_id}" if group_id else internal_id,
            "user_bound": bool(qq_uin),
            "group_bound": bool(qq_group_id),
            "user_code": internal_id,
            "group_code": group_id,
            "qq_uin": qq_uin,
            "qq_group_id": qq_group_id,
            "group_id": group_id,
        }

    def bind_qq_by_openid(self, openid: str, qq_uin: str) -> dict[str, Any]:
        """按 openid 找到账号后绑定 QQ；冲突规则复用 bind_qq。"""

        account = self.account_by_openid(openid)
        if account is None:
            return {"ok": False, "reason": "account_not_found"}
        return self.bind_qq(str(account["internal_id"]), qq_uin)

    def bind_group_by_openid(
        self, group_openid: str, qq_group_id: str
    ) -> dict[str, Any]:
        """按 group_openid 找到群后绑定群号；冲突规则复用 bind_group。"""

        group = self.group_by_openid(group_openid)
        if group is None:
            return {"ok": False, "reason": "group_not_found"}
        return self.bind_group(str(group["group_id"]), qq_group_id)

    def bind_qq(self, internal_id: str, qq_uin: str) -> dict[str, Any]:
        """绑定 QQ；唯一冲突返回 conflict，不覆盖。"""
        qq_uin = str(qq_uin or "").strip()
        now = time.time()
        with self._lock:
            connection = self._require()
            try:
                connection.execute("BEGIN IMMEDIATE")
                other = connection.execute(
                    "SELECT internal_id FROM identity_accounts WHERE qq_uin = ?",
                    (qq_uin,),
                ).fetchone()
                if other is not None and other["internal_id"] != internal_id:
                    self._insert_conflict(
                        connection,
                        kind="qq_other_account",
                        openid="",
                        existing_internal_id=other["internal_id"],
                        incoming_internal_id=internal_id,
                        detail="QQ 号已绑定其他账号",
                    )
                    connection.commit()
                    return {"ok": False, "reason": "qq_other_account"}
                cur = connection.execute(
                    "UPDATE identity_accounts SET qq_uin = ?, updated_at = ? "
                    "WHERE internal_id = ?",
                    (qq_uin or None, now, internal_id),
                )
                connection.commit()
                if cur.rowcount == 0:
                    return {"ok": False, "reason": "account_not_found"}
                return {"ok": True}
            except sqlite3.IntegrityError:
                connection.rollback()
                return {"ok": False, "reason": "unique_conflict"}
            except Exception:
                connection.rollback()
                raise

    def bind_group(self, group_id: str, qq_group_id: str) -> dict[str, Any]:
        qq_group_id = str(qq_group_id or "").strip()
        now = time.time()
        with self._lock:
            connection = self._require()
            try:
                connection.execute("BEGIN IMMEDIATE")
                other = connection.execute(
                    "SELECT group_id FROM identity_groups WHERE qq_group_id = ?",
                    (qq_group_id,),
                ).fetchone()
                if other is not None and other["group_id"] != group_id:
                    self._insert_conflict(
                        connection,
                        kind="qq_group_other_group",
                        detail="QQ 群号已绑定其他群",
                        existing_internal_id=other["group_id"],
                        incoming_internal_id=group_id,
                    )
                    connection.commit()
                    return {"ok": False, "reason": "qq_group_other_group"}
                cur = connection.execute(
                    "UPDATE identity_groups SET qq_group_id = ?, updated_at = ? "
                    "WHERE group_id = ?",
                    (qq_group_id or None, now, group_id),
                )
                connection.commit()
                if cur.rowcount == 0:
                    return {"ok": False, "reason": "group_not_found"}
                return {"ok": True}
            except sqlite3.IntegrityError:
                connection.rollback()
                return {"ok": False, "reason": "unique_conflict"}
            except Exception:
                connection.rollback()
                raise

    def list_accounts(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._require().execute(
                "SELECT * FROM identity_accounts ORDER BY created_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return [dict(row) for row in rows]

    def list_groups(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._require().execute(
                "SELECT * FROM identity_groups ORDER BY created_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return [dict(row) for row in rows]

    def list_conflicts(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._require().execute(
                "SELECT * FROM routing_conflict ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return [dict(row) for row in rows]

    def _insert_conflict(
        self,
        connection: sqlite3.Connection,
        *,
        kind: str,
        official_bot_key: str = "",
        openid: str = "",
        group_openid: str = "",
        existing_internal_id: str = "",
        incoming_internal_id: str = "",
        detail: str = "",
    ) -> None:
        connection.execute(
            "INSERT INTO routing_conflict"
            "(kind, official_bot_key, openid, group_openid, "
            " existing_internal_id, incoming_internal_id, detail, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                kind,
                official_bot_key,
                openid,
                group_openid,
                existing_internal_id,
                incoming_internal_id,
                detail,
                time.time(),
            ),
        )


def default_identity_path() -> Path:
    return Path(os.getenv("ASSIST_ROUTER_DB", "database/assist_router.db"))


__all__ = ["ID_ALPHABET", "ID_WIDTH", "IdentityStore", "encode_id"]
