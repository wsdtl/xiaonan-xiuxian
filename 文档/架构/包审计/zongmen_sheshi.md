# features/zongmen_sheshi

## 身份

- 包：`plugins/xiuxian/game/features/zongmen_sheshi`
- owner：本宗芥子空间炼丹/炼器/炼阵设施玩法投影
- 公开面：FacilityFailure、FacilityUnknown、FixedGrade、PageInvalid、ThreePhasesInvalid、SectAlchemyPreview、SectCraftResult、SectFacilityFeature、SectFacilityFeatureError、SectFacilityPage、SectForgingPreview、SectFormationPreview

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `alchemy_categories/grades/formation_catalog` | 设施 | 分类/品级/阵法目录 | 无 |
| `page(...)` | 人物/设施/分页 | 设施页面 | PageInvalid |
| `preview(...)` | 人物/配方/器律/阵法 | 制作预览 | FacilityFailure |
| `replay/craft(...)` | 请求/制作 | 事务结果/回执 | FacilityFailure/Conflict |

## 错误出口

- SectFacilityFeatureError 是玩法错误；FacilityFailure 是可映射回执的业务失败。
- 只做设施页面/预览投影；成本、材料、制作事务在 core/sect_facilities。

## 调用方向

- 允许：features、cmd、web 使用公开面。
- 禁止：zongmen_sheshi 反向 import web/cmd；不直接写资产。

## 出口与测试

- 无 HTTP/命令出口；由演阵台/宗门炼制页面与命令调用。
- 判据：宗门炼制、演阵台页面、宗门设施。
