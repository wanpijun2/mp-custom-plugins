"""
榜单订阅助手 - MoviePilot V3 官方插件入口
支持 TMDB RSS、豆瓣 RSS（含混合榜）及 BangumiTV 官方 API 的电影/剧集/动漫/综艺自动订阅。
"""

import json
import re
import threading
import time
import asyncio
import copy
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from apscheduler.triggers.cron import CronTrigger
try:
    from fastapi import Body, Depends, HTTPException
    from fastapi.params import Depends as _FastAPIDepends
except Exception:  # pragma: no cover
    def Body(default: Any = None, **kwargs: Any) -> Any:
        return default

    def Depends(dependency: Any = None, **kwargs: Any) -> Any:
        return dependency

    class HTTPException(Exception):  # type: ignore[no-redef]
        def __init__(self, status_code: int = 403, detail: str = ""):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail

    _FastAPIDepends = None  # type: ignore[assignment]

try:
    from .api_models import PluginApiResponse
except Exception:  # pragma: no cover
    PluginApiResponse = None  # type: ignore[assignment,misc]

try:
    from app.api.dependencies.auth import (
        get_current_active_superuser as _HOST_REQUIRE_SUPERUSER,
        get_current_active_user as _HOST_GET_CURRENT_USER,
    )
except Exception:  # pragma: no cover
    _HOST_REQUIRE_SUPERUSER = None
    _HOST_GET_CURRENT_USER = None

try:
    from app.api.dependencies.auth import (
        get_current_active_user_async as _HOST_GET_CURRENT_USER_ASYNC,
    )
except Exception:  # pragma: no cover
    _HOST_GET_CURRENT_USER_ASYNC = None


def _noop_current_user() -> Any:
    return None


_CURRENT_USER_DEP = _HOST_GET_CURRENT_USER or _noop_current_user
_CURRENT_USER_ASYNC_DEP = _HOST_GET_CURRENT_USER_ASYNC or _CURRENT_USER_DEP


def _unwrap_user_arg(user: Any) -> Any:
    if _FastAPIDepends is not None and isinstance(user, _FastAPIDepends):
        return None
    if user in (_noop_current_user, _HOST_GET_CURRENT_USER, _HOST_GET_CURRENT_USER_ASYNC):
        return None
    return user


def _reject_missing_admin_auth() -> Any:
    """宿主管理员依赖导入失败时严格 fail-closed，拒绝所有写操作。"""
    raise HTTPException(status_code=403, detail="管理员权限校验不可用")


def _is_admin_user(user: Any) -> bool:
    """严格 fail-closed：仅明确传入已激活超级管理员对象时返回 True，None 或未知对象一律返回 False。"""
    resolved = _unwrap_user_arg(user)
    if resolved is None:
        return False
    return _auth_is_admin_user(resolved)


def _subscription_scope(user: Any) -> Tuple[Optional[str], Optional[str]]:
    """返回订阅查询范围，普通用户绝不以两个 None 进入全局查询。"""
    resolved = _unwrap_user_arg(user)
    return _auth_subscription_scope(resolved)

from app.chain.media import MediaChain
from app.chain.subscribe import SubscribeChain
from app.schemas.types import MediaSource, MediaType, MessageType
try:
    from app.schemas.message import (
        NotificationBlock,
        NotificationContent,
        NotificationField,
        PluginNotificationSample,
        PluginNotificationType,
    )
except Exception:  # pragma: no cover
    NotificationBlock = None  # type: ignore[assignment]
    NotificationContent = None  # type: ignore[assignment]
    NotificationField = None  # type: ignore[assignment]
    PluginNotificationSample = None  # type: ignore[assignment]
    PluginNotificationType = None  # type: ignore[assignment]
from app.sdk.config import settings
from app.sdk.logging import logger
from app.sdk.media import MetaInfo
from app.sdk.network import RequestUtils
from app.sdk.plugin import _PluginBase

from .models import RankingItem, sanitize_log_text
from .auth_helpers import (
    is_admin_user as _auth_is_admin_user,
    subscription_scope as _auth_subscription_scope,
)
from .presets import (
    DEFAULT_CRON,
    PRESET_BANGUMI_FEEDS,
    PRESET_MOVIE_FEEDS,
    PRESET_TV_FEEDS,
    SECTION_BANGUMI,
    SECTION_MOVIE,
    SECTION_TV,
)
from .service import (
    RankingSyncService,
    add_blacklist_rule_text,
    append_history,
    build_blacklist_rule_from_payload,
    build_effective_feeds,
    build_notification_payload,
    format_summary_notification,
    match_blacklist_item,
    parse_blacklist_rules,
    prune_recognize_fail_cache,
    prune_release_cache,
    remove_blacklist_rules_text,
    subscribe_history_keys,
)
from .ui import _resolve_poster_url, build_form


_SEASON_SUFFIX_RE = re.compile(
    r"(?:\s*(?:第\s*[一二三四五六七八九十百0-9]+\s*(?:季|部分)|Season\s*\d+|\d{1,2}(?:st|nd|rd|th)\s+Season|Part\s*\d+|Cour\s*\d+|S\d{1,2}|[\u2160-\u216b\u2170-\u217b]))+\s*$",
    re.IGNORECASE,
)


def _strip_season_title(title: str) -> str:
    """去掉剧集标题末尾的季号或分割放送后缀（第二季 / 第2部分 / 3rd Season / Part 2 / S02 / Ⅱ），用于 TMDB 反查与订阅对齐。"""
    raw = str(title or "").strip()
    cleaned = _SEASON_SUFFIX_RE.sub("", raw).strip()
    return cleaned or raw


def _norm_media_source(raw: Any) -> str:
    """将 MoviePilot V3 媒体来源字段统一规范为 tmdb / douban / bangumi。"""
    val = str(raw or "").strip().lower()
    if val in ("themoviedb", "tmdb"):
        return "tmdb"
    if val == "douban":
        return "douban"
    if val in ("bangumi", "bgm"):
        return "bangumi"
    return val


def _season_dict_has_season(seasons: Any, season_num: Optional[int]) -> bool:
    """
    判断 ExistMediaInfo.seasons / MediaServerItem.seasoninfo 中目标季是否存在有效集数。
    兼容 int 与 str 键；明确指定 season_num 时严格只检查目标季，绝不因其他季存在而误判。
    """
    if not isinstance(seasons, dict) or not seasons:
        return False
    if season_num is not None:
        try:
            target = int(season_num)
        except (TypeError, ValueError):
            target = 0
        if target > 0:
            eps = seasons.get(target)
            if eps is None:
                eps = seasons.get(str(target))
            return bool(eps)
    return any(bool(eps) for eps in seasons.values())


def _has_season_episodes(mediainfo: Any, season: Optional[int]) -> bool:
    """检查 MediaInfo.seasons 中目标季是否包含有效集数（兼容 int / str 键）。"""
    if not mediainfo or not season:
        return False
    seasons = getattr(mediainfo, "seasons", None)
    return _season_dict_has_season(seasons, season)


def _candidate_season_episode_group_ids(
    mediainfo: Any, target_season: int, max_candidates: int = 3
) -> List[str]:
    """
    从 TMDB MediaInfo.episode_groups 中筛选 type == 6（Seasons 剧集组）候选 ID。
    优先尝试分组数量覆盖目标季（group_count >= target_season）及名称含 Season/季 的组。
    """
    raw_groups = getattr(mediainfo, "episode_groups", None)
    if not isinstance(raw_groups, list) or not raw_groups:
        return []
    candidates: List[Tuple[Tuple[int, int, int, int], str]] = []
    seen: set = set()
    for idx, grp in enumerate(raw_groups):
        if isinstance(grp, dict):
            g_id = str(grp.get("id") or "").strip()
            g_type = grp.get("type")
            g_name = str(grp.get("name") or "")
            g_count = grp.get("group_count")
            ep_count = grp.get("episode_count")
        else:
            g_id = str(getattr(grp, "id", "") or "").strip()
            g_type = getattr(grp, "type", None)
            g_name = str(getattr(grp, "name", "") or "")
            g_count = getattr(grp, "group_count", None)
            ep_count = getattr(grp, "episode_count", None)
        if not g_id or g_id in seen:
            continue
        try:
            if int(g_type) != 6:
                continue
        except (TypeError, ValueError):
            continue
        seen.add(g_id)
        try:
            gc_val = int(g_count) if g_count is not None else 0
        except (TypeError, ValueError):
            gc_val = 0
        try:
            ep_val = int(ep_count) if ep_count is not None else 0
        except (TypeError, ValueError):
            ep_val = 0
        covers_season = 0 if (gc_val >= int(target_season)) else (1 if gc_val == 0 else 2)
        name_hint = 0 if ("season" in g_name.lower() or "季" in g_name) else 1
        candidates.append(((covers_season, name_hint, -ep_val, idx), g_id))
    candidates.sort(key=lambda pair: pair[0])
    return [gid for _, gid in candidates[: max(1, max_candidates)]]


def _resolve_federation_assets_path() -> str:
    """读取构建生成的 dist/federation.json，返回带内容哈希的联邦资源目录以彻底避免浏览器/宿主旧缓存。"""
    plugin_dir = Path(__file__).resolve().parent
    manifest_file = plugin_dir / "dist" / "federation.json"
    if manifest_file.is_file():
        try:
            data = json.loads(manifest_file.read_text(encoding="utf-8"))
            rel_path = str(data.get("path") or "").strip().strip("/")
            if rel_path and (plugin_dir / rel_path / "remoteEntry.js").is_file():
                return rel_path
        except Exception:
            pass
    return "dist/assets"


class _MoviePilotV3Bridge:
    """MoviePilot V3 标准媒体识别与订阅桥接器（不直接操作核心数据库表）。"""

    def __init__(self, username: str = "admin"):
        self._media_chain = MediaChain()
        self._subscribe_chain = SubscribeChain()
        self._username = username

    def recognize(self, item: RankingItem) -> Optional[Dict[str, Any]]:
        mtype = MediaType.TV if item.media_type == "tv" else MediaType.MOVIE
        meta = MetaInfo(title=item.title)
        meta.type = mtype
        if item.year:
            meta.year = str(item.year)
        if mtype == MediaType.TV and item.season:
            meta.begin_season = int(item.season)

        mediainfo = None
        confident = True

        # 按需求文档优先级识别：TMDB -> Douban -> Bangumi -> 标题+年份
        # 优先使用 MoviePilot V3 公开门面 recognize_by_meta，兼容官方 V3 与 Lite
        try:
            if item.tmdb_id:
                mediainfo = self._media_chain.recognize_by_meta(
                    metainfo=meta,
                    mtype=mtype,
                    media_source=MediaSource.TMDB,
                    media_id=str(item.tmdb_id),
                )
            elif item.douban_id:
                mediainfo = self._media_chain.recognize_by_meta(
                    metainfo=meta,
                    mtype=mtype,
                    media_source=MediaSource.Douban,
                    media_id=str(item.douban_id),
                )
            elif item.bangumi_id:
                mediainfo = self._media_chain.recognize_by_meta(
                    metainfo=meta,
                    mtype=mtype,
                    media_source=MediaSource.Bangumi,
                    media_id=str(item.bangumi_id),
                )
            if not mediainfo:
                mediainfo = self._media_chain.recognize_by_meta(metainfo=meta, mtype=mtype)
                # Bangumi 仅靠标题匹配且未反查出明确 ID 时降低置信度，进入待确认池
                if item.source == "bangumi" and mediainfo and not (
                    getattr(mediainfo, "tmdb_id", None) or getattr(mediainfo, "bangumi_id", None)
                ):
                    confident = False
        except Exception as exc:
            logger.warning(f"[榜单订阅助手] 媒体识别异常（{item.title}）：{sanitize_log_text(str(exc))}")
            return None

        if not mediainfo:
            return None

        rec_type = "tv" if getattr(mediainfo, "type", None) == MediaType.TV else "movie"
        tmdb_id = getattr(mediainfo, "tmdb_id", None)
        douban_id = getattr(mediainfo, "douban_id", None)
        bangumi_id = getattr(mediainfo, "bangumi_id", None)
        tmdb_mediainfo = mediainfo if tmdb_id else None

        # 豆瓣 / Bangumi 条目（尤其是多季剧集）通常不含 tmdb_id，导致详情页没有“季/集数”列表，
        # 也无法读取 TMDB 剧集组与精准核对 TMDB 订阅；用去季号后的干净标题反查一次 TMDB。
        if not tmdb_id:
            clean_title = _strip_season_title(getattr(mediainfo, "title", None) or item.title)
            try:
                tmdb_meta = MetaInfo(title=clean_title)
                tmdb_meta.type = mtype
                if rec_type == "movie" and (getattr(mediainfo, "year", None) or item.year):
                    tmdb_meta.year = str(getattr(mediainfo, "year", None) or item.year)
                tmdb_info = self._media_chain.recognize_by_meta(
                    metainfo=tmdb_meta,
                    mtype=mtype,
                    media_source=MediaSource.TMDB,
                )
                if tmdb_info and getattr(tmdb_info, "tmdb_id", None):
                    tmdb_id = getattr(tmdb_info, "tmdb_id")
                    tmdb_mediainfo = tmdb_info
            except Exception as exc:
                logger.debug(f"[榜单订阅助手] 反查 TMDB ID 失败（{clean_title}）：{sanitize_log_text(str(exc))}")

        season = item.season
        if rec_type == "tv" and not season:
            seasons = getattr(tmdb_mediainfo or mediainfo, "seasons", None)
            if isinstance(seasons, dict) and seasons:
                valid_s = [int(k) for k in seasons.keys() if str(k).isdigit() and int(k) > 0]
                season = max(valid_s) if valid_s else 1
            else:
                season = 1

        # 剧集组（TMDB Episode Group type=6）回退与目标季集数预检：
        # 针对《药屋少女的呢喃》《冰之城墙》等在 TMDB 标准季表把多季合并进 S1 的长篇番剧，
        # 当目标季在标准季表无集数时，自动尝试匹配的 type=6 剧集组重新识别，确保查重与建订阅使用完整身份；
        # 若标准季表与剧集组均尚未录入目标季集数（如未开播新番），标记 season_episodes_ready=False 供上层跳过等待。
        episode_group = ""
        season_episodes_ready = True
        if rec_type == "tv" and tmdb_id and season and tmdb_mediainfo is not None:
            if (
                not _has_season_episodes(tmdb_mediainfo, season)
                and not getattr(tmdb_mediainfo, "episode_groups", None)
            ):
                # 兜底：若初始识别（如 Bangumi/豆瓣）虽含 tmdb_id 但未携带 TMDB 季表与剧集组，先按 TMDB 源补拉一次
                try:
                    ref_meta = MetaInfo(
                        title=_strip_season_title(
                            getattr(tmdb_mediainfo, "title", None)
                            or getattr(mediainfo, "title", None)
                            or item.title
                        )
                    )
                    ref_meta.type = MediaType.TV
                    ref_meta.begin_season = int(season)
                    refreshed = self._media_chain.recognize_by_meta(
                        metainfo=ref_meta,
                        mtype=MediaType.TV,
                        media_source=MediaSource.TMDB,
                        media_id=str(tmdb_id),
                    )
                    if refreshed:
                        tmdb_mediainfo = refreshed
                except Exception as exc:
                    logger.debug(
                        f"[榜单订阅助手] 补拉 TMDB 剧集组信息失败（{tmdb_id}）：{sanitize_log_text(str(exc))}"
                    )
            if _has_season_episodes(tmdb_mediainfo, season):
                episode_group = str(getattr(tmdb_mediainfo, "episode_group", None) or "").strip()
                season_episodes_ready = True
            else:
                cand_groups = _candidate_season_episode_group_ids(tmdb_mediainfo, int(season))
                base_title = _strip_season_title(
                    getattr(tmdb_mediainfo, "title", None)
                    or getattr(mediainfo, "title", None)
                    or item.title
                )
                matched_eg = False
                for eg_id in cand_groups:
                    try:
                        eg_meta = MetaInfo(title=base_title)
                        eg_meta.type = MediaType.TV
                        eg_meta.begin_season = int(season)
                        eg_info = self._media_chain.recognize_by_meta(
                            metainfo=eg_meta,
                            mtype=MediaType.TV,
                            media_source=MediaSource.TMDB,
                            media_id=str(tmdb_id),
                            episode_group=eg_id,
                        )
                    except TypeError:
                        # 兼容不支持 episode_group 关键字参数的旧版宿主
                        break
                    except Exception as exc:
                        logger.debug(
                            f"[榜单订阅助手] 尝试 TMDB 剧集组失败（{base_title} / {eg_id}）：{sanitize_log_text(str(exc))}"
                        )
                        continue
                    if eg_info and _has_season_episodes(eg_info, season):
                        tmdb_mediainfo = eg_info
                        episode_group = str(getattr(eg_info, "episode_group", None) or eg_id).strip()
                        matched_eg = True
                        logger.info(
                            f"[榜单订阅助手] 「{base_title}」第 {int(season)} 季在 TMDB 标准季表无集数，已自动匹配剧集组 {episode_group}"
                        )
                        break
                if not matched_eg and isinstance(getattr(tmdb_mediainfo, "seasons", None), dict):
                    season_episodes_ready = False

        primary_mi = tmdb_mediainfo or mediainfo
        alt_mi = mediainfo if mediainfo is not primary_mi else None

        mp_detail = ""
        title_q = _strip_season_title(getattr(mediainfo, "title", None) or getattr(primary_mi, "title", None) or item.title) if (tmdb_id and rec_type == "tv") else (getattr(mediainfo, "title", None) or getattr(primary_mi, "title", None) or item.title)
        year_q = str(getattr(mediainfo, "year", "") or getattr(primary_mi, "year", "") or item.year)
        type_q = "电视剧" if rec_type == "tv" else "电影"
        if tmdb_id:
            mp_detail = f"#/media?media_source=themoviedb&media_id={tmdb_id}&title={quote(title_q)}&year={quote(year_q)}&type={quote(type_q)}"
        elif douban_id:
            mp_detail = f"#/media?media_source=douban&media_id={douban_id}&title={quote(title_q)}&year={quote(year_q)}&type={quote(type_q)}"
        elif bangumi_id:
            mp_detail = f"#/media?media_source=bangumi&media_id={bangumi_id}&title={quote(title_q)}&year={quote(year_q)}&type={quote(type_q)}"

        status_raw = str(getattr(primary_mi, "status", "") or getattr(mediainfo, "status", "") or "")
        airing_status = ""
        if status_raw in ("Returning Series", "In Production", "Planned"):
            airing_status = "airing"
        elif status_raw in ("Ended", "Canceled"):
            airing_status = "ended"

        return {
            "tmdb_id": str(tmdb_id) if tmdb_id else None,
            "imdb_id": getattr(primary_mi, "imdb_id", None) or getattr(mediainfo, "imdb_id", None),
            "douban_id": str(douban_id) if douban_id else None,
            "bangumi_id": str(bangumi_id) if bangumi_id else None,
            "title": getattr(mediainfo, "title", None) or getattr(primary_mi, "title", None) or item.title,
            "original_title": getattr(mediainfo, "original_title", None) or getattr(primary_mi, "original_title", None) or "",
            "year": str(getattr(mediainfo, "year", "") or getattr(primary_mi, "year", "") or item.year),
            "media_type": rec_type,
            "poster": getattr(mediainfo, "poster_path", None) or getattr(primary_mi, "poster_path", None) or "",
            "overview": getattr(mediainfo, "overview", None) or getattr(primary_mi, "overview", None) or "",
            "vote_average": getattr(mediainfo, "vote_average", None) or getattr(primary_mi, "vote_average", None),
            "vote_count": getattr(mediainfo, "vote_count", None) or getattr(primary_mi, "vote_count", None),
            "season": season,
            "episode_group": episode_group,
            "season_episodes_ready": season_episodes_ready,
            "airing_status": airing_status,
            "mp_detail_path": mp_detail,
            "confident": confident,
            "_raw_mediainfo": primary_mi,
            "_alt_mediainfo": alt_mi,
        }

    def subscribe_exists(self, recognized: Dict[str, Any], item: RankingItem) -> bool:
        """仅检查 MoviePilot 订阅列表是否已存在（同时校验 TMDB/剧集组主身份与原始来源身份）。"""
        candidates = [
            mi
            for mi in (recognized.get("_raw_mediainfo"), recognized.get("_alt_mediainfo"))
            if mi is not None
        ]
        if not candidates:
            return False
        meta = MetaInfo(title=recognized.get("title") or item.title)
        if recognized.get("media_type") == "tv":
            meta.type = MediaType.TV
            if recognized.get("season"):
                meta.begin_season = int(recognized["season"])
        else:
            meta.type = MediaType.MOVIE
        for mediainfo in candidates:
            try:
                if bool(SubscribeChain.exists(mediainfo=mediainfo, meta=meta)):
                    return True
            except Exception as exc:
                logger.warning(f"[榜单订阅助手] 检查订阅是否存在异常：{sanitize_log_text(str(exc))}")
        return False

    def media_library_exists(self, recognized: Dict[str, Any]) -> bool:
        """按 MoviePilot V3 官方 ExistMediaInfo(type, seasons, server_type, server, itemid) 判断媒体库是否已入库。"""
        candidates = [
            mi
            for mi in (recognized.get("_raw_mediainfo"), recognized.get("_alt_mediainfo"))
            if mi is not None
        ]
        if not candidates:
            return False
        for mediainfo in candidates:
            try:
                exist_info = self._media_chain.media_exists(mediainfo=mediainfo)
                if not exist_info:
                    continue
                if recognized.get("media_type") == "tv":
                    seasons = getattr(exist_info, "seasons", None)
                    if isinstance(seasons, dict):
                        season_num = recognized.get("season")
                        try:
                            s_int = int(season_num) if season_num else None
                        except (TypeError, ValueError):
                            s_int = None
                        if _season_dict_has_season(seasons, s_int):
                            return True
                        continue
                if bool(
                    getattr(exist_info, "itemid", None)
                    or getattr(exist_info, "server", None)
                    or getattr(exist_info, "server_type", None)
                ):
                    return True
            except Exception as exc:
                logger.warning(f"[榜单订阅助手] 刷新媒体库状态异常：{sanitize_log_text(str(exc))}")
        return False

    def add_subscribe(self, recognized: Dict[str, Any], item: RankingItem) -> Tuple[bool, str]:
        mtype = MediaType.TV if recognized.get("media_type") == "tv" else MediaType.MOVIE
        season = int(recognized["season"]) if (mtype == MediaType.TV and recognized.get("season")) else None
        episode_group = (
            str(recognized.get("episode_group") or "").strip() or None
            if mtype == MediaType.TV
            else None
        )

        media_source = None
        media_id = None
        if recognized.get("tmdb_id"):
            media_source = MediaSource.TMDB
            media_id = str(recognized["tmdb_id"])
        elif recognized.get("douban_id"):
            media_source = MediaSource.Douban
            media_id = str(recognized["douban_id"])
        elif recognized.get("bangumi_id"):
            media_source = MediaSource.Bangumi
            media_id = str(recognized["bangumi_id"])

        add_kwargs: Dict[str, Any] = {
            "title": recognized.get("title") or item.title,
            "year": str(recognized.get("year") or item.year),
            "mtype": mtype,
            "season": season,
            "username": self._username,
            "message": False,
            "exist_ok": True,
            "media_source": media_source,
            "media_id": media_id,
        }
        if episode_group:
            add_kwargs["episode_group"] = episode_group

        try:
            try:
                sid, message = self._subscribe_chain.add(**add_kwargs)
            except TypeError:
                if "episode_group" in add_kwargs:
                    add_kwargs.pop("episode_group", None)
                    sid, message = self._subscribe_chain.add(**add_kwargs)
                else:
                    raise
            if sid:
                return True, message or "新增订阅成功"
            return False, message or "订阅接口返回空 ID"
        except Exception as exc:
            return False, f"创建订阅异常：{sanitize_log_text(str(exc))}"


class RankingSubscribe(_PluginBase):
    """榜单订阅助手（MoviePilot V3）"""

    plugin_name = "榜单订阅助手"
    plugin_desc = "聚合 TMDB RSS、豆瓣榜单与 BangumiTV 官方 API，支持电影/剧集/动漫/综艺跨榜去重与自动订阅。"
    plugin_icon = "https://raw.githubusercontent.com/wanpijun2/mp-custom-plugins/main/icons/rankingsubscribe_icon.png"
    plugin_version = "3.6.9"
    plugin_author = "wanpijun2"
    author_url = "https://github.com/wanpijun2/mp-custom-plugins"
    plugin_config_prefix = "rankingsubscribe_"
    plugin_order = 20
    # 管理员权限保护（MoviePilot 约定：1 为管理员级，确保普通用户无法篡改配置或触发刷新）
    auth_level = 1

    _DATA_KEY_LATEST = "latest_summary"
    _DATA_KEY_HISTORY = "run_history"
    _DATA_KEY_SUBSCRIPTION_HISTORY = "subscription_history"
    _DATA_KEY_SUBSCRIBED_KEYS = "subscribed_keys"
    _DATA_KEY_PENDING = "pending_confirm"
    _DATA_KEY_RELEASE_CACHE = "movie_release_cache"
    _DATA_KEY_RECOGNIZE_FAIL_CACHE = "recognize_fail_cache"

    def __init__(self):
        super().__init__()
        self._config: Dict[str, Any] = {}
        self._enabled: bool = False
        self._schedule_enabled: bool = True
        self._cron: str = DEFAULT_CRON
        self._notify: bool = True
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._run_generation: int = 0
        self._stop_event = threading.Event()
        self._bg_threads: List[threading.Thread] = []

    def _rotate_generation(self, stop_only: bool = False) -> Tuple[int, threading.Event]:
        """
        推进运行代数并永久置位上一代停止事件。
        旧代后台线程即便网络阻塞数十秒，在插件重新初始化后仍持有旧代已置位 Event 与旧代数，绝不会写入脏数据。
        """
        with self._state_lock:
            self._stop_event.set()
            self._run_generation += 1
            if not stop_only:
                self._stop_event = threading.Event()
            return self._run_generation, self._stop_event

    def _current_generation(self) -> Tuple[int, threading.Event]:
        with self._state_lock:
            return self._run_generation, self._stop_event

    def _spawn_bg_thread(self, target: Any, name: str = "RankingSubscribe-Sync") -> threading.Thread:
        t = threading.Thread(target=target, name=name, daemon=True)
        with self._state_lock:
            self._bg_threads = [th for th in self._bg_threads if th.is_alive()]
            self._bg_threads.append(t)
        t.start()
        return t

    def init_plugin(self, config: Optional[Dict[str, Any]] = None) -> None:
        try:
            gen, stop_evt = self._rotate_generation(stop_only=False)
            _, defaults = build_form()
            merged = dict(defaults)
            if isinstance(config, dict):
                merged.update(config)
            self._config = merged
            self._enabled = bool(merged.get("enabled", False))
            self._schedule_enabled = bool(merged.get("schedule_enabled", True))
            self._cron = str(merged.get("cron") or DEFAULT_CRON).strip()
            self._notify = bool(merged.get("notify", True))
            # 首次启用且尚无缓存，或上次刷新存在失败项（如刚补填 RSS_TOKEN），后台自动拉取一次
            prev_latest = self.get_data(self._DATA_KEY_LATEST) or {}
            if self._enabled and (not prev_latest or prev_latest.get("failed_count", 0) > 0):
                self._spawn_bg_thread(
                    lambda: self.run_scheduled_sync(expected_gen=gen, run_stop_event=stop_evt),
                    name="RankingSubscribe-InitSync",
                )
        except Exception as exc:
            logger.error(f"[榜单订阅助手] 初始化配置失败（已安全降级禁用）：{sanitize_log_text(str(exc))}")
            self._enabled = False

    def get_state(self) -> bool:
        return self._enabled

    @staticmethod
    def get_render_mode() -> Tuple[str, str]:
        """启用 MoviePilot V3 原生 Vue 3 联邦前端渲染（带内容哈希路径防缓存）。"""
        return "vue", _resolve_federation_assets_path()

    def get_sidebar_nav(self) -> List[Dict[str, Any]]:
        """在主界面左侧「发现」导航栏提供全页入口。"""
        if not self.get_state():
            return []
        return [
            {
                "nav_key": "main",
                "title": "榜单订阅",
                "icon": "mdi-movie-star-outline",
                "section": "discovery",
                "permission": "discovery",
                "order": 25,
            }
        ]

    @staticmethod
    def _build_rich_content(payload: Dict[str, Any]) -> Any:
        """将通知字典转换为 MoviePilot V3 原生 NotificationContent 对象。"""
        if not (NotificationContent and NotificationBlock and NotificationField):
            return None
        try:
            fields = [
                NotificationField(
                    label=str(f["label"]),
                    value=str(f["value"]),
                    full_width=bool(f.get("full_width", False)),
                )
                for f in (payload.get("fields") or [])
            ]
            blocks = [
                NotificationBlock(
                    title=b.get("title"),
                    text=b.get("text"),
                    collapsed=bool(b.get("collapsed", False)),
                )
                for b in (payload.get("blocks") or [])
            ]
            return NotificationContent(
                title=payload.get("title"),
                fields=fields,
                blocks=blocks,
                footer=payload.get("footer"),
            )
        except Exception:
            return None

    def get_notification_types(self) -> Optional[List[Any]]:
        """声明插件通知类型，接入 MoviePilot V3 官方「通知模板」设置与预览。"""
        if not (PluginNotificationType and PluginNotificationSample):
            return None
        sample_summary = {
            "started_at": "2026-12-29 08:00:00",
            "finished_at": "2026-12-29 08:00:28",
            "feed_count": 3,
            "subscribed_count": 2,
            "exists_count": 28,
            "filtered_count": 0,
            "pending_confirm_count": 0,
            "failed_count": 0,
            "newly_subscribed_items": [
                {
                    "title": "沙丘2",
                    "year": "2024",
                    "season": None,
                    "media_type": "movie",
                    "rating": 8.3,
                    "poster": None,
                    "feed_name": "外语热门电影",
                },
                {
                    "title": "新生",
                    "year": "2026",
                    "season": 1,
                    "media_type": "tv",
                    "rating": 7.8,
                    "poster": None,
                    "feed_name": "热门剧集",
                },
            ],
            "feeds": [
                {"feed_name": "外语热门电影", "subscribed_count": 1, "exists_count": 9, "failed_count": 0, "pending_confirm_count": 0},
                {"feed_name": "热门剧集", "subscribed_count": 1, "exists_count": 9, "failed_count": 0, "pending_confirm_count": 0},
                {"feed_name": "国产剧", "subscribed_count": 0, "exists_count": 10, "failed_count": 0, "pending_confirm_count": 0},
            ],
        }
        sample_payload = build_notification_payload(sample_summary)
        sample_content = self._build_rich_content(sample_payload)
        return [
            PluginNotificationType(
                type="refresh_summary",
                name="榜单刷新汇总",
                description="定时或手动全部刷新完成后发送一次汇总通知（含新增订阅清单与各榜明细）。",
                sample=PluginNotificationSample(
                    title=sample_payload["title"],
                    text=sample_payload["text"],
                    content=sample_content,
                    variables=sample_payload["template_vars"],
                ),
            )
        ]

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return []

    @staticmethod
    def _admin_route_dependencies() -> List[Any]:
        """为全部写操作接口挂载超级管理员校验依赖（宿主依赖缺失时严格 fail-closed 拒绝访问）。"""
        if _HOST_REQUIRE_SUPERUSER is not None:
            return [Depends(_HOST_REQUIRE_SUPERUSER)]
        return [Depends(_reject_missing_admin_auth)]

    def get_api(self) -> List[Dict[str, Any]]:
        admin_deps = self._admin_route_dependencies()
        routes = [
            {
                "path": "/state",
                "endpoint": self.api_state,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取榜单订阅助手完整页面数据",
                "description": "返回统计、三区榜单海报、待确认池、历史记录与刷新状态",
            },
            {
                "path": "/permissions",
                "endpoint": self.api_permissions,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取插件页面权限",
                "description": "供 MoviePilot V3 发现栏页面按当前登录用户检查管理权限",
            },
            {
                "path": "/presets",
                "endpoint": self.api_presets,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取预置榜单选项列表",
                "description": "供 Vue 配置页面渲染电影、剧集动漫与 BangumiTV 预置榜单选项",
            },
            {
                "path": "/subscribe_item",
                "endpoint": self.api_subscribe_item,
                "methods": ["POST"],
                "auth": "bear",
                "dependencies": admin_deps,
                "summary": "单张海报一键订阅",
                "description": "在榜单海报卡片上直接为指定条目创建 MoviePilot 订阅（仅管理员）",
            },
            {
                "path": "/blacklist_add",
                "endpoint": self.api_blacklist_add,
                "methods": ["POST"],
                "auth": "bear",
                "dependencies": admin_deps,
                "summary": "一键加入订阅黑名单",
                "description": "将指定影片或规则加入订阅黑名单，后续刷新不再自动订阅（仅管理员）",
            },
            {
                "path": "/blacklist_remove",
                "endpoint": self.api_blacklist_remove,
                "methods": ["POST"],
                "auth": "bear",
                "dependencies": admin_deps,
                "summary": "从订阅黑名单移除",
                "description": "将指定影片或规则移出订阅黑名单（仅管理员）",
            },
            {
                "path": "/refresh_all",
                "endpoint": self.api_refresh_all,
                "methods": ["POST"],
                "auth": "bear",
                "dependencies": admin_deps,
                "summary": "一键刷新全部已启用榜单",
                "description": "管理员触发刷新全部电影、剧集与 BangumiTV 榜单（仅管理员）",
            },
            {
                "path": "/refresh_section",
                "endpoint": self.api_refresh_section,
                "methods": ["POST"],
                "auth": "bear",
                "dependencies": admin_deps,
                "summary": "刷新指定分区榜单",
                "description": "按 section（movie/tv/bangumi）刷新对应区域（仅管理员）",
            },
            {
                "path": "/refresh_feed",
                "endpoint": self.api_refresh_feed,
                "methods": ["POST"],
                "auth": "bear",
                "dependencies": admin_deps,
                "summary": "刷新单个榜单",
                "description": "按 feed_id 立即刷新单个榜单（仅管理员）",
            },
            {
                "path": "/retry_failed",
                "endpoint": self.api_retry_failed,
                "methods": ["POST"],
                "auth": "bear",
                "dependencies": admin_deps,
                "summary": "重试最近一次失败项",
                "description": "对最近刷新中失败的榜单或条目重新执行识别与订阅（仅管理员）",
            },
            {
                "path": "/confirm_pending",
                "endpoint": self.api_confirm_pending,
                "methods": ["POST"],
                "auth": "bear",
                "dependencies": admin_deps,
                "summary": "手动确认 Bangumi 待确认项并订阅",
                "description": "根据 primary_key 确认并创建订阅（仅管理员）",
            },
            {
                "path": "/dismiss_pending",
                "endpoint": self.api_dismiss_pending,
                "methods": ["POST"],
                "auth": "bear",
                "dependencies": admin_deps,
                "summary": "忽略待确认项",
                "description": "从待确认列表中移除指定条目（仅管理员）",
            },
            {
                "path": "/clear_history",
                "endpoint": self.api_clear_history,
                "methods": ["POST"],
                "auth": "bear",
                "dependencies": admin_deps,
                "summary": "清空刷新记录",
                "description": "清空插件保存的历史刷新记录（仅管理员）",
            },
        ]
        if PluginApiResponse is not None:
            for route in routes:
                route["response_model"] = PluginApiResponse
        return routes

    def get_service(self) -> List[Dict[str, Any]]:
        if self._enabled and self._schedule_enabled and self._cron:
            try:
                if self._cron.count(" ") == 4:
                    return [
                        {
                            "id": "RankingSubscribe",
                            "name": "榜单订阅助手定时刷新",
                            "trigger": CronTrigger.from_crontab(self._cron),
                            "func": self.run_scheduled_sync,
                            "kwargs": {},
                        }
                    ]
            except Exception as exc:
                logger.warning(f"[榜单订阅助手] Cron 表达式无效（{self._cron}）：{exc}")
        return []

    def get_form(self) -> Tuple[Optional[List[Dict[str, Any]]], Dict[str, Any]]:
        _, defaults = build_form()
        return None, defaults

    def get_page(self) -> Optional[List[Dict[str, Any]]]:
        return None

    def stop_service(self) -> None:
        """插件停用或重载时永久置位当前代停止信号、推进代数并等待后台线程短暂收尾。"""
        self._rotate_generation(stop_only=True)
        with self._state_lock:
            threads = list(self._bg_threads)
            self._bg_threads.clear()
        current = threading.current_thread()
        for th in threads:
            if th is not current and th.is_alive():
                th.join(timeout=3.0)

    # ---------- 内部执行逻辑 ----------

    def _build_service(
        self,
        release_cache: Optional[Dict[str, Dict[str, Any]]] = None,
        stop_event: Optional[threading.Event] = None,
        recognize_fail_cache: Optional[Dict[str, Dict[str, Any]]] = None,
        bypass_fail_cooldown: bool = False,
    ) -> RankingSyncService:
        proxies = getattr(settings, "PROXY", None)
        req_timeout = int(self._config.get("request_timeout") or 15)
        req_get = RequestUtils(proxies=proxies, timeout=req_timeout)

        def http_get(url: str, timeout: int = 15):
            return req_get.get_res(url=url)

        def http_request(method: str, url: str, headers=None, params=None, json=None, timeout: int = 15):
            client = RequestUtils(headers=headers, proxies=proxies, timeout=timeout)
            if method.upper() == "POST":
                return client.post_res(url=url, params=params, json=json)
            return client.get_res(url=url, params=params)

        tmdb_api_key = str(getattr(settings, "TMDB_API_KEY", "") or "").strip()
        tmdb_domain = (
            str(getattr(settings, "TMDB_API_DOMAIN", "") or "api.themoviedb.org")
            .strip()
            .replace("https://", "")
            .replace("http://", "")
            .strip("/")
            or "api.themoviedb.org"
        )
        release_timeout = min(req_timeout, 8)

        def tmdb_release_fetcher(tmdb_id: str) -> Optional[Dict[str, Any]]:
            if not tmdb_api_key or not tmdb_id:
                return None
            url = f"https://{tmdb_domain}/3/movie/{tmdb_id}/release_dates"
            res = RequestUtils(proxies=proxies, timeout=release_timeout).get_res(
                url=url,
                params={"api_key": tmdb_api_key},
            )
            if not res or getattr(res, "status_code", 0) != 200:
                return None
            try:
                data = res.json()
                return data if isinstance(data, dict) else None
            except Exception:
                return None

        bridge = _MoviePilotV3Bridge(username=self.plugin_name)
        return RankingSyncService(
            config=self._config,
            bridge=bridge,
            http_get=http_get,
            http_request=http_request,
            logger=logger,
            release_cache=release_cache,
            tmdb_release_fetcher=tmdb_release_fetcher if tmdb_api_key else None,
            stop_event=stop_event if stop_event is not None else self._stop_event,
            recognize_fail_cache=recognize_fail_cache,
            bypass_fail_cooldown=bypass_fail_cooldown,
        )

    def _load_subscribed_keys(self) -> List[str]:
        """读取历史上所有已订阅过的去重键（同时兼容合并旧的 subscription_history）。"""
        keys: List[str] = [
            str(k) for k in (self.get_data(self._DATA_KEY_SUBSCRIBED_KEYS) or []) if k
        ]
        seen = set(keys)
        for entry in self.get_data(self._DATA_KEY_SUBSCRIPTION_HISTORY) or []:
            if not isinstance(entry, dict) or not entry.get("title"):
                continue
            try:
                it = RankingItem(**{k: entry[k] for k in RankingItem.__dataclass_fields__ if k in entry})
                for hk in subscribe_history_keys(it):
                    if hk not in seen:
                        seen.add(hk)
                        keys.append(hk)
            except Exception:
                continue
        return keys

    def _record_subscribed_keys(self, new_keys: List[str]) -> None:
        if not new_keys:
            return
        existing = [str(k) for k in (self.get_data(self._DATA_KEY_SUBSCRIBED_KEYS) or []) if k]
        seen = set(existing)
        for k in new_keys:
            if k and k not in seen:
                seen.add(k)
                existing.append(k)
        # 上限保留最近 2000 个键，控制存储体积
        self.save_data(self._DATA_KEY_SUBSCRIBED_KEYS, existing[-2000:])

    def _is_generation_stale(self, expected_gen: int, run_stop_event: threading.Event) -> bool:
        with self._state_lock:
            return run_stop_event.is_set() or expected_gen != self._run_generation

    def _execute_feeds(
        self,
        target_feeds,
        send_notify: bool = True,
        expected_gen: Optional[int] = None,
        run_stop_event: Optional[threading.Event] = None,
        bypass_fail_cooldown: bool = False,
    ) -> Dict[str, Any]:
        cur_gen, cur_stop = self._current_generation()
        gen = cur_gen if expected_gen is None else expected_gen
        stop_evt = cur_stop if run_stop_event is None else run_stop_event
        if self._is_generation_stale(gen, stop_evt):
            return {"success": False, "message": "插件已停止或已重载，任务已取消"}
        if not self._lock.acquire(blocking=False):
            return {"success": False, "message": "已有刷新任务正在执行，请稍后再试"}
        try:
            if self._is_generation_stale(gen, stop_evt):
                return {"success": False, "message": "插件已停止或已重载，任务已取消"}
            release_cache = self.get_data(self._DATA_KEY_RELEASE_CACHE) or {}
            recognize_fail_cache = self.get_data(self._DATA_KEY_RECOGNIZE_FAIL_CACHE) or {}
            try:
                service = self._build_service(
                    release_cache=release_cache,
                    stop_event=stop_evt,
                    recognize_fail_cache=recognize_fail_cache,
                    bypass_fail_cooldown=bypass_fail_cooldown,
                )
            except TypeError:
                try:
                    service = self._build_service(release_cache=release_cache, stop_event=stop_evt)
                except TypeError:
                    service = self._build_service(release_cache=release_cache)
            existing_pending = self.get_data(self._DATA_KEY_PENDING) or []
            prev_sub_keys = self._load_subscribed_keys()
            summary = service.run_feeds(
                target_feeds,
                existing_pending=existing_pending,
                previously_subscribed_keys=prev_sub_keys,
            )
            if self._is_generation_stale(gen, stop_evt) or summary.get("aborted"):
                logger.info("[榜单订阅助手] 插件已停用或重载，放弃写入旧代任务的缓存与通知")
                return {"success": False, "message": "插件已停止或已重载，刷新任务已中止"}
            self._record_subscribed_keys(summary.get("newly_subscribed_keys") or [])
            if getattr(service, "release_cache_dirty", False):
                self.save_data(
                    self._DATA_KEY_RELEASE_CACHE,
                    prune_release_cache(service.release_cache, max_entries=2000),
                )
            if getattr(service, "recognize_fail_cache_dirty", False):
                self.save_data(
                    self._DATA_KEY_RECOGNIZE_FAIL_CACHE,
                    prune_recognize_fail_cache(service.recognize_fail_cache, max_entries=1000),
                )

            # 合并到 latest_summary（单榜/单区刷新时保留其他已启用榜单最新状态，同时清理已停用的旧榜缓存）
            prev_latest = self.get_data(self._DATA_KEY_LATEST) or {}
            enabled_ids = {f.id for f in build_effective_feeds(self._config) if f.enabled}
            target_ids = {
                f["feed_id"]
                for f in (summary.get("feeds") or [])
                if isinstance(f, dict) and f.get("feed_id")
            }
            keep_ids = enabled_ids | target_ids
            prev_map = {
                f["feed_id"]: f
                for f in (prev_latest.get("feeds") or [])
                if isinstance(f, dict) and f.get("feed_id") and f["feed_id"] in keep_ids
            }
            for f in summary.get("feeds") or []:
                if isinstance(f, dict) and f.get("feed_id"):
                    prev_map[f["feed_id"]] = f

            merged_latest = dict(summary)
            merged_latest["feeds"] = list(prev_map.values())
            self.save_data(self._DATA_KEY_LATEST, merged_latest)
            self.save_data(self._DATA_KEY_PENDING, summary.get("pending_confirm") or [])

            # 保存真正新增的订阅条目，供首页按豆瓣中心风格展示最近订阅。
            new_subscriptions = []
            for feed_record in summary.get("feeds") or []:
                for item in feed_record.get("items") or []:
                    if item.get("status") == "subscribed":
                        entry = dict(item)
                        entry["feed_name"] = feed_record.get("feed_name") or "榜单"
                        entry["subscribed_at"] = summary.get("finished_at") or ""
                        new_subscriptions.append(entry)
            if new_subscriptions:
                old_subscriptions = self.get_data(self._DATA_KEY_SUBSCRIPTION_HISTORY) or []
                self.save_data(
                    self._DATA_KEY_SUBSCRIPTION_HISTORY,
                    (new_subscriptions + old_subscriptions)[:50],
                )

            history = self.get_data(self._DATA_KEY_HISTORY) or []
            self.save_data(self._DATA_KEY_HISTORY, append_history(history, summary))

            if send_notify and self._notify:
                payload = build_notification_payload(summary)
                rich_content = self._build_rich_content(payload)
                try:
                    self.post_message(
                        mtype=MessageType.Subscribe,
                        title=payload["title"],
                        text=payload["text"],
                        image=payload.get("image"),
                        rich_content=rich_content,
                        notice_type="refresh_summary",
                        template_vars=payload["template_vars"],
                    )
                except TypeError:
                    # 兼容不支持 V3 rich_content / notice_type 的旧版宿主
                    self.post_message(
                        mtype=MessageType.Subscribe,
                        title=payload["title"],
                        text=payload["text"],
                        image=payload.get("image"),
                    )
            return {"success": True, "summary": summary}
        except Exception as exc:
            err = sanitize_log_text(str(exc))
            logger.error(f"[榜单订阅助手] 刷新任务异常：{err}")
            return {"success": False, "message": f"刷新失败：{err}"}
        finally:
            self._lock.release()

    def run_scheduled_sync(
        self,
        expected_gen: Optional[int] = None,
        run_stop_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        # 在构建 feeds 前原子锁定代数、停止事件与配置快照，杜绝重载瞬间用旧榜单跑在新代数上的竞态
        with self._state_lock:
            gen = self._run_generation if expected_gen is None else expected_gen
            stop_evt = self._stop_event if run_stop_event is None else run_stop_event
            enabled_snapshot = self._enabled
            config_snapshot = copy.deepcopy(self._config)
        if not enabled_snapshot:
            return {"success": False, "message": "插件未启用"}
        if self._is_generation_stale(gen, stop_evt):
            return {"success": False, "message": "插件已停止或已重载，任务已取消"}
        feeds = [f for f in build_effective_feeds(config_snapshot) if f.enabled]
        if not feeds:
            return {"success": True, "message": "未启用任何榜单"}
        return self._execute_feeds(
            feeds,
            send_notify=True,
            expected_gen=gen,
            run_stop_event=stop_evt,
        )

    @staticmethod
    def _resp(success: bool, message: str = "", data: Any = None) -> Dict[str, Any]:
        """MoviePilot V3 前端标准响应信封（必须包含 success / message / data 三个字段）。"""
        return {
            "success": success,
            "message": message,
            "data": {} if data is None else data,
        }

    def _trigger_async_feeds(self, feeds: List[Any], send_notify: bool, label: str) -> Dict[str, Any]:
        """后台线程执行刷新，接口立即返回，避免前端等待超时误报「刷新失败」。"""
        gen, stop_evt = self._current_generation()
        if stop_evt.is_set():
            return self._resp(False, "插件当前已停止，无法触发刷新")
        if self._lock.locked():
            return self._resp(True, "已有刷新任务正在后台运行，请稍候重新打开查看")

        def _worker():
            self._execute_feeds(
                feeds,
                send_notify=send_notify,
                expected_gen=gen,
                run_stop_event=stop_evt,
                bypass_fail_cooldown=True,
            )

        self._spawn_bg_thread(_worker, name="RankingSubscribe-ManualSync")
        return self._resp(True, f"已在后台开始刷新{label}（共 {len(feeds)} 个榜单），请稍候重新打开查看")

    # ---------- 管理员 API 端点 ----------

    @classmethod
    def _enrich_item_for_vue(
        cls,
        it: Dict[str, Any],
        blacklist_rules: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        from urllib.parse import quote
        item = dict(it)
        item["poster_url"] = _resolve_poster_url(item.get("poster") or "")
        href = item.get("mp_detail_path") or ""
        if href.startswith("/media"):
            href = f"#{href}"
        if not href:
            title = item.get("title") or ""
            year = str(item.get("year") or "")
            type_cn = "电视剧" if item.get("media_type") == "tv" else "电影"
            if item.get("tmdb_id"):
                href = f"#/media?media_source=themoviedb&media_id={item['tmdb_id']}&title={quote(title)}&year={quote(year)}&type={quote(type_cn)}"
            elif item.get("douban_id"):
                href = f"#/media?media_source=douban&media_id={item['douban_id']}&title={quote(title)}&year={quote(year)}&type={quote(type_cn)}"
            elif item.get("bangumi_id"):
                href = f"#/media?media_source=bangumi&media_id={item['bangumi_id']}&title={quote(title)}&year={quote(year)}&type={quote(type_cn)}"
            else:
                href = item.get("detail_url") or ""
        item["mp_href"] = href

        # 按当前生效黑名单规则实时评估卡片屏蔽状态，确保在设置页增删规则或切换隐藏后无需重刷即刻生效
        if blacklist_rules is not None:
            bl_hit = (
                match_blacklist_item(cls._dict_to_ranking_item(item), blacklist_rules)
                if blacklist_rules
                else None
            )
            if bl_hit:
                item["blacklisted_rule"] = bl_hit
                if item.get("status") not in ("exists", "subscribed"):
                    item["status"] = "filtered"
                    item["reason"] = f"命中黑名单：{bl_hit}"
            else:
                item["blacklisted_rule"] = ""
                if item.get("status") == "filtered" and str(item.get("reason") or "").startswith("命中黑名单"):
                    item["status"] = "skipped"
                    item["reason"] = ""
        return item

    def api_permissions(
        self,
        current_user: Any = Depends(_CURRENT_USER_DEP),
    ) -> Dict[str, Any]:
        """按当前登录用户身份返回管理权限（仅超级管理员允许执行刷新/订阅/黑名单等写操作）。"""
        return self._resp(True, "ok", {"can_manage": _is_admin_user(current_user)})

    async def api_state(
        self,
        current_user: Any = Depends(_CURRENT_USER_ASYNC_DEP),
    ) -> Dict[str, Any]:
        feeds = build_effective_feeds(self._config)
        enabled_feeds = [f for f in feeds if f.enabled]
        latest = self.get_data(self._DATA_KEY_LATEST) or {}
        latest = await self._async_sync_current_library_status(latest, current_user)
        history = self.get_data(self._DATA_KEY_HISTORY) or []
        subscription_history = self.get_data(self._DATA_KEY_SUBSCRIPTION_HISTORY) or []
        pending = self.get_data(self._DATA_KEY_PENDING) or []

        rec_map: Dict[str, Dict[str, Any]] = {}
        for rec in (latest.get("feeds") or []):
            if isinstance(rec, dict) and rec.get("feed_id"):
                rec_map[rec["feed_id"]] = rec

        blacklist_rules = parse_blacklist_rules(self._config.get("blacklist_keywords") or "")
        sections: Dict[str, List[Dict[str, Any]]] = {
            SECTION_MOVIE: [],
            SECTION_TV: [],
            SECTION_BANGUMI: [],
        }
        for f in enabled_feeds:
            rec = rec_map.get(f.id, {})
            items = [
                self._enrich_item_for_vue(it, blacklist_rules=blacklist_rules)
                for it in (rec.get("items") or [])
            ]
            sections.setdefault(f.section, []).append(
                {
                    "id": f.id,
                    "name": f.name,
                    "section": f.section,
                    "source": f.source,
                    "media_type": f.media_type,
                    "sort_desc": f.sort_desc,
                    "finished_at": rec.get("finished_at") or "",
                    "fetched_count": rec.get("fetched_count", 0),
                    "subscribed_count": rec.get("subscribed_count", 0),
                    "exists_count": rec.get("exists_count", 0),
                    "failed_count": rec.get("failed_count", 0),
                    "error": rec.get("error") or "",
                    "items": items,
                }
            )

        data = {
            "can_manage": _is_admin_user(current_user),
            "refreshing": self._lock.locked(),
            "enabled": self._enabled,
            "auto_subscribe": bool(self._config.get("auto_subscribe", False)),
            "worker_configured": bool(str(self._config.get("worker_base_url") or "").strip()),
            "blacklist_count": len(blacklist_rules),
            "blacklist_hide_cards": bool(self._config.get("blacklist_hide_cards", False)),
            "last_time": latest.get("finished_at") or "",
            "stats": {
                "enabled_feeds": len(enabled_feeds),
                "subscribed_count": latest.get("subscribed_count", 0),
                "exists_count": latest.get("exists_count", 0) + latest.get("filtered_count", 0),
                "pending_count": len(pending),
                "failed_count": latest.get("failed_count", 0),
            },
            "sections": sections,
            "pending_confirm": pending,
            "history": history[:30],
            "subscription_history": [
                self._enrich_item_for_vue(item) for item in subscription_history[:50]
            ],
        }
        return self._resp(True, "ok", data)

    async def _async_sync_current_library_status(
        self,
        latest: Dict[str, Any],
        current_user: Any = None,
    ) -> Dict[str, Any]:
        """
        优先调用 MoviePilot V3 官方批量异步 Oper（async_card_items / async_card_subscriptions），
        以两次轻量 IN 查询完成全部海报状态校准；老宿主缺少批量接口时自动降级为同步 Oper 查询。
        """
        is_admin = _is_admin_user(current_user)
        if not is_admin:
            # latest_summary 是插件全局共享缓存，普通用户只能在隔离副本上校准展示状态。
            latest = copy.deepcopy(latest)
        feeds_data = latest.get("feeds") or []
        if not feeds_data:
            return latest
        if is_admin:
            now = time.monotonic()
            if now - getattr(self, "_last_library_status_check", 0.0) < 15:
                return latest
            self._last_library_status_check = now

        try:
            try:
                from app.db.oper.mediaserver import MediaServerOper
                from app.db.oper.subscribe import SubscribeOper
            except ImportError:
                from app.db.mediaserver_oper import MediaServerOper
                from app.db.subscribe_oper import SubscribeOper
        except Exception:
            return latest

        media_ids: set = set()
        fallback_titles: set = set()
        include_seasons = False
        has_candidate_items = False
        for feed in feeds_data:
            for raw in feed.get("items") or []:
                if raw.get("status") not in ("exists", "subscribed", "skipped"):
                    continue
                has_candidate_items = True
                is_tv = raw.get("media_type") == "tv"
                if is_tv:
                    include_seasons = True
                for field_name in ("tmdb_id", "douban_id", "bangumi_id"):
                    val = str(raw.get(field_name) or "").strip()
                    if val:
                        media_ids.add(val)
                if not raw.get("tmdb_id"):
                    raw_t = str(raw.get("title") or "").strip()
                    if raw_t:
                        fallback_titles.add(raw_t)
                        stripped_t = _strip_season_title(raw_t)
                        if stripped_t:
                            fallback_titles.add(stripped_t)
        if not has_candidate_items or (not media_ids and not fallback_titles):
            return latest

        ms_oper = MediaServerOper()
        sub_oper = SubscribeOper()
        username, owner_identity = _subscription_scope(current_user)
        if hasattr(ms_oper, "async_card_items") and hasattr(sub_oper, "async_card_subscriptions"):
            changed = False
            try:
                lib_candidates = await ms_oper.async_card_items(
                    media_ids, fallback_titles, include_seasons
                ) or []
                sub_candidates = await sub_oper.async_card_subscriptions(
                    media_ids,
                    fallback_titles,
                    username=username,
                    owner_identity=owner_identity,
                ) or []
                changed = self._apply_card_candidates(feeds_data, lib_candidates, sub_candidates)
            except Exception as exc:
                logger.warning(
                    f"[榜单订阅助手] 批量异步校准媒体库/订阅状态失败：{sanitize_log_text(str(exc))}"
                )
                # 批量接口可能存在但因旧宿主签名/数据库实现不兼容而失败，
                # 仍然尝试同步 Oper 降级，并放到线程池避免阻塞事件循环。
                if is_admin:
                    self._last_library_status_check = 0.0
                latest = await asyncio.to_thread(
                    self._sync_current_library_status,
                    latest,
                    current_user,
                )
                return latest
            if changed and is_admin:
                try:
                    self.save_data(self._DATA_KEY_LATEST, latest)
                except Exception as exc:
                    logger.warning(
                        f"[榜单订阅助手] 保存校准后的榜单状态失败：{sanitize_log_text(str(exc))}"
                    )
            return latest

        # 兼容未提供批量异步接口的旧版宿主
        if is_admin:
            self._last_library_status_check = 0.0
        latest = await asyncio.to_thread(
            self._sync_current_library_status,
            latest,
            current_user,
        )
        return latest

    @staticmethod
    def _apply_card_candidates(
        feeds_data: List[Dict[str, Any]],
        lib_candidates: List[Any],
        sub_candidates: List[Any],
    ) -> bool:
        """将官方批量接口返回的 LibraryCandidate / SubscriptionCandidate 精准回填到各海报卡片。"""
        def _merge_lib(target_map: Dict[Any, Dict[str, Any]], key: Any, seasons_val: Any) -> None:
            entry = target_map.setdefault(key, {"seasons": set(), "has_any": True})
            if isinstance(seasons_val, dict):
                for sk, sv in seasons_val.items():
                    if sv:
                        entry["seasons"].add(str(sk))
            elif seasons_val:
                for sk in seasons_val:
                    entry["seasons"].add(str(sk))

        ms_by_id: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
        ms_by_title: Dict[Tuple[str, str], Dict[str, Any]] = {}
        ms_by_title_year: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
        ms_title_to_tmdb: Dict[Tuple[str, str], str] = {}
        for cand in lib_candidates:
            mtype = getattr(cand, "mtype", None) or getattr(cand, "item_type", None)
            m_kind = "tv" if str(mtype or "") in ("电视剧", "TV", "tv", "Series") else "movie"
            m_src = _norm_media_source(getattr(cand, "media_source", None)) or "tmdb"
            mid_s = str(getattr(cand, "media_id", None) or "").strip()
            mtitle = getattr(cand, "title", None)
            myear = str(getattr(cand, "year", None) or "").strip()
            mseasons = getattr(cand, "seasons", None)
            if mseasons is None:
                mseasons = getattr(cand, "seasoninfo", None)
            if mid_s:
                _merge_lib(ms_by_id, (m_kind, m_src, mid_s), mseasons)
            if mtitle:
                tk_full = str(mtitle).strip().lower()
                tk_base = _strip_season_title(str(mtitle)).lower()
                _merge_lib(ms_by_title, (m_kind, tk_full), mseasons)
                if tk_base != tk_full:
                    _merge_lib(ms_by_title, (m_kind, tk_base), mseasons)
                if myear:
                    _merge_lib(ms_by_title_year, (m_kind, tk_full, myear), mseasons)
                    if tk_base != tk_full:
                        _merge_lib(ms_by_title_year, (m_kind, tk_base, myear), mseasons)
                if m_src == "tmdb" and mid_s.isdigit():
                    ms_title_to_tmdb[(m_kind, tk_full)] = mid_s
                    ms_title_to_tmdb.setdefault((m_kind, tk_base), mid_s)

        sub_by_id: Dict[Tuple[str, str, str], set] = {}
        sub_by_title: Dict[Tuple[str, str], set] = {}
        sub_by_title_year: Dict[Tuple[str, str, str], set] = {}
        sub_title_to_tmdb: Dict[Tuple[str, str], str] = {}
        for sub in sub_candidates:
            sid_s = str(getattr(sub, "media_id", None) or "").strip()
            ssource = getattr(sub, "media_source", None)
            sname = getattr(sub, "title", None) or getattr(sub, "name", None)
            stype = getattr(sub, "mtype", None) or getattr(sub, "type", None)
            sseason = getattr(sub, "season", None)
            syear = str(getattr(sub, "year", None) or "").strip()

            s_kind = "tv" if str(stype or "") in ("电视剧", "TV", "tv") else "movie"
            s_src = _norm_media_source(ssource) or "tmdb"
            is_tmdb = s_src == "tmdb" and sid_s.isdigit()
            try:
                s_season_int = int(sseason) if (s_kind == "tv" and sseason) else None
            except (TypeError, ValueError):
                s_season_int = None
            if sid_s:
                sub_by_id.setdefault((s_kind, s_src, sid_s), set()).add(s_season_int)
            if sname:
                tk_full = str(sname).strip().lower()
                tk_base = _strip_season_title(str(sname)).lower()
                sub_by_title.setdefault((s_kind, tk_full), set()).add(s_season_int)
                if tk_base != tk_full:
                    sub_by_title.setdefault((s_kind, tk_base), set()).add(s_season_int)
                if syear:
                    sub_by_title_year.setdefault((s_kind, tk_full, syear), set()).add(s_season_int)
                    if tk_base != tk_full:
                        sub_by_title_year.setdefault((s_kind, tk_base, syear), set()).add(s_season_int)
                if is_tmdb:
                    sub_title_to_tmdb[(s_kind, tk_full)] = sid_s
                    sub_title_to_tmdb.setdefault((s_kind, tk_base), sid_s)

        def _ms_entry_matches(entry: Optional[Dict[str, Any]], kind: str, target_season: Optional[int]) -> bool:
            if not entry:
                return False
            if kind == "tv" and entry.get("seasons"):
                if target_season is not None and target_season > 0:
                    return str(target_season) in entry["seasons"]
                return bool(entry["seasons"])
            return bool(entry.get("has_any"))

        def _sub_seasons_match(seasons_set: Optional[set], kind: str, target_season: Optional[int]) -> bool:
            if not seasons_set:
                return False
            if kind != "tv" or target_season is None:
                return True
            return (target_season in seasons_set) or (None in seasons_set)

        changed = False
        for feed in feeds_data:
            for raw in feed.get("items") or []:
                cur_status = raw.get("status")
                if cur_status not in ("exists", "subscribed", "skipped"):
                    continue
                kind = "tv" if raw.get("media_type") == "tv" else "movie"
                type_cn = "电视剧" if kind == "tv" else "电影"
                try:
                    target_season = int(raw["season"]) if (kind == "tv" and raw.get("season")) else None
                except (TypeError, ValueError):
                    target_season = None

                typed_ids: List[Tuple[str, str]] = []
                for src_key, field_name in (("tmdb", "tmdb_id"), ("douban", "douban_id"), ("bangumi", "bangumi_id")):
                    val = str(raw.get(field_name) or "").strip()
                    if val:
                        typed_ids.append((src_key, val))

                raw_title = str(raw.get("title") or "").strip()
                clean_title = _strip_season_title(raw_title) if kind == "tv" else raw_title
                raw_year = str(raw.get("year") or "").strip()
                title_full = raw_title.lower()
                title_base = _strip_season_title(raw_title).lower()

                in_lib = any(
                    _ms_entry_matches(ms_by_id.get((kind, src, cid)), kind, target_season)
                    for src, cid in typed_ids
                )
                in_sub = any(
                    _sub_seasons_match(sub_by_id.get((kind, src, cid)), kind, target_season)
                    for src, cid in typed_ids
                )

                if not raw.get("tmdb_id"):
                    if not in_lib and title_full:
                        if raw_year:
                            in_lib = (
                                _ms_entry_matches(ms_by_title_year.get((kind, title_full, raw_year)), kind, target_season)
                                or _ms_entry_matches(ms_by_title_year.get((kind, title_base, raw_year)), kind, target_season)
                            )
                        if not in_lib:
                            in_lib = (
                                _ms_entry_matches(ms_by_title.get((kind, title_full)), kind, target_season)
                                or _ms_entry_matches(ms_by_title.get((kind, title_base)), kind, target_season)
                            )
                    if not in_sub and title_full:
                        if raw_year:
                            in_sub = (
                                _sub_seasons_match(sub_by_title_year.get((kind, title_full, raw_year)), kind, target_season)
                                or _sub_seasons_match(sub_by_title_year.get((kind, title_base, raw_year)), kind, target_season)
                            )
                        if not in_sub:
                            in_sub = (
                                _sub_seasons_match(sub_by_title.get((kind, title_full)), kind, target_season)
                                or _sub_seasons_match(sub_by_title.get((kind, title_base)), kind, target_season)
                            )

                    matched_tmdb = (
                        sub_title_to_tmdb.get((kind, title_full))
                        or sub_title_to_tmdb.get((kind, title_base))
                        or ms_title_to_tmdb.get((kind, title_full))
                        or ms_title_to_tmdb.get((kind, title_base))
                        or ""
                    )
                    if matched_tmdb and matched_tmdb.isdigit():
                        raw["tmdb_id"] = matched_tmdb
                        raw["mp_detail_path"] = (
                            f"#/media?media_source=themoviedb&media_id={matched_tmdb}"
                            f"&title={quote(clean_title)}&year={quote(raw_year)}&type={quote(type_cn)}"
                        )
                        changed = True

                if in_lib:
                    new_status, new_reason = "exists", "媒体库已存在"
                elif in_sub:
                    new_status, new_reason = "subscribed", "已在订阅列表中"
                else:
                    new_status, new_reason = "skipped", "未订阅"

                if cur_status != new_status:
                    raw["status"] = new_status
                    raw["reason"] = new_reason
                    if new_status in ("exists", "subscribed"):
                        raw["release_gate"] = ""
                    changed = True
        return changed

    def _sync_current_library_status(
        self,
        latest: Dict[str, Any],
        current_user: Any = None,
    ) -> Dict[str, Any]:
        """
        打开页面时通过 MoviePilot V3 官方 Oper 层（MediaServerOper / SubscribeOper）实时校准卡片状态，
        不直接导入宿主 ORM Model 或操作 SessionFactory。
        """
        feeds_data = latest.get("feeds") or []
        if not feeds_data:
            return latest
        is_admin = _is_admin_user(current_user)
        if is_admin:
            now = time.monotonic()
            if now - getattr(self, "_last_library_status_check", 0.0) < 15:
                return latest
            self._last_library_status_check = now

        try:
            try:
                from app.db.oper.mediaserver import MediaServerOper
                from app.db.oper.subscribe import SubscribeOper
            except ImportError:
                from app.db.mediaserver_oper import MediaServerOper
                from app.db.subscribe_oper import SubscribeOper
        except Exception:
            return latest

        has_candidate_items = any(
            raw.get("status") in ("exists", "subscribed", "skipped")
            for feed in feeds_data
            for raw in (feed.get("items") or [])
        )
        if not has_candidate_items:
            return latest

        changed = False
        try:
            ms_oper = MediaServerOper()
            sub_oper = SubscribeOper()
            username, owner_identity = _subscription_scope(current_user)
            sub_rows = None
            if username is not None or owner_identity is not None:
                # 新版/部分旧版支持按主体过滤。旧版签名不一致时再退回 list()，
                # 随后在内存中按主体过滤，确保普通用户不会看到别人的订阅。
                try:
                    sub_rows = sub_oper.list(
                        username=username,
                        owner_identity=owner_identity,
                    )
                except TypeError:
                    try:
                        sub_rows = sub_oper.list(username=username)
                    except TypeError:
                        sub_rows = sub_oper.list()
            else:
                # 只有明确超级管理员才允许读取全局订阅范围。
                sub_rows = sub_oper.list()
            sub_rows = sub_rows or []
            if username is not None or owner_identity is not None:
                def _row_matches_scope(row: Any) -> bool:
                    row_owner = str(
                        getattr(row, "owner_identity", None)
                        or getattr(row, "notification_identity", None)
                        or ""
                    ).strip()
                    row_name = str(
                        getattr(row, "username", None)
                        or getattr(row, "user_name", None)
                        or ""
                    ).strip()
                    if owner_identity and row_owner:
                        return row_owner == owner_identity
                    if username and row_name:
                        return row_name == username
                    return False

                sub_rows = [row for row in sub_rows if _row_matches_scope(row)]

            sub_by_id: Dict[Tuple[str, str, str], set] = {}
            sub_by_title: Dict[Tuple[str, str], set] = {}
            sub_by_title_year: Dict[Tuple[str, str, str], set] = {}
            sub_title_to_tmdb: Dict[Tuple[str, str], str] = {}
            for sub in sub_rows:
                sid_s = str(getattr(sub, "media_id", None) or "").strip()
                ssource = getattr(sub, "media_source", None)
                sname = getattr(sub, "name", None)
                stype = getattr(sub, "type", None)
                sseason = getattr(sub, "season", None)
                syear = str(getattr(sub, "year", None) or "").strip()

                s_kind = "tv" if str(stype or "") in ("电视剧", "TV", "tv") else "movie"
                s_src = _norm_media_source(ssource) or "tmdb"
                is_tmdb = s_src == "tmdb" and sid_s.isdigit()
                try:
                    s_season_int = int(sseason) if (s_kind == "tv" and sseason) else None
                except (TypeError, ValueError):
                    s_season_int = None
                if sid_s:
                    sub_by_id.setdefault((s_kind, s_src, sid_s), set()).add(s_season_int)
                if sname:
                    tk_full = str(sname).strip().lower()
                    tk_base = _strip_season_title(str(sname)).lower()
                    sub_by_title.setdefault((s_kind, tk_full), set()).add(s_season_int)
                    if tk_base != tk_full:
                        sub_by_title.setdefault((s_kind, tk_base), set()).add(s_season_int)
                    if syear:
                        sub_by_title_year.setdefault((s_kind, tk_full, syear), set()).add(s_season_int)
                        if tk_base != tk_full:
                            sub_by_title_year.setdefault((s_kind, tk_base, syear), set()).add(s_season_int)
                    if is_tmdb:
                        sub_title_to_tmdb[(s_kind, tk_full)] = sid_s
                        sub_title_to_tmdb.setdefault((s_kind, tk_base), sid_s)

            def _sub_seasons_match(seasons_set: Optional[set], kind: str, target_season: Optional[int]) -> bool:
                if not seasons_set:
                    return False
                if kind != "tv" or target_season is None:
                    return True
                return (target_season in seasons_set) or (None in seasons_set)

            # 同一次校准内按 (source, id, title, year, mtype, season) 记忆化 MediaServerOper.exists 结果
            ms_cache: Dict[Tuple[Any, ...], Any] = {}

            def _query_ms_oper(
                media_source: Any,
                media_id: str,
                mtype: str,
                season: Optional[int],
                title: Optional[str] = None,
                year: Optional[str] = None,
            ) -> Any:
                cache_key = (str(media_source or ""), media_id, mtype, season, title or "", year or "")
                if cache_key in ms_cache:
                    return ms_cache[cache_key]
                kwargs: Dict[str, Any] = {"mtype": mtype}
                if media_source is not None and media_id:
                    kwargs["media_source"] = media_source
                    kwargs["media_id"] = media_id
                if title:
                    kwargs["title"] = title
                if year:
                    kwargs["year"] = year
                if season is not None:
                    kwargs["season"] = season
                hit = ms_oper.exists(**kwargs)
                ms_cache[cache_key] = hit
                return hit

            for feed in feeds_data:
                for raw in feed.get("items") or []:
                    cur_status = raw.get("status")
                    if cur_status not in ("exists", "subscribed", "skipped"):
                        continue
                    kind = "tv" if raw.get("media_type") == "tv" else "movie"
                    type_cn = "电视剧" if kind == "tv" else "电影"
                    try:
                        target_season = int(raw["season"]) if (kind == "tv" and raw.get("season")) else None
                    except (TypeError, ValueError):
                        target_season = None

                    tmdb_id = str(raw.get("tmdb_id") or "").strip()
                    douban_id = str(raw.get("douban_id") or "").strip()
                    bangumi_id = str(raw.get("bangumi_id") or "").strip()

                    typed_ids: List[Tuple[str, str]] = []
                    if tmdb_id:
                        typed_ids.append(("tmdb", tmdb_id))
                    if douban_id:
                        typed_ids.append(("douban", douban_id))
                    if bangumi_id:
                        typed_ids.append(("bangumi", bangumi_id))

                    raw_title = str(raw.get("title") or "").strip()
                    clean_title = _strip_season_title(raw_title) if kind == "tv" else raw_title
                    raw_year = str(raw.get("year") or "").strip()
                    title_full = raw_title.lower()
                    title_base = _strip_season_title(raw_title).lower()

                    # 1) 媒体库状态：通过官方 MediaServerOper.exists 严格按来源、ID 与季号查询
                    ms_hit = None
                    if tmdb_id:
                        ms_hit = _query_ms_oper(MediaSource.TMDB, tmdb_id, type_cn, target_season)
                    else:
                        if douban_id:
                            ms_hit = _query_ms_oper(
                                MediaSource.Douban,
                                douban_id,
                                type_cn,
                                target_season,
                                title=clean_title or None,
                                year=raw_year or None,
                            )
                        if not ms_hit and bangumi_id:
                            ms_hit = _query_ms_oper(
                                MediaSource.Bangumi,
                                bangumi_id,
                                type_cn,
                                target_season,
                                title=clean_title or None,
                                year=raw_year or None,
                            )
                        if not ms_hit and not douban_id and not bangumi_id and clean_title:
                            ms_hit = _query_ms_oper(
                                None,
                                "",
                                type_cn,
                                target_season,
                                title=clean_title,
                                year=raw_year or None,
                            )
                    in_lib = bool(ms_hit)

                    # 2) 订阅列表状态：严格分源匹配 ID 与季号，仅缺少 tmdb_id 时才回退标题匹配
                    in_sub = any(
                        _sub_seasons_match(sub_by_id.get((kind, src, cid)), kind, target_season)
                        for src, cid in typed_ids
                    )
                    if not tmdb_id and not in_sub and title_full:
                        if raw_year:
                            in_sub = (
                                _sub_seasons_match(sub_by_title_year.get((kind, title_full, raw_year)), kind, target_season)
                                or _sub_seasons_match(sub_by_title_year.get((kind, title_base, raw_year)), kind, target_season)
                            )
                        if not in_sub:
                            in_sub = (
                                _sub_seasons_match(sub_by_title.get((kind, title_full)), kind, target_season)
                                or _sub_seasons_match(sub_by_title.get((kind, title_base)), kind, target_season)
                            )

                    # 若老缓存缺少 tmdb_id，但订阅表或媒体库匹配到了 TMDB ID，顺手升级详情链接为 TMDB 源
                    if not tmdb_id:
                        ms_tmdb = ""
                        if ms_hit is not None:
                            ms_src = _norm_media_source(getattr(ms_hit, "media_source", None))
                            ms_mid = str(getattr(ms_hit, "media_id", None) or "").strip()
                            if ms_src == "tmdb" and ms_mid.isdigit():
                                ms_tmdb = ms_mid
                        matched_tmdb = (
                            sub_title_to_tmdb.get((kind, title_full))
                            or sub_title_to_tmdb.get((kind, title_base))
                            or ms_tmdb
                            or ""
                        )
                        if matched_tmdb and matched_tmdb.isdigit():
                            raw["tmdb_id"] = matched_tmdb
                            raw["mp_detail_path"] = (
                                f"#/media?media_source=themoviedb&media_id={matched_tmdb}"
                                f"&title={quote(clean_title)}&year={quote(raw_year)}&type={quote(type_cn)}"
                            )
                            changed = True

                    if in_lib:
                        new_status, new_reason = "exists", "媒体库已存在"
                    elif in_sub:
                        new_status, new_reason = "subscribed", "已在订阅列表中"
                    else:
                        new_status, new_reason = "skipped", "未订阅"

                    if cur_status != new_status:
                        raw["status"] = new_status
                        raw["reason"] = new_reason
                        if new_status in ("exists", "subscribed"):
                            raw["release_gate"] = ""
                        changed = True
        except Exception as exc:
            logger.warning(f"[榜单订阅助手] 实时校准媒体库/订阅状态失败：{sanitize_log_text(str(exc))}")
            return latest

        if changed and is_admin:
            # 仅持久化校准后的卡片状态，不覆写最近一次刷新的「本次新增 / 本次已存在」统计数字
            try:
                self.save_data(self._DATA_KEY_LATEST, latest)
            except Exception as exc:
                logger.warning(f"[榜单订阅助手] 保存校准后的榜单状态失败：{sanitize_log_text(str(exc))}")
        return latest

    @staticmethod
    def _preset_category(feed: Dict[str, Any]) -> str:
        if feed.get("section") == SECTION_MOVIE:
            return "movie"
        fid = str(feed.get("id") or "").lower()
        path = str(feed.get("path") or "").lower()
        if "variety" in fid or "variety" in path:
            return "variety"
        if "anime" in fid or "animation" in fid or "bgm_" in fid or "animation" in path or "anime" in path:
            return "anime"
        return "tv"

    def api_presets(self) -> Dict[str, Any]:
        return self._resp(
            True,
            "ok",
            {
                "movie": [
                    {
                        "value": f["id"],
                        "title": f["name"],
                        "desc": f.get("sort_desc", ""),
                        "source": f.get("source", ""),
                        "category": "movie",
                        "bucket": "movie",
                    }
                    for f in PRESET_MOVIE_FEEDS
                ],
                "tv": [
                    {
                        "value": f["id"],
                        "title": f["name"],
                        "desc": f.get("sort_desc", ""),
                        "source": f.get("source", ""),
                        "category": self._preset_category(f),
                        "bucket": "tv",
                    }
                    for f in PRESET_TV_FEEDS
                ],
                "bangumi": [
                    {
                        "value": f["id"],
                        "title": f["name"],
                        "desc": f.get("sort_desc", ""),
                        "source": f.get("source", ""),
                        "category": "anime",
                        "bucket": "bangumi",
                    }
                    for f in PRESET_BANGUMI_FEEDS
                ],
            },
        )

    def api_subscribe_item(
        self,
        payload: Optional[Dict[str, Any]] = Body(default=None),
    ) -> Dict[str, Any]:
        body = payload or {}
        title = str(body.get("title") or "").strip()
        if not title:
            return self._resp(False, "缺少片名，无法创建订阅")

        item = RankingItem(
            title=title,
            original_title=str(body.get("original_title") or ""),
            year=str(body.get("year") or ""),
            media_type="tv" if body.get("media_type") == "tv" else "movie",
            source=str(body.get("source") or "tmdb"),
            tmdb_id=str(body["tmdb_id"]) if body.get("tmdb_id") else None,
            imdb_id=str(body["imdb_id"]) if body.get("imdb_id") else None,
            douban_id=str(body["douban_id"]) if body.get("douban_id") else None,
            bangumi_id=str(body["bangumi_id"]) if body.get("bangumi_id") else None,
            season=int(body["season"]) if body.get("season") else None,
            poster=str(body.get("poster_url") or body.get("poster") or ""),
        )
        bridge = _MoviePilotV3Bridge(username=self.plugin_name)
        recognized = bridge.recognize(item)
        if not recognized:
            return self._resp(False, f"未能识别《{title}》，请点击详情在 MoviePilot 中手动订阅")
        if bridge.media_library_exists(recognized):
            return self._resp(True, f"《{title}》已在媒体库中", {"status": "exists"})
        if bridge.subscribe_exists(recognized, item):
            return self._resp(True, f"《{title}》已在订阅列表中", {"status": "subscribed"})
        if recognized.get("media_type") == "tv" and recognized.get("season_episodes_ready") is False:
            s_label = f"第 {int(recognized['season'])} 季" if recognized.get("season") else "目标季"
            return self._resp(False, f"《{title}》{s_label}在 TMDB 尚未录入集数，暂无法创建订阅，待建季后再试")

        ok, msg = bridge.add_subscribe(recognized, item)
        if not ok:
            return self._resp(False, msg or f"《{title}》订阅失败")

        # 同步更新本地缓存里的卡片状态为已订阅
        latest = self.get_data(self._DATA_KEY_LATEST) or {}
        pk = str(body.get("primary_key") or "")
        changed = False
        for rec in (latest.get("feeds") or []):
            for it in (rec.get("items") or []):
                if (pk and it.get("primary_key") == pk) or (
                    it.get("title") == title and str(it.get("year") or "") == item.year
                ):
                    it["status"] = "subscribed"
                    it["release_gate"] = ""
                    it["blacklisted_rule"] = ""
                    changed = True
        if changed:
            self.save_data(self._DATA_KEY_LATEST, latest)
        manual_entry = item.to_dict()
        manual_entry["status"] = "subscribed"
        manual_entry["feed_name"] = "手动订阅"
        manual_entry["subscribed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        old_subscriptions = self.get_data(self._DATA_KEY_SUBSCRIPTION_HISTORY) or []
        self.save_data(self._DATA_KEY_SUBSCRIPTION_HISTORY, [manual_entry] + old_subscriptions[:49])
        self._record_subscribed_keys(subscribe_history_keys(item))
        return self._resp(True, f"已添加订阅：《{title}》", {"status": "subscribed"})

    def _save_plugin_config_safely(self) -> None:
        updater = getattr(self, "update_config", None)
        if callable(updater):
            try:
                updater(self._config)
            except Exception as exc:
                logger.warning(f"[榜单订阅助手] 持久化黑名单配置失败：{sanitize_log_text(str(exc))}")

    @staticmethod
    def _dict_to_ranking_item(raw: Dict[str, Any]) -> RankingItem:
        return RankingItem(
            **{k: v for k, v in (raw or {}).items() if k in RankingItem.__dataclass_fields__}
        )

    def api_blacklist_add(
        self,
        payload: Optional[Dict[str, Any]] = Body(default=None),
    ) -> Dict[str, Any]:
        body = payload or {}
        rule = str(body.get("rule") or "").strip() or build_blacklist_rule_from_payload(body)
        if not rule:
            return self._resp(False, "缺少片名或黑名单规则，无法添加")

        cur_text = str(self._config.get("blacklist_keywords") or "")
        updated_text, added = add_blacklist_rule_text(cur_text, rule)
        self._config["blacklist_keywords"] = updated_text
        if added:
            self._save_plugin_config_safely()

        # 同步标记本地缓存中匹配该规则的卡片（已入库/已订阅保留原状态，同时附加 blacklisted_rule 以支持隐藏与取消屏蔽）
        latest = self.get_data(self._DATA_KEY_LATEST) or {}
        changed = False
        for rec in (latest.get("feeds") or []):
            for it in (rec.get("items") or []):
                hit = match_blacklist_item(self._dict_to_ranking_item(it), [rule])
                if hit:
                    it["blacklisted_rule"] = hit
                    if it.get("status") not in ("exists", "subscribed"):
                        it["status"] = "filtered"
                        it["reason"] = f"命中黑名单：{hit}"
                    changed = True
        if changed:
            self.save_data(self._DATA_KEY_LATEST, latest)

        title = str(body.get("title") or "").strip()
        msg = f"已将《{title}》加入黑名单" if title else f"已添加黑名单规则：{rule}"
        return self._resp(
            True,
            msg,
            {
                "rule": rule,
                "added": added,
                "blacklist_count": len(parse_blacklist_rules(updated_text)),
                "blacklist_keywords": updated_text,
            },
        )

    def api_blacklist_remove(
        self,
        payload: Optional[Dict[str, Any]] = Body(default=None),
    ) -> Dict[str, Any]:
        body = payload or {}
        target_rule = str(body.get("rule") or body.get("blacklisted_rule") or "").strip()
        item_probe = self._dict_to_ranking_item(body) if body.get("title") or body.get("tmdb_id") or body.get("douban_id") or body.get("bangumi_id") else None
        if not target_rule and item_probe is None:
            return self._resp(False, "缺少要移除的黑名单规则")

        cur_text = str(self._config.get("blacklist_keywords") or "")
        updated_text, removed = remove_blacklist_rules_text(
            cur_text, target_rule=target_rule, item=item_probe
        )
        self._config["blacklist_keywords"] = updated_text
        if removed:
            self._save_plugin_config_safely()

        # 同步恢复本地缓存中已不再命中任何剩余黑名单规则的卡片
        remaining_rules = parse_blacklist_rules(updated_text)
        latest = self.get_data(self._DATA_KEY_LATEST) or {}
        changed = False
        for rec in (latest.get("feeds") or []):
            for it in (rec.get("items") or []):
                if not it.get("blacklisted_rule"):
                    continue
                still_hit = match_blacklist_item(self._dict_to_ranking_item(it), remaining_rules)
                if still_hit:
                    if it.get("blacklisted_rule") != still_hit:
                        it["blacklisted_rule"] = still_hit
                        it["reason"] = f"命中黑名单：{still_hit}"
                        changed = True
                else:
                    it["blacklisted_rule"] = ""
                    if it.get("status") == "filtered":
                        it["status"] = "skipped"
                        it["reason"] = "已移出黑名单"
                    changed = True
        if changed:
            self.save_data(self._DATA_KEY_LATEST, latest)
            self._last_library_status_check = 0.0

        title = str(body.get("title") or "").strip()
        msg = f"已取消屏蔽《{title}》" if title else "已移出黑名单"
        return self._resp(
            True,
            msg,
            {
                "removed": removed,
                "blacklist_count": len(remaining_rules),
                "blacklist_keywords": updated_text,
            },
        )

    def api_refresh_all(self) -> Dict[str, Any]:
        feeds = [f for f in build_effective_feeds(self._config) if f.enabled]
        if not feeds:
            return self._resp(False, "当前没有已启用的榜单")
        return self._trigger_async_feeds(feeds, send_notify=True, label="全部榜单")

    def api_refresh_section(
        self,
        section: str = "",
        payload: Optional[Dict[str, Any]] = Body(default=None),
    ) -> Dict[str, Any]:
        sec = (section or (payload or {}).get("section") or "").strip()
        if sec not in (SECTION_MOVIE, SECTION_TV, SECTION_BANGUMI):
            return self._resp(False, f"不支持的分区：{sec}")
        feeds = [
            f
            for f in build_effective_feeds(self._config)
            if f.enabled and f.section == sec
        ]
        if not feeds:
            return self._resp(False, f"分区「{sec}」下没有已启用的榜单")
        return self._trigger_async_feeds(feeds, send_notify=True, label=f"分区 {sec}")

    def api_refresh_feed(
        self,
        feed_id: str = "",
        payload: Optional[Dict[str, Any]] = Body(default=None),
    ) -> Dict[str, Any]:
        fid = (feed_id or (payload or {}).get("feed_id") or "").strip()
        feeds = [f for f in build_effective_feeds(self._config) if f.id == fid]
        if not feeds:
            return self._resp(False, f"未找到榜单：{fid}")
        return self._trigger_async_feeds(feeds, send_notify=False, label=f"「{feeds[0].name}」")

    def api_retry_failed(self) -> Dict[str, Any]:
        latest = self.get_data(self._DATA_KEY_LATEST) or {}
        failed_ids = {
            f["feed_id"]
            for f in (latest.get("feeds") or [])
            if f.get("failed_count", 0) > 0 or f.get("error")
        }
        # 首页日历展示的是历史刷新记录。当前 latest 已被后续成功刷新覆盖时，
        # 仍从最近 30 次历史中找出失败榜单，允许用户直接重试。
        if not failed_ids:
            history = self.get_data(self._DATA_KEY_HISTORY) or []
            for summary in history[:30]:
                for feed in (summary.get("feeds") or []):
                    if isinstance(feed, dict) and (
                        feed.get("failed_count", 0) > 0 or feed.get("error")
                    ):
                        if feed.get("feed_id"):
                            failed_ids.add(feed["feed_id"])
        if not failed_ids:
            return self._resp(True, "当前没有需要重试的失败榜单")
        feeds = [f for f in build_effective_feeds(self._config) if f.id in failed_ids]
        return self._trigger_async_feeds(feeds, send_notify=False, label="失败榜单")

    def _sync_latest_card_status(
        self,
        pk: str,
        title: str,
        year: str,
        new_status: str,
        reason: str = "",
    ) -> None:
        latest = self.get_data(self._DATA_KEY_LATEST) or {}
        changed = False
        for rec in (latest.get("feeds") or []):
            for it in (rec.get("items") or []):
                if (pk and it.get("primary_key") == pk) or (
                    title and it.get("title") == title and str(it.get("year") or "") == str(year or "")
                ):
                    it["status"] = new_status
                    if reason:
                        it["reason"] = reason
                    if new_status in ("exists", "subscribed"):
                        it["release_gate"] = ""
                    changed = True
        if changed:
            self.save_data(self._DATA_KEY_LATEST, latest)

    def api_confirm_pending(
        self,
        primary_key: str = "",
        payload: Optional[Dict[str, Any]] = Body(default=None),
    ) -> Dict[str, Any]:
        pk = (primary_key or (payload or {}).get("primary_key") or "").strip()
        pending = self.get_data(self._DATA_KEY_PENDING) or []
        target = next((p for p in pending if p.get("primary_key") == pk), None)
        if not target:
            return self._resp(False, "未找到对应的待确认项")

        it_data = target.get("item") or {}
        item = RankingItem(**{k: v for k, v in it_data.items() if k in RankingItem.__dataclass_fields__})
        candidate = target.get("candidate") if isinstance(target.get("candidate"), dict) else None
        if candidate:
            if not item.tmdb_id and candidate.get("tmdb_id"):
                item.tmdb_id = str(candidate["tmdb_id"])
            if not item.douban_id and candidate.get("douban_id"):
                item.douban_id = str(candidate["douban_id"])
            if not item.bangumi_id and candidate.get("bangumi_id"):
                item.bangumi_id = str(candidate["bangumi_id"])
            if item.media_type == "tv" and not item.season and candidate.get("season"):
                item.season = int(candidate["season"])

        bridge = _MoviePilotV3Bridge(username=self.plugin_name)
        # 优先重新识别以拿到完整 _raw_mediainfo，便于执行入库与订阅查重
        recognized = bridge.recognize(item) or candidate
        if not recognized:
            return self._resp(False, "MoviePilot 仍无法识别该条目，请在搜索页手动订阅")

        remaining = [p for p in pending if p.get("primary_key") != pk]
        title = str(recognized.get("title") or item.title or "").strip()
        year = str(recognized.get("year") or item.year or "")

        if bridge.media_library_exists(recognized):
            self.save_data(self._DATA_KEY_PENDING, remaining)
            self._sync_latest_card_status(pk, item.title, item.year, "exists", "媒体库已存在")
            return self._resp(True, f"《{title}》已在媒体库中，已移出待确认列表", {"status": "exists"})

        if bridge.subscribe_exists(recognized, item):
            self.save_data(self._DATA_KEY_PENDING, remaining)
            self._sync_latest_card_status(pk, item.title, item.year, "subscribed", "已在订阅列表中")
            return self._resp(True, f"《{title}》已在订阅列表中，已移出待确认列表", {"status": "subscribed"})

        if recognized.get("media_type") == "tv" and recognized.get("season_episodes_ready") is False:
            s_label = f"第 {int(recognized['season'])} 季" if recognized.get("season") else "目标季"
            return self._resp(False, f"《{title}》{s_label}在 TMDB 尚未录入集数，暂无法创建订阅，待建季后再试")

        ok, msg = bridge.add_subscribe(recognized, item)
        if ok:
            self.save_data(self._DATA_KEY_PENDING, remaining)
            self._sync_latest_card_status(pk, item.title, item.year, "subscribed", msg or "已手动确认并创建订阅")
            manual_entry = item.to_dict()
            manual_entry["title"] = title or item.title
            manual_entry["year"] = year
            manual_entry["status"] = "subscribed"
            manual_entry["feed_name"] = str(target.get("feed_name") or "待确认订阅")
            manual_entry["subscribed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            old_subscriptions = self.get_data(self._DATA_KEY_SUBSCRIPTION_HISTORY) or []
            self.save_data(self._DATA_KEY_SUBSCRIPTION_HISTORY, [manual_entry] + old_subscriptions[:49])
            self._record_subscribed_keys(subscribe_history_keys(item))
            return self._resp(True, msg or "已手动确认并创建订阅", {"status": "subscribed"})
        return self._resp(False, msg or "订阅创建失败")

    def api_dismiss_pending(
        self,
        primary_key: str = "",
        payload: Optional[Dict[str, Any]] = Body(default=None),
    ) -> Dict[str, Any]:
        pk = (primary_key or (payload or {}).get("primary_key") or "").strip()
        pending = self.get_data(self._DATA_KEY_PENDING) or []
        remaining = [p for p in pending if p.get("primary_key") != pk]
        self.save_data(self._DATA_KEY_PENDING, remaining)
        return self._resp(True, "已忽略该待确认项")

    def api_clear_history(self) -> Dict[str, Any]:
        self.save_data(self._DATA_KEY_HISTORY, [])
        self.save_data(self._DATA_KEY_SUBSCRIPTION_HISTORY, [])
        return self._resp(True, "刷新历史已清空")

