"""
榜单订阅助手 - 自动化测试套件
覆盖：手动刷新、定时配置、跨榜去重、电影/剧集隔离、BangumiTV API 缓存/待确认、RSS 失败容错、敏感信息脱敏、历史截断与通知生成。
"""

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
    sys.modules["app.sdk.network"].RequestUtils = object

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

from rankingsubscribe import RankingSubscribe  # noqa: E402
from rankingsubscribe.bangumi_client import BangumiClient  # noqa: E402
from rankingsubscribe.models import (  # noqa: E402
    FeedConfig,
    RankingItem,
    mask_url,
    normalize_title,
    sanitize_log_text,
)
from rankingsubscribe.rss_parser import parse_rss_xml  # noqa: E402
from rankingsubscribe.service import (  # noqa: E402
    RankingSyncService,
    append_history,
    build_effective_feeds,
    build_notification_payload,
    format_summary_notification,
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

        state_resp = plugin.api_state()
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

        # 2. 富通知载荷：只把真正本次新增的《新上映大片》列入新增清单，并带上其海报与结构化块
        payload = build_notification_payload(summary)
        self.assertEqual(payload["image"], "https://image.tmdb.org/t/p/w500/new_movie.jpg")
        self.assertEqual(payload["template_vars"]["subscribed_count"], 1)
        self.assertEqual(payload["template_vars"]["subscribed_titles"], ["新上映大片"])
        self.assertIn("《新上映大片》", payload["text"])
        self.assertNotIn("《欢迎来龙餐馆》", payload["text"])
        block_titles = [b["title"] for b in payload["blocks"]]
        self.assertTrue(any("本次新增订阅" in t for t in block_titles))
        self.assertTrue(any("榜单明细" in t for t in block_titles))


if __name__ == "__main__":
    unittest.main(verbosity=2)
