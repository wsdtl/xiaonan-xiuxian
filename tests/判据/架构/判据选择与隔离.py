"""判据 架构-205｜判据选择与隔离

域：架构
规则来源：当前领域说明与事务、资源安全边界。
判什么：正式数据可装载、夹具隔离、普通路径不强制覆盖而核心缺覆盖拒绝。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


from pathlib import Path

import pytest


from plugins.xiuxian.game import app


from plugins.xiuxian.game.core.data import JsonDataService, JsonDataError


COVERS = ('tests/运行器/', 'tests/conftest.py', 'pytest.ini', 'plugins/xiuxian/game/core/data/', 'plugins/xiuxian/game/app.py', 'plugins/xiuxian/data/')


ALWAYS = False


def test_services_share_only_immutable_data_and_restore_constructor(services,data_service,tmp_path):
    status = services.core.database.status()
    assert (status.state_count, status.location_count, status.transaction_count,
            status.shared_entity_count, status.shared_member_count) == (0, 0, 0, 0, 0)
    data=services.core.data
    assert data is not data_service
    assert data._require_loaded() is data_service._require_loaded()
    assert app.JsonDataService is JsonDataService
    with pytest.raises(TypeError):
        data.entity("丹药","100001")["名称"]="改写"
    with pytest.raises(RuntimeError):
        data.initialize()
    independent=JsonDataService(tmp_path)
    assert not independent.status().loaded
    with pytest.raises((JsonDataError,FileNotFoundError)):
        independent.initialize()


def test_selection_only_blocks_uncovered_foundations(monkeypatch, tmp_path):
    import importlib
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "运行器"))
    selector = importlib.import_module("变更选择")
    monkeypatch.setattr(selector, "ROOT", tmp_path)
    files = ["plugins/xiuxian/game/core/database/storage.py", "plugins/xiuxian/game/features/chakan/view.py",
             "tests/说明.md", "tests/conftest.py"]
    for name in files:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
    criterion = selector.Criterion(tmp_path / "tests/判据/核心.py",
                                   ("plugins/xiuxian/game/core/database/",), False, "")
    assert selector.uncovered_paths([], files) == files[:1]
    assert selector.uncovered_paths([criterion], files) == []
    assert selector.review_paths([criterion], files) == files[1:2]
    assert selector.select_criteria([criterion], files[1:3]) == []
    assert selector.select_criteria([criterion], [files[0]]) == [criterion]
    assert selector.select_criteria([criterion], [files[3]]) == [criterion]

    templates = (
        "plugins/xiuxian/templates/人物.md",
        "plugins/status/templates/状态.md",
        "assist_router/templates/绑定.md",
    )
    template_criterion = selector.Criterion(
        tmp_path / "tests/判据/模板.py", templates, False, ""
    )
    for template in templates:
        assert selector.select_criteria([template_criterion], [template]) == []
        assert selector.select_criteria([template_criterion], [files[1], template]) == [template_criterion]
        assert selector.review_paths([template_criterion], [files[1], template, files[2]]) == [files[1]]
        assert selector.review_paths([], [files[1], template]) == [files[1], template]

    # 删除仍是变更，不能因源码消失漏掉原覆盖或核心底线。
    (tmp_path / files[0]).unlink()
    assert selector.select_criteria([criterion], [files[0]]) == [criterion]
    assert selector.uncovered_paths([], [files[0]]) == [files[0]]
    assert selector.uncovered_paths([criterion], [files[0]]) == []
    (tmp_path / files[1]).unlink()
    assert selector.review_paths([], [files[1]]) == [files[1]]
    assert selector.select_criteria([criterion], [files[1]]) == []

    import subprocess
    calls = []
    def git_result(command, **kwargs):
        calls.append(command)
        if len(calls) == 1:
            return subprocess.CompletedProcess(command, 0, files[0] + "\n", "")
        return subprocess.CompletedProcess(command, 128, "", "fatal: unreadable index")
    monkeypatch.setattr(selector.subprocess, "run", git_result)
    with pytest.raises(RuntimeError, match="无法读取 Git 变更"):
        selector.changed_files()
    assert len(calls) == 2
    assert "--no-renames" in calls[0]
    def git_unavailable(*args, **kwargs):
        raise OSError("git unavailable")
    monkeypatch.setattr(selector.subprocess, "run", git_unavailable)
    with pytest.raises(RuntimeError, match="无法读取 Git 变更"):
        selector.changed_files()
