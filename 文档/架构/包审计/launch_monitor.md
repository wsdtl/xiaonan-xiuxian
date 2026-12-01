# launch.monitor

## 身份

- 包：`launch.monitor`
- owner：平台消息监测、主人身份执行；不自动创建游戏用户
- 公开面：DEFAULT_LIMIT、MessageMonitor、MonitorDispatcher、MonitorExecution、MonitorRecord、OwnerProvider

## 公开函数/对象

| 名称 | 职责 |
| --- | --- |
| MonitorRecord | 只读平台消息快照 |
| MonitorExecution | 主人身份执行结果 |
| MessageMonitor | 最近消息缓存、订阅、执行 |
| DEFAULT_LIMIT/OwnerProvider/MonitorDispatcher | 缓存上限与注入端口 |

## 边界

- 只观察平台消息、只执行命令；不创建账号、不写游戏存档。
- 没有主人或 dispatcher 时失败关闭。
- 不 import 游戏业务服务。

## 出口与测试

- 无 HTTP 路由；由 launch 组合根装配。
- 判据：插件启动、身份内部、主人绑定。
