# 晓楠修仙

QQ 文字修仙游戏：Python 3.12 及以上版本，FastAPI + SQLite。规则与内容住在 `plugins/xiuxian/data/` 的 JSON 里，Python 只做读取、编排、结算与展示。

> [系统架构.md](文档/架构/系统架构.md) 管服务与依赖，[微服务边界规范.md](文档/架构/微服务边界规范.md) 管导入边界，[核心设定.md](文档/设计/核心设定.md) 管玩法，[战斗构筑与兵势边界.md](文档/设计/战斗构筑与兵势边界.md) 管构筑/武器/兵势，[说明模版.md](文档/规范/说明模版.md) 管写法。

## 改哪儿，读哪几份

| 要改的东西 | 读这几份 |
| --- | --- |
| 数据结构、组件与 schema | [文档/规范/数据目录与装载.md](文档/规范/数据目录与装载.md)、[文档/规范/启动装载与Schema.md](文档/规范/启动装载与Schema.md)、[文档/规范/数据编排与数值口径.md](文档/规范/数据编排与数值口径.md) |
| 编号、品级、属性 | [文档/规范/启动装载与Schema.md](文档/规范/启动装载与Schema.md)、[plugins/xiuxian/data/基础/说明.md](plugins/xiuxian/data/基础/说明.md) |
| 品级、器阶、敌人阶级的区别与存储 | [文档/设计/分级体系.md](文档/设计/分级体系.md) |
| 战斗规则与卡面文本 | [文档/设计/战斗规则总纲.md](文档/设计/战斗规则总纲.md)、[plugins/xiuxian/data/战斗/说明.md](plugins/xiuxian/data/战斗/说明.md)、[文档/规范/卡面文本规范.md](文档/规范/卡面文本规范.md) |
| 某个玩法 | `plugins/xiuxian/data/玩法/<域>/<组件>/说明.md` |
| 命令、消息、按钮 | [plugins/xiuxian/game/cmd/说明.md](plugins/xiuxian/game/cmd/说明.md)、[message/消息协议说明.md](message/消息协议说明.md) |
| 某个核心服务 | `plugins/xiuxian/game/core/<包>/说明.md`（只留关键服务） |
| 启动与组合根 | [文档/架构/启动与组合根.md](文档/架构/启动与组合根.md)、[plugins/xiuxian/game/startup/说明.md](plugins/xiuxian/game/startup/说明.md)、[系统架构.md](文档/架构/系统架构.md) |
| 插件装配、启停与交付验收 | [平台与游戏组件边界](文档/架构/平台与游戏组件边界.md) |
| 通信适配 | [launch/adapter/说明.md](launch/adapter/说明.md) |
| 展示页 | [plugins/xiuxian/static/说明.md](plugins/xiuxian/static/说明.md) |
| 战报页与动画接口 | [战报动画接口.md](文档/接口/战报动画接口.md)、[plugins/xiuxian/static/说明.md](plugins/xiuxian/static/说明.md) |
| 判据与工具 | [tests/说明.md](tests/说明.md)、[tools/说明.md](tools/说明.md) |

完整文档入口见 [文档索引](文档/说明.md)。装载数量、命令与服务状态以启动输出为准。

## 目录

```text
plugins/xiuxian/data/          定义、规则、内容与展示 JSON
plugins/xiuxian/database/  玩家存档与运行日志（不进版本库）
plugins/xiuxian/templates/ Markdown 分支模板
database/                     平台身份库与备份（不进版本库）
plugins/xiuxian/game/core/     跨玩法公共微服务
plugins/xiuxian/game/features/ 具体玩法微服务
plugins/xiuxian/game/cmd/      聊天命令、按钮与消息回执
plugins/xiuxian/game/api/      HTTP 路由与数据响应
plugins/xiuxian/game/startup/  启动契约
plugins/xiuxian/game/app.py    唯一组合根
launch/        Local、QQ、HTTP、生命周期与统一身份端口
api/           平台统一入口：页面注册、主人 session、公开/后台壳
assist_router/ QQ openid / group_openid 与真实 QQ 号/群号对齐
message/       通用消息协议
plugins/xiuxian/web/           展示页面（每页一目录：正文、样式、脚本）
plugins/xiuxian/static/        图片资源
plugins/status/             服务器状态命令（无 manifest，status/状态）
tools/         数据生成器与原始参数（按需，不强制）
tests/         判据与运行器
文档/          稳定的设计、架构、规范、接口与运维依据
_输出/         可删除的中间产物、审查报告、一次性运维脚本
.runtime/      运行期状态、备份与控制台媒体
log/           运行日志
BUILD/         可重新生成的发布产物
```

## JSON 驱动边界

- 业务契约只保留当前形状，缺失必需字段直接拒绝，不根据当前定义补造历史；数据库结构演进（自动补列、列改名等）保留。
- 存档只保存资产、永久事实和必须保留的身份／活动数据；邀请、待办与日志放临时数据库，不在存档另存正文副本。资产交割所需的防重复事实随资产同事务保存。

- `plugins/xiuxian/data/<大类>/<组件>/{定义,规则,内容,展示}`；组件名与大类同名时省略一层。
- 唯一入口是 `plugins/xiuxian/data/基础/读取规则.json`，每包另有 `组件.json`；一份正式 JSON 必须且只能匹配一条规则。
- Python 只固定读取这份引导文件，不硬编码业务目录；运行期不扫描、不热重载，改完必须重启。
- `data` 不保存数据库、备份或运行媒体；数据库进 `database/`，备份与控制台媒体进 `.runtime/`。
- 判据与固定测试输入在 `tests/`；生成器与原始参数在 `tools/`；一次性分析、评分、平衡与运维产物在 `_输出/`，不参与游戏裁定。
- 每个组件一份 `说明.md`：写行为、数据集与边界，不复述代码。

## 启动

Windows 用 `start.bat`，Linux/Docker 用 `bash start.sh`；脚本会先建并验证 `.venv`，缺依赖时安装 `requirements.txt`。

证书目录 `certs/` 启动时自建；**HTTP 还是 HTTPS 由证书实际在不在决定**：没配或文件不在就走 HTTP，两个文件都在才走 HTTPS。

地址取自 `.env` 的 `SERVER_HOST` 与 `SERVER_PORT`（示例见 `.env.example`）。公开页面：`/info`、`/baike`、`/world-map`、`/battle/<战报编号>`、`/assembly`、`/lingbao`、`/wanzhen`、`/lianzhen`、`/butian`、`/tongquetai`、`/jiaoyi`；后台：`/admin`、`/admin/console`、`/assist-router`。隐藏命令「天道后台」提供平台聊天台链接。聊天台用主人会话鉴权，登录密码由 `WEB_CONSOLE_PASSWORD` 提供。游戏进程不加载 `tools`。

系统级平台入口 `api/` 由 `ROUTER_FOLDERS` 挂载：公开门户 `/`、主人登录 `/login`、owner 壳 `/admin` 与页面注册表；它只 import `launch`，不 import `game` / `assist_router`。页面注册与调用方式见 [api/说明.md](api/说明.md)。

`PLUGINS_ENABLED` 控制载入的插件，默认修仙与服务器状态。显式设置 `[]` 时只运行平台。插件目录、设置方法和升级验收见 [平台与游戏组件边界](文档/架构/平台与游戏组件边界.md)。

QQ 统一身份由 `assist_router` 维护：官方 openid 解析到 internal_id，QQ 号只作外部展示/业务身份，openid 是当前平台通道；游戏主键始终是 internal_id。未绑定 QQ 的用户可正常进入游戏，换 openid 不做自动匹配，冲突写入 `routing_conflict` 由绑定页人工处理。只保留官方 WebSocket 驱动。
消息头只显示 display_code（群聊 4 位群代码 + 4 位用户代码，私聊 4 位用户代码）；未绑定 QQ/群号的字段出无边框按钮。`OWNER_INTERNAL_ID` 是 JSON 列表，可填写内部 ID 或已绑定的 QQ 号。列表内账号可在群聊使用 `br@目标 QQ号` / `bq 群号`，空列表关闭绑定命令，冲突保留原绑定。

## 打包发布

图片资源通过 `plugins/xiuxian/static/images/` 单独交付。新检出后，先从完整工作区复制该目录，再打包。发布判据检查包内正式数据引用的图片及七张 256×256 PNG 活动开场图。

```bat
.venv\Scripts\python.exe -X utf8 build.py
```

发布包包含平台资源、插件、规则数据和运行用 Markdown 模板。普通说明文档通过 `--含说明` 附带。打包器在同级临时目录组包并核对复制结果，通过后替换原 `BUILD/`。模板语法、片段引用、图片规格与隔离启动由插件启动判据验证。部署时将发布包覆盖到安装目录，按包内 `构建信息.json` 核对需清理的旧文件和旧代码目录。存档、配置、日志、运行状态与证书由部署目录管理。

更新包含构筑、功法或真意改名时，用发布包里的 `plugins/xiuxian/data/战斗/内容/构筑`、`功法`、`真意` 三个完整目录替换安装目录中的对应版本，避免旧文件残留导致同编号重复装载。

## 验证

```powershell
# 按工作区变更选中判据并运行
.venv/Scripts/python.exe -X utf8 tests/运行器/主程序.py

# 只列出会跑哪些判据
.venv/Scripts/python.exe -X utf8 tests/运行器/主程序.py --list
```

判据在 `tests/判据/`，按域分目录。日常按变更选择，阶段收口可显式使用 `--all --reason "阶段收口"`。选择和覆盖规则见 [判据说明](tests/说明.md)。

`pytest` 不在 `requirements.txt` 里，需单独安装。所有判据使用独立临时数据库，不读取或修改 `database/`。判据挡下改动时先改做法，不改判据口径。

## 静态检查

`ruff` 同样不在 `requirements.txt` 里，需单独安装：

```powershell
.venv\Scripts\python.exe -m pip install ruff
.venv\Scripts\python.exe -m ruff check .
```

规则集与理由在 `pyproject.toml` 的 `[tool.ruff.lint]`：只开 `F`（未定义名、未使用导入、重复定义、`__all__` 里的幽灵名）、`BLE`（裸 `except` 必须显式 `# noqa: BLE001 - 原因`）、`A`（遮蔽内建名必须显式说明）。格式类规则一律不开——这个项目的行长与导入顺序有大量有意为之的取舍。

推送与 PR 由 `.github/workflows/ci.yml` 跑一次全量判据加静态检查，本地不必重复跑全量。
