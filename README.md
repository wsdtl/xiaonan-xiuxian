# 晓楠修仙

QQ 文字修仙游戏：Python 3.12 + FastAPI + SQLite。规则与内容住在 `data/` 的 JSON 里，Python 只做读取、编排、结算与展示。

> [系统架构.md](文档/架构/系统架构.md) 管服务与依赖，[微服务边界规范.md](文档/架构/微服务边界规范.md) 管导入边界，[核心设定.md](文档/设计/核心设定.md) 管玩法，[战斗构筑与兵势边界.md](文档/设计/战斗构筑与兵势边界.md) 管构筑/武器/兵势，[说明模版.md](文档/规范/说明模版.md) 管写法。

## 改哪儿，读哪几份

| 要改的东西 | 读这几份 |
| --- | --- |
| 数据结构、组件与 schema | [文档/规范/数据目录与装载.md](文档/规范/数据目录与装载.md)、[文档/规范/启动装载与Schema.md](文档/规范/启动装载与Schema.md)、[文档/规范/数据编排与数值口径.md](文档/规范/数据编排与数值口径.md) |
| 编号、品级、属性 | [文档/规范/启动装载与Schema.md](文档/规范/启动装载与Schema.md)、[data/基础/说明.md](data/基础/说明.md) |
| 战斗规则与卡面文本 | [文档/设计/战斗规则总纲.md](文档/设计/战斗规则总纲.md)、[data/战斗/说明.md](data/战斗/说明.md)、[文档/规范/卡面文本规范.md](文档/规范/卡面文本规范.md) |
| 某个玩法 | `data/玩法/<域>/<组件>/说明.md` |
| 命令、消息、按钮 | [game/cmd/说明.md](game/cmd/说明.md)、[message/消息协议说明.md](message/消息协议说明.md) |
| 某个核心服务 | `game/core/<包>/说明.md`（只留关键服务） |
| 启动与组合根 | [文档/架构/启动与组合根.md](文档/架构/启动与组合根.md)、[game/startup/说明.md](game/startup/说明.md)、[系统架构.md](文档/架构/系统架构.md) |
| 通信适配 | [launch/adapter/说明.md](launch/adapter/说明.md) |
| 展示页 | [static/说明.md](static/说明.md) |
| 战报页与动画接口 | [战报动画接口.md](文档/接口/战报动画接口.md)、[static/说明.md](static/说明.md) |
| 判据与工具 | [tests/说明.md](tests/说明.md)、[tools/说明.md](tools/说明.md) |

## 当前规模

- 数据：**2217 份 JSON、54 个组件包**；正式装载 **2163 文档、1982 实体、242 资源池**。
- 服务：**42 个核心微服务、49 个玩法微服务（FeatureServices 另挂 1 条天道后台消息流）**；命令层 **49 个二级组件**（查看与工具 12、修行 6、关系 3、行动 7、战斗 2、炼制 3、宗门 10、特殊地点 5、后台入口 1）。
- 命令：**86 条命令（含别名共 108 条路由）、5 条守卫规则**；页面 13 个。
- 这些数以实际装载与启动日志为准。

## 目录

```text
data/          定义、规则、内容与展示 JSON
database/      玩家存档、运行日志与辅助路由库（不进版本库）
game/core/     跨玩法公共微服务
game/features/ 具体玩法微服务
game/cmd/      命令、按钮与 HTTP 触发
game/startup/  启动契约
game/app.py    唯一组合根
launch/        Local、QQ、HTTP、生命周期与统一身份端口
assist_router/ QQ openid / group_openid 与真实 QQ 号/群号对齐
message/       通用消息协议
static/        展示页面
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

- `data/<大类>/<组件>/{定义,规则,内容,展示}`；组件名与大类同名时省略一层。
- 唯一入口是 `data/基础/读取规则.json`，每包另有 `组件.json`；一份正式 JSON 必须且只能匹配一条规则。
- Python 只固定读取这份引导文件，不硬编码业务目录；运行期不扫描、不热重载，改完必须重启。
- `data` 不保存数据库、备份或运行媒体；数据库进 `database/`，备份与控制台媒体进 `.runtime/`。
- 判据与固定测试输入在 `tests/`；生成器与原始参数在 `tools/`；一次性分析、评分、平衡与运维产物在 `_输出/`，不参与游戏裁定。
- 每个组件一份 `说明.md`：写行为、数据集与边界，不复述代码。

## 启动

Windows 用 `start.bat`，Linux/Docker 用 `bash start.sh`；脚本会先建并验证 `.venv`，缺依赖时安装 `requirements.txt`。

证书目录 `certs/` 启动时自建；**HTTP 还是 HTTPS 由证书实际在不在决定**：没配或文件不在就走 HTTP，两个文件都在才走 HTTPS。

地址取自 `.env` 的 `SERVER_HOST` 与 `SERVER_PORT`（本机 `0.0.0.0:8443`）。页面：`/baike`、`/game-console`、`/battle/<战报编号>`、`/world-map`、`/assembly`。天道后台命令隐藏，密码由 `WEB_CONSOLE_PASSWORD` 提供。游戏进程不加载 `tools`。

QQ 统一身份由 `assist_router` 维护：官方 openid 对齐到 QQ 号，游戏账号主键使用 QQ 号，openid 只作平台回复目标。未建立路由的 QQ 命令会回复“身份同步中，请稍后再发一次”；本地/后台命令不受影响。

## 打包发布

```bat
.venv\Scripts\python.exe -X utf8 build.py
```

把游戏本体与 `data/` 拷进 `BUILD/`：只放代码与数据，`.md` 不进包（要留档加 `--含说明`）。运行期状态与 `*.lock` / `*.db` / `*.bak` 不进包。打包器默认做一次全新部署自检；更新时用 `BUILD/` 覆盖，`database/`、`.env`、`log/`、`.runtime/`、`certs/` 都不进包。

## 验证

```powershell
# 按工作区变更选中判据并运行
.venv/Scripts/python.exe -X utf8 tests/运行器/主程序.py

# 只列出会跑哪些判据
.venv/Scripts/python.exe -X utf8 tests/运行器/主程序.py --list
```

判据在 `tests/判据/`，按域分目录；文件名中文、函数名英文；文件头写判据说明，`COVERS` 写覆盖路径。复杂整合文件可含多个 test，仍算同一判据文件。运行器默认按变更选中判据，核心基础路径无覆盖失败关闭，普通规则按说明交叉核对；不提供全量开关。

`pytest` 不在 `requirements.txt` 里，需单独安装。普通判据用临时数据库；存档判据只读真实存档的临时副本，不写 `database/`。判据挡下改动时先改做法，不改判据口径。

存档判据只在缺少 `database/game.db` 时跳过；当前没有功能判据 skip。
