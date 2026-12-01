# launch

## 身份

- 包：`launch`
- owner：应用框架公共入口、配置、生命周期、调度器、日志
- 公开面：C、FastAPIAllowed、FastAPIIncludeRouter、FastAPIMount、LOGGING_CONFIG、OnEvent、Scheduler、config、lifespan、logger

## 公开函数/对象

| 名称 | 职责 |
| --- | --- |
| config/lifespan | 全局配置与应用生命周期 |
| FastAPIAllowed/FastAPIIncludeRouter/FastAPIMount | FastAPI 挂载能力 |
| OnEvent | 事件装饰器 |
| Scheduler | 调度器 |
| logger/C/LOGGING_CONFIG | 日志与颜色 |

## 边界

- launch 是框架组合根，不 import 游戏业务包。
- 协议/驱动器能力在 launch.adapter；消息协议在 message。
- 业务只从这里取配置、生命周期、调度和日志，不反向依赖游戏层。

## 出口与测试

- 无 HTTP 路由；由 main/组合根与各插件使用。
- 判据：插件启动、包边界、航道周期、判据选择与隔离。
