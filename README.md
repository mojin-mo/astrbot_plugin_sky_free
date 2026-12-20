# .光遇小助手（AstrBot 插件）

一个精简的《光·遇》免费功能聚合插件：用同一个聊天命令查询每日任务、季蜡/大蜡位置图、每日魔法、红石、复刻、活动、倒计时、服务器状态、公告和光翼统计。

- 当前版本：`v0.2.3`
- 作者：墨墨
- 最低适配：AstrBot `4.29.3`，同时兼容 `4.30.x`（已在源码层核对 `4.30.4`）
- 版本约束：`astrbot_version: ">=4.29.3,<5"`
- 平台：OneBot v11、QQ 官方机器人（WebSocket / Webhook）、个人微信
- 后台：只有 1 个可选配置项 `t1qq_key`
- 额外依赖：无（使用 AstrBot 自带的 `aiohttp` 和 `Pillow`）

## 版本下载

当前版本：**v0.2.3**。各版本 ZIP 均包含完整插件源码，可直接在 AstrBot 中上传安装。

| 版本 | 插件包 | GitHub Release |
| --- | --- | --- |
| v0.2.3（当前） | [astrbot_plugin_sky_free-v0.2.3.zip](releases/astrbot_plugin_sky_free-v0.2.3.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.3) |
| v0.2.3-beta（历史 Beta） | [astrbot_plugin_sky_free-v0.2.3-beta.zip](releases/astrbot_plugin_sky_free-v0.2.3-beta.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.3-beta) |
| v0.2.2 | [astrbot_plugin_sky_free-v0.2.2.zip](releases/astrbot_plugin_sky_free-v0.2.2.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.2) |
| v0.2.1 | [astrbot_plugin_sky_free-v0.2.1.zip](releases/astrbot_plugin_sky_free-v0.2.1.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.1) |
| v0.2.0 | [astrbot_plugin_sky_free-v0.2.0.zip](releases/astrbot_plugin_sky_free-v0.2.0.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.0) |
| v0.1.0 | [astrbot_plugin_sky_free-v0.1.0.zip](releases/astrbot_plugin_sky_free-v0.1.0.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.1.0) |

校验文件：[releases/SHA256SUMS.txt](releases/SHA256SUMS.txt)

## 更新日志

完整日志见 [CHANGELOG.md](CHANGELOG.md)。维护约定：每次更新都要新增版本小节，并写清「修复」与「新增」内容。

### v0.2.3

- 修复与合并：将“今日任务图/每日任务”合并为“每日”，“活动日历/活动日历图”合并为“活动”，“今日免费魔法/免费魔法图”合并为“每日魔法”；三组均为图文合并。
- 修复与精简：删除“季蜡/大蜡位置”文字和“任务位置图”独立功能，目录精简为 11 个功能；红石指令改为 `/光遇 红石` 并修复报错。
- 修复：每日任务与图片使用当天正确内容；图片异常自动更换免 Key 图源；WebP 转 JPEG；聊天输出移除来源标记。
- 修复：去除命令中的“接口”层级；纯文字功能不输出原始字典或网页地址。

## 支持平台

插件只使用 AstrBot 的文本与图片消息能力，不依赖合并转发、按钮、Markdown 等平台专属消息，因此声明支持以下适配器：

| 适配器 | AstrBot 类型 | 说明 |
| --- | --- | --- |
| OneBot v11 | `aiocqhttp` | 群聊、私聊；NapCat 等协议端均可 |
| QQ 官方机器人（WebSocket） | `qq_official` | 群聊、C2C 私聊及适配器支持的频道事件 |
| QQ 官方机器人（Webhook） | `qq_official_webhook` | 同上，使用 Webhook 接入 |
| 个人微信 | `weixin_oc` | AstrBot 4.22.0 引入的个人微信适配器 |

> 聊天命令和图片的实际可用范围，仍以对应平台权限、AstrBot 适配器能力及账号状态为准。

## 版本兼容

| AstrBot 版本 | 状态 | 说明 |
| --- | --- | --- |
| `4.29.3` | 最低适配 | 使用该版本已有的命令注册、配置注入、文本/图片消息与临时文件接口 |
| `4.30.4` | 兼容 | 逐项核对 `filter.command`、`Star`、`AstrMessageEvent`、插件配置注入与临时文件清理接口，均保持一致 |
| `4.30.x` 后续 | 兼容范围 | 未使用 4.30 才新增的特性，也未使用已删除接口；版本约束允许 `<5` |

插件只调用两版都存在的公开插件接口：`filter.command`、`Star`、`Context`、`event.plain_result()`、`event.image_result()`、`event.track_temporary_local_file()` 和 AstrBot 自动生成的插件配置。没有使用任何版本的私有 API 或新增视图、按钮、Agent 接口。

## 安装与覆盖升级

1. 在 AstrBot WebUI 打开「插件」，上传 ZIP 安装；压缩包解压后为 `astrbot_plugin_sky_free/`。
2. 需要时打开插件配置填写 `t1qq_key`，保存并重载插件。
3. 在聊天中发送 `/光遇` 或 `/光遇 帮助` 查看菜单。

从旧版本升级时可直接用 `v0.2.3` 的 ZIP 覆盖安装：插件名仍为 `astrbot_plugin_sky_free`，配置结构没有变化，`t1qq_key` 继续使用。手动安装则把 `astrbot_plugin_sky_free` 目录放进 AstrBot 的 `data/plugins/` 后重启或重载插件。

## 配置（精简到 1 项）

`_conf_schema.json` 只注册一个配置：

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `t1qq_key` | `string`（`secret: true`） | 空 | 可选免费 Key。仅季节倒计时会用到；留空仍可使用每日、全部图片功能、红石、每日魔法、活动、状态、公告和光翼统计 |

申请地址：<https://api.t1qq.com/user/key>

没有数据库、定时任务、Web 面板、自定义数据目录，也没有其他开关。Key 由 AstrBot 保存在插件配置文件中；`secret` 只是在管理界面遮挡显示，不会加密配置文件。

## 命令

以下用 `/` 表示 AstrBot 的唤醒前缀；实际前缀以你的 `wake_prefix` 设置为准。群聊需要前缀或 @ 机器人；OneBot / 个人微信的私聊通常可直接触发。命令别名 `sky` 同样可用（例如 `/sky 今日`）。

| 命令 | 说明 | 是否需要 Key |
| --- | --- | --- |
| `/光遇` | 查看全部 11 个免费功能及编号 | 否 |
| `/光遇 帮助` | 查看使用说明 | 否 |
| `/光遇 <序号或名称>` | 直接调用功能，如 `/光遇 每日`、`/光遇 活动` | 视功能而定 |
| `/光遇 每日` | 每日任务文字 + 今日任务图（图文合并） | 否 |
| `/光遇 状态` | 光遇服务器排队状态 | 否 |
| `/光遇 公告 [live\|pc\|qa]` | 官方公告，默认正式服，可选 PC / 测试服 | 否 |
| `/光遇 光翼` | 光翼总数、永久翼、地图分布 | 否 |
| `/光遇 每日魔法` | 每日魔法文字 + 免费魔法图（图文合并） | 否 |
| `/光遇 倒计时` | 当前季节剩余时间 | 是 |
| `/光遇 红石` | 当天红石位置文字 | 否 |
| `/光遇 活动` | 活动文字 + 活动日历图（图文合并） | 否 |
| `/光遇 复刻`、`季蜡图`、`大蜡图` | 对应的位置/汇总图片 | 否 |

使用 `/光遇 <序号或名称>` 可以直接调用目录中的任意功能；未在快捷命令列出的入口也能从目录调用。旧的多余中间层子指令已移除。

## 已收录的 11 个免费功能

| # | 功能 | 类型 | Key | 说明 |
| --- | --- | --- | --- | --- |
| 1 | 每日 | 图文 | 免 | 当天四条任务文字 + 今日任务图 |
| 2 | 季蜡位置图 | 图片 | 免 | 当天季蜡位置图 |
| 3 | 大蜡位置图 | 图片 | 免 | 当天大蜡位置图 |
| 4 | 每日魔法 | 图文 | 免 | 每日免费魔法文字 + 免费魔法图 |
| 5 | 季节剩余倒计时 | 文字 | 需 | 当前季节倒计时 |
| 6 | 红石 | 文字 | 免 | 当天红石位置文字 |
| 7 | 活动 | 图文 | 免 | 活动文字 + 活动日历图 |
| 8 | 复刻先祖位置图 | 图片 | 免 | 当前/最近复刻先祖图 |
| 9 | 服务器排队状态 | 文字 | 免 | 光遇服务器状态 |
| 10 | 官方公告（live / pc / qa） | 文字 | 免 | 官方公告 |
| 11 | 光翼统计 | 文字 | 免 | 光翼总数与分布 |

> 第三方接口会变化；本版本把 11 个入口固定写在 `api.py` 的 `ENDPOINTS` 表中，后续增删只需改这一处。每日任务和图片优先使用已核对当天日期的公开图源，出错时降级来源或给出中文提示。

## 设计与精简说明

- **单命令调度**：只有一个 `@filter.command("光遇")` 入口，通过子动作解析；避免为每个功能写重复 Handler。
- **统一日志**：`api.py` 和 `main.py` 只从 `astrbot.api` 导入 `logger`，不自行创建 logging 日志记录器。
- **固定上游**：所有 URL 写死在 `ENDPOINTS` 和常量中，不接受用户传入 URL；请求不跟随重定向，单次请求超时 25 秒。
- **短缓存**：成功结果在内存中缓存 300 秒（包括图片字节），缓存键含北京时间日期，跨天不会误用旧数据；失败不缓存。
- **输出不带来源**：文字结果、图片说明、功能目录和错误提示都不附加来源尾注或提供方名称。
- **图文分工明确**：纯文字功能只发文字，会清理原始字典/列表和网页地址；图片功能只发图片；每日、活动与每日魔法为图文组合，会同时发送文字和图片。
- **Key 不落聊天消息**：图片由插件服务端下载、校验文件头后写入临时文件，通过 AstrBot 本地图片消息发送，不会把带 Key 的图片 URL 发给聊天平台或用户；临时文件交给 AstrBot 的事件清理机制处理。
- **图片完整性**：检查 JPEG/PNG/GIF/WebP 结束标记，避免把上游在 HTTP 200 下返回的截断图片发给用户；截断时自动重试一次。
- **图片转码**：WebP 会在本地转为 JPEG 再发送，兼容对 WebP 支持不完整的聊天平台。
- **每日任务防错**：只接受日期等于当天的任务图/任务文字；当日内容未更新时直接提示稍后重试，不使用旧日期或旧版错图兜底。
- **错误信息收敛**：配置缺失、Key 无效、空返回、非图片响应、超时等都会变成简短中文提示；不打印请求 URL、Key 或异常堆栈到聊天或日志。

## 数据来源与致谢

- 应天 API 免费光遇接口及其文档：<https://api.t1qq.com/user/api-list?type=2>（仅部分需 Key 的文字入口及其图片兜底使用）
- 网易游戏公开的排队状态、公告与光翼数据接口
- 倾慕公益 API（QMKJCM）的免费光遇图源：<https://api.qmkjcm.cn/>（每日任务等当天图片的主要来源）
- 九游《光·遇》游戏专区每日任务文章（作为当天任务文字的转写来源）：<https://a.9game.cn/skygy/>
- BWiki 光遇任务页（用于任务名称规范化）：<https://wiki.biligame.com/sky/任务>
- 功能思路与免费来源线索参考了：
  - [Tlon-Sky](https://gitee.com/Tloml-Starry/Tlon-Sky)（MulanPSL-2.0）
  - [astrbot_plugin_sky](https://github.com/wzq10314/astrbot_plugin_sky)（MulanPSL-2.0）

本项目与《光·遇》、网易、腾讯及上述接口提供方均无隶属关系；接口可用性、数据准确性和使用条款由各提供方负责。聊天输出不显示来源，但本文件保留来源说明以便核对与致谢。

## 验证说明

- 离线测试：`python3 -m pytest -q`，覆盖命令合并与直接调用、目录/别名解析、任务/活动文字解析、红石文字、每日/活动/每日魔法图文合并、文字入口不发图片/网址、图片格式转换、来源回退、Key 不泄漏、日志规范、缓存、图片完整性重试和插件调度，共 28 项。
- 真实网络：已验证免 Key 的每日图文（当天任务文字与任务图）、季蜡图、大蜡图、每日魔法图文、红石、活动图文、复刻图、服务器状态、公告（live / pc / qa）和光翼统计；图片可正常下载并转成 JPEG。
- 兼容核对：分别读取 AstrBot `4.29.3` 和 `4.30.4` 源码，核对本插件使用的命令注册、配置注入、事件返回和临时文件清理接口。
- 需 Key 的文字入口现在只剩季节倒计时；开发环境没有填入用户自己的 `t1qq_key`，因此未消耗真实 Key 额度。

## 许可证

[MIT](LICENSE)

## 联系方式

QQ：854274883（需备注来意）
