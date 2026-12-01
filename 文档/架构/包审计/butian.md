# features/butian

## 身份

- 包：`plugins/xiuxian/game/features/butian`
- owner：裂天原补天入口、目标/丹/境界解析、结果投影
- 公开面：MendFailure、MendUnknown、ButianConflictError、ButianError、ButianFeature、ButianResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `apply_from_text/apply` | 人物/文本 | 补天结果/回执 | ButianError/Conflict/MendFailure |
| `page` | 人物 | 补天页面数据 | ButianError |

## 错误出口

- ButianError 是玩法错误；ButianConflictError 表示并发；MendFailure 可映射回执，MendUnknown 表示目标/药品/节点未知。
- 补天状态/资产写入由 core/companion + character + asset 事务完成；feature 只做入口与页面投影。

## 调用方向

- 允许：features、cmd、web 使用公开面。
- 禁止：butian 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由补天命令/页面调用。
- 判据：补天页面、道侣培养、角色改造。
