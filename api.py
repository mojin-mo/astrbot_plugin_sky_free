"""光遇免费接口的数据源、缓存与文本整理。

除统一日志记录器外不依赖 AstrBot 运行时，方便单独测试；所有请求地址和参数都在这里固定，
不接受用户传入 URL，也不记录或回显 API Key。
"""

from __future__ import annotations

import asyncio
import hashlib
import html
import io
import json
import re
import time
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

import aiohttp
from astrbot.api import logger

from .daily import (
    BJT,
    ArticleCandidate,
    SpiritEvent,
    canonical_task_titles,
    clean_schedule_text,
    clean_shard_text,
    extract_spirit_location,
    news_article_candidates,
    normalize_tasks,
    now_bjt,
    parse_dashen_spirit_events,
    parse_event_text,
    parse_shard_times,
    parse_spirit_window,
    parse_task_article,
    today_bjt,
    zone_article_candidates,
)

try:  # AstrBot 自带 Pillow；缺少时保留原图格式，不影响查询。
    from PIL import Image
except ImportError:  # pragma: no cover - 标准化环境中会安装 Pillow
    Image = None

VERSION = "v0.2.6"
T1QQ_BASE = "https://api.t1qq.com/api/sky/"
NE_STATUS_URL = "https://live-queue-sky-merge.game.163.com/queue?type=json"
NE_WINGS_URL = "https://s.166.net/config/ds_yy_02/ma75_wing_wings.json"
NE_NOTICE_URL = (
    "https://ma75.update.netease.com/game_notice/announcement_{channel}.json"
)
NE_STATUS_HEADERS = {"X-Sky-content": "c2t5R2FtZQ=="}

QM_BASE = "https://api.qmkjcm.cn"
QM_GUIDE_BASE = QM_BASE + "/gyapi/rwt/"
QM_IMAGE_BASE = QM_BASE + "/gyapi/images/"
QM_MAGIC_TEXT = QM_BASE + "/api/gy/mfwz/"
QM_MAGIC_IMAGE = QM_BASE + "/api/gy/mf/images/sc_image.jpg"
QM_FK_IMAGE = QM_BASE + "/api/gy/fk/images/sc_image.jpg"
NINE_GAME_ZONE_URL = "https://a.9game.cn/skygy/"
NINE_GAME_NEWS_URL = "https://a.9game.cn/skygy/news_1.html"
BWIKI_TASK_API = "https://wiki.biligame.com/sky/api.php"
XJR_API = QM_BASE + "/api/gy/xjr/"
GYCS_API = QM_BASE + "/api/gy/gycs/"
QM_TOMORROW_TASKS_URL = QM_BASE + "/api/gy_mr_rw/"
QM_VERSION_NOTICE_URL = QM_BASE + "/api/gy/appgg/"
DASHEN_FEED_URL = "https://inf.ds.163.com/v1/web/feed/basic/getSomeOneFeeds"
DASHEN_OFFICIAL_UID = "154db622a20e4327ac277bc35d4f2e76"
DASHEN_FEED_TYPES = "1,2,3,4,6,7,10,11"
WEIBO_OFFICIAL_UID = "6355968578"
WEIBO_VISITOR_ENTRY_URL = "https://visitor.passport.weibo.cn/visitor/visitor"
WEIBO_VISITOR_GENERATE_URL = "https://visitor.passport.weibo.cn/visitor/genvisitor2"
WEIBO_MOBILE_INDEX_URL = "https://m.weibo.cn/api/container/getIndex"

SPIRIT_MAPS = (
    "晨岛",
    "云野",
    "雨林",
    "霞谷",
    "暮土",
    "禁阁",
    "伊甸",
    "破晓季",
    "狂欢季",
)
XJR_MAPS = (
    "晨岛",
    "云野",
    "雨林",
    "霞谷",
    "暮土",
    "禁阁",
    "伊甸",
    "破晓季",
    "狂欢季",
)
BWIKI_SPIRIT_PAGE = "旅行先祖回归记录"

DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36"
)
NINE_GAME_HEADERS = {
    "User-Agent": MOBILE_UA,
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Referer": NINE_GAME_ZONE_URL,
}
QMKJCM_HEADERS = {"User-Agent": DESKTOP_UA, "Referer": QM_BASE + "/"}
QMKJCM_IMAGE_HEADERS = {
    "User-Agent": DESKTOP_UA,
    "Accept": "image/webp,image/*,*/*;q=0.8",
    "Referer": QM_BASE + "/",
}
BWIKI_HEADERS = {
    "User-Agent": DESKTOP_UA,
    "Referer": "https://wiki.biligame.com/sky/",
}
DASHEN_HEADERS = {
    "User-Agent": DESKTOP_UA,
    "Accept": "application/json,text/plain,*/*",
}
WEIBO_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36"
)
WEIBO_IMAGE_HEADERS = {
    "User-Agent": WEIBO_USER_AGENT,
    "Referer": "https://weibo.com/",
}

USER_AGENT = "AstrBot-SkyFree/0.2.6"
CACHE_TTL = 300.0
REQUEST_TIMEOUT = 25.0
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_PAGE_BYTES = 3 * 1024 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_TEXT_LENGTH = 1500
MAX_CACHE_ENTRIES = 64
CANONICAL_TASKS_TTL = 12 * 3600.0
_TIMEOUT_EXCEPTIONS = (TimeoutError, asyncio.TimeoutError)
_NETWORK_EXCEPTIONS = (*_TIMEOUT_EXCEPTIONS, aiohttp.ClientError)


class SkyError(Exception):
    """可以直接展示给用户的查询错误。"""


@dataclass(frozen=True)
class Endpoint:
    """一个可调用的免费接口入口。"""

    id: str
    title: str
    aliases: tuple[str, ...]
    kind: str  # "text" 或 "image"
    needs_key: bool
    handler: str
    path: str = ""
    params: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class APIResult:
    """接口返回：文字说明，以及可选的图片字节。"""

    text: str = ""
    image: bytes | None = None
    ext: str = "jpg"
    extra_images: tuple[tuple[bytes, str], ...] = ()


@dataclass(frozen=True)
class AnnouncementUpdate:
    """最新一条官方公告及其日期与内容指纹。"""

    title: str
    body: str
    fingerprint: str
    today: str
    official_date: str
    text: str


@dataclass(frozen=True)
class ShardPushInfo:
    """当天落石数据；time_text 为可解析的场次开始时刻。"""

    has_event: bool
    text: str
    times: tuple[str, ...] = ()


# 按展示顺序排列；序号即 /光遇 <序号> 使用的编号。
ENDPOINTS: tuple[Endpoint, ...] = (
    Endpoint(
        "daily",
        "每日任务",
        (
            "每日",
            "今日",
            "今日图",
            "今日任务图",
            "任务",
            "每日任务",
            "today",
            "tasks",
            "gyrw",
        ),
        "both",
        False,
        "daily_combined",
    ),
    Endpoint(
        "tokens",
        "每日代币",
        ("每日代币", "代币", "光遇每日代币", "db"),
        "both",
        False,
        "qmkjcm_rwt",
        "db",
    ),
    Endpoint(
        "candle_image",
        "季蜡位置图",
        ("季蜡图", "季节蜡烛图", "season-candle-image", "scjl"),
        "image",
        False,
        "qmkjcm_image",
        "sc/scjl",
    ),
    Endpoint(
        "bigcandle_image",
        "大蜡烛位置",
        (
            "大蜡",
            "大蜡图",
            "大蜡烛",
            "大蜡烛图",
            "大蜡烛位置",
            "大蜡烛位置图",
            "big-candle-image",
            "scdl",
        ),
        "both",
        False,
        "qmkjcm_rwt",
        "sc/scdl",
    ),
    Endpoint(
        "magic",
        "每日魔法",
        (
            "每日魔法",
            "今日免费魔法",
            "魔法",
            "免费魔法",
            "魔法图",
            "免费魔法图",
            "magic",
            "magic-text",
            "magic-image",
            "mf",
        ),
        "both",
        False,
        "magic_combined",
        "mf/mf",
    ),
    Endpoint(
        "countdown",
        "季节倒计时",
        ("倒计时", "季节倒计时", "countdown", "djs"),
        "text",
        True,
        "t1qq_json",
        "sc/gf/djs",
    ),
    Endpoint(
        "xjr",
        "小金人位置图",
        ("小金人", "小金人位置", "小金人位置图", "光之翼位置", "光翼位置图", "xjr"),
        "image",
        False,
        "xjr_images",
    ),
    Endpoint(
        "shard",
        "红石",
        (
            "红石",
            "红石天气",
            "红石落石点",
            "落石点",
            "落石",
            "shard",
            "gytq",
            "lsd",
        ),
        "both",
        False,
        "shard_combined",
        "gytq",
    ),
    Endpoint(
        "events",
        "活动",
        (
            "活动",
            "活动日历",
            "活动日历图",
            "活动图",
            "events",
            "events-image",
            "hdrl",
        ),
        "both",
        False,
        "events_combined",
        "sc/hdrl",
        (("type", "img"),),
    ),
    Endpoint(
        "ts_image",
        "复刻先祖",
        (
            "复刻",
            "复刻图",
            "复刻先祖",
            "复刻先祖(新)",
            "traveling-spirit",
            "scfk",
        ),
        "both",
        False,
        "spirit_combined",
        "sc/scfk",
    ),
    Endpoint(
        "status",
        "服务器状态",
        ("状态", "服务器状态", "status", "queue"),
        "text",
        False,
        "netease_status",
    ),
    Endpoint(
        "announcements",
        "官方公告",
        ("公告", "官方公告", "notice", "announcement"),
        "text",
        False,
        "netease_notice",
    ),
    Endpoint(
        "gycs",
        "光翼查询",
        ("光翼查询", "光翼进度", "账号光翼", "gycs"),
        "text",
        False,
        "qmkjcm_gycs",
    ),
    Endpoint(
        "wings",
        "光翼统计",
        ("光翼", "光翼统计", "wings"),
        "text",
        False,
        "netease_wings",
    ),
)

# QMKJCM 新接口的固定图片编号：季蜡图 01、任务图 02、大蜡图 03、近期活动日历 08。
_QM_GUIDE_IMAGES: dict[str, tuple[str, str]] = {
    "candle_image": ("jlwz", "01"),
}


def _build_resolve_index() -> dict[str, Endpoint]:
    index: dict[str, Endpoint] = {}
    for endpoint in ENDPOINTS:
        for name in (endpoint.id, endpoint.title, *endpoint.aliases):
            index[name.strip().lower()] = endpoint
    return index


_RESOLVE_INDEX = _build_resolve_index()


def resolve_endpoint(name: str) -> Endpoint | None:
    """按编号、ID、标题或别名查找接口。"""

    token = (name or "").strip().lower()
    if not token:
        return None
    if token.isdigit():
        index = int(token) - 1
        return ENDPOINTS[index] if 0 <= index < len(ENDPOINTS) else None
    return _RESOLVE_INDEX.get(token)


def help_text() -> str:
    return (
        f"🕯 光遇小助手 {VERSION}\n\n"
        "/光遇              查看全部功能\n"
        "/光遇 <名称或编号> 直接调用\n"
        "/光遇 帮助         查看本说明\n\n"
        "/光遇 每日任务     今日任务 + 明日任务 + 今日任务图\n"
        "/光遇 每日代币     每日代币获取方式\n"
        "/光遇 每日魔法     每日魔法文字 + 魔法图\n"
        "/光遇 小金人 <地图> 小金人位置图\n"
        "/光遇 红石         红石落石点信息\n"
        "/光遇 复刻         复刻先祖信息 + 兑换树\n"
        "/光遇 活动         活动文字 + 日历图\n"
        "/光遇 状态         服务器排队状态\n"
        "/光遇 公告 [live|pc|qa] 官方公告\n"
        "/光遇 光翼查询 <ID> 光翼查询\n"
        "/光遇 光翼         光翼统计\n"
        "/光遇 倒计时       季节倒计时（需 Key）\n\n"
        "推送管理（仅 AstrBot 管理员，当前会话生效）\n"
        "/开启每日任务推送  /关闭每日任务推送\n"
        "/开启老奶奶干饭提醒  /关闭老奶奶干饭提醒\n"
        "/开启献祭刷新提醒  /关闭献祭刷新提醒\n"
        "/开启碎石提醒  /关闭碎石提醒\n"
        "/开启公告推送  /关闭公告推送\n"
        "/光遇推送状态"
    )


def catalog_text() -> str:
    lines = [f"📚 光遇小助手（共 {len(ENDPOINTS)} 个）"]
    for index, endpoint in enumerate(ENDPOINTS, 1):
        kind = {"image": "图", "text": "文字", "both": "图文"}.get(
            endpoint.kind, "文字"
        )
        access = "需 Key" if endpoint.needs_key else "免 Key"
        lines.append(f"{index}. {endpoint.title} · {kind} · {access}")
    lines.extend(("", "调用：/光遇 <序号或名称>"))
    return "\n".join(lines)


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    if "&" in text:
        text = html.unescape(text)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</p\s*>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _inline(value: Any) -> str:
    return " ".join(_clean_text(value).split())


_URL_RE = re.compile(r"https?://[^\s<>\"'，。；！？、）】]+", re.IGNORECASE)
_URL_KEYS = {
    "img",
    "imgae",
    "image",
    "images",
    "imgs",
    "imgurl",
    "imgurls",
    "imageurl",
    "url",
    "link",
    "href",
    "pic",
    "picture",
    "icon",
    "avatar",
    "cover",
}


def _strip_urls(text: str) -> str:
    text = _URL_RE.sub("", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def _text_value(value: Any) -> str:
    """从真正需要文字的字段里取值，忽略图片地址和原始字典结构。"""

    if value is None:
        return ""
    if isinstance(value, str):
        return _strip_urls(_inline(value))
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, dict):
        for key in ("text", "content", "name", "value", "desc", "title"):
            if key in value and value[key] not in (None, "", []):
                text = _text_value(value[key])
                if text:
                    return text
        return "；".join(_payload_lines(value))
    if isinstance(value, list):
        parts = [_text_value(item) for item in value]
        return "、".join(part for part in parts if part)
    return ""


def _labelled(label: str, value: Any) -> str:
    """避免上游返回值本身已带标题时出现「标题：标题：内容」。"""

    text = _inline(value)
    if not text or text.startswith(label):
        return text
    return f"{label}：{text}"


def _lines(value: Any) -> list[str]:
    """把 list[str]、list[dict] 或字符串整理成短文本行。"""

    if value is None:
        return []
    if isinstance(value, str):
        return [
            line
            for line in (_strip_urls(_inline(part)) for part in value.splitlines())
            if line
        ]
    if isinstance(value, (int, float)):
        return [str(value)]
    if isinstance(value, dict):
        return _payload_lines(value)
    if isinstance(value, list):
        result: list[str] = []
        for item in value:
            if isinstance(item, dict):
                for key in (
                    "text",
                    "content",
                    "name",
                    "title",
                    "desc",
                    "description",
                    "value",
                ):
                    if isinstance(item.get(key), (str, int, float)) and _inline(
                        item[key]
                    ):
                        text = _strip_urls(_inline(item[key]))
                        if text:
                            result.append(text)
                            break
                else:
                    result.extend(_payload_lines(item))
            else:
                result.extend(_lines(item))
        return result
    return []


def _multiline_text(value: Any) -> str:
    """保留换行的文本读取，供需要逐行整理的上游字段使用。"""

    if value is None:
        return ""
    if isinstance(value, str):
        return _clean_text(value)
    if isinstance(value, (list, dict)):
        return "\n".join(_lines(value))
    if isinstance(value, (int, float)):
        return str(value)
    return ""


_KEY_LABELS = {
    "rw": "每日任务",
    "magic": "免费魔法",
    "mf": "免费魔法",
    "jlwz": "季蜡位置",
    "dlwz": "大蜡位置",
    "hs": "红石位置",
    "img": "图片",
    "image": "图片",
    "data": "数据",
    "day": "剩余天数",
    "days": "剩余时间",
    "time": "当前时间",
    "seasonal": "有季卡毕业",
    "notSeasonal": "无季卡毕业",
    "reward": "有季卡可得",
    "orderReward": "无季卡可得",
    "grad": "季节毕业所需",
    "list": "列表",
    "items": "列表",
    "name": "名称",
    "title": "标题",
    "text": "内容",
    "desc": "说明",
    "start": "开始",
    "end": "结束",
    "date": "日期",
    "startDate": "开始",
    "endDate": "结束",
}
_META_KEYS = {"code", "msg", "from", "exec_time", "ip", "imgae"}


def _payload_lines(value: Any) -> list[str]:
    """通用 JSON 降级展示，保留字段名与层级。"""

    if isinstance(value, dict):
        result: list[str] = []
        for key, item in value.items():
            key_text = str(key)
            if (
                key_text in _META_KEYS
                or key_text.lower() in _URL_KEYS
                or item is None
                or item == ""
            ):
                continue
            label = _KEY_LABELS.get(key_text, key_text)
            if isinstance(item, (str, int, float, bool)):
                text = _strip_urls(_clean_text(item))
                if text:
                    result.append(f"{label}：{text}")
            elif isinstance(item, (list, dict)):
                child = _payload_lines(item)
                if child:
                    result.append(f"{label}：")
                    result.extend(child)
        return result
    if isinstance(value, list):
        result = []
        for item in value:
            if isinstance(item, (dict, list)):
                child = _payload_lines(item)
                if child:
                    result.append(f"• {child[0]}")
                    result.extend(f"  {line}" for line in child[1:])
            else:
                result.extend(f"• {line}" for line in _lines(item))
        return result
    return _lines(value)


def _without_meta(data: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in data.items() if str(key) not in _META_KEYS}


def _finish(title: str, body: str) -> str:
    """问答结果只保留标题和正文，不再附加任何来源标记。"""

    text = f"{_strip_urls(title)}\n{_strip_urls(_clean_text(body))}"
    budget = MAX_TEXT_LENGTH
    if len(text) > budget:
        marker = "\n…（内容过长，已截断）"
        text = text[: max(0, budget - len(marker))].rstrip() + marker
    return text


def _render_tasks(data: dict[str, Any]) -> str:
    items = _lines(data.get("rw")) or _lines(data.get("data"))
    if not items:
        items = _payload_lines(_without_meta(data))
    if not items:
        raise SkyError("没有返回每日任务内容。")
    body = "\n".join(f"{index}. {item}" for index, item in enumerate(items, 1))
    return _finish("🕯 光遇每日任务", body)


def _render_magic(data: dict[str, Any]) -> str:
    items = _lines(data.get("magic")) or _lines(data.get("data"))
    if not items:
        heading = _inline(data.get("mf"))
        if heading and heading != "今日免费魔法":
            items = [heading]
    if not items:
        remaining = {key: value for key, value in data.items() if key != "mf"}
        items = _payload_lines(_without_meta(remaining))
    if not items:
        raise SkyError("没有返回每日魔法。")
    body = "\n".join(f"• {item}" for item in items)
    return _finish("✨ 每日魔法", body)


def _render_countdown(data: dict[str, Any]) -> str:
    payload = data.get("data")
    lines: list[str] = []
    if isinstance(payload, dict):
        days = _inline(payload.get("days"))
        current_time = _inline(payload.get("time"))
        if days:
            lines.append(days)
        if current_time:
            lines.append(current_time)
        inner = payload.get("data")
        if isinstance(inner, dict):
            labels = (
                ("seasonal", "有季卡毕业"),
                ("notSeasonal", "无季卡毕业"),
                ("reward", "有季卡可获得"),
                ("orderReward", "无季卡可获得"),
                ("grad", "季节毕业所需"),
            )
            for key, label in labels:
                value = _labelled(label, inner.get(key))
                if value:
                    lines.append(value)
        elif inner:
            lines.extend(_lines(inner))
        if not lines:
            day = _inline(payload.get("day"))
            if day:
                lines.append(f"剩余天数：{day}")
        if not lines:
            lines = _payload_lines(payload)
    elif payload:
        lines = _lines(payload)
    if not lines:
        lines = _payload_lines(_without_meta(data))
    if not lines:
        raise SkyError("没有返回季节倒计时。")
    return _finish("⏳ 光遇季节倒计时", "\n".join(lines))


def _render_shard(data: dict[str, Any]) -> str:
    hs = _text_value(data.get("hs"))
    if not hs:
        inner = data.get("data")
        if isinstance(inner, dict):
            hs = _text_value(inner.get("hs"))
    if hs:
        body = _labelled("红石位置", hs)
    else:
        remaining = {key: value for key, value in data.items() if key != "data"}
        body = "\n".join(_payload_lines(_without_meta(remaining)))
    if not body:
        raise SkyError("没有返回红石位置。")
    return _finish("🪨 光遇红石", body)


_T1QQ_RENDERERS = {
    "tasks": _render_tasks,
    "magic": _render_magic,
    "countdown": _render_countdown,
    "shard": _render_shard,
}


def render_t1qq(endpoint_id: str, data: dict[str, Any]) -> str:
    renderer = _T1QQ_RENDERERS.get(endpoint_id)
    if renderer is None:
        raise SkyError("未支持的功能类型。")
    return renderer(data)


def format_wait(value: Any) -> str:
    try:
        seconds = int(float(value))
    except (TypeError, ValueError):
        return _inline(value) or "未知"
    if seconds < 0:
        return "未知"
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours} 时 {minutes} 分"
    if minutes:
        return f"{minutes} 分 {secs} 秒"
    return f"{secs} 秒"


def render_status(data: Any) -> str:
    if not isinstance(data, dict):
        raise SkyError("服务器状态返回格式异常。")
    state = str(data.get("text") or "")
    if state == "enter":
        body = "当前光遇服务器畅通，无需排队。"
    elif state == "queue":
        position = _inline(data.get("pos")) or "未知"
        body = (
            f"当前排队人数：{position}\n预计等待：{format_wait(data.get('wait_time'))}"
        )
    else:
        raise SkyError("服务器状态返回未知状态，可能正在维护。")
    return _finish("📡 光遇服务器状态", body)


_CHANNELS = {
    "": ("live", "正式服"),
    "live": ("live", "正式服"),
    "正式服": ("live", "正式服"),
    "国服": ("live", "正式服"),
    "pc": ("pc", "PC"),
    "qa": ("qa", "测试服"),
    "测试服": ("qa", "测试服"),
}


def normalize_channel(arg: str) -> tuple[str, str]:
    token = (arg or "").strip().lower()
    if token not in _CHANNELS:
        raise SkyError("公告频道仅支持 live（正式服）、pc、qa（测试服）。")
    return _CHANNELS[token]


def parse_notice_date(value: str, today: datetime) -> date | None:
    """从公告标题或版本记录中提取日期，缺年份时取离今天最近的年份。"""

    text = _inline(value)
    if not text:
        return None
    full = re.search(
        r"(\d{4})\s*[年./-]\s*(\d{1,2})\s*[月./-]\s*(\d{1,2})\s*日?",
        text,
    )
    if full:
        try:
            return date(int(full.group(1)), int(full.group(2)), int(full.group(3)))
        except ValueError:
            return None
    partial = re.search(r"(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*日", text)
    if partial is None:
        return None
    month, day = int(partial.group(1)), int(partial.group(2))
    base = today.date() if isinstance(today, datetime) else today
    candidates: list[date] = []
    for year in (base.year - 1, base.year, base.year + 1):
        try:
            candidates.append(date(year, month, day))
        except ValueError:
            continue
    if not candidates:
        return None
    return min(candidates, key=lambda item: abs((item - base).days))


def _notice_title_body(data: Any) -> tuple[str, str]:
    if not isinstance(data, dict):
        raise SkyError("官方公告返回格式异常。")
    title = _inline(data.get("Title")) or "光遇官方公告"
    content = ""
    for key in ("NeteaseMessage", "OtherChannelMessage", "message", "content"):
        content = _multiline_text(data.get(key))
        if content:
            break
    if not content:
        content = "（公告正文为空）"
    return title, content


def notice_fingerprint(data: Any) -> str:
    """公告标题或正文任意字段变化都会产生不同指纹。"""

    if not isinstance(data, dict):
        raise SkyError("官方公告返回格式异常。")
    payload = json.dumps(
        data, ensure_ascii=False, sort_keys=True, default=str
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def render_notice(
    data: Any,
    channel_label: str,
    *,
    today: str = "",
    official_date: str = "",
) -> str:
    title, content = _notice_title_body(data)
    lines = [title]
    if today:
        lines.append(f"今日日期：{today}")
    if official_date:
        lines.append(f"官方公告日期：{official_date}")
    lines.append(content)
    return _finish(
        f"📣 光遇官方公告 · {channel_label}", "\n".join(lines)
    )


def _render_wings(data: Any) -> str:
    if not isinstance(data, list) or not data:
        raise SkyError("光翼数据返回内容为空。")
    counts = Counter(
        str(item.get("一级标签") or "其他") for item in data if isinstance(item, dict)
    )
    if not counts:
        raise SkyError("光翼数据返回格式异常。")
    total = len(data)
    permanent = counts.get("复刻永久", 0) + counts.get("普通永久", 0)
    lines = [
        f"光翼总数：{total}",
        f"永久翼：{permanent}（复刻 {counts.get('复刻永久', 0)} / 常驻 {counts.get('普通永久', 0)}）",
    ]
    ordered = ["晨岛", "云野", "雨林", "霞谷", "暮土", "禁阁", "暴风眼"]
    extra = [
        name
        for name in counts
        if name not in ordered and name not in ("复刻永久", "普通永久")
    ]
    for name in ordered + sorted(extra):
        if name in counts:
            lines.append(f"{name}：{counts[name]}")
    return _finish("🪶 光遇光翼统计", "\n".join(lines))


def _sniff_image(data: bytes) -> str:
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return ""


def _image_complete(data: bytes, ext: str) -> bool:
    """检查图片结束标记，避免把被上游截断的 JPEG 当作成功结果。"""

    tail = data.rstrip(b"\x00\t\r\n ")
    if ext == "jpg":
        return tail.endswith(b"\xff\xd9")
    if ext == "png":
        return tail.endswith(b"IEND\xaeB`\x82")
    if ext == "gif":
        return tail.endswith(b";")
    if ext == "webp":
        return len(data) >= 12 and int.from_bytes(data[4:8], "little") + 8 == len(data)
    return False


def _normalize_image(data: bytes, ext: str) -> tuple[bytes, str]:
    """把 WebP 转成通用 JPEG，避免部分机器人平台直接发 WebP 时不显示。"""

    if ext != "webp" or Image is None:
        return data, ext
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            if image.mode in ("RGBA", "LA") or "transparency" in image.info:
                rgba = image.convert("RGBA")
                background = Image.new("RGB", rgba.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.getchannel("A"))
                rgb = background
            else:
                rgb = image.convert("RGB")
            output = io.BytesIO()
            rgb.save(output, format="JPEG", quality=88, optimize=True)
            converted = output.getvalue()
        if converted:
            return converted, "jpg"
    except Exception:  # noqa: BLE001 - 图片解码异常类型较多，失败时保留原图
        logger.warning("WebP 图片转换失败，保留原格式。")
    return data, "webp"


def _image_caption(endpoint: Endpoint) -> str:
    return f"🕯 光遇{endpoint.title}"


def _format_countdown(delta: timedelta) -> str:
    total = max(0, int(delta.total_seconds()))
    days, remainder = divmod(total, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{days}天{hours}小时{minutes}分{seconds}秒"


def _parse_spirit_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("/", "-")
    for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(text, pattern)
            break
        except ValueError:
            continue
    else:
        return None
    return parsed.replace(tzinfo=BJT)


def _spirit_entries(payload: object) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    entries: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for key in ("current", "next", "previous", "history"):
        items = payload.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            marker = (
                str(item.get("start_time") or ""),
                str(item.get("end_time") or ""),
                str(item.get("ancestor") or ""),
            )
            if marker in seen:
                continue
            seen.add(marker)
            entries.append(item)
    return entries


_WEIBO_MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
_WEIBO_SPIRIT_KEYWORDS = (
    "旅行先祖",
    "复刻先祖",
    "先祖复刻",
    "先祖到临",
    "先祖回归",
    "先祖返场",
    "集体复刻",
    "物品回归",
    "先祖",
)
_WEIBO_REQUEST_ID_RE = re.compile(
    r"\bvar\s+request_id\s*=\s*[\"']([^\"']+)[\"']\s*;"
)
_WEIBO_RETURN_URL_RE = re.compile(
    r"\bvar\s+return_url\s*=\s*[\"']([^\"']+)[\"']\s*;"
)


def _parse_weibo_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    match = re.match(
        r"[A-Za-z]{3}\s+([A-Za-z]{3})\s+(\d{1,2})\s+"
        r"(\d{2}):(\d{2}):(\d{2})\s+([+-])(\d{2})(\d{2})\s+(\d{4})",
        value.strip(),
    )
    if match is None:
        return None
    month = _WEIBO_MONTHS.get(match.group(1).lower())
    if month is None:
        return None
    offset = timedelta(
        hours=int(match.group(7)), minutes=int(match.group(8))
    )
    if match.group(6) == "-":
        offset = -offset
    return datetime(
        int(match.group(9)),
        month,
        int(match.group(2)),
        int(match.group(3)),
        int(match.group(4)),
        int(match.group(5)),
        tzinfo=timezone(offset),
    ).astimezone(BJT)


def _iter_weibo_mblogs(payload: object):
    if not isinstance(payload, dict):
        return
    data = payload.get("data")
    if not isinstance(data, dict):
        return
    seen: set[str] = set()

    def walk(value: object):
        if isinstance(value, dict):
            mblog = value.get("mblog")
            if isinstance(mblog, dict):
                marker = str(mblog.get("mid") or mblog.get("id") or "")
                if marker not in seen:
                    seen.add(marker)
                    yield mblog
            for key in ("card_group", "cards"):
                items = value.get(key)
                if isinstance(items, list):
                    for item in items:
                        yield from walk(item)
        elif isinstance(value, list):
            for item in value:
                yield from walk(item)

    cards = data.get("cards")
    if isinstance(cards, list):
        for card in cards:
            yield from walk(card)


def _weibo_image_url(item: object) -> str:
    if isinstance(item, str):
        return item if item.startswith(("https://", "http://")) else ""
    if not isinstance(item, dict):
        return ""
    for key in ("large", "original", "bmiddle", "thumbnail", "url"):
        value = item.get(key)
        if isinstance(value, dict):
            url = value.get("url") or value.get("secure_url")
            if isinstance(url, str) and url.startswith(("https://", "http://")):
                return url
        elif isinstance(value, str) and value.startswith(
            ("https://", "http://")
        ):
            return value
    return ""


def _weibo_post_images(mblog: dict[str, Any]) -> list[str]:
    images: list[str] = []
    pics = mblog.get("pics")
    if isinstance(pics, list):
        for pic in pics:
            url = _weibo_image_url(pic)
            if url and url not in images:
                images.append(url)
    mix = mblog.get("mix_media_info")
    if isinstance(mix, dict):
        items = mix.get("items")
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict):
                    continue
                url = _weibo_image_url(item.get("data"))
                if url and url not in images:
                    images.append(url)
    return images


def _weibo_spirit_images(
    payload: object, event: SpiritEvent
) -> list[str]:
    candidates: list[tuple[datetime, list[str]]] = []
    for mblog in _iter_weibo_mblogs(payload):
        text = _clean_text(str(mblog.get("text") or ""))
        if not text or not any(
            keyword in text for keyword in _WEIBO_SPIRIT_KEYWORDS
        ):
            continue
        published = _parse_weibo_time(str(mblog.get("created_at") or ""))
        if published is None or published > event.start:
            continue
        window = parse_spirit_window(text, published)
        if window is None:
            continue
        start, end = window
        if (
            start.date() != event.start.date()
            or end.date() != event.end.date()
        ):
            continue
        images = _weibo_post_images(mblog)
        if images:
            candidates.append((published, images))
    if not candidates:
        return []
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _weibo_tree_search_images(
    payload: object,
    ancestor: str,
    event: SpiritEvent,
    now: datetime,
) -> list[str]:
    candidates: list[tuple[datetime, str]] = []
    earliest = event.start - timedelta(days=21)
    latest = now + timedelta(days=1)
    for mblog in _iter_weibo_mblogs(payload):
        text = _clean_text(str(mblog.get("text") or ""))
        if not text or ancestor not in text:
            continue
        if "兑换图" not in text and "兑换树" not in text:
            continue
        published = _parse_weibo_time(str(mblog.get("created_at") or ""))
        if published is None or not (earliest <= published <= latest):
            continue
        images = _weibo_post_images(mblog)
        if not images:
            continue
        index: int | None = None
        for match in re.finditer(r"(?:兑换图|兑换树)", text):
            prefix = text[max(0, match.start() - 50) : match.start()]
            found = list(
                re.finditer(r"(?:图|p)\s*(\d{1,2})", prefix, re.IGNORECASE)
            )
            if found:
                try:
                    index = int(found[-1].group(1))
                except ValueError:
                    index = None
                break
        if index is not None and 1 <= index <= len(images):
            candidates.append((published, images[index - 1]))
        elif len(images) == 1:
            candidates.append((published, images[0]))
    if not candidates:
        return []
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [candidates[0][1]]


def _wiki_date(value: str) -> datetime | None:
    text = value.strip().replace("/", "-")
    for pattern in ("%Y-%m-%d", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, pattern).replace(tzinfo=BJT)
        except ValueError:
            continue
    return None


def _bwiki_spirit_names(
    wikitext: str, start: datetime, end: datetime
) -> tuple[list[str], list[str]]:
    names: list[str] = []
    maps: list[str] = []
    for block in re.findall(r"\{\{\s*复刻项\s*\|(.*?)\}\}", wikitext, flags=re.DOTALL):
        fields: dict[str, str] = {}
        for part in block.split("|"):
            key, separator, value = part.partition("=")
            if separator:
                fields[key.strip()] = value.strip()
        begin = _wiki_date(fields.get("开始时间", ""))
        finish = _wiki_date(fields.get("结束时间", ""))
        if begin is None or finish is None:
            continue
        if begin.date() != start.date() or finish.date() != end.date():
            continue
        name = _inline(fields.get("先祖中文名"))
        place = _inline(fields.get("所属地图"))
        if name and name not in names:
            names.append(name)
        if place and place not in maps:
            maps.append(place)
    return names, maps


class SkyAPI:
    """最小 HTTP 客户端：固定上游、限时缓存、不跟随跳转。"""

    def __init__(self, key: str = "", cache_ttl: float = CACHE_TTL) -> None:
        self.key = (key or "").strip()
        self._cache_ttl = max(0.0, float(cache_ttl))
        self._cache: dict[tuple[str, str, str], tuple[float, APIResult]] = {}
        self._session: aiohttp.ClientSession | None = None
        self._canonical_tasks: list[str] = []
        self._canonical_at = 0.0
        self._weibo_cookie: str | None = None

    async def close(self) -> None:
        session, self._session = self._session, None
        if session is not None and not session.closed:
            await session.close()

    def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
                headers={"User-Agent": USER_AGENT},
                cookie_jar=aiohttp.DummyCookieJar(),
            )
        return self._session

    async def call(self, endpoint: Endpoint, arg: str = "") -> APIResult:
        arg = (arg or "").strip()
        cache_arg = arg.lower()
        cache_key = (endpoint.id, cache_arg, today_bjt())
        now = time.monotonic()
        cache_enabled = bool(self._cache_ttl) and endpoint.id != "ts_image"
        if cache_enabled:
            hit = self._cache.get(cache_key)
            if hit is not None and hit[0] > now:
                return hit[1]

        result = await self._call_endpoint(endpoint, arg)
        if not result.text and result.image is None:
            raise SkyError("功能返回内容为空。")
        if cache_enabled:
            self._cache[cache_key] = (now + self._cache_ttl, result)
            if len(self._cache) > MAX_CACHE_ENTRIES:
                self._cache = {
                    key: item
                    for key, item in self._cache.items()
                    if item[0] > time.monotonic()
                }
                while len(self._cache) > MAX_CACHE_ENTRIES:
                    oldest = min(self._cache, key=lambda item: self._cache[item][0])
                    self._cache.pop(oldest, None)
        return result

    async def _call_endpoint(self, endpoint: Endpoint, arg: str) -> APIResult:
        handler = endpoint.handler
        if handler == "t1qq_json":
            data = await self._t1qq_json(endpoint)
            return APIResult(text=render_t1qq(endpoint.id, data))
        if handler == "daily_combined":
            return await self._daily_combined()
        if handler == "qmkjcm_rwt":
            return await self._qmkjcm_rwt_combined(endpoint)
        if handler == "qmkjcm_gycs":
            return await self._qmkjcm_gycs(arg)
        if handler == "xjr_images":
            return await self._xjr_images(arg)
        if handler == "shard_combined":
            return await self._shard_combined(endpoint)
        if handler == "spirit_combined":
            return await self._spirit_combined()
        if handler == "events_combined":
            return await self._events_combined(endpoint)
        if handler == "magic_combined":
            return await self._magic_combined(endpoint)
        if handler == "qmkjcm_image":
            return await self._qmkjcm_image_endpoint(endpoint)
        if handler == "t1qq_image":
            data, ext = await self._t1qq_image(endpoint)
            return APIResult(text=_image_caption(endpoint), image=data, ext=ext)
        if handler == "netease_status":
            data = await self._request_json(NE_STATUS_URL, headers=NE_STATUS_HEADERS)
            return APIResult(text=render_status(data))
        if handler == "netease_wings":
            data = await self._request_json(NE_WINGS_URL)
            return APIResult(text=_render_wings(data))
        if handler == "netease_notice":
            channel, label = normalize_channel(arg)
            data = await self.fetch_notice(channel)
            today, official = await self.announcement_dates(data)
            return APIResult(
                text=render_notice(
                    data, label, today=today, official_date=official
                )
            )
        raise SkyError("未支持的功能类型。")

    async def fetch_notice(self, channel: str = "live") -> dict[str, Any]:
        data = await self._request_json(NE_NOTICE_URL.format(channel=channel))
        if not isinstance(data, dict):
            raise SkyError("官方公告返回格式异常。")
        return data

    async def _version_notice_date(self, today: datetime) -> date | None:
        try:
            payload = await self._request_json(
                QM_VERSION_NOTICE_URL, headers=QMKJCM_HEADERS
            )
        except SkyError:
            return None
        if not isinstance(payload, dict):
            return None
        if str(payload.get("code", "200")) != "200":
            return None
        return parse_notice_date(str(payload.get("date") or ""), today)

    async def announcement_dates(
        self, data: Any, now: datetime | None = None
    ) -> tuple[str, str]:
        moment = now or now_bjt()
        title, _ = _notice_title_body(data)
        published = parse_notice_date(title, moment)
        if published is None:
            published = await self._version_notice_date(moment)
        return (
            moment.strftime("%Y-%m-%d"),
            published.isoformat() if published else "未知",
        )

    async def live_announcement(self) -> AnnouncementUpdate:
        data = await self.fetch_notice("live")
        title, body = _notice_title_body(data)
        today, official = await self.announcement_dates(data)
        return AnnouncementUpdate(
            title=title,
            body=body,
            fingerprint=notice_fingerprint(data),
            today=today,
            official_date=official,
            text=render_notice(
                data, "正式服", today=today, official_date=official
            ),
        )

    def _require_key(self) -> str:
        if not self.key:
            raise SkyError(
                "这个功能需要免费 Key。请在 AstrBot 后台的插件配置中填写 t1qq_key。"
            )
        return self.key

    def _raise_api_error(
        self, data: dict[str, Any], *, keyed: bool = True
    ) -> None:
        code = data.get("code")
        if str(code) in ("401", "403"):
            if keyed:
                raise SkyError(
                    "免费 Key 无效或未开通。请在 AstrBot 后台的插件配置中核对 "
                    "t1qq_key。"
                )
            raise SkyError("上游接口暂时无法访问，请稍后重试。")
        message = _inline(data.get("msg")) or "上游返回错误"
        if self.key:
            message = message.replace(self.key, "***")
        if code is None:
            raise SkyError(f"查询失败：{message[:100]}")
        raise SkyError(f"查询失败（code {code}）：{message[:100]}")

    async def _t1qq_json(self, endpoint: Endpoint) -> dict[str, Any]:
        params = {"key": self._require_key(), **dict(endpoint.params)}
        data = await self._request_json(T1QQ_BASE + endpoint.path, params=params)
        if not isinstance(data, dict):
            raise SkyError("返回格式异常。")
        code = data.get("code")
        if code is not None and str(code) != "200":
            self._raise_api_error(data)
        return data

    async def _t1qq_image(
        self, endpoint: Endpoint, *, use_key: bool = True
    ) -> tuple[bytes, str]:
        params: dict[str, str] = dict(endpoint.params)
        if use_key:
            params["key"] = self._require_key()
        return await self._fetch_image(
            T1QQ_BASE + endpoint.path, params=params, keyed=True
        )

    async def _fetch_image(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        keyed: bool = False,
    ) -> tuple[bytes, str]:
        last_error: SkyError | None = None
        for _ in range(2):  # 上游偶尔在 HTTP 200 下返回被截断的图片，完整性问题重试一次
            _, data = await self._request_raw(
                url, params=params, headers=headers, limit=MAX_IMAGE_BYTES
            )
            ext = _sniff_image(data)
            if ext and _image_complete(data, ext):
                return _normalize_image(data, ext)
            if ext:
                last_error = SkyError("上游返回的图片不完整，请稍后重试。")
                continue
            if data.lstrip()[:1] in (b"{", b"["):
                try:
                    payload = json.loads(data.decode("utf-8-sig"))
                except (UnicodeDecodeError, ValueError):
                    payload = None
                if isinstance(payload, dict):
                    code = payload.get("code")
                    if code is not None and str(code) != "200":
                        self._raise_api_error(payload, keyed=keyed)
            last_error = SkyError("上游没有返回图片，请稍后重试。")
            break
        raise last_error or SkyError("上游没有返回图片，请稍后重试。")

    async def _qmkjcm_guide_image(
        self, guide_type: str, file_number: str
    ) -> tuple[bytes, str]:
        """查询当天的 QMKJCM 汇总图；接口失败时再尝试同日期的固定图床地址。"""

        today = today_bjt()
        last_error: SkyError | None = None
        try:
            payload = await self._request_json(
                QM_GUIDE_BASE + guide_type + "/", headers=QMKJCM_HEADERS
            )
            if not isinstance(payload, dict):
                raise SkyError("今日图源返回格式异常。")
            if str(payload.get("code")) != "200":
                self._raise_api_error(payload, keyed=False)
            if str(payload.get("date") or "") != today:
                raise SkyError("今日图源尚未更新到今天的日期。")
            status = str(payload.get("status") or "")
            if status and status != "normal":
                raise SkyError("今日图源暂无内容。")
            image_url = payload.get("tcurl") or payload.get("image")
            if isinstance(image_url, str) and image_url.startswith(
                ("https://", "http://")
            ):
                return await self._fetch_image(
                    image_url, headers=QMKJCM_IMAGE_HEADERS
                )
            raise SkyError("今日图源没有返回图片。")
        except SkyError as exc:
            last_error = exc
        try:
            direct_url = (
                f"{QM_IMAGE_BASE}{today.replace('-', '')}/{file_number}.webp"
            )
            return await self._fetch_image(
                direct_url, headers=QMKJCM_IMAGE_HEADERS
            )
        except SkyError:
            pass
        raise last_error or SkyError("今日图片暂不可用，请稍后重试。")

    async def _qmkjcm_rwt_combined(self, endpoint: Endpoint) -> APIResult:
        today = today_bjt()
        if endpoint.id == "tokens":
            guide_type = "db"
            title = "🪙 光遇每日代币"
            hint = "今日代币获取方式见下图。"
        else:
            guide_type = "dljz"
            title = "🕯 光遇大蜡烛位置"
            hint = "今日大蜡烛位置见下图。"
        last_error: SkyError | None = None
        try:
            payload = await self._request_json(
                QM_GUIDE_BASE + guide_type + "/", headers=QMKJCM_HEADERS
            )
            if not isinstance(payload, dict):
                raise SkyError("今日图源返回格式异常。")
            if str(payload.get("code")) != "200":
                self._raise_api_error(payload, keyed=False)
            if str(payload.get("date") or "") != today:
                raise SkyError("今日图源尚未更新到今天的日期。")
            status = str(payload.get("status") or "")
            raw_text = _multiline_text(payload.get("text"))
            body = ""
            if raw_text and raw_text not in {"数据正常", "正常", "ok", "OK"}:
                body = clean_schedule_text(raw_text)
            image: bytes | None = None
            ext = "jpg"
            image_url = payload.get("tcurl") or payload.get("image")
            if isinstance(image_url, str) and image_url.startswith(
                ("https://", "http://")
            ):
                try:
                    image, ext = await self._fetch_image(
                        image_url, headers=QMKJCM_IMAGE_HEADERS
                    )
                except SkyError as exc:
                    last_error = exc
            if not body and image is None:
                if status in {"no_event", "empty", "ended"}:
                    body = "今日暂无内容。"
                elif status and status != "normal":
                    raise SkyError("今日图源暂无内容。")
                else:
                    raise last_error or SkyError("今日图源没有返回内容。")
            if not body and image is not None:
                body = hint
            return APIResult(text=_finish(title, body), image=image, ext=ext)
        except SkyError as exc:
            last_error = exc
        if endpoint.id == "bigcandle_image" and self.key:
            try:
                data, ext = await self._t1qq_image(endpoint, use_key=True)
                return APIResult(
                    text=_finish(title, "今日大蜡烛位置见下图。"),
                    image=data,
                    ext=ext,
                )
            except SkyError as exc:
                last_error = exc
        raise last_error or SkyError("今日内容暂不可用，请稍后重试。")

    async def _xjr_images(self, arg: str) -> APIResult:
        map_name = (arg or "").strip().replace(" ", "")
        if not map_name:
            raise SkyError(
                "请指定地图：" + "、".join(XJR_MAPS) + "。"
            )
        if map_name not in XJR_MAPS:
            raise SkyError(
                "不支持的地图；可选：" + "、".join(XJR_MAPS) + "。"
            )
        payload = await self._request_json(
            XJR_API,
            params={"map": map_name},
            headers=QMKJCM_HEADERS,
        )
        if not isinstance(payload, dict):
            raise SkyError("小金人位置图返回格式异常。")
        if str(payload.get("code")) != "200":
            self._raise_api_error(payload, keyed=False)
        raw_images = payload.get("images")
        if not isinstance(raw_images, list):
            raise SkyError("小金人位置图没有返回图片。")
        fetched: list[tuple[bytes, str]] = []
        deadline = time.monotonic() + 30.0
        for item in raw_images[:10]:
            if not isinstance(item, dict):
                continue
            image_url = item.get("url")
            if not isinstance(image_url, str) or not image_url.startswith(
                ("https://", "http://")
            ):
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                fetched.append(
                    await asyncio.wait_for(
                        self._fetch_image(
                            image_url, headers=QMKJCM_IMAGE_HEADERS
                        ),
                        timeout=remaining,
                    )
                )
            except _TIMEOUT_EXCEPTIONS:
                break
            except SkyError:
                continue
        if not fetched:
            raise SkyError("小金人位置图暂时无法获取，请稍后重试。")
        first_data, first_ext = fetched[0]
        return APIResult(
            text=_finish(
                "🗺️ 光遇小金人位置图",
                f"地图：{map_name}\n共 {len(fetched)} 张",
            ),
            image=first_data,
            ext=first_ext,
            extra_images=tuple(fetched[1:]),
        )

    async def _qmkjcm_gycs(self, arg: str) -> APIResult:
        role_id = (arg or "").strip()
        if not role_id:
            raise SkyError("请提供角色ID，例如：/光遇 光翼查询 123456789。")
        if not re.fullmatch(r"[0-9A-Za-z_-]{4,32}", role_id):
            raise SkyError("角色ID格式不正确。")
        _, raw = await self._request_raw(
            GYCS_API,
            params={"id": role_id, "format": "text"},
            headers=QMKJCM_HEADERS,
            limit=MAX_PAGE_BYTES,
        )
        text = raw.decode("utf-8-sig", "replace").strip()
        if not text:
            raise SkyError("光翼查询没有返回有效内容。")
        if text.startswith("{"):
            try:
                payload = json.loads(text)
            except ValueError:
                payload = None
            if isinstance(payload, dict):
                if str(payload.get("code") or "") != "200":
                    raise SkyError("光翼查询服务暂时不可用，请稍后重试。")
                data = payload.get("data")
                if isinstance(data, str) and data.strip():
                    text = data.strip()
                elif isinstance(payload.get("text"), str):
                    text = str(payload["text"]).strip()
        if (
            "连接查询服务失败" in text
            or "Failed to connect" in text
            or "timed out" in text.lower()
        ):
            raise SkyError("光翼查询服务暂时不可用，请稍后重试。")
        return APIResult(text=_finish("🪽 光遇光翼查询", text))

    async def _official_spirit_events(self) -> list[SpiritEvent]:
        now = now_bjt()
        params = {
            "feedTypes": DASHEN_FEED_TYPES,
            "someOneUid": DASHEN_OFFICIAL_UID,
            "maxTime": str(int((now.timestamp() + 86400) * 1000)),
            "minTime": "0",
        }
        feeds: list[dict] = []
        for _ in range(4):
            payload = await self._request_json(
                DASHEN_FEED_URL, params=params, headers=DASHEN_HEADERS
            )
            if not isinstance(payload, dict):
                raise SkyError("官方复刻信息返回格式异常。")
            result = payload.get("result")
            if not isinstance(result, dict):
                raise SkyError("官方复刻信息返回格式异常。")
            page_feeds = result.get("feeds")
            if not isinstance(page_feeds, list) or not page_feeds:
                break
            feeds.extend(item for item in page_feeds if isinstance(item, dict))
            next_range = result.get("nextRangeParam")
            if not isinstance(next_range, dict):
                break
            next_max = next_range.get("maxTime")
            if not next_max or str(next_max) == params.get("maxTime"):
                break
            params = {
                **params,
                "maxTime": str(next_max),
                "minTime": str(next_range.get("minTime") or "0"),
            }
        return parse_dashen_spirit_events(feeds)

    async def _bwiki_spirit_details(
        self, event: SpiritEvent
    ) -> tuple[list[str], list[str], list[str]]:
        try:
            data = await self._request_json(
                BWIKI_TASK_API,
                params={
                    "action": "parse",
                    "page": BWIKI_SPIRIT_PAGE,
                    "prop": "wikitext",
                    "format": "json",
                },
                headers=BWIKI_HEADERS,
            )
        except SkyError:
            return [], [], []
        wikitext = ""
        if isinstance(data, dict):
            parse = data.get("parse")
            if isinstance(parse, dict):
                value = parse.get("wikitext")
                if isinstance(value, dict):
                    wikitext = str(value.get("*") or "")
        if not wikitext:
            return [], [], []
        names, maps = _bwiki_spirit_names(wikitext, event.start, event.end)
        images: list[str] = []
        for name in names[:4]:
            try:
                result = await self._request_json(
                    BWIKI_TASK_API,
                    params={
                        "action": "query",
                        "list": "allimages",
                        "aiprefix": f"{name}复刻兑换图",
                        "ailimit": "20",
                        "format": "json",
                    },
                    headers=BWIKI_HEADERS,
                )
            except SkyError:
                continue
            query = result.get("query") if isinstance(result, dict) else None
            files = query.get("allimages") if isinstance(query, dict) else None
            if not isinstance(files, list):
                continue
            for item in files:
                if not isinstance(item, dict):
                    continue
                filename = str(item.get("name") or "")
                url = item.get("url")
                if "复刻兑换图" in filename and isinstance(url, str) and url.startswith(
                    ("https://", "http://")
                ):
                    images.append(url)
                    break
        return names, maps, images

    async def _spirit_details(
        self, event: SpiritEvent
    ) -> tuple[list[str], list[str], list[str]]:
        names: list[str] = []
        maps: list[str] = []
        images: list[str] = []
        try:
            payload = await self._request_json(
                QM_GUIDE_BASE + "fx/", headers=QMKJCM_HEADERS
            )
            entries = (
                _spirit_entries(payload)
                if isinstance(payload, dict) and str(payload.get("code")) == "200"
                else []
            )
            matched: list[dict[str, Any]] = []
            for entry in entries:
                start = _parse_spirit_time(
                    entry.get("start_time") or entry.get("start_date")
                )
                end = _parse_spirit_time(
                    entry.get("end_time") or entry.get("end_date")
                )
                if (
                    start is not None
                    and end is not None
                    and start.date() == event.start.date()
                    and end.date() == event.end.date()
                ):
                    matched.append(entry)
            if not matched:
                for entry in entries:
                    start = _parse_spirit_time(
                        entry.get("start_time") or entry.get("start_date")
                    )
                    if start is not None and start.date() == event.start.date():
                        matched.append(entry)
            for entry in matched:
                name = _inline(entry.get("ancestor"))
                place = _inline(entry.get("map"))
                image = entry.get("image_url")
                if name and name not in names:
                    names.append(name)
                if place and place not in maps:
                    maps.append(place)
                if isinstance(image, str) and image.startswith(
                    ("https://", "http://")
                ):
                    images.append(image)
        except SkyError:
            pass
        if not names or not maps or not images:
            b_names, b_maps, b_images = await self._bwiki_spirit_details(event)
            for name in b_names:
                if name not in names:
                    names.append(name)
            for place in b_maps:
                if place not in maps:
                    maps.append(place)
            if not images:
                images.extend(b_images)
        if not maps:
            location = extract_spirit_location(event.text)
            if location:
                maps.append(location)
        return names, maps, images

    async def _weibo_visitor_cookie(self) -> str:
        if self._weibo_cookie:
            return self._weibo_cookie
        session = self._get_session()
        base_headers = {
            "User-Agent": WEIBO_USER_AGENT,
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        params = {
            "entry": "sinawap",
            "a": "enter",
            "url": "https://m.weibo.cn/",
            "domain": ".weibo.cn",
            "sudaref": "",
            "ua": "php-sso_sdk_client-0.6.36",
            "_rand": f"{time.time():.16f}",
        }
        try:
            async with session.get(
                WEIBO_VISITOR_ENTRY_URL,
                params=params,
                headers={
                    **base_headers,
                    "Accept": "text/html,application/xhtml+xml",
                },
            ) as response:
                if response.status != 200:
                    raise SkyError("官方微博暂时无法读取，请稍后重试。")
                text = await response.text()
        except SkyError:
            raise
        except _NETWORK_EXCEPTIONS:
            raise SkyError("官方微博暂时无法读取，请稍后重试。") from None
        request_match = _WEIBO_REQUEST_ID_RE.search(text)
        return_match = _WEIBO_RETURN_URL_RE.search(text)
        if request_match is None or return_match is None:
            raise SkyError("官方微博暂时无法读取，请稍后重试。")
        request_id = request_match.group(1)
        return_url = return_match.group(1)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", request_id):
            raise SkyError("官方微博暂时无法读取，请稍后重试。")
        if not return_url.startswith("https://m.weibo.cn"):
            raise SkyError("官方微博暂时无法读取，请稍后重试。")
        form = {
            "cb": "visitor_gray_callback",
            "ver": "",
            "request_id": request_id,
            "tid": "",
            "from": "weibo",
            "webdriver": "false",
            "rid": str(int(time.time() * 1000)),
            "return_url": return_url,
        }
        try:
            async with session.post(
                WEIBO_VISITOR_GENERATE_URL,
                data=form,
                headers={
                    **base_headers,
                    "Accept": "text/javascript,application/javascript,*/*;q=0.1",
                },
            ) as response:
                if response.status != 200:
                    raise SkyError("官方微博暂时无法读取，请稍后重试。")
                script = await response.text()
        except SkyError:
            raise
        except _NETWORK_EXCEPTIONS:
            raise SkyError("官方微博暂时无法读取，请稍后重试。") from None
        start = script.find("{")
        end = script.rfind("}")
        if start < 0 or end <= start:
            raise SkyError("官方微博暂时无法读取，请稍后重试。")
        try:
            payload = json.loads(script[start : end + 1])
        except ValueError:
            raise SkyError("官方微博暂时无法读取，请稍后重试。") from None
        if (
            not isinstance(payload, dict)
            or str(payload.get("retcode")) != "20000000"
        ):
            raise SkyError("官方微博暂时无法读取，请稍后重试。")
        data = payload.get("data")
        sub = data.get("sub") if isinstance(data, dict) else None
        if not isinstance(sub, str) or not sub:
            raise SkyError("官方微博暂时无法读取，请稍后重试。")
        subp = data.get("subp") if isinstance(data, dict) else ""
        cookie = f"SUB={sub}; SUBP={subp}" if subp else f"SUB={sub}"
        self._weibo_cookie = cookie
        return cookie

    async def _weibo_index_json(
        self, params: dict[str, str], *, referer: str
    ) -> dict[str, Any]:
        last_error: SkyError | None = None
        for _ in range(2):
            cookie = await self._weibo_visitor_cookie()
            headers = {
                "User-Agent": WEIBO_USER_AGENT,
                "Accept": "application/json",
                "Accept-Language": "zh-CN,zh;q=0.9",
                "Referer": referer,
                "Cookie": cookie,
            }
            try:
                payload = await self._request_json(
                    WEIBO_MOBILE_INDEX_URL,
                    params=params,
                    headers=headers,
                )
            except SkyError as exc:
                last_error = exc
                self._weibo_cookie = None
                continue
            if isinstance(payload, dict) and str(payload.get("ok")) == "1":
                return payload
            last_error = SkyError("官方微博暂时无法读取，请稍后重试。")
            self._weibo_cookie = None
        raise last_error or SkyError("官方微博暂时无法读取，请稍后重试。")

    async def _weibo_timeline_page(self, page: int) -> dict[str, Any]:
        return await self._weibo_index_json(
            {
                "containerid": f"107603{WEIBO_OFFICIAL_UID}",
                "page": str(page),
            },
            referer=f"https://m.weibo.cn/u/{WEIBO_OFFICIAL_UID}",
        )

    async def _weibo_tree_images(
        self, event: SpiritEvent, names: list[str]
    ) -> list[str]:
        now = now_bjt()
        for name in names[:3]:
            if not name:
                continue
            try:
                payload = await self._weibo_index_json(
                    {
                        "containerid": f"100103type=1&q={name} 复刻",
                        "page_type": "searchall",
                    },
                    referer="https://m.weibo.cn/",
                )
            except SkyError:
                break
            images = _weibo_tree_search_images(payload, name, event, now)
            if images:
                return images
        return []

    async def _weibo_announcement_images(
        self, event: SpiritEvent
    ) -> list[str]:
        for page in (1, 2):
            try:
                payload = await self._weibo_timeline_page(page)
            except SkyError:
                break
            images = _weibo_spirit_images(payload, event)
            if images:
                return images
        return []

    async def _fetch_spirit_images(
        self,
        urls: list[str],
        *,
        limit: int = 8,
        budget_seconds: float = 45.0,
    ) -> list[tuple[bytes, str]]:
        fetched: list[tuple[bytes, str]] = []
        seen: set[str] = set()
        deadline = time.monotonic() + budget_seconds
        for url in urls:
            if len(fetched) >= limit:
                break
            if (
                not isinstance(url, str)
                or not url.startswith(("https://", "http://"))
                or url in seen
            ):
                continue
            seen.add(url)
            if "sinaimg.cn" in url or "weibo" in url:
                header_options = (
                    WEIBO_IMAGE_HEADERS,
                    QMKJCM_IMAGE_HEADERS,
                    BWIKI_HEADERS,
                )
            else:
                header_options = (
                    QMKJCM_IMAGE_HEADERS,
                    BWIKI_HEADERS,
                    WEIBO_IMAGE_HEADERS,
                )
            for headers in header_options:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    fetched.append(
                        await asyncio.wait_for(
                            self._fetch_image(url, headers=headers),
                            timeout=remaining,
                        )
                    )
                    break
                except _TIMEOUT_EXCEPTIONS:
                    break
                except SkyError:
                    continue
            if time.monotonic() >= deadline:
                break
        return fetched

    async def _spirit_combined(self) -> APIResult:
        events = await self._official_spirit_events()
        now = now_bjt()
        active = [event for event in events if event.start <= now < event.end]
        upcoming = [event for event in events if event.start > now]
        if active:
            event = max(active, key=lambda item: (item.start, item.end))
        elif upcoming:
            event = min(upcoming, key=lambda item: (item.start, item.end))
        else:
            return APIResult(text="目前不在复刻期间")
        names, maps, tree_urls = await self._spirit_details(event)
        running = event.start <= now < event.end
        if running and not tree_urls and names:
            tree_urls = await self._weibo_tree_images(event, names)
        announce_fetched: list[tuple[bytes, str]] = []
        tree_fetched: list[tuple[bytes, str]] = []
        if running:
            tree_fetched = await self._fetch_spirit_images(tree_urls)
            fetched = tree_fetched
        else:
            announce_urls = await self._weibo_announcement_images(event)
            if not announce_urls:
                announce_urls = [
                    url
                    for url in event.images
                    if isinstance(url, str)
                    and url.startswith(("https://", "http://"))
                ]
            announce_fetched = await self._fetch_spirit_images(announce_urls)
            remaining = max(0, 8 - len(announce_fetched))
            tree_fetched = await self._fetch_spirit_images(
                tree_urls, limit=remaining
            )
            fetched = announce_fetched + tree_fetched
        now = now_bjt()
        if now >= event.end:
            return APIResult(text="目前不在复刻期间")
        lines = [
            "复刻先祖：" + ("、".join(names) if names else "官方已公布"),
            "所在位置：" + ("、".join(maps) if maps else "官方公告未注明"),
            f"复刻时间：{event.start:%Y-%m-%d %H:%M} 至 {event.end:%Y-%m-%d %H:%M}",
        ]
        if running:
            lines.extend(
                [
                    "当前状态：复刻进行中",
                    "复刻倒计时：" + _format_countdown(event.end - now),
                    "兑换树：" + ("见下图" if tree_fetched else "暂未获取"),
                ]
            )
        else:
            lines.extend(
                [
                    "当前状态：尚未开始（官方已公布）",
                    "距离复刻时间还有：" + _format_countdown(event.start - now),
                    "先祖公布图："
                    + ("见下图" if announce_fetched else "暂未获取"),
                    "兑换树：" + ("见下图" if tree_fetched else "暂未获取"),
                ]
            )
        first_data = fetched[0][0] if fetched else None
        first_ext = fetched[0][1] if fetched else "jpg"
        return APIResult(
            text=_finish("🕯 光遇复刻", "\n".join(lines)),
            image=first_data,
            ext=first_ext,
            extra_images=tuple(fetched[1:]),
        )

    async def _qmkjcm_magic(self) -> dict[str, Any]:
        _, data = await self._request_raw(
            QM_MAGIC_TEXT, headers=QMKJCM_HEADERS, limit=MAX_JSON_BYTES
        )
        text = data.decode("utf-8-sig", "replace")
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise SkyError("每日魔法没有返回有效内容。")
        try:
            payload = json.loads(text[start : end + 1])
        except ValueError:
            raise SkyError("每日魔法没有返回有效内容。") from None
        if not isinstance(payload, dict):
            raise SkyError("每日魔法返回格式异常。")
        if payload.get("code") is not None and str(payload.get("code")) != "200":
            self._raise_api_error(payload, keyed=False)
        return payload

    async def _qmkjcm_magic_text(self, endpoint: Endpoint) -> str:
        last_error: SkyError | None = None
        try:
            payload = await self._qmkjcm_magic()
            return render_t1qq("magic", payload)
        except SkyError as exc:
            last_error = exc
        if self.key:
            try:
                payload = await self._t1qq_json(endpoint)
                return render_t1qq("magic", payload)
            except SkyError as exc:
                last_error = exc
        raise last_error or SkyError("每日魔法暂不可用，请稍后重试。")

    async def _magic_combined(self, endpoint: Endpoint) -> APIResult:
        text = ""
        try:
            text = await self._qmkjcm_magic_text(endpoint)
        except SkyError:
            pass
        image: bytes | None = None
        ext = "jpg"
        try:
            image, ext = await self._fetch_image(
                QM_MAGIC_IMAGE, headers=QMKJCM_IMAGE_HEADERS
            )
        except SkyError:
            if self.key:
                try:
                    image, ext = await self._fetch_image(
                        T1QQ_BASE + "mf/magic",
                        params={"key": self.key},
                    )
                except SkyError:
                    image = None
        if not text and image is None:
            raise SkyError("每日魔法暂不可用，请稍后重试。")
        return APIResult(text=text, image=image, ext=ext)

    async def _qmkjcm_image_endpoint(self, endpoint: Endpoint) -> APIResult:
        last_error: SkyError | None = None
        try:
            mapping = _QM_GUIDE_IMAGES.get(endpoint.id)
            if mapping is None:
                raise SkyError("未支持的图片功能。")
            data, ext = await self._qmkjcm_guide_image(*mapping)
            return APIResult(text=_image_caption(endpoint), image=data, ext=ext)
        except SkyError as exc:
            last_error = exc
        if self.key:
            try:
                data, ext = await self._t1qq_image(endpoint, use_key=True)
                return APIResult(
                    text=_image_caption(endpoint), image=data, ext=ext
                )
            except SkyError as exc:
                last_error = exc
        raise last_error or SkyError("图片暂时无法获取，请稍后重试。")

    async def _daily_image(self) -> tuple[bytes, str]:
        """今日任务图只采用当天校验过的准确图源，不再回退旧版错图接口。"""

        try:
            return await self._qmkjcm_guide_image("mrrw", "02")
        except SkyError:
            raise SkyError("今日任务图暂时无法获取，请稍后重试。") from None

    async def _get_canonical_tasks(self) -> list[str]:
        now = time.monotonic()
        if (
            self._canonical_tasks
            and now - self._canonical_at < CANONICAL_TASKS_TTL
        ):
            return self._canonical_tasks
        try:
            data = await self._request_json(
                BWIKI_TASK_API,
                params={
                    "action": "parse",
                    "page": "任务",
                    "prop": "wikitext",
                    "format": "json",
                },
                headers=BWIKI_HEADERS,
            )
            wikitext = ""
            if isinstance(data, dict):
                parse = data.get("parse")
                if isinstance(parse, dict):
                    value = parse.get("wikitext")
                    if isinstance(value, dict):
                        wikitext = str(value.get("*") or "")
            titles = canonical_task_titles(wikitext)
            if titles:
                self._canonical_tasks = titles
                self._canonical_at = now
                return titles
        except (SkyError, TypeError):
            pass
        return self._canonical_tasks

    async def _today_9game_pages(self):
        """按日期筛选并遍历九游主文章，控制最多读取 8 篇。"""

        today = today_bjt()
        seen: set[str] = set()
        fetched = 0
        sources = (
            (NINE_GAME_ZONE_URL, zone_article_candidates),
            (NINE_GAME_NEWS_URL, news_article_candidates),
        )
        for page_url, parser in sources:
            try:
                listing = await self._request_text(
                    page_url, headers=NINE_GAME_HEADERS
                )
            except SkyError:
                continue
            candidates: list[ArticleCandidate] = parser(listing, today)
            ordered = sorted(
                candidates,
                key=lambda item: 0
                if ("B站" in item.source or "季蜡" in item.title)
                else 1,
            )
            for candidate in ordered:
                if candidate.url in seen:
                    continue
                seen.add(candidate.url)
                if fetched >= 8:
                    return
                try:
                    page = await self._request_text(
                        candidate.url, headers=NINE_GAME_HEADERS
                    )
                except SkyError:
                    continue
                fetched += 1
                yield candidate, page

    async def _daily_tasks(self) -> list[str]:
        tasks: list[str] | None = None
        fallback: list[str] | None = None
        async for _, page in self._today_9game_pages():
            parsed, score = parse_task_article(page)
            if len(parsed) != 4:
                continue
            if score >= 2:
                tasks = parsed
                break
            if fallback is None:
                fallback = parsed
        if tasks is None:
            tasks = fallback
        if tasks is None:
            raise SkyError(
                "今日任务文字尚未更新，请稍后重试；"
                "发送 /光遇 今日 可查看今日任务图。"
            )
        canonical = await self._get_canonical_tasks()
        return normalize_tasks(tasks, canonical)

    async def _qmkjcm_schedule_text(self) -> str:
        payload = await self._request_json(
            QM_GUIDE_BASE + "rl/", headers=QMKJCM_HEADERS
        )
        if not isinstance(payload, dict):
            raise SkyError("活动文字返回格式异常。")
        if str(payload.get("code")) != "200":
            self._raise_api_error(payload, keyed=False)
        if str(payload.get("date") or "") != today_bjt():
            raise SkyError("活动文字尚未更新到今天的日期。")
        text = clean_schedule_text(_multiline_text(payload.get("text")))
        if not text:
            raise SkyError("活动文字暂无内容。")
        return text

    async def _qmkjcm_shard_payload(self) -> dict[str, Any]:
        payload = await self._request_json(
            QM_GUIDE_BASE + "lsd/", headers=QMKJCM_HEADERS
        )
        if not isinstance(payload, dict):
            raise SkyError("红石文字返回格式异常。")
        if str(payload.get("code")) != "200":
            self._raise_api_error(payload, keyed=False)
        if str(payload.get("date") or "") != today_bjt():
            raise SkyError("红石内容尚未更新到今天的日期。")
        return payload

    async def shard_push_info(self) -> ShardPushInfo:
        payload = await self._qmkjcm_shard_payload()
        status = str(payload.get("status") or "")
        body = clean_shard_text(_multiline_text(payload.get("text")))
        if status in {"no_event", "empty", "ended"} or not body:
            return ShardPushInfo(has_event=False, text="")
        if "今日无落石" in body:
            return ShardPushInfo(has_event=False, text="")
        return ShardPushInfo(
            has_event=True,
            text=_finish("🪨 光遇红石", body),
            times=tuple(parse_shard_times(body)),
        )

    async def _shard_combined(self, endpoint: Endpoint) -> APIResult:
        last_error: SkyError | None = None
        try:
            payload = await self._qmkjcm_shard_payload()
            text = clean_shard_text(_multiline_text(payload.get("text")))
            if not text:
                raise SkyError("红石内容暂无文字说明。")
            image: bytes | None = None
            ext = "jpg"
            image_url = payload.get("tcurl") or payload.get("image")
            if isinstance(image_url, str) and image_url.startswith(
                ("https://", "http://")
            ):
                try:
                    image, ext = await self._fetch_image(
                        image_url, headers=QMKJCM_IMAGE_HEADERS
                    )
                except SkyError:
                    image = None
            return APIResult(
                text=_finish("🪨 光遇红石", text), image=image, ext=ext
            )
        except SkyError as exc:
            last_error = exc
        if self.key:
            try:
                payload = await self._t1qq_json(endpoint)
                return APIResult(text=render_t1qq("shard", payload))
            except SkyError as exc:
                last_error = exc
        raise last_error or SkyError("红石内容暂不可用，请稍后重试。")

    async def _events_text(self) -> str:
        blocks: list[str] = []
        event_text = ""
        async for _, page in self._today_9game_pages():
            parsed = parse_event_text(page)
            if parsed:
                event_text = parsed
                break
        if event_text:
            blocks.append(event_text)
        try:
            schedule = await self._qmkjcm_schedule_text()
        except SkyError:
            schedule = ""
        if schedule:
            blocks.append(schedule)
        if not blocks:
            raise SkyError("今日活动文字尚未更新，请稍后重试。")
        return _finish("📅 光遇活动", "\n\n".join(blocks))

    async def _events_combined(self, endpoint: Endpoint) -> APIResult:
        text = ""
        try:
            text = await self._events_text()
        except SkyError:
            pass
        image: bytes | None = None
        ext = "jpg"
        try:
            image, ext = await self._qmkjcm_guide_image("rl", "08")
        except SkyError:
            if self.key:
                try:
                    image, ext = await self._t1qq_image(endpoint, use_key=True)
                except SkyError:
                    image = None
        if not text and image is None:
            raise SkyError("今日活动内容尚未更新，请稍后重试。")
        return APIResult(text=text, image=image, ext=ext)

    async def _daily_text(self) -> str:
        tasks = await self._daily_tasks()
        moment = now_bjt()
        body = "\n".join(
            f"{index}. {task}" for index, task in enumerate(tasks, 1)
        )
        return _finish(
            f"🕯 光遇每日任务 · {moment.month}月{moment.day}日", body
        )

    async def _daily_text_merged(self) -> tuple[str, bool]:
        """返回今日任务文字（含明日）以及是否已取得今日内容。"""

        text = ""
        has_today = False
        try:
            text = await self._daily_text()
            has_today = bool(text)
        except SkyError:
            pass
        today_tasks: list[str] = []
        tomorrow_date = ""
        tomorrow_tasks: list[str] = []
        try:
            _today_date, today_tasks, tomorrow_date, tomorrow_tasks = (
                await self._task_days()
            )
        except SkyError:
            pass
        if not text and today_tasks:
            moment = now_bjt()
            body = "\n".join(
                f"{index}. {task}"
                for index, task in enumerate(today_tasks, 1)
            )
            text = _finish(
                f"🕯 光遇每日任务 · {moment.month}月{moment.day}日", body
            )
            has_today = True
        if tomorrow_tasks:
            block = f"明日（{tomorrow_date}）\n" + "\n".join(
                f"{index}. {task}"
                for index, task in enumerate(tomorrow_tasks, 1)
            )
            if text:
                lines = text.splitlines()
                title = lines[0] if lines else "🕯 光遇每日任务"
                body = "\n".join(lines[1:]).strip()
                text = _finish(
                    title, f"{body}\n\n{block}" if body else block
                )
            else:
                text = _finish("🕯 光遇每日任务", block)
        return text, has_today

    async def daily_text_for_push(self) -> str:
        text, has_today = await self._daily_text_merged()
        if not text or not has_today:
            raise SkyError("今日任务文字尚未更新，请稍后重试。")
        return text

    async def _daily_combined(self) -> APIResult:
        text, _ = await self._daily_text_merged()
        image: bytes | None = None
        ext = "jpg"
        try:
            image, ext = await self._daily_image()
        except SkyError:
            image = None
        if not text and image is None:
            raise SkyError("今日任务内容尚未更新，请稍后重试。")
        return APIResult(text=text, image=image, ext=ext)

    async def _task_days(
        self,
    ) -> tuple[str, list[str], str, list[str]]:
        payload = await self._request_json(
            QM_TOMORROW_TASKS_URL, headers=QMKJCM_HEADERS
        )
        if not isinstance(payload, dict):
            raise SkyError("明日任务返回格式异常。")
        if str(payload.get("code")) != "200":
            self._raise_api_error(payload, keyed=False)
        data = payload.get("data")
        task_list = (
            data.get("task_list")
            if isinstance(data, dict)
            else payload.get("task_list")
        )
        if not isinstance(task_list, list):
            raise SkyError("明日任务没有返回有效内容。")
        now = now_bjt()
        today = now.strftime("%Y-%m-%d")
        tomorrow = (now + timedelta(days=1)).strftime("%Y-%m-%d")
        grouped: dict[str, list[str]] = {}
        for item in task_list:
            if not isinstance(item, dict):
                continue
            day = str(item.get("date") or "").strip()[:10]
            if day not in (today, tomorrow):
                continue
            task = _inline(item.get("quest_cn"))
            if not task or task in grouped.setdefault(day, []):
                continue
            grouped[day].append(task)
        return (
            today,
            grouped.get(today, []),
            tomorrow,
            grouped.get(tomorrow, []),
        )

    async def _request_json(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        _, data = await self._request_raw(
            url, params=params, headers=headers, limit=MAX_JSON_BYTES
        )
        try:
            return json.loads(data.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError):
            raise SkyError("上游没有返回有效 JSON，请稍后重试。") from None

    async def _request_text(
        self, url: str, *, headers: dict[str, str] | None = None
    ) -> str:
        _, data = await self._request_raw(
            url, headers=headers, limit=MAX_PAGE_BYTES
        )
        return data.decode("utf-8", "replace")

    async def _request_raw(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        limit: int,
    ) -> tuple[str, bytes]:
        try:
            async with self._get_session().get(
                url,
                params=params,
                headers=headers,
                allow_redirects=False,
            ) as response:
                if 300 <= response.status < 400:
                    raise SkyError("上游发生跳转，已停止查询。")
                if response.status >= 400:
                    raise SkyError(f"上游返回 HTTP {response.status}，请稍后重试。")
                body = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    body.extend(chunk)
                    if len(body) > limit:
                        raise SkyError("上游返回内容过大，已停止查询。")
                return response.headers.get("Content-Type", ""), bytes(body)
        except SkyError:
            raise
        except _TIMEOUT_EXCEPTIONS:
            logger.warning("光遇功能请求超时。")
            raise SkyError("请求超时，请稍后重试。") from None
        except aiohttp.ClientError:
            logger.warning("光遇功能网络请求失败。")
            raise SkyError("网络请求失败，请检查网络或稍后重试。") from None
