> 先完整读取并执行 C:\Users\16841\.dsh\AGENTS.md
> 读完再回第一句话。

## 本项目执行门禁

1. 开工前运行：

   ```powershell
   python -X utf8 tools\开工检查.py --task "任务" --accept "验收命令"
   ```

   记录已写入 `.runtime/preflight.json`；未记录不得提交。

2. 日常测试只用变更选择：

   ```powershell
   python -X utf8 tests\运行器\主程序.py
   ```

3. 只有阶段收口或用户明确要求才跑全量，且必须写原因：

   ```powershell
   python -X utf8 tests\运行器\主程序.py --all --reason "阶段收口"
   ```

4. 提交钩子已指向 `.githooks`；开工记录缺失、HEAD 变化或必读文档变化时提交会被拒绝。

## 代码风格（依赖方向与职责归属）

> 取代原 `文档/架构/包审计/` 手写清单——那套文档只做「名字写没写进文档」的机械比对，拦不住语义越界（如 weapon_text.py 重复翻译兵势），还每次改 `__all__` 都要手动同步，已废弃删除。真正的约束是下面几条，写死在这里当风格遵守；「包列表/公开面/数量」由 `tools/边界清单.py`、`tools/插件模块清单.py`、`tools/框架模块清单.py` 从源码 AST 自动生成，不手写。

1. **依赖方向单向**：`core → core/launch`，`features → core`，`cmd → features / core 公开面`，`web → core 公开面`。禁止反向（core 不得 import features/cmd/web）。
2. **features 只读 core 顶层公开面**：`from ...core.xxx import 名字` 只能取 `xxx/__init__.py` 的 `__all__`；不得 `from ...core.xxx.service import ...` 或 `core.xxx.子模块`（绕过顶层直取实现模块）。此条有 `包边界.py` 判据兜底。
3. **每个领域只有一个解释权 owner**：把「规则 JSON/能力树 → 玩家文本」这类翻译，只能由该领域的 core 模块提供（如战斗文本归 `core/combat`）。feature 不得自己再写一套解析/翻译去复刻 core 已具备的能力。
4. **重复实现上限 = lambda**：只有「一眼能看懂、lambda 能表达」的小逻辑（如 `int(v) if v==int(v) else v` 去 .0、`f"{v}%"` 拼百分号）才允许各处自写；超过 lambda 能表达的（多行解析、多字段组装、带分支翻译）就是重复，必须收口到唯一 owner。
5. **展示原语只读**：core 的展示/翻译函数（card_text 等）只读数据、产出文本，不得借展示函数写状态。
6. **错误出口不写存档**：纯计算/翻译服务不写存档、不做副作用；结算事务由调用方组合。

## 战报动画（web/battle）改动流程

> 战报动画属于「视觉演出」，方向极易跑偏、来回返工代价高。凡涉及排兵布阵、箭头、连锁、结算、血条、旗帜等视觉行为的改动，一律先出草稿，草稿经用户确认通过后才准动代码。

1. **先草稿后代码**：先在文字里讲清「分几阶段、每个阶段视觉上发生什么、关键改动点、需要用户拍板的细节」，等用户明确说「草稿对 / 通过」再改 `app.js` / `enhance.css` / `style.css`。
2. **草稿不写代码**：草稿只描述视觉时序与行为，不贴代码、不直接改文件。
3. **细节先问清**：涉及两条代价不同的视觉路线（如放射直线 vs 折线、正序 vs 逆序结算），用 `ask_user_question` 弹窗问清，不擅自猜方向。
4. **改前先核查机制**：动连锁/箭头/结算相关逻辑前，先回 `game/core/combat`（engine.py / mechanics.py / animation.py / models.py）核查「主动/极主动/应对/极应对/应式/极应式」的连锁继续机制与事件真实时序，再回来核对草稿，避免把演出层时序建立在错误的事件顺序上。
