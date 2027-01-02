"""
榜单订阅助手 - 自动化测试套件
覆盖：手动刷新、定时配置、跨榜去重、电影/剧集隔离、BangumiTV API 缓存/待确认、RSS 失败容错、敏感信息脱敏、历史截断与通知生成。
"""

import asyncio
import copy
from datetime import date
import os
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ROOT = ROOT / "plugins.v3"
sys.path.insert(0, str(PLUGIN_ROOT))

# 仅在本地脱离 MoviePilot 容器运行单元测试时注入轻量级宿主模块桩，生产环境自动使用真实 MoviePilot V3 SDK
if "app" not in sys.modules:
    for mod_name in (
        "apscheduler",
        "apscheduler.triggers",
        "apscheduler.triggers.cron",
        "app",
        "app.chain",
        "app.chain.media",
        "app.chain.subscribe",
        "app.schemas",
        "app.schemas.types",
        "app.sdk",
        "app.sdk.config",
        "app.sdk.logging",
        "app.sdk.media",
        "app.sdk.network",
        "app.sdk.plugin",
    ):
        sys.modules[mod_name] = types.ModuleType(mod_name)

    class _DummyCronTrigger:
        @staticmethod
        def from_crontab(expr):
            return f"cron({expr})"

    sys.modules["apscheduler.triggers.cron"].CronTrigger = _DummyCronTrigger
    sys.modules["app.chain.media"].MediaChain = object
    sys.modules["app.chain.subscribe"].SubscribeChain = object
    sys.modules["app.schemas.types"].MediaSource = types.SimpleNamespace(TMDB="themoviedb", Douban="douban", Bangumi="bangumi")
    sys.modules["app.schemas.types"].MediaType = types.SimpleNamespace(MOVIE="电影", TV="电视剧")
    sys.modules["app.schemas.types"].MessageType = types.SimpleNamespace(Subscribe="Subscribe")
    sys.modules["app.sdk.config"].settings = types.SimpleNamespace(PROXY=None, SUPERUSER="admin")
    sys.modules["app.sdk.logging"].logger = types.SimpleNamespace(info=lambda *a: None, warning=lambda *a: None, error=lambda *a: None)
    sys.modules["app.sdk.media"].MetaInfo = lambda title="": types.SimpleNamespace(title=title)
    class _DummyRequestUtils:
        def __init__(self, *args, **kwargs):
            pass

    sys.modules["app.sdk.network"].RequestUtils = _DummyRequestUtils

    class _DummyPluginBase:
        def __init__(self):
            self._store = {}
        def get_data(self, key=None, plugin_id=None):
            return self._store.get(key)
        def save_data(self, key, value, plugin_id=None):
            self._store[key] = value
        def post_message(self, **kwargs):
            self._last_message = kwargs

    sys.modules["app.sdk.plugin"]._PluginBase = _DummyPluginBase

from rankingsubscribe import (  # noqa: E402
    RankingSubscribe,
    _MoviePilotV3Bridge,
    _candidate_season_episode_group_ids,
    _has_season_episodes,
)
from rankingsubscribe.bangumi_client import BangumiClient  # noqa: E402
from rankingsubscribe.models import (  # noqa: E402
    FeedConfig,
    RankingItem,
    extract_season_from_text,
    mask_url,
    normalize_title,
    sanitize_log_text,
)
from rankingsubscribe.rss_parser import parse_rss_xml  # noqa: E402
from rankingsubscribe.service import (  # noqa: E402
    RankingSyncService,
    add_blacklist_rule_text,
    append_history,
    build_blacklist_rule_from_payload,
    build_effective_feeds,
    build_notification_payload,
    evaluate_movie_release_gate,
    format_summary_notification,
    match_blacklist_item,
    parse_blacklist_rules,
    parse_tmdb_release_dates,
    prune_recognize_fail_cache,
    prune_release_cache,
    remove_blacklist_rules_text,
)
from rankingsubscribe.ui import build_form, get_default_config  # noqa: E402


class FakeResponse:
    def __init__(self, status_code=200, text="", json_data=None):
        self.status_code = status_code
        self.text = text
        self._json = json_data

    def json(self):
        return self._json


class FakeMediaBridge:
    """模拟 MoviePilot V3 媒体识别与订阅行为"""

    def __init__(self, existing_keys=None, fail_titles=None):
        self.existing_keys = set(existing_keys or [])
        self.fail_titles = set(fail_titles or [])
        self.created = []

    def recognize(self, item: RankingItem):
        # 模拟沙丘2（不管来自 TMDB 693134 还是豆瓣 35295960，都统一识别到同一个 TMDB ID）
        if item.tmdb_id == "693134" or item.douban_id == "35295960":
            return {
                "tmdb_id": "693134",
                "imdb_id": "tt15239678",
                "douban_id": "35295960",
                "title": "沙丘2",
                "original_title": "Dune: Part Two",
                "year": "2024",
                "media_type": "movie",
                "poster": "https://image.tmdb.org/t/p/w500/8b8R8l88Qje9dn9OE8PY05Nxl1X.jpg",
                "vote_average": 8.2,
                "vote_count": 5600,
                "mp_detail_path": "/media?mediaid=tmdb:693134&type=电影",
                "confident": True,
            }
        if item.douban_id == "34780991":
            return {
                "tmdb_id": "980477",
                "douban_id": "34780991",
                "title": "哪吒之魔童闹海",
                "original_title": "哪吒之魔童闹海",
                "year": "2025",
                "media_type": "movie",
                "vote_average": 8.0,
                "vote_count": 1200,
                "mp_detail_path": "/media?mediaid=tmdb:980477&type=电影",
                "confident": True,
            }
        if item.tmdb_id == "96102":
            return {
                "tmdb_id": "96102",
                "title": "庆余年",
                "original_title": "庆余年",
                "year": "2024",
                "media_type": "tv",
                "season": 2,
                "airing_status": "airing",
                "vote_average": 8.1,
                "vote_count": 320,
                "mp_detail_path": "/media?mediaid=tmdb:96102&type=电视剧",
                "confident": True,
            }
        if item.tmdb_id == "209867" or item.bangumi_id == "400602":
            return {
                "tmdb_id": "209867",
                "bangumi_id": "400602",
                "title": "葬送的芙莉莲",
                "original_title": "葬送のフリーレン",
                "year": "2023",
                "media_type": "tv",
                "season": 1,
                "airing_status": "ended",
                "vote_average": 8.8,
                "vote_count": 950,
                "mp_detail_path": "/media?mediaid=tmdb:209867&type=电视剧",
                "confident": True,
            }
        if item.bangumi_id == "999888":
            # 模拟 Bangumi 低置信度条目 -> 应进入待确认列表
            return {
                "tmdb_id": None,
                "bangumi_id": None,
                "title": item.title,
                "year": item.year,
                "media_type": "tv",
                "confident": False,
            }
        if item.bangumi_id == "555666":
            # 模拟动画电影 -> 应识别为 movie
            return {
                "tmdb_id": "555666",
                "bangumi_id": "555666",
                "title": "剧场版 测试动画电影",
                "year": "2026",
                "media_type": "movie",
                "confident": True,
            }
        return None

    def subscribe_exists(self, recognized, item):
        key = f"{recognized.get('media_type')}:{recognized.get('tmdb_id')}:{recognized.get('season') or ''}"
        return key in self.existing_keys

    def add_subscribe(self, recognized, item):
        if item.title in self.fail_titles:
            return False, "模拟订阅接口返回错误"
        key = f"{recognized.get('media_type')}:{recognized.get('tmdb_id')}:{recognized.get('season') or ''}"
        self.existing_keys.add(key)
        self.created.append(key)
        return True, "新增订阅成功"


class TestRankingSubscribe(unittest.TestCase):
    def setUp(self):
        self.tmdb_movie_xml = (ROOT / "examples" / "sample_tmdb_movie.xml").read_text(encoding="utf-8")
        self.tmdb_tv_xml = (ROOT / "examples" / "sample_tmdb_tv.xml").read_text(encoding="utf-8")
        self.douban_movie_xml = (ROOT / "examples" / "sample_douban_movie.xml").read_text(encoding="utf-8")

    def test_01_mask_url_and_log_sanitization(self):
        raw = "https://worker.example.com/movie?token=secret123&api_key=abc999&limit=10"
        masked = mask_url(raw)
        self.assertNotIn("secret123", masked)
        self.assertNotIn("abc999", masked)
        self.assertIn("limit=10", masked)

        log_msg = sanitize_log_text("request failed with token=my_secret_tok password=12345")
        self.assertNotIn("my_secret_tok", log_msg)
        self.assertNotIn("12345", log_msg)

    def test_02_rss_parse_movie_and_tv(self):
        f_movie = FeedConfig(id="m1", name="TMDB电影", section="movie", source="tmdb", media_type="movie", url="https://a.test/movie")
        items, err = parse_rss_xml(self.tmdb_movie_xml, f_movie)
        self.assertEqual(err, "")
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].tmdb_id, "693134")
        self.assertEqual(items[0].year, "2024")
        self.assertEqual(items[0].rating_count, 5600)

        f_tv = FeedConfig(id="t1", name="TMDB剧集", section="tv", source="tmdb", media_type="tv", url="https://a.test/tv")
        tv_items, err2 = parse_rss_xml(self.tmdb_tv_xml, f_tv)
        self.assertEqual(err2, "")
        self.assertEqual(tv_items[0].media_type, "tv")
        self.assertEqual(tv_items[0].season, 2)
        self.assertEqual(tv_items[0].airing_status, "airing")
        self.assertEqual(tv_items[1].season, 1)
        self.assertEqual(tv_items[1].airing_status, "ended")

    def test_03_cross_feed_dedup_and_filtering(self):
        feeds = [
            FeedConfig(id="tmdb_m", name="全球热门电影 Top 10", section="movie", source="tmdb", media_type="movie", url="https://a.test/tmdb_movie", enabled=True, subscribe=True, limit=10),
            FeedConfig(id="douban_m", name="豆瓣热门电影", section="movie", source="douban", media_type="movie", url="https://a.test/douban_movie", enabled=True, subscribe=True, limit=10),
        ]

        def fake_get(url, timeout=15):
            if "tmdb_movie" in url:
                return FakeResponse(200, self.tmdb_movie_xml)
            return FakeResponse(200, self.douban_movie_xml)

        bridge = FakeMediaBridge()
        svc = RankingSyncService(
            config={"min_rating": 6.0, "min_votes": 50},
            bridge=bridge,
            http_get=fake_get,
            http_request=lambda **kw: FakeResponse(200, json_data={}),
        )
        summary = svc.run_feeds(feeds)

        # 沙丘2 在 TMDB 榜订阅 1 次，在豆瓣榜自动去重不重复订阅；哪吒2 在豆瓣榜订阅 1 次；低分测试片被过滤
        self.assertEqual(summary["subscribed_count"], 2)
        self.assertEqual(summary["filtered_count"], 1)
        self.assertEqual(summary["exists_count"], 1)
        self.assertEqual(len(bridge.created), 2)

        # 检查跨榜去重记录了全部来源榜单
        douban_items = summary["feeds"][1]["items"]
        dune_douban = [i for i in douban_items if i["douban_id"] == "35295960"][0]
        self.assertEqual(dune_douban["status"], "subscribed")
        self.assertIn("来自多个榜单", dune_douban["reason"])
        self.assertEqual(len(dune_douban["source_feeds"]), 2)

        # 再次刷新应全部跳过（已存在订阅，不重复创建）
        summary2 = svc.run_feeds(feeds)
        self.assertEqual(summary2["subscribed_count"], 0)
        self.assertGreaterEqual(summary2["exists_count"], 2)

    def test_04_rss_failure_isolation_and_bad_xml(self):
        feeds = [
            FeedConfig(id="bad_500", name="故障榜500", section="movie", source="tmdb", media_type="movie", url="https://a.test/500", enabled=True),
            FeedConfig(id="bad_xml", name="损坏XML榜", section="movie", source="tmdb", media_type="movie", url="https://a.test/badxml", enabled=True),
            FeedConfig(id="good_tv", name="正常剧集榜", section="tv", source="tmdb", media_type="tv", url="https://a.test/tv", enabled=True),
        ]

        def fake_get(url, timeout=15):
            if url.endswith("/500"):
                return FakeResponse(503, "Service Unavailable")
            if url.endswith("/badxml"):
                return FakeResponse(200, "<rss><broken")
            return FakeResponse(200, self.tmdb_tv_xml)

        bridge = FakeMediaBridge()
        svc = RankingSyncService(
            config={},
            bridge=bridge,
            http_get=fake_get,
            http_request=lambda **kw: FakeResponse(200, json_data={}),
        )
        summary = svc.run_feeds(feeds)
        # 2 个坏榜失败，但第 3 个好榜继续执行并成功订阅 2 部剧集
        self.assertEqual(summary["feeds"][0]["error"], "RSS 返回非 200 状态码（HTTP 503）")
        self.assertIn("XML 解析失败", summary["feeds"][1]["error"])
        self.assertEqual(summary["feeds"][2]["subscribed_count"], 2)
        self.assertIn("tv:96102:2", bridge.created)
        self.assertIn("tv:209867:1", bridge.created)

    def test_05_bangumi_api_cache_and_pending_confirm(self):
        call_count = {"n": 0}

        def fake_req(method, url, headers=None, params=None, json=None, timeout=15):
            call_count["n"] += 1
            if url.endswith("/calendar"):
                return FakeResponse(
                    200,
                    json_data=[
                        {
                            "weekday": {"id": 1},
                            "items": [
                                {
                                    "id": 400602,
                                    "name": "葬送のフリーレン",
                                    "name_cn": "葬送的芙莉莲",
                                    "air_date": "2023-09-29",
                                    "rating": {"score": 8.7, "total": 12000, "rank": 5},
                                    "images": {"large": "https://lain.bgm.tv/pic/cover/l/frieren.jpg"},
                                }
                            ],
                        }
                    ],
                )
            return FakeResponse(
                200,
                json_data={
                    "data": [
                        {
                            "id": 999888,
                            "name": "謎の新作アニメ",
                            "name_cn": "神秘冷门新番",
                            "date": "2026-10-01",
                            "rating": {"score": 7.5, "total": 300},
                            "images": {"large": "https://lain.bgm.tv/pic/cover/l/mystery.jpg"},
                        },
                        {
                            "id": 555666,
                            "name": "劇場版 テスト",
                            "name_cn": "剧场版 测试动画电影",
                            "platform": "剧场版",
                            "date": "2026-11-01",
                            "rating": {"score": 8.1, "total": 500},
                            "images": {"large": "https://lain.bgm.tv/pic/cover/l/movie.jpg"},
                        },
                    ]
                },
            )

        feeds = [
            FeedConfig(id="bgm_cal", name="BangumiTV 每日放送", section="bangumi", source="bangumi", media_type="tv", bgm_kind="calendar", enabled=True, subscribe=True, limit=5),
            FeedConfig(id="bgm_sea", name="BangumiTV 当前季度番剧", section="bangumi", source="bangumi", media_type="tv", bgm_kind="season", enabled=True, subscribe=True, limit=5),
        ]
        bridge = FakeMediaBridge()
        svc = RankingSyncService(
            config={"bgm_access_token": "bgm_secret_token_xyz"},
            bridge=bridge,
            http_get=lambda url, timeout=15: FakeResponse(200, ""),
            http_request=fake_req,
        )
        summary = svc.run_feeds(feeds)
        # 400602(tv) + 555666(movie) 成功订阅；999888 置信度不足进入待确认池
        self.assertEqual(summary["subscribed_count"], 2)
        self.assertEqual(summary["pending_confirm_count"], 1)
        self.assertIn("tv:209867:1", bridge.created)
        self.assertIn("movie:555666:", bridge.created)
        self.assertEqual(len(summary["pending_confirm"]), 1)

        # 验证缓存命中（同样参数再拉不会新增 HTTP 请求）
        before = call_count["n"]
        svc.bgm_client.fetch_feed(feeds[0])
        self.assertEqual(call_count["n"], before)

    def test_06_history_cap_notification_and_ui_builders(self):
        _, defaults = build_form()
        feeds = build_effective_feeds(defaults)
        self.assertGreaterEqual(len(feeds), 40)

        history = []
        for i in range(35):
            history = append_history(history, {"started_at": f"2026-12-24 08:{i:02d}:00", "feed_count": 3})
        self.assertEqual(len(history), 30)

        fake_summary = {
            "started_at": "2026-12-24 08:00:00",
            "finished_at": "2026-12-24 08:00:05",
            "feed_count": 2,
            "subscribed_count": 3,
            "exists_count": 5,
            "filtered_count": 1,
            "pending_confirm_count": 1,
            "failed_count": 1,
            "feeds": [
                {"feed_id": "tmdb_movie_global", "feed_name": "全球热门电影 Top 10", "subscribed_count": 2, "exists_count": 3, "failed_count": 1, "pending_confirm_count": 0, "items": []},
                {"feed_id": "douban_movie_hot", "feed_name": "豆瓣热门电影", "subscribed_count": 1, "exists_count": 2, "failed_count": 0, "pending_confirm_count": 0, "items": []},
            ],
        }
        ntitle, ntext = format_summary_notification(fake_summary)
        self.assertIn("榜单订阅助手", ntitle)
        self.assertIn("新增 3 部", ntext)
        self.assertIn("失败项目", ntext)

        cfg_defaults = get_default_config()
        self.assertIn("worker_base_url", cfg_defaults)
        self.assertIn("worker_rss_token", cfg_defaults)
        self.assertFalse(cfg_defaults["auto_subscribe"])

    def test_07_plugin_lifecycle_cron_and_api(self):
        plugin = RankingSubscribe()
        plugin.init_plugin({"enabled": True, "schedule_enabled": True, "cron": "0 8 * * *", "notify": True})
        self.assertTrue(plugin.get_state())
        self.assertEqual(plugin.auth_level, 1)

        services = plugin.get_service()
        self.assertEqual(len(services), 1)
        self.assertEqual(services[0]["id"], "RankingSubscribe")

        apis = plugin.get_api()
        api_paths = {a["path"] for a in apis}
        for expected in (
            "/state",
            "/presets",
            "/subscribe_item",
            "/refresh_all",
            "/refresh_section",
            "/refresh_feed",
            "/retry_failed",
            "/confirm_pending",
            "/dismiss_pending",
            "/clear_history",
        ):
            self.assertIn(expected, api_paths)
        for api in apis:
            self.assertEqual(api.get("auth"), "bear")

        mode, assets_path = plugin.get_render_mode()
        self.assertEqual(mode, "vue")
        self.assertTrue(assets_path.startswith("dist/assets/r"), f"expected hashed path, got {assets_path}")
        nav = plugin.get_sidebar_nav()
        self.assertEqual(len(nav), 1)
        self.assertEqual(nav[0]["section"], "discovery")

        form, defaults = plugin.get_form()
        self.assertIsNone(form)
        self.assertEqual(defaults["cron"], "0 8 * * *")
        self.assertEqual(defaults["worker_rss_token"], "")

        state_resp = asyncio.run(plugin.api_state())
        self.assertTrue(state_resp["success"])
        self.assertIn("sections", state_resp["data"])

        from rankingsubscribe.service import build_worker_url
        built = build_worker_url("https://demo.workers.dev", "/movie?release=global", limit=10, rss_token="secret_tok_99")
        self.assertTrue(built.endswith("token=secret_tok_99"))
        self.assertNotIn("secret_tok_99", mask_url(built))

        self.assertIsNone(plugin.get_page())

    def test_08_manifest_consistency_and_hashed_federation(self):
        import json as _json
        repo_root = Path(__file__).resolve().parent.parent
        manifest_path = repo_root / "package.v3.json"
        doc = _json.loads(manifest_path.read_text(encoding="utf-8"))
        meta = doc["RankingSubscribe"]
        self.assertEqual(meta["version"], RankingSubscribe.plugin_version)
        self.assertEqual(meta["icon"], RankingSubscribe.plugin_icon)
        self.assertEqual(meta["system_version"], ">=3.0.0")
        self.assertTrue(meta["v3"])

        mode, rel_path = RankingSubscribe.get_render_mode()
        self.assertEqual(mode, "vue")
        remote_entry = repo_root / "plugins.v3" / "rankingsubscribe" / rel_path / "remoteEntry.js"
        self.assertTrue(remote_entry.is_file(), f"missing {remote_entry}")
        # 确认已剔除 240KB 冗余 Vuetify 样式，精简后体积远小于 80KB
        self.assertLess(remote_entry.stat().st_size, 80_000)
        entry_text = remote_entry.read_text(encoding="utf-8")
        self.assertNotIn(".bg-red-lighten-5", entry_text)

    def test_09_separate_library_vs_subscribe_status(self):
        class SplitBridge(FakeMediaBridge):
            def recognize(self, item):
                return {
                    "tmdb_id": item.tmdb_id,
                    "title": item.title,
                    "year": item.year or "2026",
                    "media_type": item.media_type,
                    "confident": True,
                }

            def media_library_exists(self, recognized):
                return recognized.get("tmdb_id") == "111"

            def subscribe_exists(self, recognized, item):
                return recognized.get("tmdb_id") == "222"

        bridge = SplitBridge()
        service = RankingSyncService(
            config={"worker_base_url": "https://demo.workers.dev", "auto_subscribe": True},
            bridge=bridge,
            http_get=lambda url, timeout=15: FakeResponse(
                200,
                """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Test</title>
<item><title>已入库电影 (2026)</title><link>https://www.themoviedb.org/movie/111</link><guid>tmdb-movie-111</guid><description>TMDB 8.0</description></item>
<item><title>仅订阅电影 (2026)</title><link>https://www.themoviedb.org/movie/222</link><guid>tmdb-movie-222</guid><description>TMDB 7.9</description></item>
</channel></rss>""",
            ),
            http_request=lambda *a, **kw: FakeResponse(200, json_data={}),
        )
        feed = FeedConfig(
            id="t1",
            name="测试电影",
            section="movie",
            source="tmdb",
            media_type="movie",
            url="https://demo.workers.dev/movie?limit=5",
            enabled=True,
            subscribe=True,
        )
        summary = service.run_feeds([feed])
        items = {it["title"]: it for it in summary["feeds"][0]["items"]}
        self.assertEqual(items["已入库电影"]["status"], "exists")
        self.assertEqual(items["仅订阅电影"]["status"], "subscribed")
        self.assertEqual(bridge.created, [])

    def test_10_no_resubscribe_after_cancel(self):
        class CancelBridge(FakeMediaBridge):
            def recognize(self, item):
                return {
                    "tmdb_id": item.tmdb_id,
                    "title": item.title,
                    "year": item.year or "2026",
                    "media_type": item.media_type,
                    "season": item.season,
                    "confident": True,
                }

            def media_library_exists(self, recognized):
                return False

            def subscribe_exists(self, recognized, item):
                return False

        bridge = CancelBridge()
        rss_s2 = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>TV</title>
<item><title>家族计划 S02 (2024)</title><link>https://www.themoviedb.org/tv/236356</link><guid>tmdb-tv-236356</guid><description>TMDB 7.5</description></item>
</channel></rss>"""
        rss_s3 = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>TV</title>
<item><title>家族计划 S03 (2024)</title><link>https://www.themoviedb.org/tv/236356</link><guid>tmdb-tv-236356</guid><description>TMDB 7.8</description></item>
</channel></rss>"""
        feed = FeedConfig(
            id="tv_kr",
            name="韩剧",
            section="tv",
            source="tmdb",
            media_type="tv",
            url="https://demo.workers.dev/tv?origin=KR&season=1&limit=5",
            enabled=True,
            subscribe=True,
        )
        svc1 = RankingSyncService(
            config={"worker_base_url": "https://demo.workers.dev", "auto_subscribe": True},
            bridge=bridge,
            http_get=lambda url, timeout=15: FakeResponse(200, rss_s2),
            http_request=lambda *a, **kw: FakeResponse(200, json_data={}),
        )
        # 1. 首次自动订阅 S02 成功
        s1 = svc1.run_feeds([feed], previously_subscribed_keys=[])
        self.assertEqual(len(bridge.created), 1)
        saved_keys = s1["newly_subscribed_keys"]
        self.assertTrue(any(k.endswith(":s2") for k in saved_keys))

        # 2. 用户在 MP 取消订阅 S02 后再次刷新：命中历史键，不再自动回订
        s2 = svc1.run_feeds([feed], previously_subscribed_keys=saved_keys)
        self.assertEqual(len(bridge.created), 1)
        self.assertEqual(s2["feeds"][0]["items"][0]["status"], "skipped")

        # 3. 后续出 S03 新季：不受 S02 取消影响，正常自动订阅
        svc3 = RankingSyncService(
            config={"worker_base_url": "https://demo.workers.dev", "auto_subscribe": True},
            bridge=bridge,
            http_get=lambda url, timeout=15: FakeResponse(200, rss_s3),
            http_request=lambda *a, **kw: FakeResponse(200, json_data={}),
        )
        s3 = svc3.run_feeds([feed], previously_subscribed_keys=saved_keys)
        self.assertEqual(len(bridge.created), 2)
        self.assertEqual(s3["feeds"][0]["items"][0]["status"], "subscribed")

    def test_11_duplicate_inherits_poster_and_rich_notification(self):
        class PosterBridge(FakeMediaBridge):
            def recognize(self, item):
                if "龙餐馆" in item.title:
                    return {
                        "tmdb_id": "900101",
                        "title": "欢迎来龙餐馆",
                        "year": "2026",
                        "media_type": "movie",
                        "poster": "https://image.tmdb.org/t/p/w500/dragon.jpg",
                        "mp_detail_path": "/media?mediaid=tmdb:900101&type=电影",
                        "confident": True,
                    }
                return {
                    "tmdb_id": "900202",
                    "title": item.title,
                    "year": "2026",
                    "media_type": "movie",
                    "poster": "https://image.tmdb.org/t/p/w500/new_movie.jpg",
                    "mp_detail_path": "/media?mediaid=tmdb:900202&type=电影",
                    "confident": True,
                }

            def media_library_exists(self, recognized):
                return recognized.get("tmdb_id") == "900101"

            def subscribe_exists(self, recognized, item):
                return False

        rss_tmdb = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>华语热门电影</title>
<item><title>欢迎来龙餐馆 (2026)</title><link>https://www.themoviedb.org/movie/900101</link><guid>tmdb-movie-900101</guid><description>TMDB 8.7</description></item>
<item><title>新上映大片 (2026)</title><link>https://www.themoviedb.org/movie/900202</link><guid>tmdb-movie-900202</guid><description>TMDB 8.1</description></item>
</channel></rss>"""
        rss_douban = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>豆瓣国产热门电影</title>
<item><title>欢迎来龙餐馆 (2026)</title><link>https://movie.douban.com/subject/36999999/</link><guid>douban-36999999</guid><description>豆瓣 8.7</description></item>
</channel></rss>"""

        f_tmdb = FeedConfig(
            id="tmdb_cn",
            name="华语热门电影",
            section="movie",
            source="tmdb",
            media_type="movie",
            url="https://demo.workers.dev/movie?origin=CN&limit=5",
            enabled=True,
            subscribe=True,
        )
        f_douban = FeedConfig(
            id="db_cn",
            name="豆瓣国产热门电影",
            section="movie",
            source="douban",
            media_type="movie",
            url="https://demo.workers.dev/douban/movie/cn?limit=5",
            enabled=True,
            subscribe=True,
        )

        def fake_get(url, timeout=15):
            if "douban/movie" in url:
                return FakeResponse(200, rss_douban)
            if "rexxar" in url:
                return FakeResponse(403, "")
            return FakeResponse(200, rss_tmdb)

        svc = RankingSyncService(
            config={"worker_base_url": "https://demo.workers.dev", "auto_subscribe": True},
            bridge=PosterBridge(),
            http_get=fake_get,
            http_request=lambda *a, **kw: FakeResponse(200, json_data={}),
        )
        summary = svc.run_feeds([f_tmdb, f_douban])

        # 1. 豆瓣「多榜」条目必须继承 TMDB 条目的海报、tmdb_id 与详情链接
        douban_item = summary["feeds"][1]["items"][0]
        self.assertEqual(douban_item["title"], "欢迎来龙餐馆")
        self.assertEqual(douban_item["status"], "exists")
        self.assertEqual(douban_item["poster"], "https://image.tmdb.org/t/p/w500/dragon.jpg")
        self.assertEqual(douban_item["tmdb_id"], "900101")
        self.assertIn("tmdb:900101", douban_item["mp_detail_path"])
        self.assertGreaterEqual(len(douban_item["source_feeds"]), 2)

        # 2. 富通知载荷：只把真正本次新增的《新上映大片》列入新增清单，且不附带图片防止渠道降级吐链接
        payload = build_notification_payload(summary)
        self.assertIsNone(payload["image"])
        self.assertEqual(payload["template_vars"]["subscribed_count"], 1)
        self.assertEqual(payload["template_vars"]["subscribed_titles"], ["新上映大片"])
        self.assertIn("《新上映大片》", payload["text"])
        self.assertNotIn("《欢迎来龙餐馆》", payload["text"])
        block_titles = [b["title"] for b in payload["blocks"]]
        self.assertTrue(any("本次新增订阅" in t for t in block_titles))
        self.assertTrue(any("榜单明细" in t for t in block_titles))

    def test_12_permissions_api_and_movie_release_gate(self):
        # 1. /permissions 路由注册与返回值校验（修复发现页 404 Not Found 弹窗）
        plugin = RankingSubscribe()
        plugin.init_plugin({"enabled": True})
        built_svc = plugin._build_service()
        self.assertEqual(built_svc.bridge._username, plugin.plugin_name)
        api_paths = {entry["path"]: entry for entry in plugin.get_api()}
        self.assertIn("/permissions", api_paths)
        self.assertEqual(api_paths["/permissions"]["methods"], ["GET"])
        perm_admin = plugin.api_permissions(current_user=types.SimpleNamespace(is_superuser=True))
        self.assertTrue(perm_admin["success"])
        self.assertTrue(perm_admin["data"]["can_manage"])
        # fail-closed：未传入有效用户或非管理员一律返回 can_manage=False
        perm_anon = plugin.api_permissions()
        self.assertTrue(perm_anon["success"])
        self.assertFalse(perm_anon["data"]["can_manage"])

        # 默认配置：防空挂开关默认关闭，不影响既有用户行为
        defaults = get_default_config()
        self.assertFalse(defaults["movie_wait_home_release"])
        self.assertEqual(defaults["movie_release_lead_days"], 3)
        self.assertEqual(defaults["movie_release_fallback_days"], 45)

        # 2. TMDB release_dates 解析（取全球最早的数字 type=4 / 实体 type=5 / 院线 type=3,2）
        parsed = parse_tmdb_release_dates(
            {
                "id": 1001,
                "results": [
                    {
                        "iso_3166_1": "US",
                        "release_dates": [
                            {"type": 3, "release_date": "2026-04-01T00:00:00.000Z"},
                            {"type": 4, "release_date": "2026-05-15T00:00:00.000Z"},
                            {"type": 5, "release_date": "2026-06-10T00:00:00.000Z"},
                        ],
                    },
                    {
                        "iso_3166_1": "GB",
                        "release_dates": [
                            {"type": 4, "release_date": "2026-05-10T00:00:00.000Z"},
                            {"type": 1, "release_date": "2026-02-01T00:00:00.000Z"},
                        ],
                    },
                ],
            }
        )
        self.assertEqual(parsed["digital_release_date"], "2026-05-10")
        self.assertEqual(parsed["physical_release_date"], "2026-06-10")
        self.assertEqual(parsed["theatrical_release_date"], "2026-04-01")
        self.assertEqual(parsed["home_release_date"], "2026-05-10")
        self.assertEqual(parsed["home_release_type"], "digital")

        # 实体早于数字时取 physical
        parsed_phy = parse_tmdb_release_dates(
            {
                "results": [
                    {
                        "iso_3166_1": "JP",
                        "release_dates": [
                            {"type": 5, "release_date": "2026-07-01T00:00:00.000Z"},
                            {"type": 4, "release_date": "2026-07-20T00:00:00.000Z"},
                        ],
                    }
                ]
            }
        )
        self.assertEqual(parsed_phy["home_release_date"], "2026-07-01")
        self.assertEqual(parsed_phy["home_release_type"], "physical")

        # 3. 门控逻辑单元测试（提前天数、国产片院线兜底、兜底=0、未知日期 fail-open、剧集不拦截）
        movie_digital = RankingItem(
            title="数字大片",
            media_type="movie",
            home_release_date="2026-05-10",
            home_release_type="digital",
        )
        ok_early, reason_early = evaluate_movie_release_gate(
            movie_digital, today=date(2026, 5, 5), lead_days=3, fallback_days=45
        )
        self.assertFalse(ok_early)
        self.assertIn("2026-05-10", reason_early)
        self.assertIn("2026-05-07", reason_early)

        ok_lead, _ = evaluate_movie_release_gate(
            movie_digital, today=date(2026, 5, 7), lead_days=3, fallback_days=45
        )
        self.assertTrue(ok_lead)

        # 无数字发行日的国产片：院线 2026-04-01 + 45 天 = 2026-05-16
        movie_cn = RankingItem(
            title="国产院线片",
            media_type="movie",
            theatrical_release_date="2026-04-01",
        )
        ok_cn_wait, _ = evaluate_movie_release_gate(
            movie_cn, today=date(2026, 4, 20), lead_days=3, fallback_days=45
        )
        self.assertFalse(ok_cn_wait)
        ok_cn_pass, _ = evaluate_movie_release_gate(
            movie_cn, today=date(2026, 5, 16), lead_days=3, fallback_days=45
        )
        self.assertTrue(ok_cn_pass)
        # fallback_days = 0 时不等待，立即放行
        ok_cn_zero, _ = evaluate_movie_release_gate(
            movie_cn, today=date(2026, 4, 2), lead_days=3, fallback_days=0
        )
        self.assertTrue(ok_cn_zero)

        # 完全无发行日期时 fail-open
        ok_unknown, _ = evaluate_movie_release_gate(
            RankingItem(title="老电影", media_type="movie"),
            today=date(2026, 5, 1),
            lead_days=3,
            fallback_days=45,
        )
        self.assertTrue(ok_unknown)

        # 4. 端到端集成测试：开启门控 -> 未到提前窗口被暂缓且不入取消黑名单；到期后自动订阅；剧集/接口报错/多榜均正常
        rss_movies = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>电影榜</title>
<item><title>待出源大片 (2026)</title><link>https://www.themoviedb.org/movie/770001</link><guid>m-770001</guid><description>TMDB 8.2</description></item>
<item><title>国产热映片 (2026)</title><link>https://www.themoviedb.org/movie/770002</link><guid>m-770002</guid><description>TMDB 7.8</description></item>
<item><title>接口报错片 (2026)</title><link>https://www.themoviedb.org/movie/770003</link><guid>m-770003</guid><description>TMDB 7.6</description></item>
</channel></rss>"""
        rss_dup_movie = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>豆瓣电影榜</title>
<item><title>待出源大片 (2026)</title><link>https://movie.douban.com/subject/3770001/</link><guid>db-3770001</guid><description>豆瓣 8.2</description></item>
</channel></rss>"""
        rss_tv = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>热门剧集</title>
<item><title>热播新剧 (2026)</title><link>https://www.themoviedb.org/tv/880001</link><guid>tv-880001</guid><description>TMDB 8.5</description></item>
</channel></rss>"""

        class ReleaseBridge(FakeMediaBridge):
            def recognize(self, item):
                if item.media_type == "tv" or item.tmdb_id == "880001":
                    return {
                        "tmdb_id": "880001",
                        "title": "热播新剧",
                        "year": "2026",
                        "media_type": "tv",
                        "season": 1,
                        "confident": True,
                    }
                if "待出源大片" in item.title:
                    tid = "770001"
                elif "国产热映片" in item.title:
                    tid = "770002"
                else:
                    tid = "770003"
                return {
                    "tmdb_id": tid,
                    "title": item.title,
                    "year": "2026",
                    "media_type": "movie",
                    "poster": f"https://image.tmdb.org/t/p/w500/{tid}.jpg",
                    "confident": True,
                }

        def fake_release_fetcher(tmdb_id: str):
            if tmdb_id == "770001":
                return {
                    "results": [
                        {
                            "iso_3166_1": "US",
                            "release_dates": [
                                {"type": 3, "release_date": "2026-04-01T00:00:00.000Z"},
                                {"type": 4, "release_date": "2026-05-10T00:00:00.000Z"},
                            ],
                        }
                    ]
                }
            if tmdb_id == "770002":
                return {
                    "results": [
                        {
                            "iso_3166_1": "CN",
                            "release_dates": [
                                {"type": 3, "release_date": "2026-04-20T00:00:00.000Z"},
                            ],
                        }
                    ]
                }
            # 770003 模拟网络超时/异常，必须 fail-open 且不写入缓存
            raise RuntimeError("tmdb timeout")

        f_m1 = FeedConfig(
            id="f_m1", name="电影榜", section="movie", source="tmdb", media_type="movie",
            url="https://demo.workers.dev/m1", enabled=True, subscribe=True,
        )
        f_m2 = FeedConfig(
            id="f_m2", name="豆瓣电影榜", section="movie", source="douban", media_type="movie",
            url="https://demo.workers.dev/m2", enabled=True, subscribe=True,
        )
        f_tv = FeedConfig(
            id="f_tv", name="热门剧集", section="tv", source="tmdb", media_type="tv",
            url="https://demo.workers.dev/tv", enabled=True, subscribe=True,
        )

        def fake_get(url, timeout=15):
            if url.endswith("/m1"):
                return FakeResponse(200, rss_movies)
            if url.endswith("/m2"):
                return FakeResponse(200, rss_dup_movie)
            if url.endswith("/tv"):
                return FakeResponse(200, rss_tv)
            return FakeResponse(404, "")

        # 4a) 2026-05-05（距 05-10 还有 5 天 > lead 3 天）：770001/770002 被暂缓，770003(报错 fail-open) 和 880001(剧集) 正常订阅
        bridge_1 = ReleaseBridge()
        shared_cache = {}
        svc_day1 = RankingSyncService(
            config={
                "worker_base_url": "https://demo.workers.dev",
                "auto_subscribe": True,
                "movie_wait_home_release": True,
                "movie_release_lead_days": 3,
                "movie_release_fallback_days": 45,
            },
            bridge=bridge_1,
            http_get=fake_get,
            http_request=lambda *a, **kw: FakeResponse(200, json_data={}),
            release_cache=shared_cache,
            tmdb_release_fetcher=fake_release_fetcher,
            today_fn=lambda: date(2026, 5, 5),
        )
        sum_day1 = svc_day1.run_feeds([f_m1, f_m2, f_tv])
        m1_items = sum_day1["feeds"][0]["items"]
        self.assertEqual(m1_items[0]["status"], "skipped")
        self.assertEqual(m1_items[0]["release_gate"], "waiting")
        self.assertEqual(m1_items[0]["home_release_date"], "2026-05-10")
        self.assertEqual(m1_items[1]["status"], "skipped")
        self.assertEqual(m1_items[1]["release_gate"], "waiting")
        self.assertEqual(m1_items[2]["status"], "subscribed")  # fail-open
        self.assertEqual(sum_day1["feeds"][2]["items"][0]["status"], "subscribed")  # 剧集不受影响

        # 多榜条目继承发行日期与 waiting 状态
        dup_item = sum_day1["feeds"][1]["items"][0]
        self.assertEqual(dup_item["home_release_date"], "2026-05-10")
        self.assertEqual(dup_item["release_gate"], "waiting")

        # 报错项不入缓存，成功项入缓存；被暂缓项不写入 newly_subscribed_keys
        self.assertIn("770001", svc_day1.release_cache)
        self.assertIn("770002", svc_day1.release_cache)
        self.assertNotIn("770003", svc_day1.release_cache)
        self.assertFalse(any("770001" in k for k in sum_day1["newly_subscribed_keys"]))

        # 4b) 2026-05-07（进入提前 3 天窗口），复用缓存且携带 day1 的 prev_sub_keys，770001 自动放行订阅！
        bridge_2 = ReleaseBridge()
        svc_day2 = RankingSyncService(
            config={
                "worker_base_url": "https://demo.workers.dev",
                "auto_subscribe": True,
                "movie_wait_home_release": True,
                "movie_release_lead_days": 3,
                "movie_release_fallback_days": 45,
            },
            bridge=bridge_2,
            http_get=fake_get,
            http_request=lambda *a, **kw: FakeResponse(200, json_data={}),
            release_cache=svc_day1.release_cache,
            tmdb_release_fetcher=fake_release_fetcher,
            today_fn=lambda: date(2026, 5, 7),
        )
        sum_day2 = svc_day2.run_feeds([f_m1], previously_subscribed_keys=sum_day1["newly_subscribed_keys"])
        m1_day2 = sum_day2["feeds"][0]["items"]
        self.assertEqual(m1_day2[0]["status"], "subscribed")
        self.assertEqual(m1_day2[0]["release_gate"], "ready")
        self.assertEqual(m1_day2[1]["status"], "skipped")  # 国产片 04-20+45d=06-04，仍等待

        # 4c) 开关关闭时，即使在 2026-05-05 也直接订阅（100% 保持原行为）
        bridge_off = ReleaseBridge()
        svc_off = RankingSyncService(
            config={
                "worker_base_url": "https://demo.workers.dev",
                "auto_subscribe": True,
                "movie_wait_home_release": False,
            },
            bridge=bridge_off,
            http_get=fake_get,
            http_request=lambda *a, **kw: FakeResponse(200, json_data={}),
            release_cache=svc_day1.release_cache,
            tmdb_release_fetcher=fake_release_fetcher,
            today_fn=lambda: date(2026, 5, 5),
        )
        sum_off = svc_off.run_feeds([f_m1])
        self.assertEqual(sum_off["feeds"][0]["items"][0]["status"], "subscribed")

        # 缓存裁剪校验
        big_cache = {str(i): {"fetched_at": f"2026-05-01 00:{i // 60:02d}:{i % 60:02d}"} for i in range(5)}
        pruned = prune_release_cache(big_cache, max_entries=3)
        self.assertEqual(len(pruned), 3)
        self.assertIn("4", pruned)

    def test_13_mix_feed_parsing_and_douban_poster_fallback(self):
        rss_mix = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>混合 · 全球热门电影</title>
<item>
  <title>双源电影</title>
  <link>https://movie.douban.com/subject/3900001/</link>
  <year>2026</year><type>movie</type>
  <guid isPermaLink="false">douban-3900001</guid>
  <pubDate>Fri, 10 Apr 2026 00:00:00 GMT</pubDate>
  <description><![CDATA[<img src="https://image.tmdb.org/t/p/w500/mix1.jpg" width="300"><br>TMDB 7.8（123 票） · 豆瓣 8.1（4567 票）<br>2026-04-10 · 精彩简介]]></description>
</item>
<item>
  <title>纯豆瓣无图电影</title>
  <link>https://movie.douban.com/subject/3900002/</link>
  <year>2026</year><type>movie</type>
  <guid isPermaLink="false">douban-3900002</guid>
  <pubDate>Sat, 18 Apr 2026 00:00:00 GMT</pubDate>
  <description><![CDATA[豆瓣 7.4（890 票）<br>中国大陆 / 剧情]]></description>
</item>
</channel></rss>"""

        mix_feed = FeedConfig(
            id="mix_movie_global",
            name="TMDB + 豆瓣全球热门电影",
            section="movie",
            source="mix",
            media_type="movie",
            url="https://demo.workers.dev/mix/movie?limit=10",
            enabled=True,
            subscribe=True,
        )

        # 1. 解析验证：双源评分、中文票数、日期与 RFC2822 pubDate 规范化
        items, err = parse_rss_xml(rss_mix, mix_feed)
        self.assertEqual(err, "")
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].tmdb_rating, 7.8)
        self.assertEqual(items[0].douban_rating, 8.1)
        self.assertEqual(items[0].rating_count, 4567)
        self.assertEqual(items[0].air_date, "2026-04-10")
        self.assertEqual(items[1].douban_rating, 7.4)
        self.assertEqual(items[1].rating_count, 890)
        self.assertEqual(items[1].air_date, "2026-04-18")

        # 2. 混合榜里纯豆瓣无封面条目自动触发豆瓣 rexxar 补图兜底
        class NoPosterBridge(FakeMediaBridge):
            def recognize(self, item):
                return {
                    "douban_id": item.douban_id,
                    "title": item.title,
                    "year": item.year,
                    "media_type": "movie",
                    "poster": "",
                    "confident": True,
                }

        def fake_get(url, timeout=15):
            if "rexxar/api/v2/subject/3900002" in url:
                return FakeResponse(200, '{"cover":{"url":"https://img9.doubanio.com/view/photo/s_ratio_poster/p3900002.jpg"}}')
            return FakeResponse(200, rss_mix)

        svc = RankingSyncService(
            config={"worker_base_url": "https://demo.workers.dev", "auto_subscribe": False},
            bridge=NoPosterBridge(),
            http_get=fake_get,
            http_request=lambda *a, **kw: FakeResponse(200, json_data={}),
        )
        summary = svc.run_feeds([mix_feed])
        res_items = summary["feeds"][0]["items"]
        self.assertEqual(res_items[0]["poster"], "https://image.tmdb.org/t/p/w500/mix1.jpg")
        self.assertEqual(
            res_items[1]["poster"],
            "https://img9.doubanio.com/view/photo/s_ratio_poster/p3900002.jpg",
        )

    def test_14_latest_summary_prunes_disabled_feeds(self):
        plugin = RankingSubscribe()
        # 模拟历史上曾启用、现已停用的旧榜残留在 latest_summary（先预置避免 init_plugin 触发后台线程抢锁）
        plugin.save_data(
            plugin._DATA_KEY_LATEST,
            {
                "finished_at": "2026-12-28 08:00:00",
                "feeds": [
                    {"feed_id": "tmdb_movie_global", "feed_name": "已停用的旧榜", "items": []},
                    {"feed_id": "tmdb_movie_chinese", "feed_name": "华语热门电影", "items": []},
                ],
            },
        )
        plugin.init_plugin(
            {
                "enabled": True,
                "worker_base_url": "https://demo.workers.dev",
                "enabled_movie_feeds": ["tmdb_movie_chinese"],
                "enabled_tv_feeds": [],
                "enabled_bgm_feeds": [],
                "bgm_enabled": False,
                "notify": False,
            }
        )

        class _FakeSvc:
            release_cache_dirty = False
            release_cache = {}

            def run_feeds(self, target_feeds, **kwargs):
                return {
                    "started_at": "2026-12-29 17:45:00",
                    "finished_at": "2026-12-29 17:45:02",
                    "feed_count": 1,
                    "subscribed_count": 0,
                    "exists_count": 1,
                    "filtered_count": 0,
                    "pending_confirm_count": 0,
                    "failed_count": 0,
                    "feeds": [
                        {
                            "feed_id": "tmdb_movie_chinese",
                            "feed_name": "华语热门电影",
                            "items": [],
                            "subscribed_count": 0,
                            "exists_count": 1,
                            "failed_count": 0,
                        }
                    ],
                    "pending_confirm": [],
                    "failed_items": [],
                    "newly_subscribed_keys": [],
                    "newly_subscribed_items": [],
                }

        plugin._build_service = lambda release_cache=None: _FakeSvc()
        target = [f for f in build_effective_feeds(plugin._config) if f.enabled]
        res = plugin._execute_feeds(target, send_notify=False)
        self.assertTrue(res["success"])
        saved = plugin.get_data(plugin._DATA_KEY_LATEST)
        saved_ids = [f["feed_id"] for f in saved["feeds"]]
        self.assertEqual(saved_ids, ["tmdb_movie_chinese"])
        self.assertNotIn("tmdb_movie_global", saved_ids)

    def test_15_tmdb_episode_group_fallback_and_dedup(self):
        import rankingsubscribe as rs_mod

        # 1. 辅助函数单测：季集判断与 type=6 剧集组筛选排序
        mi_std = types.SimpleNamespace(
            seasons={1: list(range(1, 73))},
            episode_groups=[
                {"id": "eg_arc", "name": "Story Arcs", "type": 7, "group_count": 6, "episode_count": 72},
                {"id": "eg_small", "name": "Mini Split", "type": 6, "group_count": 2, "episode_count": 48},
                {"id": "eg_seasons", "name": "Seasons", "type": 6, "group_count": 3, "episode_count": 72},
            ],
        )
        self.assertTrue(_has_season_episodes(mi_std, 1))
        self.assertFalse(_has_season_episodes(mi_std, 3))
        self.assertEqual(
            _candidate_season_episode_group_ids(mi_std, target_season=3),
            ["eg_seasons", "eg_small"],
        )

        # 2. 端到端桥接层测试：还原《药屋少女的呢喃 第三季》已用剧集组订阅 + 《冰之城墙 第二季》自动剧集组新建
        existing_subs = {
            ("themoviedb", "220542", 3, "6782169d78cfcd77ed4e89be"),
        }
        added_calls = []
        eg_lookup_calls = []

        class _FakeMediaChain:
            def recognize_by_meta(
                self,
                metainfo=None,
                mtype=None,
                media_source=None,
                media_id=None,
                episode_group=None,
            ):
                title = getattr(metainfo, "title", "")
                if media_source == rs_mod.MediaSource.Bangumi and media_id == "5001":
                    return types.SimpleNamespace(
                        type=rs_mod.MediaType.TV,
                        bangumi_id="5001",
                        tmdb_id=None,
                        title="药屋少女的呢喃 第三季",
                        year="2026",
                        seasons={},
                        episode_groups=[],
                    )
                if media_source == rs_mod.MediaSource.Bangumi and media_id == "5002":
                    return types.SimpleNamespace(
                        type=rs_mod.MediaType.TV,
                        bangumi_id="5002",
                        tmdb_id=None,
                        title="冰之城墙 第二季",
                        year="2026",
                        seasons={},
                        episode_groups=[],
                    )
                # TMDB 反查 & 剧集组重识别
                if media_source == rs_mod.MediaSource.TMDB:
                    if media_id == "220542" or "药屋" in title:
                        if episode_group == "6782169d78cfcd77ed4e89be":
                            eg_lookup_calls.append(("220542", episode_group))
                            return types.SimpleNamespace(
                                type=rs_mod.MediaType.TV,
                                tmdb_id="220542",
                                title="药屋少女的呢喃",
                                year="2023",
                                seasons={1: list(range(1, 25)), 2: list(range(1, 25)), 3: list(range(1, 25))},
                                episode_group=episode_group,
                                episode_groups=[],
                            )
                        return types.SimpleNamespace(
                            type=rs_mod.MediaType.TV,
                            tmdb_id="220542",
                            title="药屋少女的呢喃",
                            year="2023",
                            seasons={1: list(range(1, 73))},
                            episode_group=None,
                            episode_groups=[
                                {"id": "6782169d78cfcd77ed4e89be", "name": "Seasons", "type": 6, "group_count": 3, "episode_count": 72}
                            ],
                        )
                    if media_id == "283428" or "冰之城墙" in title:
                        if episode_group == "6abff07397b158fd446873f3":
                            eg_lookup_calls.append(("283428", episode_group))
                            return types.SimpleNamespace(
                                type=rs_mod.MediaType.TV,
                                tmdb_id="283428",
                                title="冰之城墙",
                                year="2026",
                                seasons={1: list(range(1, 15)), 2: list(range(1, 14))},
                                episode_group=episode_group,
                                episode_groups=[],
                            )
                        return types.SimpleNamespace(
                            type=rs_mod.MediaType.TV,
                            tmdb_id="283428",
                            title="冰之城墙",
                            year="2026",
                            seasons={1: list(range(1, 28))},
                            episode_group=None,
                            episode_groups=[
                                {"id": "6abff07397b158fd446873f3", "name": "Seasons", "type": 6, "group_count": 2, "episode_count": 27}
                            ],
                        )
                    if media_id == "999001" or "正常番" in title:
                        return types.SimpleNamespace(
                            type=rs_mod.MediaType.TV,
                            tmdb_id="999001",
                            title="正常番",
                            year="2026",
                            seasons={1: list(range(1, 13)), 2: list(range(1, 13))},
                            episode_group=None,
                            episode_groups=[
                                {"id": "unused_eg", "name": "Seasons", "type": 6, "group_count": 2, "episode_count": 24}
                            ],
                        )
                return None

            def media_exists(self, mediainfo=None):
                return None

        class _FakeSubscribeChain:
            @classmethod
            def exists(cls, mediainfo=None, meta=None):
                if not mediainfo:
                    return False
                tid = getattr(mediainfo, "tmdb_id", None)
                src = "themoviedb" if tid else ("bangumi" if getattr(mediainfo, "bangumi_id", None) else "")
                mid = str(tid or getattr(mediainfo, "bangumi_id", "") or "")
                s_num = getattr(meta, "begin_season", None)
                eg = getattr(mediainfo, "episode_group", None)
                return (src, mid, s_num, eg) in existing_subs

            def add(self, **kwargs):
                added_calls.append(kwargs)
                if kwargs.get("media_id") == "283428" and kwargs.get("season") == 2:
                    if kwargs.get("episode_group") != "6abff07397b158fd446873f3":
                        return None, "未获取到第 2 季的总集数"
                return 888, "新增订阅成功"

        old_mc = rs_mod.MediaChain
        old_sc = rs_mod.SubscribeChain
        try:
            rs_mod.MediaChain = _FakeMediaChain
            rs_mod.SubscribeChain = _FakeSubscribeChain
            bridge = _MoviePilotV3Bridge(username="榜单订阅助手")

            # 2a) 药屋少女的呢喃 第三季 -> 自动匹配剧集组 -> subscribe_exists 命中已有订阅 #143，不再重复建订阅
            yaowu = RankingItem(
                title="药屋少女的呢喃 第三季",
                year="2026",
                media_type="tv",
                season=3,
                source="bangumi",
                bangumi_id="5001",
            )
            rec_yw = bridge.recognize(yaowu)
            self.assertIsNotNone(rec_yw)
            self.assertEqual(rec_yw["tmdb_id"], "220542")
            self.assertEqual(rec_yw["episode_group"], "6782169d78cfcd77ed4e89be")
            self.assertTrue(bridge.subscribe_exists(rec_yw, yaowu))

            # 2b) 冰之城墙 第二季 -> 自动匹配剧集组 -> subscribe_exists 为 False -> add_subscribe 透传 episode_group 成功建订阅
            ice = RankingItem(
                title="冰之城墙 第二季",
                year="2026",
                media_type="tv",
                season=2,
                source="bangumi",
                bangumi_id="5002",
            )
            rec_ice = bridge.recognize(ice)
            self.assertIsNotNone(rec_ice)
            self.assertEqual(rec_ice["tmdb_id"], "283428")
            self.assertEqual(rec_ice["episode_group"], "6abff07397b158fd446873f3")
            self.assertFalse(bridge.subscribe_exists(rec_ice, ice))
            ok, msg = bridge.add_subscribe(rec_ice, ice)
            self.assertTrue(ok, msg)
            self.assertEqual(len(added_calls), 1)
            self.assertEqual(added_calls[0]["episode_group"], "6abff07397b158fd446873f3")
            self.assertEqual(added_calls[0]["season"], 2)
            self.assertEqual(added_calls[0]["username"], "榜单订阅助手")

            # 2c) 标准季表已有第 2 季的正常番剧：不触发剧集组重识别，episode_group 保持空串
            normal_tv = RankingItem(
                title="正常番 第二季",
                year="2026",
                media_type="tv",
                season=2,
                source="tmdb",
                tmdb_id="999001",
            )
            rec_norm = bridge.recognize(normal_tv)
            self.assertIsNotNone(rec_norm)
            self.assertEqual(rec_norm["episode_group"], "")
            self.assertEqual(len(eg_lookup_calls), 2)
        finally:
            rs_mod.MediaChain = old_mc
            rs_mod.SubscribeChain = old_sc

    def test_16_blacklist_rules_and_api(self):
        # 1. 规则解析与多语法匹配测试（关键词 / 空格且 / ID+注释 / regex / case / 非法正则兜底）
        raw_rules = """
        # 这是注释行
        小猪佩奇
        韩国 综艺
        tmdb:12345 # 讨厌的电影
        douban:35295960
        bgm:5001 # 某冷门番
        regex:第[一二]季
        case:SpecialTV
        regex:[invalid(regex
        """
        rules = parse_blacklist_rules(raw_rules)
        self.assertEqual(len(rules), 8)

        self.assertEqual(
            match_blacklist_item(RankingItem(title="小猪佩奇大电影", media_type="movie"), rules),
            "小猪佩奇",
        )
        self.assertEqual(
            match_blacklist_item(RankingItem(title="爆笑韩国新综艺", media_type="tv"), rules),
            "韩国 综艺",
        )
        self.assertIsNone(
            match_blacklist_item(RankingItem(title="韩国爱情剧", media_type="tv"), rules)
        )
        self.assertEqual(
            match_blacklist_item(RankingItem(title="任意名字", media_type="movie", tmdb_id="12345"), rules),
            "tmdb:12345 # 讨厌的电影",
        )
        self.assertEqual(
            match_blacklist_item(RankingItem(title="任意番剧", media_type="tv", bangumi_id="5001"), rules),
            "bgm:5001 # 某冷门番",
        )
        self.assertEqual(
            match_blacklist_item(RankingItem(title="某剧第二季", media_type="tv"), rules),
            "regex:第[一二]季",
        )
        self.assertIsNone(
            match_blacklist_item(RankingItem(title="specialtv", media_type="tv"), rules)
        )
        self.assertEqual(
            match_blacklist_item(RankingItem(title="SpecialTV", media_type="tv"), rules),
            "case:SpecialTV",
        )

        # 2. 增删工具与规则生成
        built = build_blacklist_rule_from_payload({"title": "测试片", "tmdb_id": "9988"})
        self.assertEqual(built, "tmdb:9988 # 测试片")
        txt1, added1 = add_blacklist_rule_text("", built)
        self.assertTrue(added1)
        txt2, added2 = add_blacklist_rule_text(txt1, "tmdb:9988")
        self.assertFalse(added2)  # 核心 ID 相同自动去重
        txt3, removed = remove_blacklist_rules_text(txt2, target_rule="tmdb:9988")
        self.assertEqual(len(removed), 1)
        self.assertEqual(txt3, "")

        # 3. 端到端刷新拦截：黑名单不自动订阅；已入库/已订阅不受黑名单影响；不写入取消保护黑名单
        rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>热门电影</title>
<item><title>被拉黑的新片 (2026)</title><link>https://www.themoviedb.org/movie/600001</link><guid>tmdb-movie-600001</guid><description>TMDB 7.5</description></item>
<item><title>已入库的同关键词片 (2026)</title><link>https://www.themoviedb.org/movie/600002</link><guid>tmdb-movie-600002</guid><description>TMDB 8.0</description></item>
<item><title>正常新片 (2026)</title><link>https://www.themoviedb.org/movie/600003</link><guid>tmdb-movie-600003</guid><description>TMDB 8.2</description></item>
</channel></rss>"""

        class _BlBridge(FakeMediaBridge):
            def recognize(self, item):
                return {
                    "tmdb_id": item.tmdb_id,
                    "title": item.title,
                    "year": "2026",
                    "media_type": "movie",
                    "confident": True,
                }

            def media_library_exists(self, recognized):
                return recognized.get("tmdb_id") == "600002"

            def subscribe_exists(self, recognized, item):
                return False

        feed = FeedConfig(
            id="f_bl", name="热门电影", section="movie", source="tmdb", media_type="movie",
            url="https://demo.workers.dev/movie", enabled=True, subscribe=True,
        )
        bridge = _BlBridge()
        svc = RankingSyncService(
            config={
                "worker_base_url": "https://demo.workers.dev",
                "auto_subscribe": True,
                "blacklist_keywords": "被拉黑\n同关键词",
            },
            bridge=bridge,
            http_get=lambda url, timeout=15: FakeResponse(200, rss_xml),
            http_request=lambda *a, **kw: FakeResponse(200, json_data={}),
        )
        summary = svc.run_feeds([feed])
        res_items = summary["feeds"][0]["items"]
        self.assertEqual(res_items[0]["status"], "filtered")
        self.assertEqual(res_items[0]["blacklisted_rule"], "被拉黑")
        self.assertEqual(res_items[1]["status"], "exists")  # 已入库状态保留，同时打上黑名单标记以支持海报墙隐藏
        self.assertEqual(res_items[1]["blacklisted_rule"], "同关键词")
        self.assertEqual(res_items[2]["status"], "subscribed")
        self.assertEqual(len(bridge.created), 1)
        self.assertFalse(any("600001" in k for k in summary["newly_subscribed_keys"]))

        # 4. API 端点一键屏蔽 & 取消屏蔽 + 配置页保存黑名单后无需重刷即刻在 api_state 生效
        plugin = RankingSubscribe()
        saved_cfgs = []
        plugin.update_config = lambda cfg: saved_cfgs.append(dict(cfg))
        summary["feeds"][0]["feed_id"] = "tmdb_movie_global"
        plugin.save_data(plugin._DATA_KEY_LATEST, summary)
        plugin.init_plugin(
            {
                "enabled": True,
                "enabled_movie_feeds": ["tmdb_movie_global"],
                "enabled_tv_feeds": [],
                "enabled_bgm_feeds": [],
                "bgm_enabled": False,
                "blacklist_keywords": "",
                "blacklist_hide_cards": True,
            }
        )
        api_paths = {e["path"] for e in plugin.get_api()}
        self.assertIn("/blacklist_add", api_paths)
        self.assertIn("/blacklist_remove", api_paths)

        # 未配置黑名单时，api_state 实时清空老缓存上残留的 blacklisted_rule
        state_empty = asyncio.run(plugin.api_state())
        st_items_empty = state_empty["data"]["sections"]["movie"][0]["items"]
        self.assertEqual(st_items_empty[0]["blacklisted_rule"], "")
        self.assertEqual(st_items_empty[1]["blacklisted_rule"], "")

        # 模拟用户在设置页新增黑名单（针对已入库与未订阅两部片）并保存，不重新刷新榜单，api_state 必须立刻命中
        plugin.init_plugin(
            {
                "enabled": True,
                "enabled_movie_feeds": ["tmdb_movie_global"],
                "enabled_tv_feeds": [],
                "enabled_bgm_feeds": [],
                "bgm_enabled": False,
                "blacklist_keywords": "被拉黑\n同关键词",
                "blacklist_hide_cards": True,
            }
        )
        state_cfg = asyncio.run(plugin.api_state())
        st_items_cfg = state_cfg["data"]["sections"]["movie"][0]["items"]
        self.assertEqual(st_items_cfg[0]["blacklisted_rule"], "被拉黑")
        self.assertEqual(st_items_cfg[0]["status"], "filtered")
        self.assertEqual(st_items_cfg[1]["blacklisted_rule"], "同关键词")
        self.assertEqual(st_items_cfg[1]["status"], "exists")  # 已入库状态保留，但可被海报墙隐藏

        # 一键屏蔽已订阅卡片（600003）：保留 subscribed 状态，同时写入 blacklisted_rule
        add_resp = plugin.api_blacklist_add({"title": "正常新片", "tmdb_id": "600003"})
        self.assertTrue(add_resp["success"])
        self.assertEqual(add_resp["data"]["rule"], "tmdb:600003 # 正常新片")
        self.assertEqual(add_resp["data"]["blacklist_count"], 3)
        self.assertEqual(len(saved_cfgs), 1)
        latest_mid = plugin.get_data(plugin._DATA_KEY_LATEST)
        self.assertEqual(latest_mid["feeds"][0]["items"][2]["status"], "subscribed")
        self.assertEqual(latest_mid["feeds"][0]["items"][2]["blacklisted_rule"], "tmdb:600003 # 正常新片")

        rem_resp = plugin.api_blacklist_remove({"rule": "被拉黑", "title": "被拉黑的新片", "tmdb_id": "600001"})
        self.assertTrue(rem_resp["success"])
        self.assertEqual(rem_resp["data"]["blacklist_count"], 2)
        latest_after = plugin.get_data(plugin._DATA_KEY_LATEST)
        self.assertEqual(latest_after["feeds"][0]["items"][0]["status"], "skipped")
        self.assertEqual(latest_after["feeds"][0]["items"][0]["blacklisted_rule"], "")

        state_resp = asyncio.run(plugin.api_state())
        self.assertEqual(state_resp["data"]["blacklist_count"], 2)
        self.assertTrue(state_resp["data"]["blacklist_hide_cards"])

    def test_17_season_key_types_source_id_sync_and_pending_dedup(self):
        import rankingsubscribe as rs_mod

        # 1. media_library_exists 严格按季判断 & 兼容 str/int 季键：S1 已入库时 S2 绝不能误判已入库
        class _FakeSeasonMediaChain:
            def media_exists(self, mediainfo=None):
                if getattr(mediainfo, "tmdb_id", None) == "91801":
                    # 模拟 MoviePilot PostgreSQL 返回字符串季键，且媒体库仅有第 1 季
                    return types.SimpleNamespace(
                        type=rs_mod.MediaType.TV,
                        seasons={"1": [1, 2, 3, 4]},
                        itemid="emby-91801",
                    )
                return None

        old_mc = rs_mod.MediaChain
        try:
            rs_mod.MediaChain = _FakeSeasonMediaChain
            bridge = _MoviePilotV3Bridge(username="榜单订阅助手")
            mi = types.SimpleNamespace(tmdb_id="91801")
            self.assertTrue(
                bridge.media_library_exists(
                    {"media_type": "tv", "season": 1, "_raw_mediainfo": mi}
                )
            )
            self.assertFalse(
                bridge.media_library_exists(
                    {"media_type": "tv", "season": 2, "_raw_mediainfo": mi}
                )
            )
            self.assertTrue(
                bridge.media_library_exists(
                    {"media_type": "tv", "season": None, "_raw_mediainfo": mi}
                )
            )
        finally:
            rs_mod.MediaChain = old_mc

        # 2. _async_sync_current_library_status 优先走官方批量异步 Oper（仅 2 次批量 IN 查询，零 N+1）
        #    模拟：TMDB 12345 剧集仅 S1 在媒体库、仅 S2 在订阅表；
        #    榜单中有一部 Bangumi ID 恰好也为 12345（无 TMDB ID）的无关番剧，不能撞车误判！
        batch_calls = {"lib": 0, "sub": 0}

        class _FakeMediaServerOper:
            async def async_card_items(self, media_ids, titles, include_seasons):
                batch_calls["lib"] += 1
                self.assert_ids = set(media_ids)
                return [
                    types.SimpleNamespace(
                        media_source="themoviedb",
                        media_id="12345",
                        title="测试长篇剧",
                        year="2024",
                        mtype="电视剧",
                        server="emby",
                        item_id="item-12345",
                        seasons=frozenset({"1"}),
                    )
                ]

            def exists(self, **kwargs):
                raise AssertionError("存在批量异步接口时不应退化为逐条 exists 查询")

        class _FakeSubscribeOper:
            async def async_card_subscriptions(self, media_ids, titles, *, username, owner_identity):
                batch_calls["sub"] += 1
                return [
                    types.SimpleNamespace(
                        media_source="themoviedb",
                        media_id="12345",
                        title="测试长篇剧",
                        year="2024",
                        mtype="电视剧",
                        season=2,
                        music_type=None,
                        episode_group=None,
                        best_version=0,
                        best_version_full=0,
                    )
                ]

            def list(self, state=None):
                raise AssertionError("存在批量异步接口时不应退化为全表 list 查询")

        fake_db_mod = types.ModuleType("app.db")
        fake_oper_mod = types.ModuleType("app.db.oper")
        fake_ms_oper_mod = types.ModuleType("app.db.oper.mediaserver")
        fake_ms_oper_mod.MediaServerOper = _FakeMediaServerOper
        fake_sub_oper_mod = types.ModuleType("app.db.oper.subscribe")
        fake_sub_oper_mod.SubscribeOper = _FakeSubscribeOper

        saved_modules = {
            name: sys.modules.get(name)
            for name in ("app.db", "app.db.oper", "app.db.oper.mediaserver", "app.db.oper.subscribe")
        }
        try:
            sys.modules["app.db"] = fake_db_mod
            sys.modules["app.db.oper"] = fake_oper_mod
            sys.modules["app.db.oper.mediaserver"] = fake_ms_oper_mod
            sys.modules["app.db.oper.subscribe"] = fake_sub_oper_mod

            plugin = RankingSubscribe()
            latest_data = {
                "finished_at": "2026-12-30 19:50:00",
                "feeds": [
                    {
                        "feed_id": "tmdb_tv_global",
                        "items": [
                            {"title": "测试长篇剧", "year": "2024", "media_type": "tv", "tmdb_id": "12345", "season": 1, "status": "skipped"},
                            {"title": "测试长篇剧", "year": "2024", "media_type": "tv", "tmdb_id": "12345", "season": 2, "status": "skipped"},
                            {"title": "测试长篇剧", "year": "2024", "media_type": "tv", "tmdb_id": "12345", "season": 3, "status": "skipped"},
                            {"title": "完全无关的撞号番剧", "year": "2026", "media_type": "tv", "bangumi_id": "12345", "season": 1, "status": "skipped"},
                        ],
                    }
                ],
            }
            plugin._last_library_status_check = 0.0
            admin_user = types.SimpleNamespace(name="admin", is_superuser=True)
            latest_data = asyncio.run(
                plugin._async_sync_current_library_status(latest_data, admin_user)
            )
            synced_items = latest_data["feeds"][0]["items"]
            self.assertEqual(batch_calls, {"lib": 1, "sub": 1})
            self.assertEqual(synced_items[0]["status"], "exists")      # S1 在媒体库
            self.assertEqual(synced_items[1]["status"], "subscribed")  # S2 在订阅表
            self.assertEqual(synced_items[2]["status"], "skipped")     # S3 既未入库也未订阅
            self.assertEqual(synced_items[3]["status"], "skipped")     # Bangumi 12345 绝不撞车 TMDB 12345
        finally:
            for name, prev in saved_modules.items():
                if prev is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = prev

        # 3. api_confirm_pending 确认前查重（已入库/已订阅不再重复调用 add_subscribe，且同步清理待确认池与更新卡片）
        add_called = []

        class _FakeConfirmBridge:
            def __init__(self, username="admin"):
                self.username = username

            def recognize(self, item):
                return {
                    "tmdb_id": item.tmdb_id or "55501",
                    "title": item.title,
                    "year": item.year,
                    "media_type": item.media_type,
                    "season": item.season,
                    "_raw_mediainfo": types.SimpleNamespace(tmdb_id=item.tmdb_id or "55501"),
                }

            def media_library_exists(self, recognized):
                return recognized.get("tmdb_id") == "55501"

            def subscribe_exists(self, recognized, item):
                return recognized.get("tmdb_id") == "55502"

            def add_subscribe(self, recognized, item):
                add_called.append(recognized.get("tmdb_id"))
                return True, "新增订阅成功"

        old_bridge_cls = rs_mod._MoviePilotV3Bridge
        try:
            rs_mod._MoviePilotV3Bridge = _FakeConfirmBridge
            plugin2 = RankingSubscribe()
            plugin2.save_data(
                plugin2._DATA_KEY_LATEST,
                {
                    "feeds": [
                        {
                            "feed_id": "bgm_onair",
                            "items": [
                                {"primary_key": "pk-lib", "title": "已入库待确认番", "year": "2026", "status": "pending_confirm"},
                                {"primary_key": "pk-sub", "title": "已订阅待确认番", "year": "2026", "status": "pending_confirm"},
                                {"primary_key": "pk-new", "title": "全新待确认番", "year": "2026", "status": "pending_confirm"},
                            ],
                        }
                    ]
                },
            )
            plugin2.save_data(
                plugin2._DATA_KEY_PENDING,
                [
                    {"primary_key": "pk-lib", "feed_name": "BangumiTV", "item": {"title": "已入库待确认番", "year": "2026", "media_type": "tv", "tmdb_id": "55501"}},
                    {"primary_key": "pk-sub", "feed_name": "BangumiTV", "item": {"title": "已订阅待确认番", "year": "2026", "media_type": "tv", "tmdb_id": "55502"}},
                    {"primary_key": "pk-new", "feed_name": "BangumiTV", "item": {"title": "全新待确认番", "year": "2026", "media_type": "tv", "tmdb_id": "55503"}},
                ],
            )
            r1 = plugin2.api_confirm_pending("pk-lib")
            self.assertTrue(r1["success"])
            self.assertEqual(r1["data"]["status"], "exists")
            r2 = plugin2.api_confirm_pending("pk-sub")
            self.assertTrue(r2["success"])
            self.assertEqual(r2["data"]["status"], "subscribed")
            r3 = plugin2.api_confirm_pending("pk-new")
            self.assertTrue(r3["success"])
            self.assertEqual(r3["data"]["status"], "subscribed")

            # 仅全新条目调用了一次 add_subscribe，已入库与已订阅均被安全拦截且移出待确认池
            self.assertEqual(add_called, ["55503"])
            self.assertEqual(plugin2.get_data(plugin2._DATA_KEY_PENDING), [])
            latest2 = plugin2.get_data(plugin2._DATA_KEY_LATEST)
            statuses = [it["status"] for it in latest2["feeds"][0]["items"]]
            self.assertEqual(statuses, ["exists", "subscribed", "subscribed"])
            self.assertEqual(len(plugin2.get_data(plugin2._DATA_KEY_SUBSCRIPTION_HISTORY)), 1)
        finally:
            rs_mod._MoviePilotV3Bridge = old_bridge_cls

    def test_18_stop_service_custom_rss_auth_and_resource_limits(self):
        import threading
        import rankingsubscribe as rs_mod
        from rankingsubscribe.rss_parser import MAX_RSS_BYTES

        # 1. 全局关闭 auto_subscribe 时，自定义 RSS 同样必须为 subscribe=False
        feeds_off = build_effective_feeds(
            {
                "auto_subscribe": False,
                "custom_feeds_text": "我的自建榜|movie|tmdb|https://example.com/rss.xml|10|1",
                "enabled_movie_feeds": [],
                "enabled_tv_feeds": [],
                "enabled_bgm_feeds": [],
                "bgm_enabled": False,
            }
        )
        custom_off = [f for f in feeds_off if f.id.startswith("custom_")]
        self.assertEqual(len(custom_off), 1)
        self.assertFalse(custom_off[0].subscribe)

        feeds_on = build_effective_feeds(
            {
                "auto_subscribe": True,
                "custom_feeds_text": "允许订|movie|tmdb|https://example.com/a.xml|10|1\n仅展示|movie|tmdb|https://example.com/b.xml|10|0",
                "enabled_movie_feeds": [],
                "enabled_tv_feeds": [],
                "enabled_bgm_feeds": [],
                "bgm_enabled": False,
            }
        )
        custom_on = [f for f in feeds_on if f.id.startswith("custom_")]
        self.assertTrue(custom_on[0].subscribe)
        self.assertFalse(custom_on[1].subscribe)

        # 2. stop_service() + 代数隔离：即使在旧线程尚未返回时重新 init_plugin()，旧代线程仍永久失效，绝不写入脏缓存或发通知
        started_evt = threading.Event()
        release_old_evt = threading.Event()
        finished_old_evt = threading.Event()
        plugin = RankingSubscribe()
        plugin.save_data(plugin._DATA_KEY_LATEST, {"finished_at": "old", "feeds": []})
        plugin.init_plugin({"enabled": True, "notify": True, "bgm_enabled": False})
        notify_calls = []
        plugin.post_message = lambda **kw: notify_calls.append(kw)

        class _SlowSvc:
            release_cache_dirty = False
            release_cache = {}

            def __init__(self, stop_event):
                self._stop_event = stop_event

            def run_feeds(self, target_feeds, **kwargs):
                started_evt.set()
                release_old_evt.wait(timeout=3.0)
                aborted = self._stop_event.is_set()
                finished_old_evt.set()
                return {
                    "finished_at": "new-aborted",
                    "feeds": [],
                    "aborted": aborted,
                }

        plugin._build_service = lambda release_cache=None, stop_event=None: _SlowSvc(stop_event)
        fake_feed = FeedConfig(
            id="f_stop", name="测试榜", section="movie", source="tmdb", media_type="movie",
            url="https://demo.workers.dev/movie", enabled=True, subscribe=False,
        )
        old_gen = plugin._run_generation
        old_stop_evt = plugin._stop_event
        resp = plugin._trigger_async_feeds([fake_feed], send_notify=True, label="测试")
        self.assertTrue(resp["success"])
        self.assertTrue(started_evt.wait(timeout=2.0))
        # 模拟重载：在旧线程还卡在网络请求时重新 init_plugin()
        plugin.init_plugin({"enabled": True, "notify": True, "bgm_enabled": False})
        self.assertGreater(plugin._run_generation, old_gen)
        self.assertTrue(old_stop_evt.is_set())          # 旧代事件永久置位
        self.assertFalse(plugin._stop_event.is_set())   # 新代拥有全新事件
        release_old_evt.set()
        self.assertTrue(finished_old_evt.wait(timeout=2.0))
        plugin.stop_service()
        self.assertEqual(plugin.get_data(plugin._DATA_KEY_LATEST)["finished_at"], "old")
        self.assertEqual(len(notify_calls), 0)

        # 2.5 run_scheduled_sync 入口原子锁定代数：构建 feeds 期间若发生重载，绝不用旧榜单跑在新代数上
        plugin_sched = RankingSubscribe()
        plugin_sched.save_data(plugin_sched._DATA_KEY_LATEST, {"finished_at": "old", "feeds": []})
        plugin_sched.init_plugin(
            {
                "enabled": True,
                "enabled_movie_feeds": ["tmdb_movie_global"],
                "enabled_tv_feeds": [],
                "enabled_bgm_feeds": [],
                "bgm_enabled": False,
            }
        )
        exec_called = []
        old_build_feeds = rs_mod.build_effective_feeds

        def _reloading_build_feeds(cfg):
            res = old_build_feeds(cfg)
            # 模拟构建 feeds 瞬间插件发生重载
            plugin_sched.init_plugin({"enabled": True, "enabled_movie_feeds": [], "bgm_enabled": False})
            return res

        try:
            rs_mod.build_effective_feeds = _reloading_build_feeds
            plugin_sched._build_service = lambda release_cache=None, stop_event=None: exec_called.append(True)
            sched_res = plugin_sched.run_scheduled_sync()
            self.assertFalse(sched_res["success"])
            self.assertEqual(exec_called, [])
        finally:
            rs_mod.build_effective_feeds = old_build_feeds

        # 3. 权限校验（严格 fail-closed）+ 全路由 Pydantic response_model 声明
        admin_user = types.SimpleNamespace(is_superuser=True)
        normal_user = types.SimpleNamespace(is_superuser=False)
        self.assertTrue(plugin.api_permissions(current_user=admin_user)["data"]["can_manage"])
        self.assertFalse(plugin.api_permissions(current_user=normal_user)["data"]["can_manage"])
        self.assertFalse(plugin.api_permissions(current_user=None)["data"]["can_manage"])
        self.assertTrue(asyncio.run(plugin.api_state(current_user=admin_user))["data"]["can_manage"])
        self.assertFalse(asyncio.run(plugin.api_state(current_user=normal_user))["data"]["can_manage"])
        self.assertFalse(asyncio.run(plugin.api_state(current_user=None))["data"]["can_manage"])

        if rs_mod.PluginApiResponse is not None:
            for entry in plugin.get_api():
                self.assertIs(entry.get("response_model"), rs_mod.PluginApiResponse)

        old_req_super = rs_mod._HOST_REQUIRE_SUPERUSER
        try:
            # 模拟宿主认证模块导入失败：所有写接口仍必须挂载 fail-closed 拒绝依赖并抛出 403
            rs_mod._HOST_REQUIRE_SUPERUSER = None
            api_list_fallback = plugin.get_api()
            readonly_paths = {"/state", "/permissions", "/presets"}
            for entry in api_list_fallback:
                if entry["path"] in readonly_paths:
                    self.assertNotIn("dependencies", entry)
                else:
                    deps = entry.get("dependencies") or []
                    self.assertEqual(len(deps), 1, f"{entry['path']} 缺少 fail-closed 权限依赖")
                    dep_fn = getattr(deps[0], "dependency", deps[0])
                    with self.assertRaises(rs_mod.HTTPException) as ctx:
                        dep_fn()
                    self.assertEqual(ctx.exception.status_code, 403)

            # 模拟真实宿主：写接口挂载宿主超级管理员依赖
            fake_super_dep = lambda: admin_user
            rs_mod._HOST_REQUIRE_SUPERUSER = fake_super_dep
            api_list_host = plugin.get_api()
            for entry in api_list_host:
                if entry["path"] not in readonly_paths:
                    deps = entry.get("dependencies") or []
                    self.assertEqual(len(deps), 1)
                    dep_fn = getattr(deps[0], "dependency", deps[0])
                    self.assertIs(dep_fn, fake_super_dep)
        finally:
            rs_mod._HOST_REQUIRE_SUPERUSER = old_req_super

        # 4. RSS XML 安全防护（超大小 / DOCTYPE / ENTITY 拦截）与黑名单正则 ReDoS 防护
        dummy_feed = FeedConfig(
            id="f_sec", name="安全测试", section="movie", source="tmdb", media_type="movie",
            url="https://demo.workers.dev/sec",
        )
        items_dtd, err_dtd = parse_rss_xml(
            '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe "bar">]><rss><channel></channel></rss>',
            dummy_feed,
        )
        self.assertEqual(items_dtd, [])
        self.assertIn("实体或 DOCTYPE", err_dtd)

        oversized = "<rss><channel>" + ("a" * (MAX_RSS_BYTES + 64)) + "</channel></rss>"
        items_big, err_big = parse_rss_xml(oversized, dummy_feed)
        self.assertEqual(items_big, [])
        self.assertIn("大小限制", err_big)

        # 嵌套量词灾难正则与超长正则被安全降级，不会阻塞匹配
        evil_item = RankingItem(title="a" * 32 + "!", media_type="movie")
        self.assertIsNone(match_blacklist_item(evil_item, ["regex:(a+)+$"]))
        self.assertIsNone(match_blacklist_item(evil_item, ["regex:" + ("a" * 260)]))

    def test_19_scoped_status_sync_fallback_and_async_boundary(self):
        import rankingsubscribe as rs_mod

        user = types.SimpleNamespace(
            name="alice",
            notification_identity="notify:alice",
            is_superuser=False,
        )
        admin = types.SimpleNamespace(name="admin", notification_identity="notify:admin", is_superuser=True)
        self.assertEqual(rs_mod._subscription_scope(admin), (None, None))
        self.assertEqual(rs_mod._subscription_scope(user), ("alice", "notify:alice"))
        self.assertNotEqual(rs_mod._subscription_scope(None), (None, None))

        calls = {"list": [], "thread": 0}

        class _FailingMediaServerOper:
            async def async_card_items(self, *args, **kwargs):
                raise RuntimeError("模拟批量接口不兼容")

            def exists(self, **kwargs):
                return False

        class _ScopedSubscribeOper:
            async def async_card_subscriptions(self, *args, **kwargs):
                raise RuntimeError("模拟批量接口不兼容")

            def list(self, **kwargs):
                calls["list"].append(kwargs)
                return [
                    types.SimpleNamespace(
                        media_id="80001",
                        media_source="themoviedb",
                        name="同名片",
                        type="电影",
                        season=None,
                        username="bob",
                        owner_identity="notify:bob",
                    ),
                    types.SimpleNamespace(
                        media_id="80001",
                        media_source="themoviedb",
                        name="同名片",
                        type="电影",
                        season=None,
                        username="alice",
                        owner_identity="notify:alice",
                    ),
                ]

        fake_db_mod = types.ModuleType("app.db")
        fake_oper_mod = types.ModuleType("app.db.oper")
        fake_ms_oper_mod = types.ModuleType("app.db.oper.mediaserver")
        fake_ms_oper_mod.MediaServerOper = _FailingMediaServerOper
        fake_sub_oper_mod = types.ModuleType("app.db.oper.subscribe")
        fake_sub_oper_mod.SubscribeOper = _ScopedSubscribeOper
        saved_modules = {
            name: sys.modules.get(name)
            for name in ("app.db", "app.db.oper", "app.db.oper.mediaserver", "app.db.oper.subscribe")
        }
        old_to_thread = rs_mod.asyncio.to_thread

        async def _tracked_to_thread(func, *args, **kwargs):
            calls["thread"] += 1
            return await old_to_thread(func, *args, **kwargs)

        try:
            sys.modules["app.db"] = fake_db_mod
            sys.modules["app.db.oper"] = fake_oper_mod
            sys.modules["app.db.oper.mediaserver"] = fake_ms_oper_mod
            sys.modules["app.db.oper.subscribe"] = fake_sub_oper_mod
            rs_mod.asyncio.to_thread = _tracked_to_thread

            plugin = RankingSubscribe()
            latest = {
                "feeds": [{"items": [{
                    "title": "同名片",
                    "year": "2026",
                    "media_type": "movie",
                    "tmdb_id": "80001",
                    "status": "skipped",
                }]}]
            }
            plugin._last_library_status_check = 0.0
            global_latest_before = copy.deepcopy(latest)
            plugin.save_data(plugin._DATA_KEY_LATEST, global_latest_before)
            plugin._last_library_status_check = 0.0
            latest = asyncio.run(plugin._async_sync_current_library_status(latest, user))
            self.assertEqual(calls["thread"], 1)
            self.assertEqual(calls["list"], [{"username": "alice", "owner_identity": "notify:alice"}])
            self.assertEqual(latest["feeds"][0]["items"][0]["status"], "subscribed")
            self.assertEqual(plugin.get_data(plugin._DATA_KEY_LATEST), global_latest_before)
            self.assertEqual(plugin._last_library_status_check, 0.0)
        finally:
            rs_mod.asyncio.to_thread = old_to_thread
            for name, previous in saved_modules.items():
                if previous is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = previous

        plugin2 = RankingSubscribe()
        captured = {}

        async def _capture(latest, current_user):
            captured["user"] = current_user
            return latest

        plugin2._async_sync_current_library_status = _capture
        asyncio.run(plugin2.api_state(user))
        self.assertIs(captured["user"], user)

    def test_20_season_part_parsing_missing_season_precheck_and_fail_cooldown(self):
        from datetime import datetime as _dt
        import rankingsubscribe as rs_mod

        # 1. 季号解析：排除「第N部分 / Part N / 前篇后篇」，并支持 2nd/3rd Season 与罗马数字 Ⅱ/Ⅲ
        self.assertEqual(extract_season_from_text("香格里拉边境 第三季"), 3)
        self.assertIsNone(extract_season_from_text("恶女不才，请多关照 ～雏宫蝶鼠换身传～ 第2部分"))
        self.assertIsNone(extract_season_from_text("某动画 第二部分"))
        self.assertIsNone(extract_season_from_text("某动画 Part 2"))
        self.assertEqual(extract_season_from_text("进击的巨人 Season 4 Part 2"), 4)
        self.assertEqual(extract_season_from_text("Re:从零开始的异世界生活 3rd Season"), 3)
        self.assertEqual(extract_season_from_text("测试番剧 Ⅱ"), 2)
        self.assertEqual(extract_season_from_text("测试番剧Ⅲ ～副标题～"), 3)
        self.assertEqual(extract_season_from_text("经典系列 第2部"), 2)

        # _strip_season_title 同步剥离分割放送与英文序数/罗马数字后缀，确保反查 TMDB 母剧命中
        self.assertEqual(
            rs_mod._strip_season_title("恶女不才，请多关照 ～雏宫蝶鼠换身传～ 第2部分"),
            "恶女不才，请多关照 ～雏宫蝶鼠换身传～",
        )
        self.assertEqual(
            rs_mod._strip_season_title("Re:从零开始的异世界生活 3rd Season"),
            "Re:从零开始的异世界生活",
        )
        self.assertEqual(rs_mod._strip_season_title("测试番剧 Ⅱ"), "测试番剧")
        self.assertEqual(rs_mod._strip_season_title("沙丘2"), "沙丘2")

        # 2. TMDB 标准季表与剧集组均无目标季集数时：
        #    _MoviePilotV3Bridge.recognize 标记 season_episodes_ready=False；
        #    RankingSyncService 预检跳过（等待建季自动重试），不调用 add_subscribe、不计失败、不入取消保护池。
        add_calls = []

        class _UnbuiltSeasonMediaChain:
            def recognize_by_meta(self, metainfo=None, mtype=None, media_source=None, media_id=None, episode_group=None):
                title = getattr(metainfo, "title", "")
                if media_source == rs_mod.MediaSource.Bangumi:
                    return types.SimpleNamespace(
                        type=rs_mod.MediaType.TV,
                        bangumi_id=str(media_id or ""),
                        tmdb_id=None,
                        title=title,
                        year="2026",
                    )
                if media_source == rs_mod.MediaSource.TMDB:
                    if "香格里拉边境" in title or media_id == "205050":
                        return types.SimpleNamespace(
                            type=rs_mod.MediaType.TV,
                            tmdb_id="205050",
                            title="香格里拉边境",
                            year="2023",
                            seasons={1: list(range(1, 26)), 2: list(range(1, 26))},
                            episode_group=None,
                            episode_groups=[],
                        )
                    if "恶女不才" in title or media_id == "286345":
                        return types.SimpleNamespace(
                            type=rs_mod.MediaType.TV,
                            tmdb_id="286345",
                            title="恶女不才，请多关照",
                            year="2026",
                            seasons={1: list(range(1, 13))},
                            episode_group=None,
                            episode_groups=[],
                        )
                return None

            def media_exists(self, mediainfo=None):
                return None

        class _StubSubChain:
            @classmethod
            def exists(cls, mediainfo=None, meta=None):
                return False

            def add(self, **kwargs):
                add_calls.append(kwargs)
                return 901, "新增订阅成功"

        old_mc = rs_mod.MediaChain
        old_sc = rs_mod.SubscribeChain
        try:
            rs_mod.MediaChain = _UnbuiltSeasonMediaChain
            rs_mod.SubscribeChain = _StubSubChain
            bridge = _MoviePilotV3Bridge(username="榜单订阅助手")

            # 香格里拉边境 第三季：TMDB 只有 S1/S2 -> season_episodes_ready=False
            s3_item = RankingItem(
                title="香格里拉边境 第三季",
                year="2026",
                media_type="tv",
                season=3,
                source="bangumi",
                bangumi_id="6001",
            )
            rec_s3 = bridge.recognize(s3_item)
            self.assertIsNotNone(rec_s3)
            self.assertEqual(rec_s3["tmdb_id"], "205050")
            self.assertFalse(rec_s3["season_episodes_ready"])

            # 恶女不才 第2部分：经 BangumiClient 解析为 S1（不再误判 S2） -> season_episodes_ready=True
            bgm_feed = FeedConfig(
                id="bgm_s", name="BangumiTV 当季番剧", section="bangumi", source="bangumi",
                media_type="tv", bgm_kind="season", enabled=True, subscribe=True, limit=10,
            )

            def _fake_bgm_req(method, url, headers=None, params=None, json=None, timeout=15):
                return FakeResponse(
                    200,
                    json_data={
                        "data": [
                            {
                                "id": 6001,
                                "name": "シャングリラ・フロンティア 3rd Season",
                                "name_cn": "香格里拉边境 第三季",
                                "date": "2026-10-01",
                                "rating": {"score": 7.9, "total": 500},
                            },
                            {
                                "id": 6002,
                                "name": "悪女は不才 第2部分",
                                "name_cn": "恶女不才，请多关照 ～雏宫蝶鼠换身传～ 第2部分",
                                "date": "2026-10-01",
                                "rating": {"score": 7.5, "total": 300},
                            },
                        ]
                    },
                )

            svc = RankingSyncService(
                config={"auto_subscribe": True},
                bridge=bridge,
                http_get=lambda url, timeout=15: FakeResponse(200, ""),
                http_request=_fake_bgm_req,
            )
            summary = svc.run_feeds([bgm_feed])
            self.assertEqual(summary["failed_count"], 0)
            self.assertEqual(summary["subscribed_count"], 1)  # 仅《恶女不才》S1 创建订阅
            items_by_bgm = {it["bangumi_id"]: it for it in summary["feeds"][0]["items"]}
            self.assertEqual(items_by_bgm["6001"]["status"], "skipped")
            self.assertIn("尚未录入第 3 季集数", items_by_bgm["6001"]["reason"])
            self.assertEqual(items_by_bgm["6002"]["status"], "subscribed")
            self.assertEqual(items_by_bgm["6002"]["season"], 1)
            self.assertEqual(len(add_calls), 1)
            self.assertEqual(add_calls[0]["media_id"], "286345")
            self.assertEqual(add_calls[0]["season"], 1)
            # 未建季条目不得进入取消保护键，待 TMDB 建季后才能自动重试
            self.assertFalse(any("205050" in k for k in summary["newly_subscribed_keys"]))
        finally:
            rs_mod.MediaChain = old_mc
            rs_mod.SubscribeChain = old_sc

        # 3. 识别失败同轮跨榜去重 + 24h 跨天失败冷却 + 手动刷新穿透恢复清理
        rec_calls = []
        allow_recover = {"ok": False}

        class _FailTrackBridge(FakeMediaBridge):
            def recognize(self, item):
                rec_calls.append((item.title, item.douban_id, item.bangumi_id))
                if allow_recover["ok"] and item.douban_id == "38645712":
                    return {
                        "tmdb_id": "778899",
                        "douban_id": "38645712",
                        "title": "喜人奇妙夜3",
                        "year": "2026",
                        "media_type": "tv",
                        "season": 3,
                        "season_episodes_ready": True,
                        "confident": True,
                    }
                return None

        rss_dup_fail = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>豆瓣综艺</title>
<item><title>喜人奇妙夜3 (2026)</title><link>https://movie.douban.com/subject/38645712/</link><guid>douban-38645712</guid><description>豆瓣 8.0</description></item>
</channel></rss>"""
        f_db1 = FeedConfig(
            id="db_v1", name="豆瓣国内综艺", section="tv", source="douban", media_type="tv",
            url="https://demo.workers.dev/douban/variety", enabled=True, subscribe=True,
        )
        f_db2 = FeedConfig(
            id="db_v2", name="豆瓣实时热门电视", section="tv", source="douban", media_type="tv",
            url="https://demo.workers.dev/douban/tv_hot", enabled=True, subscribe=True,
        )

        # 3a) 首轮刷新：同一失败条目跨 2 个榜单，只调用 1 次 recognize，且只计 1 次失败
        t0 = _dt(2027, 1, 2, 8, 0, 0)
        bridge_f = _FailTrackBridge()
        svc_r1 = RankingSyncService(
            config={"auto_subscribe": True},
            bridge=bridge_f,
            http_get=lambda url, timeout=15: FakeResponse(200, rss_dup_fail),
            http_request=lambda **kw: FakeResponse(200, json_data={}),
            recognize_fail_cache={},
            bypass_fail_cooldown=False,
            now_fn=lambda: t0,
        )
        sum_r1 = svc_r1.run_feeds([f_db1, f_db2])
        self.assertEqual(len(rec_calls), 1)
        self.assertEqual(sum_r1["failed_count"], 1)
        self.assertEqual(sum_r1["feeds"][1]["items"][0]["status"], "failed")
        self.assertIn("来自多个榜单", sum_r1["feeds"][1]["items"][0]["reason"])
        self.assertTrue(svc_r1.recognize_fail_cache_dirty)
        fail_cache = prune_recognize_fail_cache(svc_r1.recognize_fail_cache, max_entries=100)
        self.assertTrue(any("38645712" in k for k in fail_cache))

        # 3b) 6 小时后定时刷新（冷却期内）：0 次 recognize 调用、0 次失败报错
        rec_calls.clear()
        t_cool = _dt(2027, 1, 2, 14, 0, 0)
        svc_r2 = RankingSyncService(
            config={"auto_subscribe": True},
            bridge=bridge_f,
            http_get=lambda url, timeout=15: FakeResponse(200, rss_dup_fail),
            http_request=lambda **kw: FakeResponse(200, json_data={}),
            recognize_fail_cache=fail_cache,
            bypass_fail_cooldown=False,
            now_fn=lambda: t_cool,
        )
        sum_r2 = svc_r2.run_feeds([f_db1, f_db2])
        self.assertEqual(len(rec_calls), 0)
        self.assertEqual(sum_r2["failed_count"], 0)
        self.assertEqual(sum_r2["feeds"][0]["items"][0]["status"], "skipped")
        self.assertIn("冷却跳过", sum_r2["feeds"][0]["items"][0]["reason"])

        # 3c) 冷却期内手动刷新（bypass_fail_cooldown=True）且条目恢复可识别：穿透重试成功并清理冷却缓存
        allow_recover["ok"] = True
        svc_r3 = RankingSyncService(
            config={"auto_subscribe": True},
            bridge=bridge_f,
            http_get=lambda url, timeout=15: FakeResponse(200, rss_dup_fail),
            http_request=lambda **kw: FakeResponse(200, json_data={}),
            recognize_fail_cache=fail_cache,
            bypass_fail_cooldown=True,
            now_fn=lambda: t_cool,
        )
        sum_r3 = svc_r3.run_feeds([f_db1, f_db2])
        self.assertEqual(len(rec_calls), 1)
        self.assertEqual(sum_r3["subscribed_count"], 1)
        self.assertEqual(sum_r3["failed_count"], 0)
        self.assertEqual(svc_r3.recognize_fail_cache, {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
