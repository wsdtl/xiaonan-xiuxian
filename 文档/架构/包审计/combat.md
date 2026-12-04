# core/combat

## 身份

- 包：`plugins/xiuxian/game/core/combat`
- owner：战斗规则、构筑形状、响应链、战报结算与战斗展示原语
- 公开面：final_speed、base_attribute_names、growth_attribute_names、treatment_multiplier、CombatLoadout、SlotRef、StandingBaseSources、BUILD_SECTIONS、BattleEvent、BuildContractError、CombatBuildRef、CombatFieldResult、CombatFieldSpec、CombatFormationResult、CombatFormationSpec、CombatGroupSpec、CombatInjurySpec、CombatMedicineSpec、CombatMomentumSpec、CombatReportSpec、CombatRequest、CombatResult、CombatService、CombatStatus、CombatStatusSpec、CombatantReportSpec、CombatantResult、CombatantSpec、MAX_CHAIN_LINKS、MergedResult、ResponseChain、ResponseChainError、ResponseEntry、ResponseWindow、StatusResult、prepare_weapon_momentum、generate_five_elements、root_elements、load_build_contracts、card_display_sections、card_lines、effect_lines、event_phrase、listener_lines、ActionGaugeEffect、AtomicChange、AddStatusEffect、DamageEffect、PayCostEffect、TriggerSkillEffect、EffectDisplay、EffectHeading、EffectSequence、FormEffect、StatusAttributeChange、SurvivalEffect、InlineEffectGroup、ResourceEffect、CardSection、PassiveSkillDisplay、ListenerCondition、NumericCondition、DisplayReference、DisplayTarget、SkillSelection、StatusSelection、DisplayValue、TargetSelection、ValueAggregate、ValueCalculation、ValueRandom、ValueRead、ProbabilityCondition、StatusCondition、SkillDisplay、StandingAbilityDisplay、card_line、ListenerDisplay、environment_effects、listener_display、is_base_attribute、validate_build_templates、validate_builds

## 公开函数

| 方法/函数 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载战斗规则与战报目录 | 规则/构建错误 |
| `execute(request)` | `CombatRequest` | `CombatResult`，只读战斗计算 | 构建/响应链错误 |
| `report_catalog()` | 无 | 战报目录 | 无 |
| `build_report_animation(report)` | 战报载荷 | 动画投影 | 载荷错误 |
| 构筑/效果函数 | 契约对象 | 属性/效果/展示投影 | 契约错误 |

## 错误出口

- `BuildContractError`：构筑/规则契约错误。
- `ResponseChainError`：响应链不合法。
- 战斗服务不写存档；结算事务由调用方组合。

## 调用方向

- 允许：core 战斗相关服务、features、cmd、web 从包顶层使用契约与纯计算。
- 禁止：combat 反向 import features/cmd/web；不读数据库。
- 展示原语可从 core 公开面读取，但不能借展示函数写状态。

## 出口与测试

- 无 HTTP/命令出口；由战斗/切磋/宗门战/探险玩法调用。
- 判据：战斗系列、链内核、契约形状、展示文本、页面模块。
