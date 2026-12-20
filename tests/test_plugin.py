from __future__ import annotations

import asyncio
import importlib
import io
import json
import logging
import os
import sys
import types
from datetime import datetime
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))


def _install_astrbot_stubs() -> None:
    if "astrbot.api.event" in sys.modules:
        return

    astrbot = types.ModuleType("astrbot")
    astrbot.__path__ = []
    api_pkg = types.ModuleType("astrbot.api")
    api_pkg.__path__ = []
    api_pkg.logger = logging.getLogger("astrbot.test")
    event_mod = types.ModuleType("astrbot.api.event")
    star_mod = types.ModuleType("astrbot.api.star")

    class AstrMessageEvent:
        pass

    class Filter:
        @staticmethod
        def command(name, alias=None):
            def decorator(function):
                function.__command_name__ = name
                function.__command_alias__ = alias
                return function

            return decorator

    class Context:
        pass

    class Star:
        def __init__(self, context, config=None):
            self.context = context
            self.config = config
            self.logger = logging.getLogger("astrbot.test")

    event_mod.AstrMessageEvent = AstrMessageEvent
    event_mod.filter = Filter
    star_mod.Context = Context
    star_mod.Star = Star

    sys.modules["astrbot"] = astrbot
    sys.modules["astrbot.api"] = api_pkg
    sys.modules["astrbot.api.event"] = event_mod
    sys.modules["astrbot.api.star"] = star_mod


_install_astrbot_stubs()


class FakeResult:
    def __init__(self, kind: str, value):
        self.kind = kind
        self.value = value


class FakeEvent:
    def __init__(self):
        self.tracked: list[str] = []

    def plain_result(self, text: str) -> FakeResult:
        return FakeResult("plain", text)

    def image_result(self, path: str) -> FakeResult:
        return FakeResult("image", path)

    def track_temporary_local_file(self, path: str) -> None:
        self.tracked.append(path)


async def _collect(
    plugin, event, action: str = "", query: str = ""
) -> list[FakeResult]:
    return [item async for item in plugin.sky(event, action, query)]


@pytest.fixture(scope="module")
def sky_api():
    return importlib.import_module("astrbot_plugin_sky_free.api")


@pytest.fixture(scope="module")
def daily_module():
    return importlib.import_module("astrbot_plugin_sky_free.daily")


@pytest.fixture(scope="module")
def main_module():
    _install_astrbot_stubs()
    return importlib.import_module("astrbot_plugin_sky_free.main")


def _jpeg() -> bytes:
    return b"\xff\xd8\xff\xe0" + b"data" * 20 + b"\xff\xd9"


def _webp() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (30, 60, 90)).save(buffer, format="WEBP")
    return buffer.getvalue()


def test_metadata_and_config_are_minimal():
    metadata = yaml.safe_load((ROOT / "metadata.yaml").read_text(encoding="utf-8"))
    schema = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))

    # 覆盖安装兼容：名称、目录和配置键保持不变。
    assert metadata["name"] == "astrbot_plugin_sky_free"
    assert ROOT.name == metadata["name"]
    assert metadata["version"] == "v0.2.3-beta"
    assert metadata["display_name"] == ".光遇小助手"
    assert metadata["author"] == "墨墨"
    assert metadata["astrbot_version"] == ">=4.29.3,<5"
    assert metadata["support_platforms"] == [
        "aiocqhttp",
        "qq_official",
        "qq_official_webhook",
        "weixin_oc",
    ]
    assert list(schema) == ["t1qq_key"]
    assert schema["t1qq_key"]["type"] == "string"
    assert schema["t1qq_key"]["secret"] is True
    assert schema["t1qq_key"]["default"] == ""

    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    version_heading = f"## {metadata['version']}"
    assert version_heading in changelog
    current_section = changelog.split(version_heading, 1)[1].split("\n## ", 1)[0]
    assert "### 修复" in current_section
    assert "### 新增" in current_section


def test_plugin_logging_uses_astrbot_logger():
    for path in ROOT.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "import logging" not in source, path.name
        assert "logging.getLogger" not in source, path.name
    for path in (ROOT / "api.py", ROOT / "main.py"):
        assert "from astrbot.api import logger" in path.read_text(
            encoding="utf-8"
        )


def test_catalog_is_complete_conflict_free_and_source_neutral(sky_api):
    from astrbot_plugin_sky_free import api

    assert api.VERSION == "v0.2.3-beta"
    assert len(api.ENDPOINTS) == 11
    ids = [endpoint.id for endpoint in api.ENDPOINTS]
    assert len(ids) == len(set(ids))

    by_name: dict[str, object] = {}
    for endpoint in api.ENDPOINTS:
        for name in (endpoint.id, endpoint.title, *endpoint.aliases):
            key = name.strip().lower()
            assert key not in by_name or by_name[key] is endpoint
            by_name[key] = endpoint

    assert [e.id for e in api.ENDPOINTS if not e.needs_key] == [
        "daily",
        "candle_image",
        "bigcandle_image",
        "magic",
        "shard",
        "events",
        "ts_image",
        "status",
        "announcements",
        "wings",
    ]
    assert all(
        not endpoint.needs_key
        for endpoint in api.ENDPOINTS
        if endpoint.kind == "image"
    )
    assert api.resolve_endpoint("1").id == "daily"
    assert api.resolve_endpoint("11").id == "wings"
    assert api.resolve_endpoint("12") is None
    assert api.resolve_endpoint("季蜡") is None
    assert api.resolve_endpoint("任务图") is None
    assert api.resolve_endpoint("季蜡图").id == "candle_image"
    assert api.resolve_endpoint("魔法图") is api.resolve_endpoint("每日魔法")
    assert api.resolve_endpoint("magic").id == "magic"
    assert api.resolve_endpoint("红石").id == "shard"
    assert api.resolve_endpoint("活动") is api.resolve_endpoint("活动日历图")
    assert api.resolve_endpoint("任务") is api.resolve_endpoint("每日")
    assert api.resolve_endpoint("old-not-an-id") is None
    assert api.resolve_endpoint("接口") is None

    catalog = api.catalog_text()
    assert "共 11 个" in catalog
    assert ".光遇小助手" in catalog
    assert "季蜡/大蜡位置" not in catalog
    assert "季蜡/大蜡位置" not in api.help_text()
    assert "t1qq_key" in catalog
    assert len(catalog) <= 1500
    assert len(api.help_text()) <= 1500
    for output in (catalog, api.help_text()):
        assert "来源" not in output
        assert "应天" not in output
        assert "网易" not in output
        assert "t1qq.com" not in output
        assert "接口" not in output


def test_documented_payload_rendering_is_source_neutral(sky_api):
    from astrbot_plugin_sky_free import api

    tasks = api.render_t1qq(
        "tasks",
        {
            "code": "200",
            "msg": "查询成功",
            "rw": [
                {"text": "向一位朋友招手"},
                {"text": "在禁阁赏一会儿花"},
            ],
        },
    )
    assert "1. 向一位朋友招手" in tasks
    assert "2. 在禁阁赏一会儿花" in tasks
    assert "来源" not in tasks
    assert "应天" not in tasks

    magic = api.render_t1qq(
        "magic",
        {
            "code": 200,
            "msg": "查询成功",
            "mf": "今日免费魔法",
            "magic": [{"text": "体型重塑"}, {"text": "彩虹魔法"}],
        },
    )
    assert "• 体型重塑" in magic
    assert "• 彩虹魔法" in magic
    assert magic.startswith("✨ 每日魔法")
    assert magic.count("每日魔法") == 1
    assert "来源" not in magic

    countdown = api.render_t1qq(
        "countdown",
        {
            "code": 200,
            "msg": "成功",
            "data": {
                "day": "76天",
                "days": "九色鹿季剩余时间：76天1时48分46秒",
                "time": "现在时间：2024-01-22 22:10:14",
                "data": {
                    "seasonal": "有季卡毕业：62天",
                    "notSeasonal": "无季卡毕业：78天",
                    "reward": "有季卡可获得：462季蜡",
                    "orderReward": "无季卡可获得：385季蜡",
                    "grad": "季节毕业所需：398季蜡",
                },
            },
        },
    )
    assert "九色鹿季剩余时间：76天1时48分46秒" in countdown
    assert "有季卡毕业：62天" in countdown
    assert "有季卡毕业：有季卡毕业" not in countdown
    assert "季节毕业所需：398季蜡" in countdown
    assert "来源" not in countdown

    shard = api.render_t1qq(
        "shard", {"code": 200, "msg": "成功", "hs": "暮土-远古战场"}
    )
    assert "红石位置：暮土-远古战场" in shard
    assert "来源" not in shard


def test_unknown_payloads_degrade_gracefully(sky_api):
    from astrbot_plugin_sky_free import api

    text = api.render_t1qq(
        "tasks", {"code": 200, "rw": None, "data": {"text": "备用任务"}}
    )
    assert "备用任务" in text
    with pytest.raises(api.SkyError):
        api.render_t1qq("tasks", {"code": 200, "rw": []})
    with pytest.raises(api.SkyError):
        api.render_t1qq("not-an-endpoint", {"code": 200})

    long_text = api.render_t1qq(
        "tasks", {"code": 200, "rw": [{"text": "很长的任务" * 400}]}
    )
    assert len(long_text) <= api.MAX_TEXT_LENGTH
    assert "已截断" in long_text
    assert "来源" not in long_text


def test_official_payload_rendering_is_source_neutral(sky_api):
    from astrbot_plugin_sky_free import api

    status = api.render_status({"text": "enter"})
    assert "无需排队" in status
    assert "来源" not in status
    queued = api.render_status({"text": "queue", "pos": 321, "wait_time": 3725})
    assert "排队人数：321" in queued
    assert "预计等待：1 时 2 分" in queued
    with pytest.raises(api.SkyError):
        api.render_status({"text": "maintenance"})

    assert api.normalize_channel("") == ("live", "正式服")
    assert api.normalize_channel("QA") == ("qa", "测试服")
    with pytest.raises(api.SkyError):
        api.normalize_channel("unknown")

    notice = api.render_notice(
        {
            "Title": "版本更新",
            "NeteaseMessage": (
                "<p>第一段</p><p>第二段</p>"
                "<p>https://example.invalid/notice</p>" + "内容" * 1000
            ),
        },
        "正式服",
    )
    assert "光遇官方公告 · 正式服" in notice
    assert "第一段" in notice
    assert "<p>" not in notice
    assert len(notice) <= api.MAX_TEXT_LENGTH
    assert "来源" not in notice
    assert "http" not in notice

    wings = api._render_wings(
        [
            {"一级标签": "晨岛"},
            {"一级标签": "晨岛"},
            {"一级标签": "云野"},
            {"一级标签": "复刻永久"},
            {"一级标签": "普通永久"},
        ]
    )
    assert "光翼总数：5" in wings
    assert "永久翼：2（复刻 1 / 常驻 1）" in wings
    assert "晨岛：2" in wings
    assert "来源" not in wings


def test_sniff_image_and_webp_conversion(sky_api):
    from astrbot_plugin_sky_free.api import _image_complete, _sniff_image

    assert _sniff_image(b"\xff\xd8\xff\xe0" + b"0" * 20) == "jpg"
    assert _sniff_image(b"\x89PNG\r\n\x1a\n" + b"0" * 20) == "png"
    assert _sniff_image(b"GIF89a" + b"0" * 20) == "gif"
    assert _sniff_image(b"RIFF1234WEBP" + b"0" * 20) == "webp"
    assert _sniff_image(b'{"code":403}') == ""

    jpeg = b"\xff\xd8\xff\xe0" + b"0" * 20 + b"\xff\xd9"
    assert _image_complete(jpeg, "jpg")
    assert not _image_complete(jpeg[:-2], "jpg")
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 20 + b"IEND\xaeB`\x82"
    assert _image_complete(png, "png")
    assert not _image_complete(png[:-4], "png")
    assert _image_complete(b"GIF89a" + b"0" * 20 + b";", "gif")
    webp = b"RIFF" + (12).to_bytes(4, "little") + b"WEBPVP8 " + b"0" * 4
    assert _image_complete(webp, "webp")
    assert not _image_complete(webp[:-1], "webp")

    converted, ext = sky_api._normalize_image(_webp(), "webp")
    assert ext == "jpg"
    assert converted.startswith(b"\xff\xd8\xff")
    assert _image_complete(converted, "jpg")


def test_daily_candidates_only_today(daily_module):
    from astrbot_plugin_sky_free import daily

    day = "2026-12-20"
    noon = int(datetime(2026, 12, 20, 12, tzinfo=daily.BJT).timestamp() * 1000)
    state = {
        "components": [
            {
                "newsSimpleList": [
                    {
                        "pathUrl": "https://a.9game.cn/skygy/12296918.html",
                        "title": "光·遇【12.20每日任务】季蜡·大蜡·落石点·复刻信息",
                        "publishTime": noon,
                        "source": "B站-图文",
                    },
                    {
                        "pathUrl": "https://a.9game.cn/skygy/12295672.html",
                        "title": "《光·遇》12.19每日任务攻略！",
                        "publishTime": noon - 86_400_000,
                        "source": "九游",
                    },
                    {
                        "pathUrl": "https://a.9game.cn/skygy/12200000.html",
                        "title": "国际服每日任务",
                        "publishTime": noon,
                        "source": "九游",
                    },
                    {
                        "pathUrl": "https://a.9game.cn/skygy/12200001.html",
                        "title": "其他文章",
                        "publishTime": noon,
                        "source": "九游",
                    },
                ]
            }
        ]
    }
    page = (
        "<script>window.__INITIAL_STATE__ = "
        + json.dumps(state, ensure_ascii=False)
        + ";</script>"
    )
    candidates = daily.zone_article_candidates(page, day)
    assert [item.url for item in candidates] == [
        "https://a.9game.cn/skygy/12296918.html"
    ]
    assert candidates[0].source == "B站-图文"

    news = """
    <a class="game-article-li pic" href="https://a.9game.cn/skygy/12296918.html">
      <div class="desc">《光·遇》12.20每日任务攻略！</div>
      <div class="date">12-20 10:03</div>
    </a>
    <a class="game-article-li pic" href="https://a.9game.cn/skygy/12295672.html">
      <div class="desc">《光·遇》12.19每日任务攻略！</div>
      <div class="date">12-19 10:03</div>
    </a>
    <a class="game-article-li pic" href="https://a.9game.cn/skygy/12200000.html">
      <div class="desc">光遇国际服每日任务</div>
      <div class="date">12-20 10:00</div>
    </a>
    """
    news_candidates = daily.news_article_candidates(news, day)
    assert [item.url for item in news_candidates] == [
        "https://a.9game.cn/skygy/12296918.html"
    ]


def test_task_article_parsing_and_canonical_normalization(daily_module):
    from astrbot_plugin_sky_free import daily

    page = """
    <p>『每日任务』</p>
    <p>「与蝴蝶在蝴蝶平原一起飞翔」在云野<a href="#">图一</a>有蝴蝶的位置飞</p>
    <p>「在荧光<span>小菇</span>恢复能量」完全没有能量后靠近荧光蘑菇</p>
    <p>「向一位朋友招手」面向好友做招手动作</p>
    <p>「光之低语者在云顶浮石需要帮助」前往云野右侧隐藏图</p>
    <p>『宴会节』</p>
    """
    tasks, score = daily.parse_task_article(page)
    assert score == 2
    assert tasks == [
        "与蝴蝶在蝴蝶平原一起飞翔",
        "在荧光小菇恢复能量",
        "向一位朋友招手",
        "光之低语者在云顶浮石需要帮助",
    ]

    numbered_page = """
    <p>【每日任务】</p>
    <p>1、「在禁阁二层祈祷」说明</p>
    <p>2、「收集30点烛光」</p>
    <p>3、「在水母上恢复能量」说明</p>
    <p>4、「和陌生人坐在长椅上」</p>
    <p>『宴会节』</p>
    """
    numbered_tasks, numbered_score = daily.parse_task_article(numbered_page)
    assert numbered_score == 1
    assert numbered_tasks == [
        "在禁阁二层祈祷",
        "收集30点烛光",
        "在水母上恢复能量",
        "和陌生人坐在长椅上",
    ]

    wikitext = """
    {{任务|UI-每日任务-指南针|在荧光小菇旁恢复能量}}
    {{任务|UI-每日任务-互动|向一位朋友招手}}
    """
    canonical = daily.canonical_task_titles(wikitext)
    assert canonical == ["在荧光小菇旁恢复能量", "向一位朋友招手"]
    normalized = daily.normalize_tasks(
        ["在荧光小菇恢复能量", "不相关的任务"], canonical
    )
    assert normalized == ["在荧光小菇旁恢复能量", "不相关的任务"]


def test_activity_text_parsing_ignores_related_articles_and_urls(daily_module):
    from astrbot_plugin_sky_free import daily

    page = """
    <div class="humanContent-main">
      <p>『宴会节』</p>
      <p>活动时间:2026.12.19 - 2027.01.08</p>
      <p>包含今日在内，已获得代币:10+15（15为一次性代币）</p>
      <p>每日代币获取方式:圆梦村礼物台挂机 / 爱丽丝咖啡屋做任务</p>
      <p>注:有4个新增冰雕家具别忘了</p>
      <p>https://example.invalid/ignored.png</p>
    </div>
    <div class="optionBar-share">分享</div>
    <div class="humanContent-old">
      <p>『旧活动』</p>
      <p>活动时间:2025.01.01 - 2025.01.02</p>
    </div>
    """
    text = daily.parse_event_text(page)
    assert "【宴会节】" in text
    assert "活动时间：2026.12.19 - 2027.01.08" in text
    assert "每日代币获取方式：" in text
    assert "圆梦村礼物台挂机" in text
    assert "爱丽丝咖啡屋做任务" in text
    assert "旧活动" not in text
    assert "http" not in text

    schedule = daily.clean_schedule_text(
        "=『日程提醒』=\n𝟭.魔法工坊\n"
        "🔹常规免费魔法:（每周日）绚丽彩虹\n#超话创作官##光遇#\n"
        "https://example.invalid/ignored.png"
    )
    assert "日程提醒：" in schedule
    assert "魔法工坊" in schedule
    assert "#" not in schedule
    assert "http" not in schedule


def test_daily_merges_text_and_image_from_current_article(
    sky_api, monkeypatch, daily_module
):
    from astrbot_plugin_sky_free import api

    today = daily_module.today_bjt()
    image_url = f"{api.QM_IMAGE_BASE}{today.replace('-', '')}/02.webp"
    jpeg = _jpeg()
    article = """
    <p>『每日任务』</p>
    <p>「与蝴蝶在蝴蝶平原一起飞翔」说明</p>
    <p>「在荧光<a href="#">小菇</a>恢复能量」说明</p>
    <p>「向一位朋友招手」说明</p>
    <p>「光之低语者在云顶浮石需要帮助」说明</p>
    <p>『宴会节』</p>
    """
    candidate = api.ArticleCandidate(
        url="https://a.9game.cn/skygy/12296918.html",
        title="光·遇【12.20每日任务】季蜡·大蜡·落石点·复刻信息",
        source="B站-图文",
    )

    async def fake_text(url, *, headers=None):
        assert headers is not None
        if url == api.NINE_GAME_ZONE_URL:
            return "zone"
        if url == candidate.url:
            return article
        raise api.SkyError("unexpected page")

    async def fake_json(url, *, params=None, headers=None):
        if url == api.BWIKI_TASK_API:
            return {
                "parse": {
                    "wikitext": {
                        "*": (
                            "{{任务|图标|在荧光小菇旁恢复能量}}"
                            "{{任务|图标|向一位朋友招手}}"
                        )
                    }
                }
            }
        if url == api.QM_GUIDE_BASE + "mrrw/":
            return {
                "code": 200,
                "date": today,
                "status": "normal",
                "image": image_url,
            }
        raise api.SkyError("unexpected json request")

    async def fake_raw(url, *, params=None, headers=None, limit):
        assert url == image_url
        return "image/jpeg", jpeg

    client = api.SkyAPI("", cache_ttl=0)
    monkeypatch.setattr(
        api, "zone_article_candidates", lambda page, day: [candidate]
    )
    monkeypatch.setattr(client, "_request_text", fake_text)
    monkeypatch.setattr(client, "_request_json", fake_json)
    monkeypatch.setattr(client, "_request_raw", fake_raw)

    result = asyncio.run(client.call(api.resolve_endpoint("每日")))
    assert result.image == jpeg
    assert result.ext == "jpg"
    assert "1. 与蝴蝶在蝴蝶平原一起飞翔" in result.text
    assert "2. 在荧光小菇旁恢复能量" in result.text
    assert "3. 向一位朋友招手" in result.text
    assert "4. 光之低语者在云顶浮石需要帮助" in result.text
    assert "来源" not in result.text
    assert "应天" not in result.text
    assert "网易" not in result.text


def test_activity_combines_text_and_image_without_urls(
    sky_api, monkeypatch, daily_module
):
    from astrbot_plugin_sky_free import api

    today = daily_module.today_bjt()
    candidate = api.ArticleCandidate(
        url="https://a.9game.cn/skygy/12296918.html",
        title="光·遇【12.20每日任务】季蜡·大蜡·落石点·复刻信息",
        source="B站-图文",
    )
    article = """
    <div class="humanContent-main">
      <p>『宴会节』</p>
      <p>活动时间:2026.12.19 - 2027.01.08</p>
      <p>每日代币获取方式:圆梦村礼物台挂机</p>
    </div>
    <div class="optionBar-x">分享</div>
    """

    async def fake_text(url, *, headers=None):
        if url == api.NINE_GAME_ZONE_URL:
            return "zone"
        if url == candidate.url:
            return article
        raise api.SkyError("unexpected page")

    image_url = f"{api.QM_IMAGE_BASE}{today.replace('-', '')}/08.webp"
    jpeg = _jpeg()

    async def fake_json(url, *, params=None, headers=None):
        assert url == api.QM_GUIDE_BASE + "rl/"
        return {
            "code": 200,
            "date": today,
            "status": "normal",
            "text": "=『日程提醒』=\n𝟭.魔法工坊\n#话题#",
            "image": image_url,
        }

    async def fake_raw(url, *, params=None, headers=None, limit):
        assert url == image_url
        return "image/jpeg", jpeg

    client = api.SkyAPI("", cache_ttl=0)
    monkeypatch.setattr(
        api, "zone_article_candidates", lambda page, day: [candidate]
    )
    monkeypatch.setattr(client, "_request_text", fake_text)
    monkeypatch.setattr(client, "_request_json", fake_json)
    monkeypatch.setattr(client, "_request_raw", fake_raw)
    result = asyncio.run(client.call(api.resolve_endpoint("活动")))
    assert result.image == jpeg
    assert result.ext == "jpg"
    assert "【宴会节】" in result.text
    assert "日程提醒" in result.text
    assert "http" not in result.text
    assert "图片：" not in result.text
    assert "来源" not in result.text


def test_shard_uses_keyless_current_text(sky_api, monkeypatch, daily_module):
    from astrbot_plugin_sky_free import api

    today = daily_module.today_bjt()

    async def fake_json(url, *, params=None, headers=None):
        assert url == api.QM_GUIDE_BASE + "lsd/"
        return {
            "code": 200,
            "date": today,
            "status": "normal",
            "text": (
                "=『落石点』=\n位置:霞谷雪隐峰\n性质:红石\n"
                "时间:7:08-8:00、13:08-14:00\n落石机制说明:\n"
                "https://example.invalid/shard.png"
            ),
        }

    client = api.SkyAPI("", cache_ttl=0)
    monkeypatch.setattr(client, "_request_json", fake_json)
    result = asyncio.run(client.call(api.resolve_endpoint("红石")))
    assert result.image is None
    assert "位置：霞谷雪隐峰" in result.text
    assert "性质：红石" in result.text
    assert "时间：7:08-8:00、13:08-14:00" in result.text
    assert "http" not in result.text
    assert "来源" not in result.text


def test_missing_key_is_reported_before_network(sky_api):
    from astrbot_plugin_sky_free import api

    client = api.SkyAPI("", cache_ttl=0)
    for name in ("倒计时",):
        with pytest.raises(api.SkyError) as excinfo:
            asyncio.run(client.call(api.resolve_endpoint(name)))
        assert "t1qq_key" in str(excinfo.value)


def test_key_is_not_logged_or_leaked_in_errors(sky_api, caplog):
    from astrbot_plugin_sky_free import api

    secret = "super-secret-free-key"
    client = api.SkyAPI(secret, cache_ttl=0)

    async def fake_json(url, *, params=None, headers=None):
        assert params["key"] == secret
        return {"code": 403, "msg": f"bad key {secret}"}

    client._request_json = fake_json
    with caplog.at_level(logging.DEBUG), pytest.raises(api.SkyError) as excinfo:
        asyncio.run(client.call(api.resolve_endpoint("倒计时")))
    assert secret not in str(excinfo.value)
    assert secret not in caplog.text


def test_json_call_builds_fixed_t1qq_request(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api

    client = api.SkyAPI("key-123", cache_ttl=0)
    seen = {}

    async def fake_json(url, *, params=None, headers=None):
        seen["url"] = url
        seen["params"] = params
        return {"code": 200, "data": {"days": "季节剩余 10 天"}}

    monkeypatch.setattr(client, "_request_json", fake_json)
    result = asyncio.run(client.call(api.resolve_endpoint("倒计时")))
    assert seen == {
        "url": "https://api.t1qq.com/api/sky/sc/gf/djs",
        "params": {"key": "key-123"},
    }
    assert "季节剩余 10 天" in result.text
    assert "来源" not in result.text
    assert result.image is None


def test_daily_magic_combines_text_and_image_without_key(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api

    jpeg = _jpeg()
    client = api.SkyAPI("key-should-not-be-used", cache_ttl=0)
    seen = []

    async def fake_raw(url, *, params=None, headers=None, limit):
        seen.append((url, params, headers))
        if url == api.QM_MAGIC_TEXT:
            return (
                "text/html",
                '<pre>{"code":200,"mf":"今日免费魔法",'
                '"magic":[{"text":"体型重塑"},{"text":"彩虹魔法"}]}</pre>'.encode(),
            )
        if url == api.QM_MAGIC_IMAGE:
            return "image/jpeg", jpeg
        raise api.SkyError("unexpected image request")

    monkeypatch.setattr(client, "_request_raw", fake_raw)
    result = asyncio.run(client.call(api.resolve_endpoint("每日魔法")))
    assert seen and seen[0][0] == api.QM_MAGIC_TEXT
    assert any(url == api.QM_MAGIC_IMAGE for url, _, _ in seen)
    assert result.image == jpeg
    assert result.ext == "jpg"
    assert "体型重塑" in result.text
    assert "彩虹魔法" in result.text
    assert "✨ 每日魔法" in result.text
    assert "来源" not in result.text


@pytest.mark.parametrize(
    ("command", "guide_type", "file_number"),
    [
        ("季蜡图", "jlwz", "01"),
        ("大蜡图", "dljz", "03"),
    ],
)
def test_image_endpoints_use_qmkjcm_without_key_and_convert_webp(
    sky_api, monkeypatch, daily_module, command, guide_type, file_number
):
    from astrbot_plugin_sky_free import api

    today = daily_module.today_bjt()
    webp = _webp()
    image_url = f"{api.QM_IMAGE_BASE}{today.replace('-', '')}/{file_number}.webp"
    json_urls = []

    async def fake_json(url, *, params=None, headers=None):
        json_urls.append(url)
        assert url == api.QM_GUIDE_BASE + guide_type + "/"
        return {
            "code": 200,
            "date": today,
            "status": "normal",
            "image": image_url,
        }

    async def fake_raw(url, *, params=None, headers=None, limit):
        assert url == image_url
        return "image/webp", webp

    client = api.SkyAPI("", cache_ttl=0)
    monkeypatch.setattr(client, "_request_json", fake_json)
    monkeypatch.setattr(client, "_request_raw", fake_raw)
    result = asyncio.run(client.call(api.resolve_endpoint(command)))
    assert result.image is not None
    assert result.ext == "jpg"
    assert result.image.startswith(b"\xff\xd8\xff")
    assert "来源" not in result.text
    assert "应天" not in result.text
    assert "http" not in result.text
    assert "图片：" not in result.text
    assert json_urls


def test_daily_image_rejects_stale_date_and_uses_dated_file(
    sky_api, monkeypatch, daily_module
):
    from astrbot_plugin_sky_free import api

    today = daily_module.today_bjt()
    jpeg = _jpeg()
    direct_url = f"{api.QM_IMAGE_BASE}{today.replace('-', '')}/02.webp"
    raw_urls = []

    async def fake_json(url, *, params=None, headers=None):
        return {
            "code": 200,
            "date": "2020-01-01",
            "status": "normal",
            "image": "https://example.invalid/old.webp",
        }

    async def fake_raw(url, *, params=None, headers=None, limit):
        raw_urls.append(url)
        assert url == direct_url
        return "image/jpeg", jpeg

    client = api.SkyAPI("", cache_ttl=0)
    monkeypatch.setattr(client, "_request_json", fake_json)
    monkeypatch.setattr(client, "_request_raw", fake_raw)
    data, ext = asyncio.run(client._daily_image())
    assert raw_urls == [direct_url]
    assert data == jpeg
    assert ext == "jpg"


def test_daily_image_never_uses_old_wrong_t1qq_image(
    sky_api, monkeypatch
):
    from astrbot_plugin_sky_free import api

    client = api.SkyAPI("secret-key", cache_ttl=0)
    requested_urls = []

    async def fake_json(url, *, params=None, headers=None):
        raise api.SkyError("qmkjcm down")

    async def fake_raw(url, *, params=None, headers=None, limit):
        requested_urls.append(url)
        raise api.SkyError("image down")

    monkeypatch.setattr(client, "_request_json", fake_json)
    monkeypatch.setattr(client, "_request_raw", fake_raw)
    with pytest.raises(api.SkyError):
        asyncio.run(client._daily_image())
    assert requested_urls
    assert not any("t1qq.com" in url for url in requested_urls)


def test_other_image_falls_back_to_t1qq_only_with_key(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api

    client = api.SkyAPI("key-789", cache_ttl=0)
    jpeg = _jpeg()
    t1qq_call = {}

    async def fake_json(url, *, params=None, headers=None):
        return {
            "code": 200,
            "date": "2020-01-01",
            "status": "normal",
            "image": "https://example.invalid/old.webp",
        }

    async def fake_raw(url, *, params=None, headers=None, limit):
        if url.startswith(api.QM_IMAGE_BASE):
            return "image/jpeg", b"not-an-image"
        if url == api.T1QQ_BASE + "sc/scjl":
            t1qq_call["url"] = url
            t1qq_call["params"] = params
            return "image/jpeg", jpeg
        raise api.SkyError("unexpected url")

    monkeypatch.setattr(client, "_request_json", fake_json)
    monkeypatch.setattr(client, "_request_raw", fake_raw)
    result = asyncio.run(client.call(api.resolve_endpoint("季蜡图")))
    assert t1qq_call == {
        "url": "https://api.t1qq.com/api/sky/sc/scjl",
        "params": {"key": "key-789"},
    }
    assert result.image == jpeg
    assert result.ext == "jpg"
    assert "来源" not in result.text


def test_incomplete_image_retries_once_then_raises(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api

    jpeg = _jpeg()
    responses = [jpeg[:-2], jpeg]

    async def fake_raw(url, *, params=None, headers=None, limit):
        return "image/jpeg", responses.pop(0)

    client = api.SkyAPI("", cache_ttl=0)
    monkeypatch.setattr(client, "_request_raw", fake_raw)
    data, ext = asyncio.run(client._fetch_image("https://example.test/image"))
    assert data == jpeg
    assert ext == "jpg"
    assert not responses

    calls = 0

    async def always_broken(url, *, params=None, headers=None, limit):
        nonlocal calls
        calls += 1
        return "image/jpeg", jpeg[:-2]

    client = api.SkyAPI("", cache_ttl=0)
    monkeypatch.setattr(client, "_request_raw", always_broken)
    with pytest.raises(api.SkyError, match="不完整"):
        asyncio.run(client._fetch_image("https://example.test/image"))
    assert calls == 2


def test_success_is_cached_but_failure_is_not(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api

    client = api.SkyAPI("key", cache_ttl=60)
    calls = 0

    async def fake_call(endpoint, arg):
        nonlocal calls
        calls += 1
        return api.APIResult(text="ok")

    monkeypatch.setattr(client, "_call_endpoint", fake_call)
    endpoint = api.resolve_endpoint("任务")
    assert asyncio.run(client.call(endpoint)).text == "ok"
    assert asyncio.run(client.call(endpoint)).text == "ok"
    assert calls == 1

    failing = api.SkyAPI("key", cache_ttl=60)
    fail_calls = 0

    async def fake_fail(endpoint, arg):
        nonlocal fail_calls
        fail_calls += 1
        raise api.SkyError("boom")

    monkeypatch.setattr(failing, "_call_endpoint", fake_fail)
    for _ in range(2):
        with pytest.raises(api.SkyError):
            asyncio.run(failing.call(endpoint))
    assert fail_calls == 2


def test_plugin_dispatch(main_module, monkeypatch):
    from astrbot_plugin_sky_free import api

    plugin = main_module.SkyFreePlugin(context=object(), config={})
    event = FakeEvent()
    calls: list[tuple[str, str]] = []

    async def fake_call(endpoint, arg=""):
        calls.append((endpoint.id, arg))
        return api.APIResult(text=f"{endpoint.title}:{arg}")

    monkeypatch.setattr(plugin.api, "call", fake_call)

    catalog_results = asyncio.run(_collect(plugin, event))
    assert catalog_results[0].kind == "plain"
    assert "共 11 个" in catalog_results[0].value
    assert "来源" not in catalog_results[0].value
    assert "接口" not in catalog_results[0].value
    assert calls == []

    help_results = asyncio.run(_collect(plugin, event, "帮助"))
    assert help_results[0].kind == "plain"
    assert ".光遇小助手" in help_results[0].value
    assert "接口" not in help_results[0].value

    old_command = asyncio.run(_collect(plugin, event, "接口"))
    assert "未知功能" in old_command[0].value
    assert calls == []

    removed = asyncio.run(_collect(plugin, event, "季蜡"))
    assert "未知功能" in removed[0].value
    assert calls == []

    called = asyncio.run(_collect(plugin, event, "季蜡图"))
    assert calls[-1] == ("candle_image", "")
    assert "季蜡位置图" in called[0].value

    called = asyncio.run(_collect(plugin, event, "活动"))
    assert calls[-1] == ("events", "")
    assert "活动:" in called[0].value

    called = asyncio.run(_collect(plugin, event, "活动日历图"))
    assert calls[-1] == ("events", "")

    called = asyncio.run(_collect(plugin, event, "公告", "qa"))
    assert calls[-1] == ("announcements", "qa")
    assert "官方公告:qa" in called[0].value

    called = asyncio.run(_collect(plugin, event, "每日"))
    assert calls[-1] == ("daily", "")
    assert "每日:" in called[0].value

    called = asyncio.run(_collect(plugin, event, "每日魔法"))
    assert calls[-1] == ("magic", "")
    assert "每日魔法:" in called[0].value

    called = asyncio.run(_collect(plugin, event, "红石"))
    assert calls[-1] == ("shard", "")
    assert "红石:" in called[0].value

    unknown = asyncio.run(_collect(plugin, event, "不存在"))
    assert "未知功能" in unknown[0].value

    asyncio.run(plugin.terminate())


def test_plugin_image_result_uses_tracked_temp_file(main_module, monkeypatch):
    from astrbot_plugin_sky_free import api

    plugin = main_module.SkyFreePlugin(context=object(), config={"t1qq_key": "k"})
    event = FakeEvent()
    jpeg = b"\xff\xd8\xff\xe0" + b"somedata" * 10

    async def fake_call(endpoint, arg=""):
        return api.APIResult(text="图说明", image=jpeg, ext="jpg")

    monkeypatch.setattr(plugin.api, "call", fake_call)
    results = asyncio.run(_collect(plugin, event, "今日"))
    assert [item.kind for item in results] == ["plain", "image"]
    image_path = Path(results[1].value)
    assert image_path.is_file()
    assert image_path.read_bytes() == jpeg
    assert event.tracked == [str(image_path)]
    assert str(image_path).endswith(".jpg")
    try:
        os.remove(image_path)
    except OSError:
        pass


def test_plugin_handles_sky_error(main_module, monkeypatch):
    from astrbot_plugin_sky_free import api

    plugin = main_module.SkyFreePlugin(context=object(), config={})
    event = FakeEvent()

    async def fake_call(endpoint, arg=""):
        raise api.SkyError("测试错误")

    monkeypatch.setattr(plugin.api, "call", fake_call)
    results = asyncio.run(_collect(plugin, event, "任务"))
    assert results[0].kind == "plain"
    assert "❌ 测试错误" in results[0].value


def test_plugin_never_raises_on_unexpected_error(main_module, monkeypatch):
    plugin = main_module.SkyFreePlugin(context=object(), config={})
    event = FakeEvent()

    async def fake_call(endpoint, arg=""):
        raise RuntimeError("contains https://api.t1qq.com/gyrw?key=SECRET")

    monkeypatch.setattr(plugin.api, "call", fake_call)
    results = asyncio.run(_collect(plugin, event, "任务"))
    assert results[0].kind == "plain"
    assert results[0].value == "❌ 查询失败，请稍后重试。"
