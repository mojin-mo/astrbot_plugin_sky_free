from __future__ import annotations

import asyncio
import importlib
import io
import json
import logging
import os
import sys
import types
from datetime import datetime, timedelta, timezone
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

    class MessageChain:
        def __init__(self, chain=None):
            self.chain = list(chain or [])

        def message(self, text):
            self.chain.append(("plain", text))
            return self

    class PermissionType:
        ADMIN = "admin"
        MEMBER = "member"

    class Filter:
        @staticmethod
        def command(name, alias=None):
            def decorator(function):
                function.__command_name__ = name
                function.__command_alias__ = alias
                return function

            return decorator

        @staticmethod
        def permission_type(permission_type):
            def decorator(function):
                function.__permission_type__ = permission_type
                return function

            return decorator

    Filter.PermissionType = PermissionType

    class Context:
        pass

    class Star:
        def __init__(self, context, config=None):
            self.context = context
            self.config = config
            self.logger = logging.getLogger("astrbot.test")
            self._kv: dict = {}

        async def get_kv_data(self, key, default):
            return self._kv.get(key, default)

        async def put_kv_data(self, key, value):
            self._kv[key] = value

        async def initialize(self):
            pass

        async def terminate(self):
            pass

    event_mod.AstrMessageEvent = AstrMessageEvent
    event_mod.MessageChain = MessageChain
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
    def __init__(
        self,
        *,
        admin: bool = True,
        origin: str = "group:test:1",
    ):
        self.tracked: list[str] = []
        self.admin = admin
        self.unified_msg_origin = origin

    def is_admin(self) -> bool:
        return self.admin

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


async def _collect_command(handler, event) -> list[FakeResult]:
    return [item async for item in handler(event)]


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


def _spirit_feed(
    post_id: str,
    text: str,
    announced: datetime,
    *,
    title: str = "",
    images: tuple[str, ...] = (),
) -> dict:
    body: dict = {"text": text}
    if title:
        body["title"] = title
    if images:
        body["media"] = [
            {"url": url, "mimeType": "image/png"} for url in images
        ]
    return {
        "id": post_id,
        "createTime": int(announced.timestamp() * 1000),
        "content": json.dumps({"type": 2, "body": body}, ensure_ascii=False),
    }


def test_metadata_and_config_are_minimal():
    metadata = yaml.safe_load((ROOT / "metadata.yaml").read_text(encoding="utf-8"))
    schema = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))

    # 覆盖安装兼容：名称、目录和配置键保持不变。
    assert metadata["name"] == "astrbot_plugin_sky_free"
    assert ROOT.name == metadata["name"]
    assert metadata["version"] == "v0.2.6"
    assert metadata["display_name"] == "光遇小助手"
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

    assert api.VERSION == "v0.2.6"
    assert len(api.ENDPOINTS) == 14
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
        "tokens",
        "candle_image",
        "bigcandle_image",
        "magic",
        "xjr",
        "shard",
        "events",
        "ts_image",
        "status",
        "announcements",
        "gycs",
        "wings",
    ]
    assert all(
        not endpoint.needs_key
        for endpoint in api.ENDPOINTS
        if endpoint.kind == "image"
    )
    assert api.resolve_endpoint("1").id == "daily"
    assert api.resolve_endpoint("2").id == "tokens"
    assert api.resolve_endpoint("14").id == "wings"
    assert api.resolve_endpoint("15") is None
    assert api.resolve_endpoint("季蜡") is None
    assert api.resolve_endpoint("任务图") is None
    assert api.resolve_endpoint("季蜡图").id == "candle_image"
    assert api.resolve_endpoint("魔法图") is api.resolve_endpoint("每日魔法")
    assert api.resolve_endpoint("magic").id == "magic"
    assert api.resolve_endpoint("红石").id == "shard"
    assert api.resolve_endpoint("落石点").id == "shard"
    assert api.resolve_endpoint("每日代币").id == "tokens"
    assert api.resolve_endpoint("代币").id == "tokens"
    assert api.resolve_endpoint("大蜡图").id == "bigcandle_image"
    assert api.resolve_endpoint("小金人").id == "xjr"
    assert api.resolve_endpoint("光翼查询").id == "gycs"
    assert api.resolve_endpoint("复刻").id == "ts_image"
    assert api.resolve_endpoint("每日任务") is api.resolve_endpoint("每日")
    assert api.resolve_endpoint("明日") is None
    assert api.resolve_endpoint("明日任务") is None
    assert api.resolve_endpoint("活动") is api.resolve_endpoint("活动日历图")
    assert api.resolve_endpoint("任务") is api.resolve_endpoint("每日")
    assert api.resolve_endpoint("old-not-an-id") is None
    assert api.resolve_endpoint("接口") is None

    catalog = api.catalog_text()
    assert "共 14 个" in catalog
    assert "光遇小助手" in catalog
    assert ".光遇小助手" not in catalog
    assert "1. 每日任务" in catalog
    assert "2. 每日代币" in catalog
    assert "明日任务" not in catalog
    assert "/光遇 每日任务" in api.help_text()
    assert "/光遇 明日" not in api.help_text()
    assert "季蜡/大蜡位置" not in catalog
    assert "季蜡/大蜡位置" not in api.help_text()
    assert "需 Key" in catalog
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
    assert "光遇每日任务" in result.text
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


def test_shard_combines_keyless_text_and_image(
    sky_api, monkeypatch, daily_module
):
    from astrbot_plugin_sky_free import api

    today = daily_module.today_bjt()
    jpeg = _jpeg()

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
            "image": "https://example.invalid/shard.webp",
        }

    async def fake_raw(url, *, params=None, headers=None, limit):
        assert url == "https://example.invalid/shard.webp"
        return "image/jpeg", jpeg

    client = api.SkyAPI("", cache_ttl=0)
    monkeypatch.setattr(client, "_request_json", fake_json)
    monkeypatch.setattr(client, "_request_raw", fake_raw)
    result = asyncio.run(client.call(api.resolve_endpoint("红石")))
    assert result.image == jpeg
    assert result.ext == "jpg"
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
    assert "共 14 个" in catalog_results[0].value
    assert "来源" not in catalog_results[0].value
    assert "接口" not in catalog_results[0].value
    assert calls == []

    help_results = asyncio.run(_collect(plugin, event, "帮助"))
    assert help_results[0].kind == "plain"
    assert "光遇小助手" in help_results[0].value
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
    assert "每日任务:" in called[0].value

    called = asyncio.run(_collect(plugin, event, "明日"))
    assert "未知功能" in called[0].value

    called = asyncio.run(_collect(plugin, event, "每日任务"))
    assert calls[-1] == ("daily", "")
    assert "每日任务:" in called[0].value

    called = asyncio.run(_collect(plugin, event, "明日任务"))
    assert "未知功能" in called[0].value

    called = asyncio.run(_collect(plugin, event, "每日代币"))
    assert calls[-1] == ("tokens", "")
    assert "每日代币:" in called[0].value

    called = asyncio.run(_collect(plugin, event, "每日魔法"))
    assert calls[-1] == ("magic", "")
    assert "每日魔法:" in called[0].value

    called = asyncio.run(_collect(plugin, event, "红石"))
    assert calls[-1] == ("shard", "")
    assert "红石:" in called[0].value

    called = asyncio.run(_collect(plugin, event, "大蜡"))
    assert calls[-1] == ("bigcandle_image", "")
    assert "大蜡烛位置:" in called[0].value

    called = asyncio.run(_collect(plugin, event, "小金人", "晨岛"))
    assert calls[-1] == ("xjr", "晨岛")
    assert "小金人位置图:晨岛" in called[0].value

    called = asyncio.run(_collect(plugin, event, "光翼查询", "123456789"))
    assert calls[-1] == ("gycs", "123456789")
    assert "光翼查询:123456789" in called[0].value

    called = asyncio.run(_collect(plugin, event, "复刻"))
    assert calls[-1] == ("ts_image", "")
    assert "复刻先祖:" in called[0].value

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


def test_official_spirit_events_parse_relative_and_group_windows(
    daily_module,
):
    from astrbot_plugin_sky_free import daily

    bjt = timezone(timedelta(hours=8))
    preview = _spirit_feed(
        "preview",
        (
            "12月10日丨本周旅行先祖即将到临\n"
            "本周四早上6:00\n"
            "记得在本周四早上6:00至下周一中午12:00\n"
            "与先祖换取喜欢的赠礼哦！"
        ),
        datetime(2026, 12, 8, 12, 0, tzinfo=bjt),
    )
    arrival = _spirit_feed(
        "arrival",
        (
            "12月10日丨本周旅行先祖到临提醒\n"
            "先祖正在晨岛踢沙包\n"
            "记得在本周四早上6:00至下周一中午12:00"
        ),
        datetime(2026, 12, 10, 12, 0, tzinfo=bjt),
        images=("https://example.invalid/tree.png",),
    )
    group = _spirit_feed(
        "group",
        (
            "11月19日丨《光·遇》归巢季物品回归\n"
            "#光遇旅行先祖#\n"
            "记得在11月19日00:00~12月2日23:59\n"
            "前往云巢服装店换取心仪的赠礼哦！"
        ),
        datetime(2026, 11, 9, 21, 37, tzinfo=bjt),
    )
    unrelated = _spirit_feed(
        "other",
        (
            "12月19日丨宴会节\n"
            "活动时间：12月19日~1月8日\n"
            "先祖准备了魔法好礼"
        ),
        datetime(2026, 12, 15, 12, 0, tzinfo=bjt),
    )
    events = daily.parse_dashen_spirit_events(
        [preview, arrival, group, unrelated]
    )
    assert len(events) == 2
    assert events[0].start == datetime(2026, 11, 19, 0, 0, tzinfo=bjt)
    assert events[0].end == datetime(2026, 12, 2, 23, 59, tzinfo=bjt)
    assert events[0].group is True
    assert events[1].start == datetime(2026, 12, 10, 6, 0, tzinfo=bjt)
    assert events[1].end == datetime(2026, 12, 14, 12, 0, tzinfo=bjt)
    assert events[1].group is False
    assert events[1].images == ("https://example.invalid/tree.png",)
    assert daily.extract_spirit_location("先祖正在晨岛踢沙包") == "晨岛"


def test_spirit_combined_not_in_period_without_details_call(
    sky_api, monkeypatch
):
    from astrbot_plugin_sky_free import api

    client = api.SkyAPI("", cache_ttl=0)
    detail_called = False

    async def no_events():
        return []

    async def unexpected_details(event):
        nonlocal detail_called
        detail_called = True
        return [], [], []

    monkeypatch.setattr(client, "_official_spirit_events", no_events)
    monkeypatch.setattr(client, "_spirit_details", unexpected_details)
    result = asyncio.run(client.call(api.resolve_endpoint("复刻")))
    assert result.text == "目前不在复刻期间"
    assert result.image is None
    assert detail_called is False


def test_spirit_combined_upcoming_has_second_countdown(
    sky_api, monkeypatch
):
    from astrbot_plugin_sky_free import api, daily

    now = datetime(2026, 12, 21, 12, 0, 0, tzinfo=daily.BJT)
    event = daily.SpiritEvent(
        start=now + timedelta(days=2, hours=3, minutes=4, seconds=5),
        end=now + timedelta(days=6, hours=9, minutes=4, seconds=5),
        title="",
        text="",
        images=(),
        post_id="upcoming",
    )
    client = api.SkyAPI("", cache_ttl=0)

    async def events():
        return [event]

    async def details(_event):
        return ["古怪边缘人"], ["晨岛"], ["https://example.invalid/tree.png"]

    async def weibo_images(_event):
        return ["https://example.invalid/weibo.png"]

    async def fake_fetch_image(url, *, params=None, headers=None):
        if url == "https://example.invalid/weibo.png":
            return b"weibo", "jpg"
        assert url == "https://example.invalid/tree.png"
        return b"tree", "jpg"

    monkeypatch.setattr(api, "now_bjt", lambda: now)
    monkeypatch.setattr(client, "_official_spirit_events", events)
    monkeypatch.setattr(client, "_spirit_details", details)
    monkeypatch.setattr(
        client, "_weibo_announcement_images", weibo_images
    )
    monkeypatch.setattr(client, "_fetch_image", fake_fetch_image)
    result = asyncio.run(client.call(api.resolve_endpoint("复刻")))
    assert result.image == b"weibo"
    assert result.extra_images == ((b"tree", "jpg"),)
    assert "当前状态：尚未开始（官方已公布）" in result.text
    assert "距离复刻时间还有：2天3小时4分5秒" in result.text
    assert "复刻先祖：古怪边缘人" in result.text
    assert "所在位置：晨岛" in result.text
    assert "先祖公布图：见下图" in result.text
    assert "兑换树：见下图" in result.text


def test_spirit_combined_active_has_end_countdown(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api, daily

    now = datetime(2026, 12, 21, 12, 0, 0, tzinfo=daily.BJT)
    event = daily.SpiritEvent(
        start=now - timedelta(hours=2),
        end=now + timedelta(days=1, hours=2, minutes=3, seconds=4),
        title="",
        text="",
        images=(),
        post_id="active",
    )
    client = api.SkyAPI("", cache_ttl=0)

    async def events():
        return [event]

    async def details(_event):
        return ["古怪边缘人"], ["晨岛"], []

    async def unexpected_weibo(_event):
        raise AssertionError("进行中的复刻不应读取微博公布图")

    async def tree_images(_event, _names):
        return ["https://example.invalid/tree.png"]

    async def fake_fetch_image(url, *, params=None, headers=None):
        assert url == "https://example.invalid/tree.png"
        return b"tree", "jpg"

    monkeypatch.setattr(api, "now_bjt", lambda: now)
    monkeypatch.setattr(client, "_official_spirit_events", events)
    monkeypatch.setattr(client, "_spirit_details", details)
    monkeypatch.setattr(
        client, "_weibo_announcement_images", unexpected_weibo
    )
    monkeypatch.setattr(client, "_weibo_tree_images", tree_images)
    monkeypatch.setattr(client, "_fetch_image", fake_fetch_image)
    result = asyncio.run(client.call(api.resolve_endpoint("复刻")))
    assert result.image == b"tree"
    assert "当前状态：复刻进行中" in result.text
    assert "复刻倒计时：1天2小时3分4秒" in result.text
    assert "兑换树：见下图" in result.text


def test_weibo_spirit_images_match_official_announcement(sky_api):
    from astrbot_plugin_sky_free import api, daily

    event = daily.SpiritEvent(
        start=datetime(2026, 12, 24, 6, 0, tzinfo=daily.BJT),
        end=datetime(2026, 12, 28, 12, 0, tzinfo=daily.BJT),
        title="",
        text="",
        images=(),
        post_id="weibo-test",
    )
    image = "https://wx4.sinaimg.cn/mw2000/example.jpg"
    payload = {
        "ok": 1,
        "data": {
            "cards": [
                {
                    "mblog": {
                        "mid": "1",
                        "created_at": "Tue Dec 22 12:00:00 +0800 2026",
                        "text": (
                            "#光遇# #光遇旅行先祖# 红狐面具，热情蹦跳 "
                            "本周四早上6:00 下一位旅行先祖 即将抵达天空王国啦~ "
                            "记得在本周四早上6:00至下周一中午12:00 与先祖换取喜欢的赠礼哦！"
                        ),
                        "pics": [{"large": {"url": image}}],
                    }
                }
            ]
        },
    }
    assert api._weibo_spirit_images(payload, event) == [image]
    other_event = daily.SpiritEvent(
        start=datetime(2026, 12, 25, 6, 0, tzinfo=daily.BJT),
        end=event.end,
        title="",
        text="",
        images=(),
        post_id="weibo-other",
    )
    assert api._weibo_spirit_images(payload, other_event) == []


def test_weibo_tree_search_images_match_current_event(sky_api):
    from astrbot_plugin_sky_free import api, daily

    event = daily.SpiritEvent(
        start=datetime(2026, 12, 24, 6, 0, tzinfo=daily.BJT),
        end=datetime(2026, 12, 28, 12, 0, tzinfo=daily.BJT),
        title="",
        text="",
        images=(),
        post_id="tree-test",
    )
    tree = "https://wx3.sinaimg.cn/mw2000/tree.jpg"
    payload = {
        "ok": 1,
        "data": {
            "cards": [
                {
                    "mblog": {
                        "mid": "2",
                        "created_at": "Tue Dec 22 12:54:06 +0800 2026",
                        "text": (
                            "本周四（12.24-12.28）复刻-【感恩季】跳跃舞者 "
                            "图1 预估兑换树 图2 动作展示"
                        ),
                        "pics": [
                            {"large": {"url": tree}},
                            {"large": {"url": "https://wx3.sinaimg.cn/action.jpg"}},
                        ],
                    }
                }
            ]
        },
    }
    now = datetime(2026, 12, 24, 13, 0, tzinfo=daily.BJT)
    assert api._weibo_tree_search_images(payload, "跳跃舞者", event, now) == [
        tree
    ]
    assert (
        api._weibo_tree_search_images(payload, "跳跃舞者", event, now)
        == [tree]
    )
    assert api._weibo_tree_search_images(payload, "其他先祖", event, now) == []


def test_xjr_returns_multiple_images(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api

    jpeg = _jpeg()

    async def fake_json(url, *, params=None, headers=None):
        assert url == api.XJR_API
        assert params == {"map": "晨岛"}
        return {
            "code": 200,
            "map": "晨岛",
            "count": 2,
            "images": [
                {"url": "https://example.invalid/1.webp"},
                {"url": "https://example.invalid/2.webp"},
            ],
        }

    async def fake_raw(url, *, params=None, headers=None, limit):
        assert url.startswith("https://example.invalid/")
        return "image/jpeg", jpeg

    client = api.SkyAPI("", cache_ttl=0)
    monkeypatch.setattr(client, "_request_json", fake_json)
    monkeypatch.setattr(client, "_request_raw", fake_raw)
    result = asyncio.run(
        client.call(api.resolve_endpoint("小金人"), "晨岛")
    )
    assert result.image == jpeg
    assert result.extra_images == ((jpeg, "jpg"),)
    assert "地图：晨岛" in result.text
    assert "共 2 张" in result.text


@pytest.mark.parametrize(
    ("command", "guide_type", "title"),
    [
        ("每日代币", "db", "🪙 光遇每日代币"),
        ("大蜡", "dljz", "🕯 光遇大蜡烛位置"),
    ],
)
def test_qmkjcm_rwt_combined(
    sky_api, monkeypatch, daily_module, command, guide_type, title
):
    from astrbot_plugin_sky_free import api

    today = daily_module.today_bjt()
    jpeg = _jpeg()

    async def fake_json(url, *, params=None, headers=None):
        assert url == api.QM_GUIDE_BASE + guide_type + "/"
        return {
            "code": 200,
            "date": today,
            "status": "normal",
            "text": "数据正常",
            "image": "https://example.invalid/item.webp",
        }

    async def fake_raw(url, *, params=None, headers=None, limit):
        assert url == "https://example.invalid/item.webp"
        return "image/jpeg", jpeg

    client = api.SkyAPI("", cache_ttl=0)
    monkeypatch.setattr(client, "_request_json", fake_json)
    monkeypatch.setattr(client, "_request_raw", fake_raw)
    result = asyncio.run(client.call(api.resolve_endpoint(command)))
    assert result.image == jpeg
    assert title in result.text
    assert "见下图" in result.text


def test_gycs_uses_qmkjcm_text(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api

    async def fake_raw(url, *, params=None, headers=None, limit):
        assert url == api.GYCS_API
        assert params == {"id": "123456789", "format": "text"}
        return "text/plain", "光翼等级：10\n已收集：100".encode()

    client = api.SkyAPI("", cache_ttl=0)
    monkeypatch.setattr(client, "_request_raw", fake_raw)
    result = asyncio.run(
        client.call(api.resolve_endpoint("光翼查询"), "123456789")
    )
    assert "光翼等级：10" in result.text
    assert "已收集：100" in result.text
    assert "来源" not in result.text


def test_gycs_upstream_error_is_hidden(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api

    async def fake_raw(url, *, params=None, headers=None, limit):
        return (
            "text/plain",
            "连接查询服务失败: Failed to connect".encode(),
        )

    client = api.SkyAPI("", cache_ttl=0)
    monkeypatch.setattr(client, "_request_raw", fake_raw)
    with pytest.raises(api.SkyError) as excinfo:
        asyncio.run(
            client.call(api.resolve_endpoint("光翼查询"), "123456789")
        )
    message = str(excinfo.value)
    assert "暂时不可用" in message
    assert "Failed to connect" not in message


def test_plugin_sends_multiple_result_images(main_module, monkeypatch):
    from astrbot_plugin_sky_free import api

    plugin = main_module.SkyFreePlugin(context=object(), config={})
    event = FakeEvent()
    jpeg = _jpeg()

    async def fake_call(endpoint, arg=""):
        return api.APIResult(
            text="位置图",
            image=jpeg,
            ext="jpg",
            extra_images=((jpeg, "jpg"),),
        )

    monkeypatch.setattr(plugin.api, "call", fake_call)
    results = asyncio.run(_collect(plugin, event, "小金人", "晨岛"))
    assert [item.kind for item in results] == ["plain", "image", "image"]
    assert len(event.tracked) == 2
    for item in results[1:]:
        path = Path(item.value)
        assert path.is_file()
        assert path.read_bytes() == jpeg
        try:
            os.remove(path)
        except OSError:
            pass


def test_spirit_details_falls_back_to_bwiki(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api, daily

    event = daily.SpiritEvent(
        start=datetime(2026, 12, 10, 6, 0, tzinfo=daily.BJT),
        end=datetime(2026, 12, 14, 12, 0, tzinfo=daily.BJT),
        title="",
        text="",
        images=(),
        post_id="bwiki",
    )
    wikitext = (
        "{{复刻项|复刻类型=常规复刻|先祖中文名=古怪边缘人|"
        "所属地图=晨岛|开始时间=2026/12/10|结束时间=2026/12/14}}"
    )

    async def fake_json(url, *, params=None, headers=None):
        if url == api.QM_GUIDE_BASE + "fx/":
            return {"code": 200, "current": [], "next": [], "history": []}
        assert url == api.BWIKI_TASK_API
        if params.get("action") == "parse":
            return {"parse": {"wikitext": {"*": wikitext}}}
        if params.get("action") == "query":
            assert params["aiprefix"] == "古怪边缘人复刻兑换图"
            return {
                "query": {
                    "allimages": [
                        {
                            "name": "古怪边缘人复刻兑换图CN.png",
                            "url": "https://example.invalid/tree.png",
                        }
                    ]
                }
            }
        raise AssertionError(params)

    client = api.SkyAPI("", cache_ttl=0)
    monkeypatch.setattr(client, "_request_json", fake_json)
    names, maps, images = asyncio.run(client._spirit_details(event))
    assert names == ["古怪边缘人"]
    assert maps == ["晨岛"]
    assert images == ["https://example.invalid/tree.png"]


def test_gycs_missing_role_id_is_usage(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api

    client = api.SkyAPI("", cache_ttl=0)
    with pytest.raises(api.SkyError) as excinfo:
        asyncio.run(client.call(api.resolve_endpoint("光翼查询"), ""))
    assert "请提供角色ID" in str(excinfo.value)


def test_daily_merges_tomorrow_tasks(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api, daily

    now = datetime(2026, 12, 24, 12, 0, tzinfo=daily.BJT)
    jpeg = _jpeg()

    async def fake_json(url, *, params=None, headers=None):
        assert url == api.QM_TOMORROW_TASKS_URL
        return {
            "code": 200,
            "msg": "success",
            "data": {
                "task_list": [
                    {
                        "date": "2026-12-24",
                        "quest_id": "today-1",
                        "quest_cn": "今日任务一",
                    },
                    {
                        "date": "2026-12-24",
                        "quest_id": "today-2",
                        "quest_cn": "今日任务二",
                    },
                    {
                        "date": "2026-12-25",
                        "quest_id": "tomorrow-1",
                        "quest_cn": "明日任务一",
                    },
                    {
                        "date": "2026-12-25",
                        "quest_id": "tomorrow-2",
                        "quest_cn": "明日任务二",
                    },
                    {
                        "date": "2026-12-26",
                        "quest_id": "later",
                        "quest_cn": "后天任务",
                    },
                ]
            },
        }

    async def fake_daily_text():
        return "🕯 光遇每日任务 · 12月24日\n1. 今日任务一\n2. 今日任务二"

    async def fake_daily_image():
        return jpeg, "jpg"

    monkeypatch.setattr(api, "now_bjt", lambda: now)
    client = api.SkyAPI("", cache_ttl=0)
    monkeypatch.setattr(client, "_daily_text", fake_daily_text)
    monkeypatch.setattr(client, "_daily_image", fake_daily_image)
    monkeypatch.setattr(client, "_request_json", fake_json)
    result = asyncio.run(client.call(api.resolve_endpoint("每日任务")))
    assert result.image == jpeg
    assert result.text.startswith("🕯 光遇每日任务 · 12月24日")
    assert result.text.count("今日任务一") == 1
    assert "明日（2026-12-25）" in result.text
    assert "1. 明日任务一" in result.text
    assert "2. 明日任务二" in result.text
    assert "后天任务" not in result.text
    assert "http" not in result.text
    assert "来源" not in result.text


def test_daily_without_tomorrow_tasks_still_works(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api, daily

    now = datetime(2026, 12, 24, 12, 0, tzinfo=daily.BJT)
    jpeg = _jpeg()

    async def fake_json(url, *, params=None, headers=None):
        return {
            "code": 200,
            "msg": "success",
            "data": {
                "task_list": [
                    {
                        "date": "2026-12-24",
                        "quest_id": "today",
                        "quest_cn": "今日任务",
                    }
                ]
            },
        }

    async def fake_daily_text():
        return "🕯 光遇每日任务 · 12月24日\n1. 今日任务一"

    async def fake_daily_image():
        return jpeg, "jpg"

    monkeypatch.setattr(api, "now_bjt", lambda: now)
    client = api.SkyAPI("", cache_ttl=0)
    monkeypatch.setattr(client, "_daily_text", fake_daily_text)
    monkeypatch.setattr(client, "_daily_image", fake_daily_image)
    monkeypatch.setattr(client, "_request_json", fake_json)
    result = asyncio.run(client.call(api.resolve_endpoint("每日")))
    assert result.image == jpeg
    assert "今日任务一" in result.text
    assert "明日（" not in result.text


def test_readme_documents_all_endpoint_aliases(sky_api):
    from astrbot_plugin_sky_free import api

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("## 别名", 1)[1].split("\n## ", 1)[0]
    for endpoint in api.ENDPOINTS:
        line = next(
            (
                item
                for item in section.splitlines()
                if item.startswith(f"- {endpoint.title}")
            ),
            "",
        )
        assert line, endpoint.title
        assert f"ID：`{endpoint.id}`" in line
        for alias in endpoint.aliases:
            assert f"`{alias}`" in line, (endpoint.title, alias)


class _FakePushAPI:
    def __init__(self):
        self.daily_text = "🕯 光遇每日任务 · 12月24日\n1. 今日任务"
        self.daily_error = None
        self.shard_info = None
        self.shard_error = None
        self.announcement = None
        self.announcement_error = None
        self.calls = {"daily": 0, "shard": 0, "announcement": 0}

    async def daily_text_for_push(self):
        self.calls["daily"] += 1
        if self.daily_error is not None:
            raise self.daily_error
        return self.daily_text

    async def shard_push_info(self):
        self.calls["shard"] += 1
        if self.shard_error is not None:
            raise self.shard_error
        return self.shard_info

    async def live_announcement(self):
        self.calls["announcement"] += 1
        if self.announcement_error is not None:
            raise self.announcement_error
        return self.announcement


class _FakePushStore:
    def __init__(self):
        self.state = {}

    async def load(self):
        return json.loads(json.dumps(self.state))

    async def save(self, state):
        self.state = json.loads(json.dumps(state))


def _make_push_service(fake_api, store, sent):
    from astrbot_plugin_sky_free import push

    async def send_text(origin, text):
        sent.append((origin, text))
        return True

    return push.PushService(
        fake_api,
        send_text=send_text,
        load_state=store.load,
        save_state=store.save,
        clock=lambda: datetime(2030, 1, 1, 12, 0, tzinfo=push.BJT),
    )


def test_push_daily_retry_window_and_persistence(sky_api):
    from astrbot_plugin_sky_free import api, daily

    fake = _FakePushAPI()
    store = _FakePushStore()
    sent: list[tuple[str, str]] = []
    service = _make_push_service(fake, store, sent)
    now = datetime(2026, 12, 24, 8, 0, tzinfo=daily.BJT)
    fake.daily_error = api.SkyError("今日任务文字尚未更新")

    async def scenario():
        await service.set_subscription("group:1", "daily", True)
        await service.tick(now)
        assert sent == []
        assert fake.calls["daily"] == 1
        fake.daily_error = None
        await service.tick(now.replace(minute=1))
        assert len(sent) == 1
        assert sent[0] == ("group:1", fake.daily_text)
        await service.tick(now.replace(minute=2))
        assert len(sent) == 1
        await service.tick(now.replace(minute=31))
        assert len(sent) == 1

    asyncio.run(scenario())
    assert store.state["done"]["group:1"]["daily"] == "2026-12-24"

    sent.clear()
    service2 = _make_push_service(fake, store, sent)

    async def reload_and_repeat():
        await service2.start()
        await service2.stop()
        await service2.tick(now)

    asyncio.run(reload_and_repeat())
    assert sent == []


def test_push_grandma_and_sacrifice_schedule(sky_api):
    from astrbot_plugin_sky_free import daily

    fake = _FakePushAPI()
    store = _FakePushStore()
    sent: list[tuple[str, str]] = []
    service = _make_push_service(fake, store, sent)

    async def scenario():
        await service.set_subscription("group:1", "grandma", True)
        await service.set_subscription("group:2", "sacrifice", True)
        await service.tick(datetime(2026, 12, 24, 7, 50, tzinfo=daily.BJT))
        assert len(sent) == 1
        assert "10分钟后（08:00）" in sent[0][1]
        await service.tick(datetime(2026, 12, 24, 7, 51, tzinfo=daily.BJT))
        assert len(sent) == 1
        await service.tick(datetime(2026, 12, 24, 21, 50, tzinfo=daily.BJT))
        assert len(sent) == 2
        assert "10分钟后（22:00）" in sent[1][1]
        await service.tick(datetime(2027, 1, 1, 23, 50, tzinfo=daily.BJT))
        assert len(sent) == 2
        await service.tick(datetime(2027, 1, 2, 23, 50, tzinfo=daily.BJT))
        assert len(sent) == 3
        assert "周六" not in sent[2][1] and "周日 00:00" in sent[2][1]
        await service.tick(datetime(2027, 1, 3, 0, 0, tzinfo=daily.BJT))
        assert len(sent) == 4
        assert "已刷新" in sent[3][1]

    asyncio.run(scenario())


def test_push_shard_daily_and_early_reminders(sky_api):
    from astrbot_plugin_sky_free import api, daily

    fake = _FakePushAPI()
    fake.shard_info = api.ShardPushInfo(
        has_event=True,
        text="🪨 光遇红石\n落石时间：07:08-08:00、13:08-14:00",
        times=("07:08", "13:08"),
    )
    store = _FakePushStore()
    sent: list[tuple[str, str]] = []
    service = _make_push_service(fake, store, sent)

    async def scenario():
        await service.set_subscription("group:1", "shard", True)
        await service.tick(datetime(2027, 1, 1, 5, 59, tzinfo=daily.BJT))
        assert sent == []
        await service.tick(datetime(2027, 1, 1, 6, 0, tzinfo=daily.BJT))
        assert len(sent) == 1
        assert sent[0][1] == fake.shard_info.text
        await service.tick(datetime(2027, 1, 1, 6, 0, tzinfo=daily.BJT))
        assert len(sent) == 1
        await service.tick(datetime(2027, 1, 1, 6, 58, tzinfo=daily.BJT))
        assert len(sent) == 2
        assert "07:08" in sent[1][1]
        await service.tick(datetime(2027, 1, 1, 12, 58, tzinfo=daily.BJT))
        assert len(sent) == 3
        assert "13:08" in sent[2][1]

    asyncio.run(scenario())

    fake.shard_info = api.ShardPushInfo(has_event=False, text="")
    sent.clear()
    service2 = _make_push_service(fake, store, sent)

    async def no_event():
        await service2.set_subscription("group:2", "shard", True)
        await service2.tick(datetime(2027, 1, 1, 6, 0, tzinfo=daily.BJT))

    asyncio.run(no_event())
    assert sent == []


def test_push_announcement_baseline_and_any_content_change(sky_api):
    from astrbot_plugin_sky_free import api, daily

    fake = _FakePushAPI()
    fake.announcement = api.AnnouncementUpdate(
        title="标题一",
        body="正文一",
        fingerprint="fp1",
        today="2027-01-01",
        official_date="2026-12-30",
        text="公告文本一",
    )
    store = _FakePushStore()
    sent: list[tuple[str, str]] = []
    service = _make_push_service(fake, store, sent)

    async def scenario():
        await service.set_subscription("group:1", "announcement", True)
        await service.tick(datetime(2027, 1, 1, 12, 0, tzinfo=daily.BJT))
        assert sent == []
        assert store.state["announcement_seen"]["group:1"] == "fp1"
        fake.announcement = api.AnnouncementUpdate(
            title="标题一",
            body="正文一变化",
            fingerprint="fp2",
            today="2027-01-01",
            official_date="2026-12-30",
            text="公告文本二",
        )
        await service.tick(datetime(2027, 1, 1, 12, 1, tzinfo=daily.BJT))
        assert sent == []
        await service.tick(datetime(2027, 1, 1, 12, 3, tzinfo=daily.BJT))
        assert sent == [("group:1", "公告文本二")]
        await service.tick(datetime(2027, 1, 1, 12, 5, tzinfo=daily.BJT))
        assert len(sent) == 1
        assert fake.calls["announcement"] == 3

    asyncio.run(scenario())


def test_push_admin_commands_are_admin_only_and_session_scoped(
    main_module, monkeypatch
):
    plugin = main_module.SkyFreePlugin(context=object(), config={})

    async def fake_baseline(_origin):
        return True

    monkeypatch.setattr(plugin._push, "set_announcement_baseline", fake_baseline)

    async def scenario():
        member = FakeEvent(admin=False, origin="group:1")
        results = await _collect_command(plugin.enable_daily_push, member)
        assert "仅 AstrBot 管理员" in results[0].value
        assert (await plugin._push.status("group:1"))["daily"] is False

        admin = FakeEvent(admin=True, origin="group:1")
        results = await _collect_command(plugin.enable_daily_push, admin)
        assert "开启" in results[0].value
        assert (await plugin._push.status("group:1"))["daily"] is True
        assert (await plugin._push.status("group:2"))["daily"] is False

        results = await _collect_command(plugin.push_status, admin)
        status_text = results[0].value
        assert "光遇推送状态" in status_text
        assert "每日任务推送：开启" in status_text
        assert "老奶奶干饭提醒：关闭" in status_text
        assert "献祭刷新提醒：关闭" in status_text
        assert "碎石提醒：关闭" in status_text
        assert "公告推送：关闭" in status_text

        results = await _collect_command(plugin.enable_announcement_push, admin)
        assert "开启" in results[0].value
        results = await _collect_command(plugin.push_status, admin)
        assert "公告推送：开启" in results[0].value

        results = await _collect_command(plugin.disable_daily_push, admin)
        assert "关闭" in results[0].value
        assert (await plugin._push.status("group:1"))["daily"] is False

        private = FakeEvent(admin=True, origin="private:1")
        results = await _collect_command(plugin.enable_grandma_push, private)
        assert "开启" in results[0].value
        assert (await plugin._push.status("private:1"))["grandma"] is True
        assert (await plugin._push.status("group:1"))["grandma"] is False

    asyncio.run(scenario())


def test_announcement_dates_and_fingerprint(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api

    today = datetime(2027, 1, 1, 12, 0, tzinfo=api.BJT)
    assert api.parse_notice_date(
        "12月30日版本更新公告", today
    ) == datetime(2026, 12, 30, tzinfo=api.BJT).date()
    assert api.parse_notice_date(
        "1月9日版本更新公告", today
    ) == datetime(2027, 1, 9, tzinfo=api.BJT).date()
    assert api.parse_notice_date(
        "2026年12月30日版本更新公告", today
    ) == datetime(2026, 12, 30, tzinfo=api.BJT).date()

    first = {"Title": "12月30日版本更新公告", "NeteaseMessage": "正文"}
    second = {"Title": "12月30日版本更新公告", "NeteaseMessage": "正文变化"}
    title_changed = {"Title": "12月31日版本更新公告", "NeteaseMessage": "正文"}
    assert api.notice_fingerprint(first) != api.notice_fingerprint(second)
    assert api.notice_fingerprint(first) != api.notice_fingerprint(title_changed)

    text = api.render_notice(
        first,
        "正式服",
        today="2027-01-01",
        official_date="2026-12-30",
    )
    assert "今日日期：2027-01-01" in text
    assert "官方公告日期：2026-12-30" in text

    client = api.SkyAPI("", cache_ttl=0)

    async def fake_version(_today):
        return api.parse_notice_date("12月29日", _today)

    monkeypatch.setattr(client, "_version_notice_date", fake_version)
    current, official = asyncio.run(
        client.announcement_dates(
            {"Title": "版本更新", "NeteaseMessage": "正文"}, today
        )
    )
    assert current == "2027-01-01"
    assert official == "2026-12-29"


def test_announcement_query_shows_both_dates(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api

    monkeypatch.setattr(
        api, "now_bjt", lambda: datetime(2027, 1, 1, 12, 0, tzinfo=api.BJT)
    )
    client = api.SkyAPI("", cache_ttl=0)

    async def fake_notice(channel="live"):
        assert channel == "live"
        return {
            "Title": "12月30日版本更新公告",
            "NeteaseMessage": "正文",
        }

    monkeypatch.setattr(client, "fetch_notice", fake_notice)
    result = asyncio.run(
        client.call(api.resolve_endpoint("公告"))
    )
    assert "今日日期：2027-01-01" in result.text
    assert "官方公告日期：2026-12-30" in result.text


def test_cache_key_includes_query_argument(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api

    client = api.SkyAPI("", cache_ttl=60)
    calls: list[tuple[str, str]] = []

    async def fake_call(endpoint, arg):
        calls.append((endpoint.id, arg))
        return api.APIResult(text=arg)

    monkeypatch.setattr(client, "_call_endpoint", fake_call)
    xjr = api.resolve_endpoint("小金人")
    assert asyncio.run(client.call(xjr, "晨岛")).text == "晨岛"
    assert asyncio.run(client.call(xjr, "云野")).text == "云野"
    gycs = api.resolve_endpoint("光翼查询")
    assert asyncio.run(client.call(gycs, "id-one")).text == "id-one"
    assert asyncio.run(client.call(gycs, "id-two")).text == "id-two"
    assert len(calls) == 4


def test_qmkjcm_text_preserves_newlines_and_avoids_repr(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api

    client = api.SkyAPI("", cache_ttl=0)
    payload = {
        "code": 200,
        "date": api.today_bjt(),
        "status": "normal",
        "text": "晨岛：蜡烛\n云野：蜡烛",
        "image": None,
    }

    async def fake_json(url, *, params=None, headers=None):
        return payload

    monkeypatch.setattr(client, "_request_json", fake_json)
    endpoint = api.resolve_endpoint("每日代币")
    result = asyncio.run(client.call(endpoint))
    assert "晨岛：蜡烛\n云野：蜡烛" in result.text
    assert "['" not in result.text

    payload["text"] = ["第一行", "第二行"]
    result = asyncio.run(client.call(endpoint))
    assert "第一行" in result.text and "第二行" in result.text
    assert "['" not in result.text


def test_invalid_spirit_dates_do_not_crash_parsing(sky_api):
    from astrbot_plugin_sky_free import daily

    announced = datetime(2026, 1, 10, 12, 0, tzinfo=daily.BJT)
    assert daily.parse_spirit_window("复刻先祖 2月29日~3月2日", announced) is None
    assert daily.parse_spirit_window("复刻先祖 2月30日~3月2日", announced) is None
    assert daily._beijing(10**30) is None
    assert daily._safe_datetime(2026, 2, 29, 6, 0) is None


def test_parse_shard_times_prefers_ranges(sky_api):
    from astrbot_plugin_sky_free import daily

    text = "落石时间：07:08-08:00、13:08~14:00、19:08至20:00"
    assert daily.parse_shard_times(text) == ["07:08", "13:08", "19:08"]
    assert daily.parse_shard_times("落石时间：7:08、25:00") == ["07:08"]
    assert daily.parse_shard_times("今日无落石") == []


def test_timeout_and_keyless_error_messages(sky_api):
    from astrbot_plugin_sky_free import api

    assert asyncio.TimeoutError in api._TIMEOUT_EXCEPTIONS

    client = api.SkyAPI("", cache_ttl=0)
    with pytest.raises(api.SkyError) as keyless:
        client._raise_api_error({"code": 403}, keyed=False)
    assert "t1qq_key" not in str(keyless.value)
    with pytest.raises(api.SkyError) as missing:
        client._raise_api_error({})
    assert "code None" not in str(missing.value)


def test_spirit_image_budget_stops_fetching(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api

    client = api.SkyAPI("", cache_ttl=0)
    calls: list[str] = []

    async def fake_fetch(url, **kwargs):
        calls.append(url)
        raise api.SkyError("fail")

    monkeypatch.setattr(client, "_fetch_image", fake_fetch)
    result = asyncio.run(
        client._fetch_spirit_images(
            ["https://example.invalid/a.jpg"], budget_seconds=0
        )
    )
    assert result == []
    assert calls == []


def test_push_announcement_explicit_baseline_prevents_immediate_push(sky_api):
    from astrbot_plugin_sky_free import api, daily

    fake = _FakePushAPI()
    fake.announcement = api.AnnouncementUpdate(
        title="标题",
        body="正文",
        fingerprint="base",
        today="2027-01-01",
        official_date="2026-12-30",
        text="公告文本",
    )
    store = _FakePushStore()
    sent: list[tuple[str, str]] = []
    service = _make_push_service(fake, store, sent)

    async def scenario():
        await service.set_subscription("group:1", "announcement", True)
        assert await service.set_announcement_baseline("group:1") is True
        assert store.state["announcement_seen"]["group:1"] == "base"
        await service.tick(datetime(2027, 1, 1, 12, 0, tzinfo=daily.BJT))
        assert sent == []

    asyncio.run(scenario())


def test_readme_documents_push_commands(sky_api):
    from astrbot_plugin_sky_free import api

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    help_text = api.help_text()
    commands = (
        "/开启每日任务推送",
        "/关闭每日任务推送",
        "/开启老奶奶干饭提醒",
        "/关闭老奶奶干饭提醒",
        "/开启献祭刷新提醒",
        "/关闭献祭刷新提醒",
        "/开启碎石提醒",
        "/关闭碎石提醒",
        "/开启公告推送",
        "/关闭公告推送",
        "/光遇推送状态",
    )
    for command in commands:
        assert command in readme, command
        assert command in help_text, command


def test_plugin_initialize_and_terminate(main_module):
    plugin = main_module.SkyFreePlugin(context=object(), config={})

    async def scenario():
        await plugin.initialize()
        await plugin.terminate()

    asyncio.run(scenario())


def test_request_timeout_is_converted_to_user_message(sky_api, monkeypatch):
    from astrbot_plugin_sky_free import api

    client = api.SkyAPI("", cache_ttl=0)

    class TimeoutContext:
        async def __aenter__(self):
            raise asyncio.TimeoutError()  # noqa: UP041 - 模拟 Python 3.10 超时异常

        async def __aexit__(self, exc_type, exc, tb):
            return False

    class FakeSession:
        def get(self, *args, **kwargs):
            return TimeoutContext()

    monkeypatch.setattr(client, "_get_session", lambda: FakeSession())
    with pytest.raises(api.SkyError) as excinfo:
        asyncio.run(
            client._request_raw("https://example.invalid", limit=100)
        )
    assert "请求超时" in str(excinfo.value)
