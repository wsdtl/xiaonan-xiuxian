# features/lianqi

## 身份

- 包：`plugins/xiuxian/game/features/lianqi`
- owner：炼器命令入口、器律目录、预览与结果投影
- 公开面：ForgingEntry、ForgingFeature、ForgingFeatureError、ForgingLawList、ForgingOverview、ForgingPreview、ForgingResult、ForgingMaterial

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `enter_direct/enter_catalog` | 人物/命令 | 入口结果 | ForgingFeatureError |
| `overview/laws/material_name/preview` | 人物/阶段 | 总览/器律/预览 | ForgingFeatureError |
| `forge` | 炼器命令 | 结果/回执 | ForgingFeatureError |

## 错误出口

- ForgingFeatureError 是玩法错误，映射 core/forging 的业务失败。
- 器律、材料、成品事务在 core/forging；feature 只做入口与投影。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：lianqi 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由炼器命令调用。
- 判据：个人炼制事务、装配台页面。
