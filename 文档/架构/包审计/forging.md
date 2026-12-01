# core/forging

## 身份

- 包：`plugins/xiuxian/game/core/forging`
- owner：炼器器律、武器阶段、材料评估、预览与炼器事务
- 公开面：ForgingAssessment、ForgingConflictError、ForgingError、ForgingLaw、ForgingLawEntry、ForgingLawList、ForgingMaterial、ForgingMaterialError、ForgingMissingMaterial、ForgingOverview、ForgingPreview、ForgingResult、ForgingService、ForgingStatus、ForgingUnavailableError、WeaponAdvance、WeaponStage

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载器律/阶段规则 | 规则错误 |
| `law/laws/material_name/requirements` | 阶段/器律 | 器律与需求 | Material/Unavailable |
| `assess/overview/list_laws/preview` | 人物/选择 | 评估/总览/预览 | Conflict/Material |
| `advance_weapon/stages/weapon_stage` | 武器等级 | 阶段推进/投影 | 规则错误 |
| `forge(command)` | 炼器命令 | 事务结果/回执 | Conflict/Material/Unavailable |

## 错误出口

- ForgingError 是基类；Conflict、Material、MissingMaterial、Unavailable 分别对应并发、材料、缺料、不可用。
- 器律与阶段判断在核心；web 只读。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：forging 反向 import features/cmd/web。
- 武器写入只在核心事务内完成。

## 出口与测试

- 无 HTTP/命令出口；由炼制命令、装配台和宗门炼制页面调用。
- 判据：个人炼制事务、宗门炼制、装配台页面。
