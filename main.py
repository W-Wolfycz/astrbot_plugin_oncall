"""
AstrBot 插件 ONCALL：让任意程序通过 HTTP 往指定 UMO 写一条消息。

插件不注入任何 LLM 工具，只做两件事：
1. 暴露一个 HTTP 接口 ``POST /api/v1/plugins/extensions/astrbot_plugin_oncall/send``；
2. 按插件配置的白名单（留空 = 全通过）和静默时段控制消息能否发出。
"""

from __future__ import annotations

import re
import time
from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import MessageChain
from astrbot.api.star import Context, Star
from astrbot.api.web import error_response, json_response, request

PLUGIN_NAME = "astrbot_plugin_oncall"
API_SEND_PATH = f"/{PLUGIN_NAME}/send"
API_INFO_PATH = f"/{PLUGIN_NAME}"
MAX_MESSAGE_CHARS = 8000
MAX_UMO_CHARS = 256


def _config_list(config: AstrBotConfig, key: str) -> list:
    """读 list 型配置项；类型不对直接抛错，不让白名单悄悄退化成空。"""
    value = config.get(key)
    if not isinstance(value, list):
        raise TypeError(f"配置 {key} 必须是列表，当前是 {type(value).__name__}")
    return value


def _normalize_list(items: list) -> list[str]:
    """去首尾空白、去空项、保序去重。"""
    out: list[str] = []
    for item in items:
        value = str(item).strip()
        if value and value not in out:
            out.append(value)
    return out


def _fmt_ranges(ranges: list[tuple[int, int]]) -> list[str]:
    """[(start_min, end_min), ...] -> ["HH:MM-HH:MM", ...]。"""
    return [f"{s // 60:02d}:{s % 60:02d}-{e // 60:02d}:{e % 60:02d}" for s, e in ranges]


def _parse_quiet_ranges(items: list) -> list[tuple[int, int]]:
    """
    解析静默时段配置：每项 ``HH:MM-HH:MM``，支持跨午夜，可多段。

    返回 [(start_min, end_min), ...]；格式错误或越界的项跳过并告警。
    """
    ranges: list[tuple[int, int]] = []
    for item in items:
        match = re.match(
            r"^\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*$", str(item)
        )
        if not match:
            logger.warning("[ONCALL] 静默时段无法解析，已跳过: %s", item)
            continue
        h1, m1, h2, m2 = (int(g) for g in match.groups())
        if h1 > 23 or h2 > 23 or m1 > 59 or m2 > 59:
            logger.warning("[ONCALL] 静默时段数值越界，已跳过: %s", item)
            continue
        start, end = h1 * 60 + m1, h2 * 60 + m2
        if start == end:
            logger.warning("[ONCALL] 静默时段起止相同，已跳过: %s", item)
            continue
        ranges.append((start, end))
    return ranges


def _in_ranges(ranges: list[tuple[int, int]], now_min: int | None = None) -> bool:
    """当前分钟是否落在任一时段内（支持跨午夜）；now_min 供测试注入。"""
    if not ranges:
        return False
    if now_min is None:
        tm = time.localtime()
        now_min = tm.tm_hour * 60 + tm.tm_min
    for start, end in ranges:
        if start < end:
            if start <= now_min < end:
                return True
        elif now_min >= start or now_min < end:  # 跨午夜
            return True
    return False


class OnCallPlugin(Star):
    """按 UMO 白名单 + 静默时段，提供「任意程序写一条消息」的 HTTP 接口。"""

    def __init__(self, context: Context, config: AstrBotConfig) -> None:
        super().__init__(context)
        self.config = config
        self._whitelist = _normalize_list(_config_list(config, "umos"))
        self._quiet_ranges = _parse_quiet_ranges(_config_list(config, "quiet_hours"))

        self.context.register_web_api(
            API_SEND_PATH,
            self.api_send,
            ["POST"],
            "ONCALL：由任意程序向指定 UMO 写入并发送一条消息",
        )
        self.context.register_web_api(
            API_INFO_PATH,
            self.api_info,
            ["GET"],
            "ONCALL：接口说明、白名单与静默时段",
        )
        logger.info(
            "[ONCALL] 已加载：白名单 %s，静默时段 %s",
            self._whitelist or "（空=全通过）",
            _fmt_ranges(self._quiet_ranges) or "（空=不静默）",
        )

    # ----------------------------- 发送核心 -----------------------------

    async def _send_one(self, umo: str, text: str) -> bool:
        """向单个 UMO 发一条文本；异常只记日志并返回 False。"""
        try:
            ok = await self.context.send_message(umo, MessageChain().message(text))
        except Exception as exc:  # noqa: BLE001 - 任何异常都只算这个会话失败
            logger.warning(
                "[ONCALL] 发送到 %s 失败：%s: %s", umo, type(exc).__name__, exc
            )
            return False
        if not ok:
            logger.warning("[ONCALL] 发送到 %s 失败：找不到对应平台或会话", umo)
        return bool(ok)

    def _allowed_umos(self, requested: list[str]) -> tuple[list[str], list[str]]:
        """
        按白名单过滤请求的 umo；白名单为空则全通过。

        返回 (allowed, rejected)。
        """
        if not self._whitelist:
            return list(requested), []
        allowed: list[str] = []
        rejected: list[str] = []
        for umo in requested:
            (allowed if umo in self._whitelist else rejected).append(umo)
        return allowed, rejected

    # ----------------------------- HTTP API -----------------------------

    async def api_info(self):
        """
        GET /api/v1/plugins/extensions/astrbot_plugin_oncall

        返回接口说明、白名单和静默时段。
        """
        return json_response(
            {
                "status": "ok",
                "name": "ONCALL",
                "endpoint": "/api/v1/plugins/extensions" + API_SEND_PATH,
                "method": "POST",
                "body": {
                    "message": "要发送的文本（必填）",
                    "umo": "目标 UMO 列表（必填）；支持字符串或字符串数组",
                },
                "whitelist": list(self._whitelist),
                "whitelist_mode": "all" if not self._whitelist else "strict",
                "quiet_hours": _fmt_ranges(self._quiet_ranges),
                "quiet_now": _in_ranges(self._quiet_ranges),
            }
        )

    async def api_send(self):
        """
        POST /api/v1/plugins/extensions/astrbot_plugin_oncall/send

        - message: str，必填，要发送的文本
        - umo: str 或 list[str]，必填，目标 UMO；白名单非空时只发送命中的 UMO

        静默时段内不发送任何消息（返回 200 + suppressed 列表，说明被静默）。认证沿用插件扩展路由：
        后台登录态（Cookie/Bearer）或 API Key 的 plugin scope。
        """
        payload = await request.json(default=None)
        if not isinstance(payload, dict):
            return error_response("请求体必须是 JSON 对象", status_code=400)

        text = str(payload.get("message") or "").strip()
        if not text:
            return error_response("缺少 message（要发送的文本）", status_code=400)
        if len(text) > MAX_MESSAGE_CHARS:
            return error_response(
                f"message 过长（上限 {MAX_MESSAGE_CHARS} 字符）", status_code=400
            )

        raw_umo = payload.get("umo")
        if isinstance(raw_umo, str):
            raw_umo = [raw_umo]
        targets = _normalize_list(raw_umo) if isinstance(raw_umo, list) else []
        if not targets:
            return error_response(
                "缺少 umo（目标 UMO 列表，可为字符串或字符串数组）", status_code=400
            )
        for umo in targets:
            if len(umo) > MAX_UMO_CHARS or umo.count(":") < 2:
                return error_response(
                    f"umo 格式不正确：{umo[:40]}（应为 platform_id:MessageType:session_id）",
                    status_code=400,
                )

        if _in_ranges(self._quiet_ranges):
            logger.info("[ONCALL] 静默时段内，消息未发送（目标 %d 个）", len(targets))
            return json_response(
                {
                    "status": "suppressed",
                    "reason": "quiet_hours",
                    "sent": [],
                    "failed": [],
                    "suppressed": targets,
                    "rejected": [],
                    "count": 0,
                }
            )

        allowed, rejected = self._allowed_umos(targets)
        if not allowed:
            logger.info("[ONCALL] 白名单未命中，消息未发送（拒绝 %d 个）", len(rejected))
            return json_response(
                {
                    "status": "rejected",
                    "reason": "whitelist",
                    "sent": [],
                    "failed": [],
                    "suppressed": [],
                    "rejected": rejected,
                    "count": 0,
                },
                status_code=403,
            )

        sent: list[str] = []
        failed: list[dict[str, str]] = []
        for umo in allowed:
            if await self._send_one(umo, text):
                sent.append(umo)
            else:
                failed.append({"umo": umo, "error": "send_failed"})

        logger.info(
            "[ONCALL] HTTP 写入消息：成功 %d 个，失败 %d 个，白名单拒绝 %d 个",
            len(sent),
            len(failed),
            len(rejected),
        )
        if sent and not failed and not rejected:
            status = "ok"
        elif sent:
            status = "partial"
        else:
            status = "error"
        status_code = 200 if sent else 502
        return json_response(
            {
                "status": status,
                "sent": sent,
                "failed": failed,
                "suppressed": [],
                "rejected": rejected,
                "count": len(sent),
            },
            status_code=status_code,
        )
