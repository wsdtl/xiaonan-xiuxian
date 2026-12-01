# features/daolv_shiyong

## 身份

- 包：`plugins/xiuxian/game/features/daolv_shiyong`
- owner：道侣使用丹药/器律、独立解析与规则
- 公开面：CompanionUseFailure、CompanionUseUnknown、DaolvShiyongConflictError、DaolvShiyongError、DaolvShiyongFeature、DaolvShiyongResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `status()` | 无 | 是否就绪 | 无 |
| `use(...)` | 使用命令 | 使用结果 | DaolvShiyongError/Conflict |

## 错误出口

- DaolvShiyongError 是玩法错误；Conflict 表示并发/回执冲突；CompanionUseFailure 是回执失败。
- 使用规则独立于玩家使用档案；资产/状态写入由 core/companion + asset 事务完成。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：daolv_shiyong 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由道侣使用命令调用。
- 判据：道侣使用、服丹与特殊改造。
