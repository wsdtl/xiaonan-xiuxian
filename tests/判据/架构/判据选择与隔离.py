"""判据 架构-205｜判据选择与隔离

域：测试运行器 / 夹具
规则来源：按变更选择，Markdown不运行，无覆盖失败关闭；业务服务逐例隔离。
判什么：说明与清单不放大全库、混合变更仍选业务判据、基础设施保留全选、JSON输入仍受覆盖检查；共享快照只读且不替换生产装载。
不判什么：不以放宽断言或复用可变服务来提速。
覆盖：见 COVERS。
反例：只更新短账就跑全库；缓存服务导致猴子补丁泄漏；固定输入被当说明忽略。
"""
import importlib
from pathlib import Path

import pytest
from game import app
from game.core.data import JsonDataService, JsonDataError

COVERS = ("tests/运行器/", "tests/conftest.py", "pytest.ini")
ALWAYS = False


@pytest.fixture
def selector(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "运行器"))
    return importlib.import_module("变更选择")


@pytest.mark.parametrize("path", (
    "tests/说明.md", "tests/判据/清单.md", "README.md",
    "data/玩法/宗门/说明.md", "文档/架构/系统架构.md",
))
def test_markdown_changes_select_nothing(selector,path):
    criteria=selector.load_criteria()
    assert selector.select_criteria(criteria,[path])==[]
    assert selector.uncovered_paths(criteria,[path])==[]


def test_bookkeeping_does_not_expand_business_selection(selector):
    criteria=selector.load_criteria()
    business=["game/core/sect_war/service.py"]
    expected=selector.select_criteria(criteria,business)
    actual=selector.select_criteria(criteria,[*business,"tests/说明.md","tests/判据/清单.md"])
    assert actual==expected and 0<len(actual)<len(criteria)


@pytest.mark.parametrize("path", ("tests/conftest.py","tests/运行器/主程序.py","pytest.ini"))
def test_executable_infrastructure_still_selects_all(selector,path):
    criteria=selector.load_criteria()
    assert selector.select_criteria(criteria,[path])==criteria


def test_fixed_json_input_is_not_a_document_exemption(selector,monkeypatch,tmp_path):
    monkeypatch.setattr(selector,"ROOT",tmp_path)
    path="tests/判据/架构/输入.json"
    target=tmp_path/path
    target.parent.mkdir(parents=True)
    target.write_text("{}",encoding="utf-8")
    criterion=selector.Criterion(tmp_path/"tests/判据/架构/检查.py",(path,),False,"")
    assert selector.select_criteria([criterion],[path])==[criterion]
    assert selector.uncovered_paths([],[path])==[path]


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
