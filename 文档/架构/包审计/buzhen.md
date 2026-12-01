# features/buzhen

## 身份

- 包：`plugins/xiuxian/game/features/buzhen`
- owner：布阵/成阵入口；把核心“需要挑选”的领域结果再导出给命令层
- 公开面：FormationChoiceError、FormationArmFeature、FormationArmFeatureError、FormationArmResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `arm` | 人物/阵法 | 布阵结果 | FormationArmFeatureError/ChoiceError |

## 边界

- 只做入口与错误再导出；阵法写入在 core/formation。
- FormationChoiceError 是命令层需要的领域选择信号，不重新拼规则。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：buzhen 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由布阵命令调用。
- 判据：演阵台页面、宗门炼制、阵法。
