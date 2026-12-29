<p align="center"><img src="logo.png" width="128" alt="ONCALL"></p>

# astrbot_plugin_oncall（ONCALL）

**不注入 LLM 工具。** 只暴露一个 HTTP 接口，让任意插件/程序按 UMO 写一条消息。

## HTTP 接口

| 方法 | 路径 | 作用 |
|---|---|---|
| `POST` | `/api/v1/plugins/extensions/astrbot_plugin_oncall/send` | 写入一条消息并发送 |
| `GET` | `/api/v1/plugins/extensions/astrbot_plugin_oncall` | 接口说明、白名单、静默时段 |

请求体（JSON）：

```json
{
  "message": "要发送的文本（必填）",
  "umo": ["BOT1:FriendMessage:10001"]
}
```

- `umo` 是**目标 UMO 列表**，必填；支持字符串或字符串数组（数组会逐个发送）。
- `message` 必填、去首尾空白后不能为空，最长 8000 字符。
- 每个 UMO 需形如 `platform_id:MessageType:session_id`（至少两个冒号）。

响应：

```json
{"status": "ok", "sent": ["BOT1:FriendMessage:..."], "failed": [], "suppressed": [], "rejected": [], "count": 1}
```

| status | HTTP | 含义 |
|---|---|---|
| `ok` | 200 | 全部发出 |
| `partial` | 200 | 部分发出（有失败或被白名单拒绝） |
| `error` | 502 | 一个都没发出 |
| `suppressed` | 200 | 处于静默时段，未发送（`suppressed` 列出目标） |
| `rejected` | 403 | 白名单一个都没命中，未发送（`rejected` 列出被拒 UMO） |

鉴权沿用 AstrBot 插件扩展路由：后台登录态（JWT/Cookie）或 **`plugin` scope 的 API Key**；未鉴权 → 401。

## 配置

| 键 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `umos` | list[string] | `[]` | **白名单**。命中的 UMO 才发送；**留空 = 不限制，请求里给的任何 UMO 都放行**。 |
| `quiet_hours` | list[string] | `[]` | **静默时段**，每行 `HH:MM-HH:MM`，支持跨午夜（`23:00-07:30`），可多段，按宿主机本地时间。时段内不发送，返回 `suppressed`。留空 = 不静默。 |

示例：

```json
{
  "umos": ["BOT1:FriendMessage:10001"],
  "quiet_hours": ["23:00-07:30"]
}
```

## 调用示例

```bash
curl -X POST https://<host>:6185/api/v1/plugins/extensions/astrbot_plugin_oncall/send \
  -H "Authorization: Bearer <API_KEY>" -H "Content-Type: application/json" \
  -d '{"message":"来自外部程序的消息","umo":["BOT1:FriendMessage:10001"]}'
```

- 只发文本（`MessageChain().message(text)`），不分段、不带附件。
- 日志只记成功/失败/拒绝个数，不记消息正文。
- 改配置保存后走插件热重载生效。

## 文件

| 文件 | 作用 |
|---|---|
| `main.py` | 插件入口：`OnCallPlugin`（HTTP 接口 + 白名单 + 静默时段） |
| `_conf_schema.json` | 配置项定义（`umos`、`quiet_hours`） |
| `metadata.yaml` | 插件元数据 |
| `logo.png` | 插件图标（256×256） |
| `tests/test_main.py` | 配置读取、静默时段解析与跨午夜判断的单测（不参与部署） |
| `README.md` | 本文件 |
