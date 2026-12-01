# core/bloodline

## 身份

- 包：`plugins/xiuxian/game/core/bloodline`
- owner：血脉规则、DNA 生成/匹配/繁衍与族谱状态
- 公开面：Bloodline、BloodlineRules、BloodlineService、BloodlineStatus、GenderDefinition、GROUPS、awaken_multiplier、breed、dna_matches_gender、format_dna、gender_of_dna、load_bloodline_rules、matched、parse_dna、random_dna

## 公开函数

| 方法/函数 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize/status` | 无 | 装载血脉规则 | 规则错误 |
| `gender_definition/rules` | 无 | 性别/规则定义 | 无 |
| `plan_dna/dna_mutation/dna_guard` | 人物/DNA | DNA 计划/状态变更 | 规则错误 |
| `genealogy_snapshot/genealogy_state` | 人物 | 族谱快照 | 规则错误 |
| `bloodline_fixed/bloodline_percentages/awaken/bloodlines` | DNA | 血脉加成/觉醒 | 规则错误 |
| `breed/random_dna/matched` | 父母/随机源 | DNA 结果 | 规则错误 |

## 错误出口

- 无专用公开 Error 类；非法 DNA/规则抛数据或契约错误。
- 随机可注入 random.Random 复现；状态变更走数据库计划。

## 调用方向

- 允许：core、features、cmd 从包顶层使用。
- 禁止：bloodline 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由建角、生育/传位、角色属性调用。
- 判据：生育求子传位、角色培养、血脉数据。
