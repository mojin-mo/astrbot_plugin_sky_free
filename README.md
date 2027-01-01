# 光遇小助手（AstrBot 插件）

一个精简的《光·遇》免费功能聚合插件：用同一个聊天命令查询每日任务（含明日）、每日代币、季蜡/大蜡烛位置、每日魔法、小金人、红石、复刻、活动、倒计时、服务器状态、公告、光翼查询和光翼统计；AstrBot 管理员还可以为当前群聊或私聊开启纯文字定时推送。

- 当前版本：`v0.2.6`
- 作者：墨墨
- 最低适配：AstrBot `4.29.3`，同时兼容 `4.30.x`（已在源码层核对 `4.30.4`）
- 版本约束：`astrbot_version: ">=4.29.3,<5"`
- 平台：OneBot v11、QQ 官方机器人（WebSocket / Webhook）、个人微信
- 后台：只有 1 个可选配置项 `t1qq_key`
- 额外依赖：无（使用 AstrBot 自带的 `aiohttp` 和 `Pillow`）

## 更新日志

完整日志见 [CHANGELOG.md](CHANGELOG.md)。

### v0.2.6

- 新增：管理员可在当前会话开启/关闭每日任务推送、老奶奶干饭提醒、献祭刷新提醒、碎石提醒和公告推送，全部只发文字。
- 新增：`/光遇 公告` 显示今日日期和官方公告日期；正式服公告标题或正文变化时可按会话自动推送。
- 修复：带参数查询缓存串结果、每日代币/大蜡烛多行文字、复刻异常日期、超时异常、多图重试过长和免 Key 来源错误提示。

### v0.2.5

- 修复：`/光遇 复刻` 进行中的先祖缺少兑换图时，从公开攻略图自动搜索获取。
- 合并：将明日任务并入每日任务，统一为 `/光遇 每日任务`，`/光遇 每日` 保留为别名。

### v0.2.4

- 新增：明日任务，返回明日任务文字，并同时显示接口附带的今日任务。
- 新增：复刻先祖已公布但未开始时，先发送官方微博公布的先祖图片，再发送兑换树。

### v0.2.4-beta

- 修复：`/光遇 复刻` 先核对官方复刻公告；不在复刻期间且没有官方预告时仅回复“目前不在复刻期间”，预告期与进行期返回复刻信息、精确到秒的倒计时和兑换树。
- 修复：大蜡烛位置与红石接入新接口的图文内容。
- 新增：每日代币、小金人位置图（按地图返回多张图片）、光翼查询（按角色 ID 查询）。

## 版本下载

当前版本：**v0.2.6**。各版本 ZIP 均包含完整插件源码，可直接在 AstrBot 中上传安装。

| 版本 | 插件包 | GitHub Release |
| --- | --- | --- |
| v0.2.6（当前） | [astrbot_plugin_sky_free-v0.2.6.zip](releases/astrbot_plugin_sky_free-v0.2.6.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.6) |
| v0.2.5 | [astrbot_plugin_sky_free-v0.2.5.zip](releases/astrbot_plugin_sky_free-v0.2.5.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.5) |
| v0.2.4 | [astrbot_plugin_sky_free-v0.2.4.zip](releases/astrbot_plugin_sky_free-v0.2.4.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.4) |
| v0.2.4-beta（历史 Beta） | [astrbot_plugin_sky_free-v0.2.4-beta.zip](releases/astrbot_plugin_sky_free-v0.2.4-beta.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.4-beta) |
| v0.2.3 | [astrbot_plugin_sky_free-v0.2.3.zip](releases/astrbot_plugin_sky_free-v0.2.3.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.3) |
| v0.2.3-beta（历史 Beta） | [astrbot_plugin_sky_free-v0.2.3-beta.zip](releases/astrbot_plugin_sky_free-v0.2.3-beta.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.3-beta) |
| v0.2.2 | [astrbot_plugin_sky_free-v0.2.2.zip](releases/astrbot_plugin_sky_free-v0.2.2.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.2) |
| v0.2.1 | [astrbot_plugin_sky_free-v0.2.1.zip](releases/astrbot_plugin_sky_free-v0.2.1.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.1) |
| v0.2.0 | [astrbot_plugin_sky_free-v0.2.0.zip](releases/astrbot_plugin_sky_free-v0.2.0.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.0) |
| v0.1.0 | [astrbot_plugin_sky_free-v0.1.0.zip](releases/astrbot_plugin_sky_free-v0.1.0.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.1.0) |

校验文件：[releases/SHA256SUMS.txt](releases/SHA256SUMS.txt)

## 支持平台

插件只使用 AstrBot 的文本与图片消息能力，不依赖合并转发、按钮、Markdown 等平台专属消息，因此声明支持以下适配器：

| 适配器 | AstrBot 类型 | 说明 |
| --- | --- | --- |
| OneBot v11 | `aiocqhttp` | 群聊、私聊；NapCat 等协议端均可 |
| QQ 官方机器人（WebSocket） | `qq_official` | 群聊、C2C 私聊及适配器支持的频道事件 |
| QQ 官方机器人（Webhook） | `qq_official_webhook` | 同上，使用 Webhook 接入 |
| 个人微信 | `weixin_oc` | AstrBot 4.22.0 引入的个人微信适配器 |

> 聊天命令和图片的实际可用范围，仍以对应平台权限、AstrBot 适配器能力及账号状态为准。推送功能依赖 AstrBot 的主动发送能力；按 AstrBot 文档，`qq_official` 平台不支持 `context.send_message`，该平台的主动推送可能不可用，查询功能不受影响。

## 版本兼容

| AstrBot 版本 | 状态 | 说明 |
| --- | --- | --- |
| `4.29.3` | 最低适配 | 使用该版本已有的命令注册、权限过滤、配置注入、主动发送、插件数据存储、生命周期与文本/图片消息接口 |
| `4.30.4` | 兼容 | 逐项核对 `filter.command`、`filter.permission_type`、`Star`、插件 KV 存储、`Context.send_message`、初始化/停止生命周期与临时文件清理接口，均保持一致 |
| `4.30.x` 后续 | 兼容范围 | 未使用 4.30 才新增的特性，也未使用已删除接口；版本约束允许 `<5` |

插件只调用两版都存在的公开插件接口：`filter.command`、`filter.permission_type`、`Star`、`Context`、`Context.send_message()`、`event.plain_result()`、`event.image_result()`、`event.track_temporary_local_file()`、`Star` 的 KV 存储以及 AstrBot 自动生成的插件配置。没有使用任何版本的私有 API 或新增视图、按钮、Agent 接口。

## 安装与覆盖升级

1. 在 AstrBot WebUI 打开「插件」，上传 ZIP 安装；压缩包解压后为 `astrbot_plugin_sky_free/`。
2. 需要时打开插件配置填写 `t1qq_key`，保存并重载插件。
3. 在聊天中发送 `/光遇` 或 `/光遇 帮助` 查看菜单。

从旧版本升级时可直接用 `v0.2.6` 的 ZIP 覆盖安装：插件名仍为 `astrbot_plugin_sky_free`，配置结构没有变化，`t1qq_key` 继续使用。手动安装则把 `astrbot_plugin_sky_free` 目录放进 AstrBot 的 `data/plugins/` 后重启或重载插件。

## 配置（精简到 1 项）

`_conf_schema.json` 只注册一个配置：

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `t1qq_key` | `string`（`secret: true`） | 空 | 可选免费 Key。仅季节倒计时会用到；留空仍可使用每日任务（含明日）、每日代币、全部图片功能、小金人、红石、每日魔法、活动、复刻、状态、公告和光翼查询 |

申请地址：<https://api.t1qq.com/user/key>

没有数据库、Web 面板或额外配置项；推送订阅和去重状态由 AstrBot 的插件 KV 数据保存。Key 由 AstrBot 保存在插件配置文件中；`secret` 只是在管理界面遮挡显示，不会加密配置文件。

## 命令

以下用 `/` 表示 AstrBot 的唤醒前缀；实际前缀以你的 `wake_prefix` 设置为准。群聊需要前缀或 @ 机器人；OneBot / 个人微信的私聊通常可直接触发。命令别名 `sky` 同样可用（例如 `/sky 今日`）。

| 命令 | 说明 | 是否需要 Key |
| --- | --- | --- |
| `/光遇` | 查看全部 14 个功能及编号 | 否 |
| `/光遇 帮助` | 查看使用说明 | 否 |
| `/光遇 <序号或名称>` | 直接调用功能，如 `/光遇 每日任务`、`/光遇 活动` | 视功能而定 |
| `/光遇 每日任务` | 今日任务 + 明日任务 + 今日任务图（别名 `每日`） | 否 |
| `/光遇 每日代币` | 每日代币获取方式 | 否 |
| `/光遇 每日魔法` | 每日魔法文字 + 免费魔法图 | 否 |
| `/光遇 季蜡图` | 当天季蜡位置图 | 否 |
| `/光遇 大蜡` | 当天大蜡烛位置图 + 说明 | 否 |
| `/光遇 小金人 <地图>` | 小金人位置图 | 否 |
| `/光遇 红石` | 红石落石点文字 + 图片 | 否 |
| `/光遇 活动` | 活动文字 + 活动日历图 | 否 |
| `/光遇 复刻` | 复刻先祖信息、公布图/兑换树、位置和倒计时 | 否 |
| `/光遇 状态` | 光遇服务器排队状态 | 否 |
| `/光遇 公告 [live\|pc\|qa]` | 官方公告（含今日日期与官方公告日期），默认正式服，可选 PC / 测试服 | 否 |
| `/光遇 光翼查询 <角色ID>` | 按角色 ID 查询光翼等级与收集进度 | 否 |
| `/光遇 光翼` | 光翼总数、永久翼、地图分布 | 否 |
| `/光遇 倒计时` | 当前季节剩余时间 | 是 |

使用 `/光遇 <序号或名称>` 可以直接调用目录中的任意功能；未在快捷命令列出的入口也能从目录调用。旧的多余中间层子指令已移除。

小金人可选地图：晨岛、云野、雨林、霞谷、暮土、禁阁、伊甸、破晓季、狂欢季。光翼查询需在命令后填写角色 ID。

完整别名见下方「别名」。

## 推送命令（仅 AstrBot 管理员，当前会话生效）

推送订阅按**当前群聊或私聊**分别保存，AstrBot 全局管理员（`admins_id`）发送以下命令即可开启/关闭；群主或普通群管理不算。命令只影响当前会话，重启插件后仍保留。

| 命令 | 效果 |
| --- | --- |
| `/开启每日任务推送` / `/关闭每日任务推送` | 每天北京时间 08:00 推送今日+明日任务文字；08:00 数据未更新时会继续检查，最多等 30 分钟 |
| `/开启老奶奶干饭提醒` / `/关闭老奶奶干饭提醒` | 每天 07:50、09:50、11:50、15:50、17:50、19:50、21:50 提前 10 分钟提醒开饭 |
| `/开启献祭刷新提醒` / `/关闭献祭刷新提醒` | 每周六 23:50 提前提醒，周日 00:00 在刷新后提醒 |
| `/开启碎石提醒` / `/关闭碎石提醒` | 每天 06:00 推送当天碎石文字（无落石不推）；当天接口文字能解析出场次时，每场前 10 分钟再提醒 |
| `/开启公告推送` / `/关闭公告推送` | 只监控正式服公告，标题或正文任意变化都推送；开启时以当前公告为基线，不立即补发；检查间隔约 2 分钟 |
| `/光遇推送状态` | 查看当前会话的每日任务、老奶奶、献祭、碎石和公告推送开关 |

所有推送**只发文字**，不附图，不 @全体成员。推送时间为固定北京时间；公告推送和 `/光遇 公告` 均使用「今日日期」和「官方公告日期」，官方日期优先取公告标题中的日期，标题没有日期时回退版本记录日期。公告源只提供最新一条，两次检查之间若发生多次变化，只推送最新内容。

## 已收录的 14 个功能

| # | 功能 | 类型 | Key | 说明 |
| --- | --- | --- | --- | --- |
| 1 | 每日任务 | 图文 | 免 | 今日/明日任务文字 + 今日任务图 |
| 2 | 每日代币 | 图文 | 免 | 每日代币获取方式 |
| 3 | 季蜡位置图 | 图片 | 免 | 当天季蜡位置图 |
| 4 | 大蜡烛位置 | 图文 | 免 | 当天大蜡烛位置图 + 说明 |
| 5 | 每日魔法 | 图文 | 免 | 每日免费魔法文字 + 免费魔法图 |
| 6 | 季节倒计时 | 文字 | 需 | 当前季节剩余时间 |
| 7 | 小金人位置图 | 图片 | 免 | 按地图返回多张位置图 |
| 8 | 红石 | 图文 | 免 | 落石点文字 + 图片 |
| 9 | 活动 | 图文 | 免 | 活动文字 + 活动日历图 |
| 10 | 复刻先祖 | 图文 | 免 | 官方核对、公布图/兑换树、位置与倒计时 |
| 11 | 服务器状态 | 文字 | 免 | 光遇服务器排队状态 |
| 12 | 官方公告 | 文字 | 免 | 正式服 / PC / 测试服公告，含今日/官方日期 |
| 13 | 光翼查询 | 文字 | 免 | 按角色 ID 查询光翼等级与进度 |
| 14 | 光翼统计 | 文字 | 免 | 光翼总数与分布 |

> 第三方接口会变化；本版本把 14 个入口固定写在 `api.py` 的 `ENDPOINTS` 表中，后续增删只需改这一处。

## 别名

以下名称均可用于 `/光遇 <别名>`，不区分大小写；括号内为功能 ID，同样可直接调用。

- 每日任务（ID：`daily`）：`每日`、`今日`、`今日图`、`今日任务图`、`任务`、`每日任务`、`today`、`tasks`、`gyrw`
- 每日代币（ID：`tokens`）：`每日代币`、`代币`、`光遇每日代币`、`db`
- 季蜡位置图（ID：`candle_image`）：`季蜡图`、`季节蜡烛图`、`season-candle-image`、`scjl`
- 大蜡烛位置（ID：`bigcandle_image`）：`大蜡`、`大蜡图`、`大蜡烛`、`大蜡烛图`、`大蜡烛位置`、`大蜡烛位置图`、`big-candle-image`、`scdl`
- 每日魔法（ID：`magic`）：`每日魔法`、`今日免费魔法`、`魔法`、`免费魔法`、`魔法图`、`免费魔法图`、`magic`、`magic-text`、`magic-image`、`mf`
- 季节倒计时（ID：`countdown`）：`倒计时`、`季节倒计时`、`countdown`、`djs`
- 小金人位置图（ID：`xjr`）：`小金人`、`小金人位置`、`小金人位置图`、`光之翼位置`、`光翼位置图`、`xjr`
- 红石（ID：`shard`）：`红石`、`红石天气`、`红石落石点`、`落石点`、`落石`、`shard`、`gytq`、`lsd`
- 活动（ID：`events`）：`活动`、`活动日历`、`活动日历图`、`活动图`、`events`、`events-image`、`hdrl`
- 复刻先祖（ID：`ts_image`）：`复刻`、`复刻图`、`复刻先祖`、`复刻先祖(新)`、`traveling-spirit`、`scfk`
- 服务器状态（ID：`status`）：`状态`、`服务器状态`、`status`、`queue`
- 官方公告（ID：`announcements`）：`公告`、`官方公告`、`notice`、`announcement`
- 光翼查询（ID：`gycs`）：`光翼查询`、`光翼进度`、`账号光翼`、`gycs`
- 光翼统计（ID：`wings`）：`光翼`、`光翼统计`、`wings`

## 数据来源与致谢

- 应天 API 免费光遇接口及其文档：<https://api.t1qq.com/user/api-list?type=2>（仅部分需 Key 的文字入口及其图片兜底使用）
- 网易游戏公开的排队状态、公告与光翼数据接口
- 倾慕公益 API（QMKJCM）的免费光遇图源与明日任务接口：<https://api.qmkjcm.cn/>（每日任务等当天图片、每日代币、小金人、大蜡烛、红石、明日任务等的主要来源，并用于无标题日期公告的版本记录日期回退）
- 九游《光·遇》游戏专区每日任务文章（作为当天任务文字的转写来源）：<https://a.9game.cn/skygy/>
- BWiki 光遇任务页与旅行先祖回归记录（用于任务名称规范化和复刻资料）：<https://wiki.biligame.com/sky/任务>
- 官方公开动态与官方微博（用于核对复刻公告时间，以及获取公布但尚未开始的先祖图片）
- 功能思路与免费来源线索参考了：
  - [Tlon-Sky](https://gitee.com/Tloml-Starry/Tlon-Sky)（MulanPSL-2.0）
  - [astrbot_plugin_sky](https://github.com/wzq10314/astrbot_plugin_sky)（MulanPSL-2.0）

本项目与《光·遇》、网易、腾讯及上述接口提供方均无隶属关系；接口可用性、数据准确性和使用条款由各提供方负责。聊天输出不显示来源，但本文件保留来源说明以便核对与致谢。

## 许可证

[MIT](LICENSE)

## 联系方式

QQ：854274883（需备注来意）
