# core/sect_facilities

## 身份

- 包：`plugins/xiuxian/game/core/sect_facilities`
- owner：本宗芥子空间炼丹/炼器/阵法三座生产建筑的规则与事务
- 公开面：SectAlchemyPreview、SectCraftResult、SectFacility、SectFacilityEntry、SectFacilityError、SectFacilityPage、SectFacilityService、SectFacilityStatus、SectForgingPreview、SectFormationPreview

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载设施规则、费用与折扣 | 规则错误 |
| `facility/cost` | 设施/品级 | 设施定义与费用 | SectFacilityError |
| `in_cave/forging_page/alchemy_page/formation_page` | 人物/分页 | 宗门设施页面 | SectFacilityError |
| `preview_forging/preview_alchemy/preview_formation` | 人物/选择 | 三座设施的预览 | SectFacilityError |
| `forge/refine/form` | 制作命令 | 宗门制作事务/回执 | SectFacilityError |

## 错误出口

- SectFacilityError 是本包业务错误；未入宗门、园区/洞府限制等由核心或 feature 映射。
- 制作事务冲突先查回执，再决定回放或抛冲突。

## 调用方向

- 允许：features/zongmen_sheshi、cmd、web 从包顶层使用。
- 禁止：sect_facilities 反向 import features/cmd/web。
- 设施成本/折扣/制作事务在本核心；页面只读预览。

## 出口与测试

- 无 HTTP/命令出口；由宗门炼制与演阵台页面调用。
- 判据：宗门炼制事务、演阵台页面、宗门设施。
