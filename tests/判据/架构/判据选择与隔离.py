"""判据 架构-205｜判据选择与隔离

域：架构
规则来源：当前领域说明与事务、资源安全边界。
判什么：正式数据可装载、夹具隔离、普通路径不强制覆盖而核心缺覆盖拒绝。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


from pathlib import Path

import pytest


from game import app


from game.core.data import JsonDataService, JsonDataError


COVERS = ('tests/运行器/', 'tests/conftest.py', 'pytest.ini', 'game/core/data/', 'game/app.py', 'data/')


ALWAYS = False


def test_services_share_only_immutable_data_and_restore_constructor(services,data_service,tmp_path):
    data=services.core.data
    assert data is not data_service
    assert data._require_loaded() is data_service._require_loaded()
    assert app.JsonDataService is JsonDataService
    with pytest.raises(TypeError):
        data.entity("丹药","100001")["名称"]="改写"
    with pytest.raises(RuntimeError):
        data.initialize(expand=app.expand_build_section)
    independent=JsonDataService(tmp_path)
    assert not independent.status().loaded
    with pytest.raises((JsonDataError,FileNotFoundError)):
        independent.initialize(expand=False)


def test_selection_only_blocks_uncovered_foundations(monkeypatch, tmp_path):
    import importlib
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "运行器"))
    selector = importlib.import_module("变更选择")
    monkeypatch.setattr(selector, "ROOT", tmp_path)
    files = ["game/core/database/storage.py", "game/features/chakan/view.py",
             "tests/说明.md", "tests/conftest.py"]
    for name in files:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
    criterion = selector.Criterion(tmp_path / "tests/判据/核心.py",
                                   ("game/core/database/",), False, "")
    assert selector.uncovered_paths([], files) == files[:1]
    assert selector.uncovered_paths([criterion], files) == []
    assert selector.review_paths([criterion], files) == files[1:2]
    assert selector.select_criteria([criterion], files[1:3]) == []
    assert selector.select_criteria([criterion], [files[0]]) == [criterion]
    assert selector.select_criteria([criterion], [files[3]]) == [criterion]
