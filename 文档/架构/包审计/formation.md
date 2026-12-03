# core/formation

## 身份

- 包：`plugins/xiuxian/game/core/formation`
- owner：阵法定义、品级、材料、成阵/布阵与战斗阵法投影
- 公开面：FormationActivationPlan、FormationArmResult、FormationAssessment、FormationBattleProfile、FormationCandidate、FormationChoiceError、FormationConflictError、FormationDefinition、FormationEntry、FormationError、FormationMaterial、FormationMaterialError、FormationNodeRules、FormationOverview、FormationPrepared、FormationPreview、FormationRequirement、FormationResult、FormationService、FormationSnapshot、FormationStatus、FormationUnavailableError

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载阵法定义/品级 | 规则错误 |
| `fixed_grade_text` | 可追加品级、固定配方品级 | 生成三相投入被拒绝时的玩家提示 | 无 |
| `formations/definition/requirements` | 阵法 | 定义与材料需求 | Choice/Material 错误 |
| `assess/preview/overview` | 人物/选择 | 评估/预览/总览 | Conflict/Unavailable |
| `form/arm` | 成阵/布阵命令 | 事务结果/回执 | Conflict/Material |
| `prepared/snapshot/activation_plan` | 人物/快照 | 当前阵法/激活计划 | Conflict |
| `battle_profile` | 阵法/参数 | 战斗投影 | 规则错误 |

## 错误出口

- FormationError 是基类；Choice、Conflict、Material、Unavailable 分别对应选择、并发、材料、不可用。
- 布阵/成阵事务冲突先查回执，再决定回放或抛冲突。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：formation 反向 import features/cmd/web。
- 阵法写入只在核心；web 只读评估/预览。

## 出口与测试

- 无 HTTP/命令出口；由宗门炼制、演阵台和战斗服务调用。
- 判据：宗门炼制、演阵台页面、战斗阵法投影。
