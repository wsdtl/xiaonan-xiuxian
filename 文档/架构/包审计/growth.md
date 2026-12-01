# core/growth

## 身份

- 包：`plugins/xiuxian/game/core/growth`
- owner：人物与道侣共用的等级、境界、属性成长
- 公开面：base_attribute_names、resolve_base_attribute_growth、ExperienceAdvance、GrowthError、GrowthService、GrowthStatus、RealmDefinition、UnitResources

## 公开函数

| 方法/函数 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载境界/成长规则 | GrowthError |
| `realm/next_realm/realm_for_level` | 境界/等级 | 境界定义 | GrowthError |
| `experience_required` | 等级 | 所需经验 | GrowthError |
| `advance_cultivator/advance_breakthrough` | 成长输入 | 经验推进 | GrowthError |
| `cultivator_attribute_growth` | 属性 | 成长结果 | GrowthError |
| `base_attribute_names/resolve_base_attribute_growth` | 无/属性 | 基础属性名/成长 | 规则错误 |

## 错误出口

- GrowthError 表示境界/等级/成长契约不允许。
- 纯计算；不写角色状态，调用方组合角色事务。

## 调用方向

- 允许：core、features、cmd 从包顶层使用。
- 禁止：growth 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由角色、道侣、突破/培养调用。
- 判据：培养升阶、道侣培养、角色资源。
