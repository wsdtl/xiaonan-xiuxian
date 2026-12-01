# launch/adapter/local

## 身份

- 包：`launch/adapter/local`
- owner：本地命令事件、匹配规则、处理器与回复管理
- 公开面：LocalCommandEvent、LocalCommandMatch、LocalCommandRule、LocalDispatchResult、LocalEventHandler、LocalReply、current_local_event、dispatch、local_command_event、local_manager

## 公开对象

| 名称 | 职责 |
| --- | --- |
| LocalCommandEvent/local_command_event/current_local_event | 本地命令事件 |
| LocalCommandMatch/LocalCommandRule/LocalEventHandler | 命令匹配与处理器 |
| LocalDispatchResult/LocalReply/local_manager | 分发结果、回复、管理器 |
| dispatch | 本地分发入口 |

## 边界

- 只做本地驱动器的命令分发；不解析 QQ 协议、不写游戏状态。
- 通过 launch.adapter 的公共入口暴露；业务不直接依赖内部实现。

## 出口与测试

- 无 HTTP 路由；由 launch.adapter.dispatch_local_message 调用。
- 判据：模板动作调用、判据选择与隔离、页面模块契约。
