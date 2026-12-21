# 光遇小助手（AstrBot 插件）

一个精简的《光·遇》免费功能聚合插件：用同一个聊天命令查询每日任务、每日代币、季蜡/大蜡烛位置、每日魔法、小金人、红石、复刻、活动、倒计时、服务器状态、公告、光翼查询和光翼统计。

- 当前版本：`v0.2.4-beta`
- 作者：墨墨
- 最低适配：AstrBot `4.29.3`，同时兼容 `4.30.x`（已在源码层核对 `4.30.4`）
- 版本约束：`astrbot_version: ">=4.29.3,<5"`
- 平台：OneBot v11、QQ 官方机器人（WebSocket / Webhook）、个人微信
- 后台：只有 1 个可选配置项 `t1qq_key`
- 额外依赖：无（使用 AstrBot 自带的 `aiohttp` 和 `Pillow`）

## 版本下载

当前版本：**v0.2.4-beta**。各版本 ZIP 均包含完整插件源码，可直接在 AstrBot 中上传安装。

| 版本 | 插件包 | GitHub Release |
| --- | --- | --- |
| v0.2.4-beta（当前） | [astrbot_plugin_sky_free-v0.2.4-beta.zip](releases/astrbot_plugin_sky_free-v0.2.4-beta.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.4-beta) |
| v0.2.3 | [astrbot_plugin_sky_free-v0.2.3.zip](releases/astrbot_plugin_sky_free-v0.2.3.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.3) |
| v0.2.3-beta（历史 Beta） | [astrbot_plugin_sky_free-v0.2.3-beta.zip](releases/astrbot_plugin_sky_free-v0.2.3-beta.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.3-beta) |
| v0.2.2 | [astrbot_plugin_sky_free-v0.2.2.zip](releases/astrbot_plugin_sky_free-v0.2.2.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.2) |
| v0.2.1 | [astrbot_plugin_sky_free-v0.2.1.zip](releases/astrbot_plugin_sky_free-v0.2.1.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.1) |
| v0.2.0 | [astrbot_plugin_sky_free-v0.2.0.zip](releases/astrbot_plugin_sky_free-v0.2.0.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.2.0) |
| v0.1.0 | [astrbot_plugin_sky_free-v0.1.0.zip](releases/astrbot_plugin_sky_free-v0.1.0.zip) | [Release](https://github.com/mojin-mo/astrbot_plugin_sky_free/releases/tag/v0.1.0) |

校验文件：[releases/SHA256SUMS.txt](releases/SHA256SUMS.txt)

## 更新日志

完整日志见 [CHANGELOG.md](CHANGELOG.md)。

### v0.2.4-beta

- 修复：`/光遇 复刻` 先核对官方复刻公告；不在复刻期间且没有官方预告时仅回复“目前不在复刻期间”，预告期与进行期返回复刻信息、精确到秒的倒计时和兑换树。
- 修复：大蜡烛位置与红石接入新接口的图文内容。
- 新增：每日代币、小金人位置图（按地图返回多张图片）、光翼查询（按角色 ID 查询）。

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

从旧版本升级时可直接用 `v0.2.4-beta` 的 ZIP 覆盖安装：插件名仍为 `astrbot_plugin_sky_free`，配置结构没有变化，`t1qq_key` 继续使用。手动安装则把 `astrbot_plugin_sky_free` 目录放进 AstrBot 的 `data/plugins/` 后重启或重载插件。

## 配置（精简到 1 项）

`_conf_schema.json` 只注册一个配置：

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `t1qq_key` | `string`（`secret: true`） | 空 | 可选免费 Key。仅季节倒计时会用到；留空仍可使用每日、每日代币、全部图片功能、小金人、红石、每日魔法、活动、复刻、状态、公告和光翼查询 |

申请地址：<https://api.t1qq.com/user/key>

没有数据库、定时任务、Web 面板、自定义数据目录，也没有其他开关。Key 由 AstrBot 保存在插件配置文件中；`secret` 只是在管理界面遮挡显示，不会加密配置文件。

## 命令

以下用 `/` 表示 AstrBot 的唤醒前缀；实际前缀以你的 `wake_prefix` 设置为准。群聊需要前缀或 @ 机器人；OneBot / 个人微信的私聊通常可直接触发。命令别名 `sky` 同样可用（例如 `/sky 今日`）。

| 命令 | 说明 | 是否需要 Key |
| --- | --- | --- |
| `/光遇` | 查看全部 14 个功能及编号 | 否 |
| `/光遇 帮助` | 查看使用说明 | 否 |
| `/光遇 <序号或名称>` | 直接调用功能，如 `/光遇 每日`、`/光遇 活动` | 视功能而定 |
| `/光遇 每日` | 每日任务文字 + 今日任务图 | 否 |
| `/光遇 每日代币` | 每日代币获取方式 | 否 |
| `/光遇 每日魔法` | 每日魔法文字 + 免费魔法图 | 否 |
| `/光遇 季蜡图` | 当天季蜡位置图 | 否 |
| `/光遇 大蜡` | 当天大蜡烛位置图 + 说明 | 否 |
| `/光遇 小金人 <地图>` | 小金人位置图 | 否 |
| `/光遇 红石` | 红石落石点文字 + 图片 | 否 |
| `/光遇 活动` | 活动文字 + 活动日历图 | 否 |
| `/光遇 复刻` | 复刻先祖信息、兑换树、位置和倒计时 | 否 |
| `/光遇 状态` | 光遇服务器排队状态 | 否 |
| `/光遇 公告 [live\|pc\|qa]` | 官方公告，默认正式服，可选 PC / 测试服 | 否 |
| `/光遇 光翼查询 <角色ID>` | 按角色 ID 查询光翼等级与收集进度 | 否 |
| `/光遇 光翼` | 光翼总数、永久翼、地图分布 | 否 |
| `/光遇 倒计时` | 当前季节剩余时间 | 是 |

使用 `/光遇 <序号或名称>` 可以直接调用目录中的任意功能；未在快捷命令列出的入口也能从目录调用。旧的多余中间层子指令已移除。

小金人可选地图：晨岛、云野、雨林、霞谷、暮土、禁阁、伊甸、破晓季、狂欢季。光翼查询需在命令后填写角色 ID。

## 已收录的 14 个功能

| # | 功能 | 类型 | Key | 说明 |
| --- | --- | --- | --- | --- |
| 1 | 每日 | 图文 | 免 | 当天任务文字 + 今日任务图 |
| 2 | 每日代币 | 图文 | 免 | 每日代币获取方式 |
| 3 | 季蜡位置图 | 图片 | 免 | 当天季蜡位置图 |
| 4 | 大蜡烛位置 | 图文 | 免 | 当天大蜡烛位置图 + 说明 |
| 5 | 每日魔法 | 图文 | 免 | 每日免费魔法文字 + 免费魔法图 |
| 6 | 季节倒计时 | 文字 | 需 | 当前季节剩余时间 |
| 7 | 小金人位置图 | 图片 | 免 | 按地图返回多张位置图 |
| 8 | 红石 | 图文 | 免 | 落石点文字 + 图片 |
| 9 | 活动 | 图文 | 免 | 活动文字 + 活动日历图 |
| 10 | 复刻先祖 | 图文 | 免 | 官方核对、兑换树、位置与倒计时 |
| 11 | 服务器状态 | 文字 | 免 | 光遇服务器排队状态 |
| 12 | 官方公告 | 文字 | 免 | 正式服 / PC / 测试服公告 |
| 13 | 光翼查询 | 文字 | 免 | 按角色 ID 查询光翼等级与进度 |
| 14 | 光翼统计 | 文字 | 免 | 光翼总数与分布 |

> 第三方接口会变化；本版本把 14 个入口固定写在 `api.py` 的 `ENDPOINTS` 表中，后续增删只需改这一处。

## 许可证

[MIT](LICENSE)

## 联系方式

QQ：854274883（需备注来意）
