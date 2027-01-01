"""管理员按会话订阅的定时推送与公告变化提醒。"""

from __future__ import annotations

import asyncio
import copy
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from astrbot.api import logger

from .api import AnnouncementUpdate, ShardPushInfo, SkyAPI, SkyError
from .daily import BJT, now_bjt

PUSH_TYPES: tuple[tuple[str, str], ...] = (
    ("daily", "每日任务推送"),
    ("grandma", "老奶奶干饭提醒"),
    ("sacrifice", "献祭刷新提醒"),
    ("shard", "碎石提醒"),
    ("announcement", "公告推送"),
)

DAILY_START = "08:00"
DAILY_RETRY_UNTIL = "08:30"
GRANDMA_REMINDERS: tuple[tuple[str, str], ...] = (
    ("07:50", "08:00"),
    ("09:50", "10:00"),
    ("11:50", "12:00"),
    ("15:50", "16:00"),
    ("17:50", "18:00"),
    ("19:50", "20:00"),
    ("21:50", "22:00"),
)
SACRIFICE_EARLY = "23:50"
SACRIFICE_REFRESH = "00:00"
SHARD_START = "06:00"
SHARD_RETRY_UNTIL = "06:30"
ANNOUNCEMENT_POLL_SECONDS = 120
TICK_SECONDS = 15

SendText = Callable[[str, str], Awaitable[bool | None]]
LoadState = Callable[[], Awaitable[Any]]
SaveState = Callable[[dict[str, Any]], Awaitable[None]]
Clock = Callable[[], datetime]
Sleep = Callable[[float], Awaitable[Any]]


def _empty_state() -> dict[str, Any]:
    return {
        "version": 1,
        "subscriptions": {},
        "done": {},
        "announcement_seen": {},
    }


def _normalize_state(raw: Any) -> dict[str, Any]:
    state = _empty_state()
    if not isinstance(raw, dict):
        return state
    for key in ("subscriptions", "done", "announcement_seen"):
        value = raw.get(key)
        if isinstance(value, dict):
            state[key] = value
    subscriptions: dict[str, dict[str, bool]] = {}
    for origin, sub in state["subscriptions"].items():
        if not isinstance(origin, str) or not isinstance(sub, dict):
            continue
        subscriptions[origin] = {
            key: bool(sub.get(key)) for key, _ in PUSH_TYPES if key in sub
        }
    state["subscriptions"] = subscriptions
    done: dict[str, dict[str, str]] = {}
    if isinstance(state["done"], dict):
        for origin, entries in state["done"].items():
            if not isinstance(origin, str) or not isinstance(entries, dict):
                continue
            done[origin] = {
                key: value
                for key, value in entries.items()
                if isinstance(key, str) and isinstance(value, str)
            }
    state["done"] = done
    state["announcement_seen"] = {
        origin: value
        for origin, value in state["announcement_seen"].items()
        if isinstance(origin, str) and isinstance(value, str)
    }
    return state


class PushService:
    """按当前会话保存开关，并在固定时刻发纯文字提醒。"""

    def __init__(
        self,
        api: SkyAPI,
        *,
        send_text: SendText,
        load_state: LoadState,
        save_state: SaveState,
        clock: Clock = now_bjt,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._api = api
        self._send_text = send_text
        self._load_state = load_state
        self._save_state = save_state
        self._clock = clock
        self._sleep = sleep
        self._state = _empty_state()
        self._lock = asyncio.Lock()
        self._tick_lock = asyncio.Lock()
        self._task: asyncio.Task | None = None
        self._loaded = False
        self._last_announcement_check: datetime | None = None
        self._shard_date = ""
        self._shard_info: ShardPushInfo | None = None
        self._shard_warn_at: datetime | None = None
        self._daily_warn_date = ""

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        if not self._loaded:
            try:
                raw = await self._load_state()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 持久化异常不能让插件无法启动
                logger.warning("光遇推送状态读取失败：%s", type(exc).__name__)
                raw = None
            self._state = _normalize_state(raw)
            self._loaded = True
        self._task = asyncio.create_task(self._run(), name="skyfree-push")

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _run(self) -> None:
        while True:
            try:
                await self.tick(self._clock())
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 调度循环不能因单次异常退出
                logger.warning("光遇推送调度异常：%s", type(exc).__name__)
            await self._sleep(TICK_SECONDS)

    async def _save_locked(self) -> None:
        try:
            await self._save_state(copy.deepcopy(self._state))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - 保存失败也不能让发送中断
            logger.warning("光遇推送状态保存失败：%s", type(exc).__name__)

    async def set_subscription(
        self, origin: str, key: str, enabled: bool
    ) -> None:
        if key not in {item[0] for item in PUSH_TYPES}:
            raise ValueError("unknown push subscription")
        async with self._lock:
            subscriptions = self._state["subscriptions"].setdefault(origin, {})
            subscriptions[key] = bool(enabled)
            if key == "announcement":
                self._state["announcement_seen"].pop(origin, None)
            await self._save_locked()

    async def set_announcement_baseline(self, origin: str) -> bool:
        try:
            update = await self._api.live_announcement()
        except asyncio.CancelledError:
            raise
        except SkyError as exc:
            logger.warning("光遇公告基线获取失败：%s", type(exc).__name__)
            return False
        async with self._lock:
            self._state["announcement_seen"][origin] = update.fingerprint
            await self._save_locked()
        return True

    async def status(self, origin: str) -> dict[str, bool]:
        async with self._lock:
            sub = self._state["subscriptions"].get(origin, {})
            return {key: bool(sub.get(key)) for key, _ in PUSH_TYPES}

    async def _has_subscription(self, key: str) -> bool:
        async with self._lock:
            return any(
                bool(sub.get(key))
                for sub in self._state["subscriptions"].values()
                if isinstance(sub, dict)
            )

    async def _pending_targets(
        self, subscription_key: str, done_key: str, stamp: str
    ) -> list[str]:
        async with self._lock:
            targets: list[str] = []
            for origin, sub in self._state["subscriptions"].items():
                if not isinstance(sub, dict) or not sub.get(subscription_key):
                    continue
                done = self._state["done"].get(origin)
                if isinstance(done, dict) and done.get(done_key) == stamp:
                    continue
                targets.append(origin)
            return targets

    async def _claim_targets(
        self, targets: list[str], done_key: str, stamp: str
    ) -> None:
        if not targets:
            return
        async with self._lock:
            for origin in targets:
                self._state["done"].setdefault(origin, {})[done_key] = stamp
            await self._save_locked()

    async def _send(self, origin: str, text: str) -> None:
        if not text:
            return
        try:
            result = await self._send_text(origin, text)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - 单个会话失败不能影响其他会话
            logger.warning("光遇推送发送失败：%s", type(exc).__name__)
            return
        if result is False:
            logger.warning("光遇推送发送失败：平台未找到目标会话。")

    async def tick(self, now: datetime | None = None) -> None:
        moment = now or self._clock()
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=BJT)
        else:
            moment = moment.astimezone(BJT)
        async with self._tick_lock:
            handlers = (
                self._handle_daily,
                self._handle_grandma,
                self._handle_sacrifice,
                self._handle_shard,
                self._handle_announcements,
            )
            for handler in handlers:
                try:
                    await handler(moment)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001 - 单项任务失败不影响其他任务
                    logger.warning(
                        "光遇推送任务异常：%s", type(exc).__name__
                    )

    async def _handle_daily(self, now: datetime) -> None:
        minute = now.strftime("%H:%M")
        if not DAILY_START <= minute <= DAILY_RETRY_UNTIL:
            return
        today = now.strftime("%Y-%m-%d")
        targets = await self._pending_targets("daily", "daily", today)
        if not targets:
            return
        try:
            text = await self._api.daily_text_for_push()
        except asyncio.CancelledError:
            raise
        except SkyError as exc:
            today = now.strftime("%Y-%m-%d")
            if self._daily_warn_date != today:
                logger.warning(
                    "光遇每日任务推送内容尚未就绪：%s", type(exc).__name__
                )
                self._daily_warn_date = today
            return
        await self._claim_targets(targets, "daily", today)
        for origin in targets:
            await self._send(origin, text)

    async def _handle_grandma(self, now: datetime) -> None:
        minute = now.strftime("%H:%M")
        meal = next(
            (
                meal
                for reminder, meal in GRANDMA_REMINDERS
                if reminder == minute
            ),
            None,
        )
        if meal is None:
            return
        stamp = now.strftime("%Y-%m-%d %H:%M")
        targets = await self._pending_targets("grandma", "grandma", stamp)
        if not targets:
            return
        text = (
            "⏰ 老奶奶干饭提醒\n"
            f"10分钟后（{meal}）老奶奶开饭，地点：雨林秘密花园。"
        )
        await self._claim_targets(targets, "grandma", stamp)
        for origin in targets:
            await self._send(origin, text)

    async def _handle_sacrifice(self, now: datetime) -> None:
        minute = now.strftime("%H:%M")
        stamp = now.strftime("%Y-%m-%d %H:%M")
        if now.weekday() == 5 and minute == SACRIFICE_EARLY:
            done_key = "sacrifice_early"
            text = (
                "🔥 光遇献祭提醒\n"
                "10分钟后（周日 00:00）暴风眼献祭刷新。"
            )
        elif now.weekday() == 6 and minute == SACRIFICE_REFRESH:
            done_key = "sacrifice_refresh"
            text = (
                "🔥 光遇献祭已刷新\n"
                "每周献祭已在周日 00:00 刷新，可以前往暴风眼献祭了。"
            )
        else:
            return
        targets = await self._pending_targets(
            "sacrifice", done_key, stamp
        )
        if not targets:
            return
        await self._claim_targets(targets, done_key, stamp)
        for origin in targets:
            await self._send(origin, text)

    async def _get_shard_info(self, now: datetime) -> ShardPushInfo | None:
        date = now.strftime("%Y-%m-%d")
        if self._shard_date == date and self._shard_info is not None:
            return self._shard_info
        try:
            info = await self._api.shard_push_info()
        except asyncio.CancelledError:
            raise
        except SkyError as exc:
            if (
                self._shard_warn_at is None
                or (now - self._shard_warn_at).total_seconds() >= 300
            ):
                logger.warning("光遇碎石数据获取失败：%s", type(exc).__name__)
                self._shard_warn_at = now
            return None
        self._shard_date = date
        self._shard_info = info
        return info

    async def _handle_shard(self, now: datetime) -> None:
        if not await self._has_subscription("shard"):
            return
        if now.strftime("%H:%M") < SHARD_START:
            return
        info = await self._get_shard_info(now)
        if info is None or not info.has_event or not info.text:
            return
        today = now.strftime("%Y-%m-%d")
        minute = now.strftime("%H:%M")
        if SHARD_START <= minute <= SHARD_RETRY_UNTIL:
            targets = await self._pending_targets("shard", "shard", today)
            if targets:
                await self._claim_targets(targets, "shard", today)
                for origin in targets:
                    await self._send(origin, info.text)
        for time_text in info.times:
            try:
                target = datetime.strptime(
                    f"{today} {time_text}", "%Y-%m-%d %H:%M"
                ).replace(tzinfo=BJT)
            except ValueError:
                continue
            reminder = target - timedelta(minutes=10)
            reminder_minute = reminder.strftime("%H:%M")
            if reminder.date() != now.date():
                continue
            if reminder_minute != minute or reminder_minute <= SHARD_START:
                continue
            stamp = reminder.strftime("%Y-%m-%d %H:%M")
            targets = await self._pending_targets(
                "shard", "shard_early", stamp
            )
            if not targets:
                continue
            text = (
                "⏰ 光遇碎石提前提醒\n"
                f"预计 10 分钟后（{time_text}）有落石。\n\n{info.text}"
            )
            await self._claim_targets(targets, "shard_early", stamp)
            for origin in targets:
                await self._send(origin, text)

    async def _handle_announcements(self, now: datetime) -> None:
        if not await self._has_subscription("announcement"):
            return
        if self._last_announcement_check is not None:
            elapsed = (now - self._last_announcement_check).total_seconds()
            if 0 <= elapsed < ANNOUNCEMENT_POLL_SECONDS:
                return
        self._last_announcement_check = now
        try:
            update: AnnouncementUpdate = await self._api.live_announcement()
        except asyncio.CancelledError:
            raise
        except SkyError as exc:
            logger.warning("光遇公告推送检查失败：%s", type(exc).__name__)
            return
        async with self._lock:
            targets = [
                origin
                for origin, sub in self._state["subscriptions"].items()
                if isinstance(sub, dict) and sub.get("announcement")
            ]
            previous = {
                origin: self._state["announcement_seen"].get(origin)
                for origin in targets
            }
        for origin in targets:
            seen = previous.get(origin)
            if not seen:
                async with self._lock:
                    self._state["announcement_seen"][origin] = (
                        update.fingerprint
                    )
                    await self._save_locked()
                continue
            if seen == update.fingerprint:
                continue
            async with self._lock:
                self._state["announcement_seen"][origin] = update.fingerprint
                await self._save_locked()
            await self._send(origin, update.text)
