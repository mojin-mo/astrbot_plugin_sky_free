"""每日任务与活动文字来源的纯解析逻辑，方便离线测试。

数据来自公开网页，这里只负责提取文字内容，不做网络请求。
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

BJT = timezone(timedelta(hours=8))


def now_bjt() -> datetime:
    return datetime.now(BJT)


def today_bjt() -> str:
    return now_bjt().strftime("%Y-%m-%d")


@dataclass(frozen=True)
class ArticleCandidate:
    url: str
    title: str
    source: str = ""


def _clean(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", html.unescape(str(value))).strip()


def _strip_tags(value: str) -> str:
    return re.sub(r"<[^>]+>", "", value)


def _initial_state(page: str) -> object | None:
    marker = "window.__INITIAL_STATE__"
    position = page.find(marker)
    if position < 0:
        return None
    equals = page.find("=", position)
    start = page.find("{", equals)
    if equals < 0 or start < 0:
        return None
    try:
        data, _ = json.JSONDecoder().raw_decode(page[start:])
    except (TypeError, ValueError):
        return None
    return data


def _zone_candidates_from_state(state: object, day: str) -> list[ArticleCandidate]:
    candidates: list[ArticleCandidate] = []
    seen: set[str] = set()

    def visit(value: object) -> None:
        if isinstance(value, dict):
            url = value.get("pathUrl")
            title = value.get("title")
            published = value.get("publishTime")
            if (
                isinstance(url, str)
                and isinstance(title, str)
                and isinstance(published, (int, float))
                and "每日任务" in title
                and "国际服" not in title
                and url.startswith("https://a.9game.cn/skygy/")
            ):
                try:
                    date = datetime.fromtimestamp(published / 1000, BJT).strftime(
                        "%Y-%m-%d"
                    )
                except (OverflowError, OSError, ValueError):
                    date = ""
                if date == day and url not in seen:
                    seen.add(url)
                    candidates.append(
                        ArticleCandidate(
                            url=url,
                            title=_clean(title),
                            source=_clean(value.get("source") or ""),
                        )
                    )
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(state)
    return candidates


def zone_article_candidates(page: str, day: str) -> list[ArticleCandidate]:
    state = _initial_state(page)
    if state is None:
        return []
    return _zone_candidates_from_state(state, day)


def news_article_candidates(page: str, day: str) -> list[ArticleCandidate]:
    candidates: list[ArticleCandidate] = []
    seen: set[str] = set()
    today_md = day[5:]
    for block in re.findall(
        r'<a\b[^>]*class="game-article-li[^"]*"[\s\S]*?</a>',
        page,
    ):
        href = re.search(r'href="([^"]+)"', block)
        if not href:
            continue
        url = href.group(1)
        desc = re.search(r'<div class="desc">([\s\S]*?)</div>', block)
        title = _clean(_strip_tags(desc.group(1))) if desc else ""
        if not title or "每日任务" not in title or "国际服" in title:
            continue
        date = re.search(r'<div class="date">\s*(\d{1,2})-(\d{1,2})', block)
        if not date or f"{int(date.group(1)):02d}-{int(date.group(2)):02d}" != today_md:
            continue
        if url not in seen:
            seen.add(url)
            candidates.append(ArticleCandidate(url=url, title=title))
    return candidates


def html_to_text_lines(page: str) -> list[str]:
    """块级标签换行、行内标签直接去掉，避免把同一个任务名拆开。"""

    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", "", page)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(
        r"(?i)</(p|div|h[1-6]|li|tr|section|article|ul|ol)\s*>", "\n", text
    )
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    lines: list[str] = []
    for raw in text.splitlines():
        line = re.sub(r"[ \t\u00a0]+", " ", raw).strip()
        if line:
            lines.append(line)
    return lines


def main_article_html(page: str) -> str:
    """只截取九游主文章正文，排除底部推荐资讯里的旧任务/旧活动。"""

    match = re.search(r'<div class="humanContent-[^"]*">', page)
    if match is None:
        match = re.search(r'<div class="contentBody-[^"]*">', page)
    if match is None:
        return page
    tail = page[match.end() :]
    end = re.search(r'<div class="optionBar-', tail)
    if end is not None:
        tail = tail[: end.start()]
    return tail


def _section_blocks(lines: list[str]) -> list[tuple[str, list[str]]]:
    sections: list[tuple[str, list[str]]] = []
    pattern = re.compile(r"^『([^』]+)』(.*)$")
    cursor = 0
    while cursor < len(lines):
        match = pattern.match(lines[cursor])
        if match is None:
            cursor += 1
            continue
        heading = match.group(1).strip()
        content: list[str] = []
        remainder = match.group(2).strip()
        if remainder:
            content.append(remainder)
        cursor += 1
        while cursor < len(lines) and pattern.match(lines[cursor]) is None:
            content.append(lines[cursor])
            cursor += 1
        sections.append((heading, content))
    return sections


def _task_titles(section: str) -> list[str]:
    titles: list[str] = []
    seen: set[str] = set()
    for raw in re.findall(r"「([^「」\n]{2,80})」", section):
        title = _clean(raw).strip("「」")
        if not title or title in seen:
            continue
        seen.add(title)
        titles.append(title)
    return titles


def parse_task_article(page: str) -> tuple[list[str], int]:
    """返回 (任务名列表, 样式权重)。

    权重 2 是游离式 ``『每日任务』 … 「任务名」``；
    权重 1 是 ``【每日任务】`` 编号式列表，仅作缺稿时的后备。
    """

    lines = html_to_text_lines(main_article_html(page))
    markers = (("『每日任务』", 2), ("【每日任务】", 1))
    for index, line in enumerate(lines):
        for marker, score in markers:
            if marker not in line:
                continue
            remainder = line.split(marker, 1)[1].strip()
            section_lines = [remainder] if remainder else []
            cursor = index + 1
            while cursor < len(lines):
                current = lines[cursor]
                if current.startswith(("『", "【")) and (
                    section_lines or _task_titles("\n".join(section_lines))
                ):
                    break
                section_lines.append(current)
                cursor += 1
            titles = _task_titles("\n".join(section_lines))
            if len(titles) >= 4:
                return titles[:4], score
    return [], 0


def _clean_body_text(lines: list[str]) -> str:
    text = " ".join(line.strip() for line in lines if line.strip())
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s*([，。；：、！？])\s*", r"\1", text)
    text = text.replace(":", "：")
    for keyword in ("包含今日在内", "每日代币获取方式", "每日代币", "注："):
        text = re.sub(
            r"(?<!^)(?=" + re.escape(keyword) + r")", "\n", text
        )
    text = "\n".join(line.strip() for line in text.splitlines())
    return re.sub(r"\n{2,}", "\n", text).strip()


def parse_event_text(page: str) -> str:
    """提取文章里的活动小节（包含“活动时间”的段落），输出纯文字。"""

    lines = html_to_text_lines(main_article_html(page))
    blocks: list[str] = []
    for heading, content in _section_blocks(lines):
        joined = " ".join(content)
        if "活动时间" not in joined:
            continue
        body = _clean_body_text(content)
        if body:
            blocks.append(f"【{heading}】\n{body}")
    return "\n\n".join(blocks)


def clean_schedule_text(text: str) -> str:
    """整理日程提醒文字，去掉话题标签、来源行和网页地址。"""

    lines: list[str] = []
    for raw in (text or "").splitlines():
        line = _clean(raw)
        if not line or line.startswith("#"):
            continue
        if "来源" in line or "转自" in line:
            continue
        line = re.sub(r"#[^#\n]+#", "", line)
        line = re.sub(r"https?://\S+", "", line).strip()
        if not line:
            continue
        line = re.sub(r"^=\s*『([^』]+)』\s*=$", r"\1：", line)
        lines.append(line)
    return "\n".join(lines)


def clean_shard_text(text: str) -> str:
    """整理落石点/红石文字，去掉空标题和多余标签。"""

    lines: list[str] = []
    for raw in clean_schedule_text(text).splitlines():
        line = raw.replace(":", "：", 1).strip()
        if not line or line == "落石点：" or line == "落石机制说明：":
            continue
        lines.append(line)
    return "\n".join(lines)


_SHARD_RANGE_RE = re.compile(
    r"(?<!\d)(\d{1,2})[:：](\d{2})\s*[-–—~～至到]\s*"
    r"(\d{1,2})[:：](\d{2})(?!\d)"
)
_SHARD_TIME_RE = re.compile(r"(?<!\d)(\d{1,2})[:：](\d{2})(?!\d)")


def parse_shard_times(text: str) -> list[str]:
    """提取落石场次的开始时刻；无法确认时宁可为空，不猜测时刻表。"""

    def valid(hour: str, minute: str) -> str | None:
        h, m = int(hour), int(minute)
        if not (0 <= h <= 23 and 0 <= m <= 59):
            return None
        return f"{h:02d}:{m:02d}"

    starts: list[str] = []
    for match in _SHARD_RANGE_RE.finditer(text or ""):
        value = valid(match.group(1), match.group(2))
        if value and value not in starts:
            starts.append(value)
    if not starts:
        for match in _SHARD_TIME_RE.finditer(text or ""):
            value = valid(match.group(1), match.group(2))
            if value and value not in starts:
                starts.append(value)
    return sorted(starts)


def canonical_task_titles(wikitext: str) -> list[str]:
    """从 BWiki 的 ``{{任务|图标|任务名}}`` 中提取规范任务名。"""

    titles: list[str] = []
    seen: set[str] = set()
    for raw in re.findall(r"\{\{任务\|[^|{}]+\|([^{}|]+)\}\}", wikitext):
        title = _clean(raw)
        if len(title) < 3 or title in seen:
            continue
        seen.add(title)
        titles.append(title)
    return titles


def _normalized_for_match(value: str) -> str:
    return re.sub(r"[\s「」『』【】（）()：:，,。.!！、\-]", "", value)


def normalize_tasks(tasks: list[str], canonical: list[str]) -> list[str]:
    """只纠正与规范任务名几乎相同的一字之差，不做语义猜测。"""

    canonical_texts = [
        (item, _normalized_for_match(item))
        for item in canonical
        if len(_normalized_for_match(item)) >= 3
    ]
    if not canonical_texts:
        return tasks

    result: list[str] = []
    for task in tasks:
        task_key = _normalized_for_match(task)
        best_title = task
        best_ratio = 0.0
        for title, title_key in canonical_texts:
            ratio = SequenceMatcher(None, task_key, title_key).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_title = title
        result.append(best_title if best_ratio >= 0.92 else task)
    return result


_CN_WEEKDAY = {"日": 0, "天": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6}
_SPIRIT_KEYWORDS = (
    "旅行先祖",
    "复刻先祖",
    "先祖复刻",
    "先祖到临",
    "先祖到访",
    "先祖返场",
    "即将到临",
    "集结回归",
    "集体复刻",
    "集体回归",
    "先祖再相逢",
    "物品回归",
    "先祖回归",
)
_GROUP_KEYWORDS = (
    "集体复刻",
    "集体回归",
    "共同回归",
    "先祖齐聚",
    "一同回归",
    "集体到访",
    "再相逢",
    "物品回归",
)
_SPIRIT_MAPS = (
    "晨岛",
    "云野",
    "雨林",
    "霞谷",
    "暮土",
    "禁阁",
    "伊甸",
    "遇境",
    "云巢",
    "星光沙漠",
)
_WEEKDAY_TIME_RE = re.compile(
    r"(本周|下周)([日天一二三四五六])"
    r"(?:早上|上午|中午|下午|晚上)?\s*(\d{1,2})[:：](\d{2})"
)
_BARE_WEEKDAY_TIME_RE = re.compile(
    r"(?<![本下])(?:周|星期)([日天一二三四五六])"
    r"(?:早上|上午|中午|下午|晚上)?\s*(\d{1,2})[:：](\d{2})"
)
_EXPLICIT_RANGE_RE = re.compile(
    r"(\d{1,2})月(\d{1,2})日\s*(?:(\d{1,2})[:：](\d{2}))?"
    r"\s*(?:[~～]|至|到)\s*"
    r"(?:(\d{1,2})月)?(\d{1,2})日\s*(?:(\d{1,2})[:：](\d{2}))?"
)


@dataclass(frozen=True)
class SpiritEvent:
    """一条官方复刻公告所给出的时间窗口。"""

    start: datetime
    end: datetime
    title: str
    text: str
    images: tuple[str, ...]
    post_id: str
    group: bool = False
    published_at: datetime | None = None


def extract_spirit_location(text: str) -> str:
    """从官方文案中提取“先祖正在晨岛……”这类地点线索。"""

    for name in _SPIRIT_MAPS:
        if name in text:
            return name
    match = re.search(
        r"先祖(?:正)?在([\u4e00-\u9fa5]{2,8}?)(?:踢|噤声|负手|享受|等待|等候|出现|伫立|眺望|徘徊|歇息|而坐|静坐|坐|站|挥手)",
        text,
    )
    return match.group(1) if match else ""


def _strip_feed_html(value: str) -> str:
    text = re.sub(r"<\s*br\s*/?>", "\n", value, flags=re.IGNORECASE)
    text = re.sub(r"</p>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text).replace("\r", "")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _beijing(ms: object) -> datetime | None:
    try:
        stamp = float(ms) / 1000
    except (TypeError, ValueError, OverflowError):
        return None
    if stamp <= 0:
        return None
    try:
        return datetime.fromtimestamp(stamp, BJT)
    except (OverflowError, OSError, ValueError):
        return None


def _safe_datetime(
    year: int,
    month: int,
    day: int,
    hour: int,
    minute: int,
) -> datetime | None:
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    try:
        return datetime(year, month, day, hour, minute, tzinfo=BJT)
    except (ValueError, OverflowError):
        return None


def _relative_week_window(
    text: str, announced_at: datetime
) -> tuple[datetime, datetime] | None:
    found = list(_WEEKDAY_TIME_RE.finditer(text))
    if len(found) < 2:
        return None
    first, last = found[0], found[-1]
    day_start = announced_at.replace(hour=0, minute=0, second=0, microsecond=0)
    monday = day_start - timedelta(days=announced_at.weekday())
    start_hour, start_minute = int(first.group(3)), int(first.group(4))
    end_hour, end_minute = int(last.group(3)), int(last.group(4))
    if not (
        0 <= start_hour <= 23
        and 0 <= start_minute <= 59
        and 0 <= end_hour <= 23
        and 0 <= end_minute <= 59
    ):
        return None
    start = monday + timedelta(
        days=(7 if first.group(1) == "下周" else 0)
        + (int(_CN_WEEKDAY[first.group(2)]) + 6) % 7,
        hours=start_hour,
        minutes=start_minute,
    )
    end = monday + timedelta(
        days=(7 if last.group(1) == "下周" else 0)
        + (int(_CN_WEEKDAY[last.group(2)]) + 6) % 7,
        hours=end_hour,
        minutes=end_minute,
    )
    if start < announced_at - timedelta(days=2):
        start += timedelta(days=7)
        end += timedelta(days=7)
    if end <= start:
        end += timedelta(days=7)
    return start, end


def _bare_week_window(
    text: str, announced_at: datetime
) -> tuple[datetime, datetime] | None:
    found = list(_BARE_WEEKDAY_TIME_RE.finditer(text))
    if len(found) < 2:
        return None
    first, last = found[0], found[-1]
    day_start = announced_at.replace(hour=0, minute=0, second=0, microsecond=0)
    monday = day_start - timedelta(days=announced_at.weekday())
    start_hour, start_minute = int(first.group(2)), int(first.group(3))
    end_hour, end_minute = int(last.group(2)), int(last.group(3))
    if not (
        0 <= start_hour <= 23
        and 0 <= start_minute <= 59
        and 0 <= end_hour <= 23
        and 0 <= end_minute <= 59
    ):
        return None
    start = monday + timedelta(
        days=(int(_CN_WEEKDAY[first.group(1)]) + 6) % 7,
        hours=start_hour,
        minutes=start_minute,
    )
    end = monday + timedelta(
        days=(int(_CN_WEEKDAY[last.group(1)]) + 6) % 7,
        hours=end_hour,
        minutes=end_minute,
    )
    if start < announced_at - timedelta(days=2):
        start += timedelta(days=7)
        end += timedelta(days=7)
    if end <= start:
        end += timedelta(days=7)
    return start, end


def _explicit_range_window(
    text: str, announced_at: datetime
) -> tuple[datetime, datetime] | None:
    match = _EXPLICIT_RANGE_RE.search(text)
    if not match:
        return None
    sm, sd, sh, smin, em, ed, eh, emin = match.groups()
    start_month = int(sm)
    end_month = int(em) if em else start_month
    start_year = announced_at.year + (1 if start_month < announced_at.month - 6 else 0)
    end_year = announced_at.year + (1 if end_month < announced_at.month - 6 else 0)
    if (end_year, end_month, int(ed)) < (start_year, start_month, int(sd)):
        end_year += 1
    start = _safe_datetime(
        start_year,
        start_month,
        int(sd),
        int(sh) if sh else 6,
        int(smin) if smin else 0,
    )
    end = _safe_datetime(
        end_year,
        end_month,
        int(ed),
        int(eh) if eh else 23,
        int(emin) if emin else 59,
    )
    if start is None or end is None:
        return None
    if end <= start:
        return None
    return start, end


def parse_spirit_window(
    text: str, announced_at: datetime
) -> tuple[datetime, datetime] | None:
    return (
        _relative_week_window(text, announced_at)
        or _bare_week_window(text, announced_at)
        or _explicit_range_window(text, announced_at)
    )


def _feed_body(raw: dict) -> dict:
    content = raw.get("content")
    if isinstance(content, str):
        stripped = content.strip()
        if stripped.startswith("{"):
            try:
                parsed = json.loads(stripped)
            except ValueError:
                return {"text": content}
            if isinstance(parsed, dict):
                body = parsed.get("body")
                return body if isinstance(body, dict) else parsed
        return {"text": content}
    if isinstance(content, dict):
        body = content.get("body")
        return body if isinstance(body, dict) else content
    return {}


def parse_dashen_spirit_events(feeds: list[dict]) -> list[SpiritEvent]:
    """从网易大神官方账号动态中提取复刻公告和精确时间窗口。"""

    events: dict[tuple[datetime, datetime], SpiritEvent] = {}
    for raw in feeds:
        if not isinstance(raw, dict):
            continue
        body = _feed_body(raw)
        title = _strip_feed_html(str(body.get("title") or ""))
        text = _strip_feed_html(
            "\n".join(
                part
                for part in (
                    str(body.get("text") or ""),
                    str(body.get("longText") or ""),
                )
                if part
            )
        )
        if not text and not title:
            continue
        first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
        image_urls: list[str] = []
        media = body.get("media")
        if isinstance(media, list):
            for item in media:
                if not isinstance(item, dict):
                    continue
                url = item.get("url")
                mime = str(item.get("mimeType") or "")
                if (
                    isinstance(url, str)
                    and url.startswith(("https://", "http://"))
                    and mime.startswith("image/")
                ):
                    image_urls.append(url)
        all_text = "\n".join(part for part in (title, text) if part)
        if not any(keyword in all_text for keyword in _SPIRIT_KEYWORDS):
            continue
        published_at = _beijing(
            raw.get("createTime")
            or (raw.get("record") or {}).get("createTime")
        )
        if published_at is None:
            continue
        window = parse_spirit_window(all_text, published_at)
        if window is None:
            continue
        start, end = window
        group = (
            (end - start) > timedelta(days=8)
            or any(keyword in all_text for keyword in _GROUP_KEYWORDS)
        )
        event = SpiritEvent(
            start=start,
            end=end,
            title=title or first_line,
            text=text,
            images=tuple(image_urls),
            post_id=str(raw.get("id") or ""),
            group=group,
            published_at=published_at,
        )
        key = (start, end)
        existing = events.get(key)
        if existing is None or (
            published_at
            and (existing.published_at is None or published_at >= existing.published_at)
        ):
            events[key] = event
    return sorted(events.values(), key=lambda item: item.start)
