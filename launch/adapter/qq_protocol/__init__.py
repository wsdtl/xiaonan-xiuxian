"""QQ 协议层导出。

本项目只保留官方网关 WebSocket 长连接（`launch.adapter.qq_ws`）。命令匹配、
守卫、事件解析和回复管理器都在本包实现一份；网关 opcode、心跳、重连和关闭码
处理在 qq_ws。

本文件刻意保持精简：只转发业务真正需要的公共名称，不再逐个导入内部实现
模块。原因是 `launch/adapter/registry.py` 在**每个命令注册时**都会导入两个
QQ 驱动器，一旦本文件顺手把 manager / render / payload 全链拉进来，任何一个
环节出问题都会让所有游戏命令注册失败、服务起不来。
"""

from .depends import current_qq_event
from .depends import current_qq_event_id
from .depends import current_qq_event_type
from .depends import current_qq_group_openid
from .depends import current_qq_interaction_id
from .depends import current_qq_message_id
from .depends import current_qq_payload
from .depends import current_qq_send_target
from .depends import current_qq_platform_user_id
from .target import QqSendTarget
from .target import qq_group_target
from .target import qq_private_target

__all__ = (
    "QqSendTarget",
    "current_qq_event",
    "current_qq_event_id",
    "current_qq_event_type",
    "current_qq_group_openid",
    "current_qq_interaction_id",
    "current_qq_message_id",
    "current_qq_payload",
    "current_qq_platform_user_id",
    "current_qq_send_target",
    "qq_group_target",
    "qq_private_target",
)
