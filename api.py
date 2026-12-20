"""光遇免费接口的数据源、缓存与文本整理。

本模块不依赖 AstrBot 运行时，方便单独测试；所有请求地址和参数都在这里固定，
不接受用户传入 URL，也不记录或回显 API Key。
"""

from __future__ import annotations

import html
import io
import json
import logging
import re
import time
from collections import Counter
from dataclasses import dataclass
from typing import Any

import aiohttp

from .daily import (
    ArticleCandidate,
    canonical_task_titles,
    clean_schedule_text,
    clean_shard_text,
    news_article_candidates,
    normalize_tasks,
    now_bjt,
    parse_event_text,
    parse_task_article,
    today_bjt,
    zone_article_candidates,
)

try:  # AstrBot 自带 Pillow；缺少时保留原图格式，不影响查询。
    from PIL import Image
except ImportError:  # pragma: no cover - 标准化环境中会安装 Pillow
    Image = None

VERSION = "v0.2.3-beta"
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

USER_AGENT = "AstrBot-SkyFree/0.2.3-beta"
CACHE_TTL = 300.0
REQUEST_TIMEOUT = 25.0
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_PAGE_BYTES = 3 * 1024 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_TEXT_LENGTH = 1500
MAX_CACHE_ENTRIES = 64
CANONICAL_TASKS_TTL = 12 * 3600.0

logger = logging.getLogger("astrbot")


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


# 按展示顺序排列；序号即 /光遇 <序号> 使用的编号。
ENDPOINTS: tuple[Endpoint, ...] = (
    Endpoint(
        "daily",
        "每日",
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
        "大蜡位置图",
        ("大蜡图", "大蜡烛图", "big-candle-image", "scdl"),
        "image",
        False,
        "qmkjcm_image",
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
        "shard",
        "红石",
        ("红石", "红石天气", "shard", "gytq"),
        "text",
        False,
        "shard_text",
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
        "复刻先祖图",
        ("复刻", "复刻图", "复刻先祖", "traveling-spirit", "scfk"),
        "image",
        False,
        "qmkjcm_image",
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
    "bigcandle_image": ("dljz", "03"),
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
        f"🕯 .光遇小助手 {VERSION}\n"
        "OneBot V11 / QQ 官方机器人 / 个人微信通用\n\n"
        "/光遇                  查看全部功能\n"
        "/光遇 <名称或编号>     直接调用，例如 /光遇 每日\n"
        "/光遇 帮助             查看本说明\n\n"
        "/光遇 每日             每日任务文字 + 任务图（免 Key）\n"
        "/光遇 状态             服务器排队状态（免 Key）\n"
        "/光遇 公告 [live|pc|qa]  官方公告（免 Key）\n"
        "/光遇 光翼             光翼统计（免 Key）\n\n"
        "每日、全部图片功能、红石、每日魔法、活动、状态、公告、光翼均可免 Key。\n"
        "倒计时需在后台填写可选配置 t1qq_key。\n"
        "群聊请使用唤醒前缀或 @ 机器人。"
    )


def catalog_text() -> str:
    lines = [f"📚 .光遇小助手（共 {len(ENDPOINTS)} 个）"]
    for index, endpoint in enumerate(ENDPOINTS, 1):
        kind = {"image": "图", "text": "文字", "both": "图文"}.get(
            endpoint.kind, "文字"
        )
        access = "需 Key" if endpoint.needs_key else "免 Key"
        lines.append(f"{index}. {endpoint.title} · {kind} · {access}")
    free_names = "、".join(e.title for e in ENDPOINTS if not e.needs_key)
    lines.extend(
        (
            "",
            f"免 Key：{free_names}",
            "其余功能需在后台填写可选配置 t1qq_key。",
            "调用：/光遇 <序号或名称>，例如 /光遇 活动",
        )
    )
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


def render_notice(data: Any, channel_label: str) -> str:
    if not isinstance(data, dict):
        raise SkyError("官方公告返回格式异常。")
    title = _inline(data.get("Title")) or "光遇官方公告"
    content = ""
    for key in ("NeteaseMessage", "OtherChannelMessage", "message", "content"):
        content = _clean_text(data.get(key))
        if content:
            break
    if not content:
        content = "（公告正文为空）"
    return _finish(
        f"📣 光遇官方公告 · {channel_label}", f"{title}\n{content}"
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


class SkyAPI:
    """最小 HTTP 客户端：固定上游、限时缓存、不跟随跳转。"""

    def __init__(self, key: str = "", cache_ttl: float = CACHE_TTL) -> None:
        self.key = (key or "").strip()
        self._cache_ttl = max(0.0, float(cache_ttl))
        self._cache: dict[tuple[str, str, str], tuple[float, APIResult]] = {}
        self._session: aiohttp.ClientSession | None = None
        self._canonical_tasks: list[str] = []
        self._canonical_at = 0.0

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
        cache_arg = arg.lower() if endpoint.id == "announcements" else ""
        cache_key = (endpoint.id, cache_arg, today_bjt())
        now = time.monotonic()
        if self._cache_ttl:
            hit = self._cache.get(cache_key)
            if hit is not None and hit[0] > now:
                return hit[1]

        result = await self._call_endpoint(endpoint, arg)
        if not result.text and result.image is None:
            raise SkyError("功能返回内容为空。")
        if self._cache_ttl:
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
        if handler == "shard_text":
            return APIResult(text=await self._shard_text(endpoint))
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
            data = await self._request_json(NE_NOTICE_URL.format(channel=channel))
            return APIResult(text=render_notice(data, label))
        raise SkyError("未支持的功能类型。")

    def _require_key(self) -> str:
        if not self.key:
            raise SkyError(
                "这个功能需要免费 Key。请在 AstrBot 后台的插件配置中填写 t1qq_key。"
            )
        return self.key

    def _raise_api_error(self, data: dict[str, Any]) -> None:
        code = data.get("code")
        if str(code) in ("401", "403"):
            raise SkyError(
                "免费 Key 无效或未开通。请在 AstrBot 后台的插件配置中核对 "
                "t1qq_key。"
            )
        message = _inline(data.get("msg")) or "上游返回错误"
        if self.key:
            message = message.replace(self.key, "***")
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
        return await self._fetch_image(T1QQ_BASE + endpoint.path, params=params)

    async def _fetch_image(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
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
                        self._raise_api_error(payload)
            last_error = SkyError("上游没有返回图片，请稍后重试或检查 Key 权限。")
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
                self._raise_api_error(payload)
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

    async def _qmkjcm_ts_image(self) -> tuple[bytes, str]:
        try:
            payload = await self._request_json(
                QM_GUIDE_BASE + "fx/", headers=QMKJCM_HEADERS
            )
            if isinstance(payload, dict) and str(payload.get("code")) == "200":
                image_url = payload.get("tcurl") or payload.get("image")
                if isinstance(image_url, str) and image_url.startswith(
                    ("https://", "http://")
                ):
                    return await self._fetch_image(
                        image_url, headers=QMKJCM_IMAGE_HEADERS
                    )
        except SkyError:
            pass
        return await self._fetch_image(QM_FK_IMAGE, headers=QMKJCM_IMAGE_HEADERS)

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
            self._raise_api_error(payload)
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
            if endpoint.id == "ts_image":
                data, ext = await self._qmkjcm_ts_image()
            else:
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
            self._raise_api_error(payload)
        if str(payload.get("date") or "") != today_bjt():
            raise SkyError("活动文字尚未更新到今天的日期。")
        text = clean_schedule_text(str(payload.get("text") or ""))
        if not text:
            raise SkyError("活动文字暂无内容。")
        return text

    async def _qmkjcm_shard_text(self) -> str:
        payload = await self._request_json(
            QM_GUIDE_BASE + "lsd/", headers=QMKJCM_HEADERS
        )
        if not isinstance(payload, dict):
            raise SkyError("红石文字返回格式异常。")
        if str(payload.get("code")) != "200":
            self._raise_api_error(payload)
        if str(payload.get("date") or "") != today_bjt():
            raise SkyError("红石文字尚未更新到今天的日期。")
        text = clean_shard_text(str(payload.get("text") or ""))
        if not text:
            raise SkyError("红石文字暂无内容。")
        return text

    async def _shard_text(self, endpoint: Endpoint) -> str:
        last_error: SkyError | None = None
        try:
            text = await self._qmkjcm_shard_text()
            return _finish("🪨 光遇红石", text)
        except SkyError as exc:
            last_error = exc
        if self.key:
            try:
                payload = await self._t1qq_json(endpoint)
                return render_t1qq("shard", payload)
            except SkyError as exc:
                last_error = exc
        raise last_error or SkyError("红石文字暂不可用，请稍后重试。")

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
            f"🕯 光遇每日 · {moment.month}月{moment.day}日", body
        )

    async def _daily_combined(self) -> APIResult:
        text = ""
        try:
            text = await self._daily_text()
        except SkyError:
            pass
        image: bytes | None = None
        ext = "jpg"
        try:
            image, ext = await self._daily_image()
        except SkyError:
            image = None
        if not text and image is None:
            raise SkyError("今日任务内容尚未更新，请稍后重试。")
        return APIResult(text=text, image=image, ext=ext)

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
        except TimeoutError:
            logger.warning("光遇功能请求超时。")
            raise SkyError("请求超时，请稍后重试。") from None
        except aiohttp.ClientError:
            logger.warning("光遇功能网络请求失败。")
            raise SkyError("网络请求失败，请检查网络或稍后重试。") from None
