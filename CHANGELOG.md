# Changelog

## 1.0.0 — 2026-12-30

### 新增
- **HTTP 写入消息接口**：`POST /api/v1/plugins/extensions/astrbot_plugin_oncall/send` 按请求里的 UMO 列表逐个发送一条文本（最长 8000 字符），鉴权沿用 AstrBot 插件扩展路由，响应按 `ok` / `partial` / `error` 区分发出结果。
- **UMO 白名单**：`umos` 非空时只发送命中的 UMO，全部未命中返回 403 `rejected`；留空则请求里的任何 UMO 都放行。
- **静默时段**：`quiet_hours` 每项 `HH:MM-HH:MM`，支持跨午夜与多段；时段内不发送任何消息，返回 `suppressed`。
- **接口自描述**：`GET /api/v1/plugins/extensions/astrbot_plugin_oncall` 返回接口说明、白名单模式与当前是否处于静默时段。

测试：3 项通过（2026-12-30）
