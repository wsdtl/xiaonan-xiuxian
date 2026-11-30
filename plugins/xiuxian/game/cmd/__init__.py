"""发现并注册修仙聊天命令。"""

from importlib import import_module
from pathlib import Path
from pkgutil import walk_packages


def _register_commands() -> None:
    package_path = [str(Path(__file__).parent)]
    components = sorted(
        walk_packages(package_path, prefix=f"{__name__}."),
        key=lambda item: item.name,
    )
    for component in components:
        if component.ispkg:
            import_module(component.name)


_register_commands()
