"""AstrBot 光遇免费功能插件。"""

from __future__ import annotations

import os
import tempfile
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.star import Context, Star

from .api import (
    APIResult,
    SkyAPI,
    SkyError,
    catalog_text,
    help_text,
    resolve_endpoint,
)
from .push import PUSH_TYPES, PushService


class SkyFreePlugin(Star):
    """用一个命令调度全部免费功能；后台只保留一个可选 Key 配置。"""

    def __init__(self, context: Context, config: dict[str, Any] | None = None) -> None:
        super().__init__(context)
        self.config = config or {}
        self.api = SkyAPI(str(self.config.get("t1qq_key", "") or ""))
        self._push = PushService(
            self.api,
            send_text=self._send_push_text,
            load_state=self._load_push_state,
            save_state=self._save_push_state,
        )

    async def initialize(self) -> None:
        await self._push.start()

    async def terminate(self) -> None:
        await self._push.stop()
        await self.api.close()

    async def _send_push_text(self, session: str, text: str) -> bool:
        chain = MessageChain().message(text)
        return bool(await self.context.send_message(session, chain))

    async def _load_push_state(self) -> Any:
        return await self.get_kv_data("push_state_v1", {})

    async def _save_push_state(self, state: dict[str, Any]) -> None:
        await self.put_kv_data("push_state_v1", state)

    async def _set_push(
        self,
        event: AstrMessageEvent,
        key: str,
        label: str,
        enabled: bool,
    ):
        if not event.is_admin():
            return event.plain_result(
                "❌ 仅 AstrBot 管理员可使用推送管理命令。"
            )
        origin = str(event.unified_msg_origin)
        await self._push.set_subscription(origin, key, enabled)
        note = ""
        if (
            key == "announcement"
            and enabled
            and not await self._push.set_announcement_baseline(origin)
        ):
            note = "\n当前公告基线稍后自动补设。"
        action = "开启" if enabled else "关闭"
        return event.plain_result(
            f"✅ 已为当前会话{action}「{label}」。{note}"
        )

    @filter.command("开启每日任务推送")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def enable_daily_push(self, event: AstrMessageEvent):
        yield await self._set_push(event, "daily", "每日任务推送", True)

    @filter.command("关闭每日任务推送")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def disable_daily_push(self, event: AstrMessageEvent):
        yield await self._set_push(event, "daily", "每日任务推送", False)

    @filter.command("开启老奶奶干饭提醒")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def enable_grandma_push(self, event: AstrMessageEvent):
        yield await self._set_push(event, "grandma", "老奶奶干饭提醒", True)

    @filter.command("关闭老奶奶干饭提醒")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def disable_grandma_push(self, event: AstrMessageEvent):
        yield await self._set_push(event, "grandma", "老奶奶干饭提醒", False)

    @filter.command("开启献祭刷新提醒")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def enable_sacrifice_push(self, event: AstrMessageEvent):
        yield await self._set_push(event, "sacrifice", "献祭刷新提醒", True)

    @filter.command("关闭献祭刷新提醒")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def disable_sacrifice_push(self, event: AstrMessageEvent):
        yield await self._set_push(event, "sacrifice", "献祭刷新提醒", False)

    @filter.command("开启碎石提醒")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def enable_shard_push(self, event: AstrMessageEvent):
        yield await self._set_push(event, "shard", "碎石提醒", True)

    @filter.command("关闭碎石提醒")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def disable_shard_push(self, event: AstrMessageEvent):
        yield await self._set_push(event, "shard", "碎石提醒", False)

    @filter.command("开启公告推送")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def enable_announcement_push(self, event: AstrMessageEvent):
        yield await self._set_push(event, "announcement", "公告推送", True)

    @filter.command("关闭公告推送")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def disable_announcement_push(self, event: AstrMessageEvent):
        yield await self._set_push(event, "announcement", "公告推送", False)

    @filter.command("光遇推送状态")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def push_status(self, event: AstrMessageEvent):
        if not event.is_admin():
            yield event.plain_result(
                "❌ 仅 AstrBot 管理员可使用推送管理命令。"
            )
            return
        status = await self._push.status(str(event.unified_msg_origin))
        lines = ["📡 光遇推送状态（当前会话）"]
        for key, label in PUSH_TYPES:
            lines.append(f"{label}：{'开启' if status.get(key) else '关闭'}")
        yield event.plain_result("\n".join(lines))

    @filter.command("光遇", alias={"sky"})
    async def sky(
        self,
        event: AstrMessageEvent,
        action: str = "",
        query: str = "",
    ):
        """查询光遇免费功能。示例：/光遇、/光遇 今日、/光遇 状态。"""
        action = str(action or "").strip()
        query = str(query or "").strip()

        if not action:
            yield event.plain_result(catalog_text())
            return

        if action.lower() in {"帮助", "菜单", "help", "?", "？"}:
            yield event.plain_result(help_text())
            return

        endpoint = resolve_endpoint(action)
        if endpoint is None:
            yield event.plain_result(f"未知功能“{action}”。\n\n{help_text()}")
            return
        arg = query

        try:
            result = await self.api.call(endpoint, arg)
        except SkyError as exc:
            yield event.plain_result(f"❌ {exc}")
            return
        except Exception as exc:  # noqa: BLE001 - 不让单个查询拖垮插件
            logger.error("光遇功能查询异常：%s", type(exc).__name__)
            yield event.plain_result("❌ 查询失败，请稍后重试。")
            return

        for reply in self._make_replies(event, result):
            yield reply

    def _make_replies(self, event: AstrMessageEvent, result: APIResult) -> list[Any]:
        replies: list[Any] = []
        if result.text:
            replies.append(event.plain_result(result.text))
        images: list[tuple[bytes, str]] = []
        if result.image is not None:
            images.append((result.image, result.ext))
        images.extend(result.extra_images)
        for data, ext in images:
            path: str | None = None
            try:
                fd, path = tempfile.mkstemp(
                    prefix="astrbot_skyfree_", suffix=f".{ext}"
                )
                with os.fdopen(fd, "wb") as file:
                    file.write(data)
                event.track_temporary_local_file(path)
                owned_path, path = path, None
                replies.append(event.image_result(owned_path))
            except OSError:
                logger.warning("光遇图片写入临时文件失败。")
                replies.append(event.plain_result("图片写入失败，请稍后重试。"))
            finally:
                if path is not None:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
        return replies
