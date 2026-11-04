"""判据 存档-004｜数据不被写回

域：存档
规则来源：正式 JSON 只读、运行期状态只落 SQLite
判什么：派发命令前后 data/ 下文件集合与内容 sha1 完全不变。
不判什么：不判存档内容、命令回执与页面展示。
覆盖：见 COVERS。
反例：命令把状态写回 data/ 下任一 JSON。
"""
from tests.支持.审查.数据不被写回 import main

COVERS = (
    "data/",
    "game/",
    "launch/",
)
ALWAYS = False


def test_data_not_written_back() -> None:
    assert main() == 0
