"""
榜单订阅助手 - 默认配置与海报代理工具
（自 v3.1.0 起全面切换为 MoviePilot V3 独立 Vue 3 联邦前端，原旧版静态 Vuetify 弹窗已移除）
"""

from typing import Any, Dict, List, Tuple
from urllib.parse import quote

from .presets import (
    DEFAULT_BANGUMI_API_BASE,
    DEFAULT_CRON,
    DEFAULT_WORKER_BASE_URL,
    PRESET_BANGUMI_FEEDS,
    PRESET_MOVIE_FEEDS,
    PRESET_TV_FEEDS,
)


def _resolve_poster_url(poster: str) -> str:
    """豆瓣与 Bangumi 图片存在防盗链，通过 MoviePilot 内置图片代理加载并缓存。"""
    url = (poster or "").strip()
    if not url:
        return ""
    lower = url.lower()
    if any(host in lower for host in ("doubanio.com", "douban.com", "bgm.tv", "bangumi.tv")):
        return f"/api/v1/system/img/1?imgurl={quote(url, safe='')}&cache=true"
    return url


def get_default_config() -> Dict[str, Any]:
    """返回榜单订阅助手完整默认配置模型（供 init_plugin 与 Vue Config 页面共用）。"""
    return {
        "enabled": False,
        "schedule_enabled": True,
        "cron": DEFAULT_CRON,
        "notify": True,
        "only_movie": False,
        "auto_subscribe": False,
        "movie_wait_home_release": False,
        "movie_release_lead_days": 3,
        "movie_release_fallback_days": 45,
        "run_once": False,
        "default_limit": 10,
        "min_rating": "",
        "min_votes": "",
        "request_timeout": 15,
        "tv_season_mode": "auto",
        "worker_base_url": DEFAULT_WORKER_BASE_URL,
        "worker_rss_token": "",
        "enabled_movie_feeds": [f["id"] for f in PRESET_MOVIE_FEEDS if f.get("default_enabled")],
        "enabled_tv_feeds": [f["id"] for f in PRESET_TV_FEEDS if f.get("default_enabled")],
        "custom_feeds_text": "",
        "blacklist_keywords": "",
        "blacklist_hide_cards": False,
        "bgm_enabled": True,
        "bgm_api_base": DEFAULT_BANGUMI_API_BASE,
        "bgm_access_token": "",
        "bgm_limit": 10,
        "bgm_min_rating": "",
        "bgm_min_votes": "",
        "bgm_only_anime": True,
        "bgm_only_current_season": False,
        "enabled_bgm_feeds": [f["id"] for f in PRESET_BANGUMI_FEEDS if f.get("default_enabled")],
    }


def build_form() -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """兼容旧调用签名：Vue 模式下仅返回默认配置字典。"""
    return [], get_default_config()
