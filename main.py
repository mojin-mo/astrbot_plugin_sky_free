"""AstrBot 光遇免费功能插件。"""

from __future__ import annotations

import os
import tempfile
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star

from .api import (
    APIResult,
    SkyAPI,
    SkyError,
    catalog_text,
    help_text,
    resolve_endpoint,
)


class SkyFreePlugin(Star):
    """用一个命令调度全部免费功能；后台只保留一个可选 Key 配置。"""

    def __init__(self, context: Context, config: dict[str, Any] | None = None) -> None:
        super().__init__(context)
        self.config = config or {}
        self.api = SkyAPI(str(self.config.get("t1qq_key", "") or ""))

    async def terminate(self) -> None:
        await self.api.close()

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
