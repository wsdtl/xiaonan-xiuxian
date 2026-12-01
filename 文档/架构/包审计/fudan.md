# features/fudan

## 身份

- 包：`plugins/xiuxian/game/features/fudan`
- owner：人物/道侣服丹、自动用药设置与结果投影
- 公开面：MedicineFailure、MedicineUnknown、AutoMedicineRequest、AutoMedicineResult、AutoMedicineSettingError、MedicineFeature、MedicineFeatureConflictError、MedicineFeatureError、MedicineUseRequest、MedicineUseResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `use(request)` | 服用请求 | 使用结果 | MedicineFailure/Conflict |
| `set_automatic(request)` | 自动用药设置 | 保存结果 | SettingError/Failure |

## 错误出口

- MedicineFeatureError 是玩法错误；MedicineFeatureConflictError 表示并发；MedicineFailure 可映射回执。
- 丹药事实来自 core/medicine；资产/状态写入由 core + asset 事务完成。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：fudan 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由服丹命令和自动用药设置调用。
- 判据：服丹与特殊改造、恢复丹双资源、道侣使用。
