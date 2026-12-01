# features/tongquetai

## 身份

- 包：`plugins/xiuxian/game/features/tongquetai`
- owner：铜雀台预览、归流/夺元结算与结果投影
- 公开面：SeizeFailure、SeizeUnknown、SeveredTreasure、TongquetaiConflictError、TongquetaiError、TongquetaiFeature、TongquetaiOutcome、TongquetaiPreview、TongquetaiRequest、TongquetaiSettlement

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `actions` | 是否有丹 | 可用动作 | 无 |
| `preview(id)` | 人物 | 铜雀台预览 | TongquetaiError |
| `settle(request)` | 归流请求 | 结算结果 | TongquetaiError/Conflict/SeizeFailure |

## 错误出口

- TongquetaiError 是玩法错误；TongquetaiConflictError 表示并发；SeizeFailure 可映射回执，SeizeUnknown 表示目标/状态未知。
- 道侣/丹药/资产事务在 core/companion + character + asset；feature 只做预览与结算投影。

## 调用方向

- 允许：features、cmd、web 使用公开面。
- 禁止：tongquetai 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由铜雀台命令/页面调用。
- 判据：铜雀台页面、道侣使用、角色资源。
