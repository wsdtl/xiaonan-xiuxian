"""判据 身份｜内部身份与人工绑定

域：身份/路由
规则来源：本轮整改冻结决策：internal_id 为游戏主键，QQ 为外部展示，openid 为当前平台通道。
判什么：4 位 ID 唯一分配、qq 可空、openid 唯一、群多对一、改绑同步成员、冲突不覆盖。
不判什么：官方 WS 网络、迁移脚本、绑定页面视觉。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""

from __future__ import annotations

from pathlib import Path

from assist_router.identity import ID_ALPHABET, IdentityStore

COVERS = (
    "assist_router/identity.py",
    "assist_router/service.py",
    "launch/adapter/context.py",
)


def _store(tmp_path: Path) -> IdentityStore:
    store = IdentityStore(tmp_path / "identity.db")
    store.open()
    return store


def test_allocate_internal_id_is_fixed_width_and_unique(tmp_path):
    store = _store(tmp_path)
    first = store.ensure_account("openid-a", "甲")
    second = store.ensure_account("openid-b", "乙")
    assert first and second
    assert first["internal_id"] != second["internal_id"]
    assert len(first["internal_id"]) == 4
    assert set(first["internal_id"]) <= set(ID_ALPHABET)
    assert store.ensure_account("openid-a")["internal_id"] == first["internal_id"]
    store.close()


def test_qq_is_optional_and_binding_is_unique(tmp_path):
    store = _store(tmp_path)
    a = store.ensure_account("openid-a", "甲")
    b = store.ensure_account("openid-b", "乙")
    assert a["qq_uin"] is None and b["qq_uin"] is None
    assert store.bind_qq(a["internal_id"], "123456")["ok"] is True
    assert store.bind_qq(b["internal_id"], "123456")["ok"] is False
    assert store.account_by_openid("openid-a")["qq_uin"] == "123456"
    assert store.account_by_openid("openid-b")["qq_uin"] is None
    assert store.list_conflicts()
    store.close()


def test_group_member_many_groups_one_account(tmp_path):
    store = _store(tmp_path)
    account = store.ensure_account("openid-a", "甲")
    for group_openid in ("g1", "g2", "g3"):
        store.ensure_group(group_openid)
        assert store.join_group(group_openid, "openid-a", account["internal_id"])
    rows = store._require().execute(
        "SELECT COUNT(*) FROM identity_group_members WHERE internal_id = ?",
        (account["internal_id"],),
    ).fetchone()[0]
    assert rows == 3
    store.close()


def test_rebind_openid_updates_members_and_keeps_account(tmp_path):
    store = _store(tmp_path)
    account = store.ensure_account("old-openid", "甲")
    store.ensure_group("g1")
    store.join_group("g1", "old-openid", account["internal_id"])
    result = store.rebind_openid(account["internal_id"], "new-openid")
    assert result["ok"] is True
    assert store.account_by_openid("new-openid")["internal_id"] == account["internal_id"]
    assert store.account_by_openid("old-openid") is None
    row = store._require().execute(
        "SELECT openid FROM identity_group_members WHERE internal_id = ?",
        (account["internal_id"],),
    ).fetchone()
    assert row["openid"] == "new-openid"
    store.close()


def test_rebind_openid_to_occupied_account_conflicts(tmp_path):
    store = _store(tmp_path)
    a = store.ensure_account("openid-a", "甲")
    b = store.ensure_account("openid-b", "乙")
    result = store.rebind_openid(a["internal_id"], "openid-b")
    assert result["ok"] is False
    assert store.account_by_openid("openid-a")["internal_id"] == a["internal_id"]
    assert store.account_by_openid("openid-b")["internal_id"] == b["internal_id"]
    assert store.list_conflicts()
    store.close()
