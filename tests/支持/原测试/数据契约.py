"""数据契约判据的共享导入、常量与夹具。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from game.core.combat import expand_build_section
from game.core.data import JsonDataError, JsonDataService

DATA_ROOT = Path(__file__).resolve().parents[3] / "data"


@pytest.fixture(scope="module")
def data_service() -> JsonDataService:
    service = JsonDataService(DATA_ROOT)
    service.initialize(expand=expand_build_section)
    return service
