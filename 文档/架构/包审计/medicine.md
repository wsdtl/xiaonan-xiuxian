# core/medicine

## 身份

- 包：`plugins/xiuxian/game/core/medicine`
- owner：丹药定义、恢复/战斗/突破丹药、自动用药设置
- 公开面：from_payload、medicine_resource、to_payload、breakthrough_medicine、BattleMedicine、MedicineError、MedicineService、MedicineStatus、PreparedBattleMedicine、RecoveryMedicine、RecoveryMedicineStack

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载丹药定义/规则 | 规则错误 |
| `recovery_stacks` | 人物 | 恢复丹库存 | MedicineError |
| `resolve/recovery/battle` | 丹药号/品级 | 丹药事实 | MedicineError |
| `prepared_status` | 战斗丹药 | 战斗状态规格 | 契约错误 |
| `breakthrough_medicines` | 境界 | 突破丹药候选 | MedicineError |
| `from_payload/to_payload` | 载荷 | 序列化/反序列化 | 契约错误 |

## 错误出口

- MedicineError 表示丹药不存在、品级不匹配或不可用。
- 丹药事实只读；资产扣减由 asset/角色服务事务完成。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：medicine 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由服丹、战斗准备、突破和页面调用。
- 判据：服丹与特殊改造、恢复丹双资源、战斗丹药。
