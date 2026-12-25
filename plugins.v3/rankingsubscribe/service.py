"""
榜单订阅助手 - 核心刷新、过滤、去重、媒体识别与订阅引擎
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
from typing import Any, Callable, Dict, Iterable, List, Optional, Protocol, Set, Tuple
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

from .bangumi_client import BangumiClient
from .models import FeedConfig, FeedRunRecord, RankingItem, mask_url, sanitize_log_text
from .presets import (
    ALL_PRESET_FEEDS,
    DEFAULT_BANGUMI_API_BASE,
    DEFAULT_WORKER_BASE_URL,
    MAX_HISTORY_RECORDS,
    SECTION_BANGUMI,
    SECTION_MOVIE,
    SECTION_TV,
    SOURCE_BANGUMI,
)
from .rss_parser import fetch_rss_feed



# 豆瓣 RSS 有些条目不带封面。按 ID 懒加载一次并在进程内缓存，避免重复请求。
_DOUBAN_POSTER_CACHE: Dict[str, str] = {}
class MediaBridge(Protocol):
    """抽象 MoviePilot V3 媒体识别与订阅桥接接口，便于生产运行与本地单元测试解耦。"""

    def recognize(self, item: RankingItem) -> Optional[Dict[str, Any]]:
        """
        调用 MoviePilot 标准媒体识别，返回字典：
        {
            "tmdb_id": str | None,
            "imdb_id": str | None,
            "douban_id": str | None,
            "bangumi_id": str | None,
            "title": str,
            "original_title": str,
            "year": str,
            "media_type": "movie" | "tv",
            "poster": str,
            "overview": str,
            "vote_average": float | None,
            "vote_count": int | None,
            "season": int | None,
            "airing_status": str,
            "mp_detail_path": str,
            "confident": bool,
            "_raw_mediainfo": Any,
        }
        """

    def subscribe_exists(self, recognized: Dict[str, Any], item: RankingItem) -> bool:
        """检查是否已存在相同订阅"""

    def add_subscribe(self, recognized: Dict[str, Any], item: RankingItem) -> Tuple[bool, str]:
        """创建订阅，返回 (是否成功, 提示或错误信息)"""


def build_worker_url(
    base_url: str,
    path: str,
    limit: int = 10,
    min_score: Optional[float] = None,
    min_votes: Optional[int] = None,
    rss_token: str = "",
) -> str:
    """根据用户配置的 Worker 基础地址和榜单路径组装完整 RSS URL，并合并 limit/score/votes/token 参数。"""
    base = (base_url or DEFAULT_WORKER_BASE_URL).strip().rstrip("/")
    if not base:
        return ""
    full = f"{base}{path}" if path.startswith("/") else f"{base}/{path}"
    parts = urlsplit(full)
    query_dict = dict(parse_qsl(parts.query, keep_blank_values=True))
    if limit and limit > 0 and "limit" not in query_dict:
        query_dict["limit"] = str(limit)
    if min_score and min_score > 0 and "score" not in query_dict:
        query_dict["score"] = str(min_score)
    if min_votes and min_votes > 0 and "votes" not in query_dict:
        query_dict["votes"] = str(min_votes)
    # 私人模式令牌放最后一个参数，匹配 Worker 约定；日志和 UI 会通过 mask_url 自动脱敏
    token_val = (rss_token or "").strip()
    if token_val and "token" not in query_dict:
        query_dict["token"] = token_val
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(query_dict), "")
    )


def build_effective_feeds(config: Dict[str, Any]) -> List[FeedConfig]:
    """根据插件配置构建完整榜单列表（预置电影/剧集/Bangumi + 用户自定义 RSS）。"""
    worker_base = (config.get("worker_base_url") or DEFAULT_WORKER_BASE_URL).strip()
    worker_token = str(config.get("worker_rss_token") or "").strip()
    default_limit = int(config.get("default_limit") or 10)
    min_score = _to_float(config.get("min_rating"))
    min_votes = _to_int(config.get("min_votes"))
    only_movie = bool(config.get("only_movie", False))
    bgm_enabled = bool(config.get("bgm_enabled", True))
    bgm_limit = int(config.get("bgm_limit") or default_limit)
    season_mode = str(config.get("tv_season_mode") or "auto")

    enabled_movie_ids = set(config.get("enabled_movie_feeds") or [])
    enabled_tv_ids = set(config.get("enabled_tv_feeds") or [])
    enabled_bgm_ids = set(config.get("enabled_bgm_feeds") or [])
    auto_sub_default = bool(config.get("auto_subscribe", True))

    # 自定义覆盖表（允许按 feed_id 覆盖地址/上限/是否订阅）
    overrides: Dict[str, Dict[str, Any]] = {}
    for entry in config.get("feed_overrides") or []:
        if isinstance(entry, dict) and entry.get("id"):
            overrides[entry["id"]] = entry

    feeds: List[FeedConfig] = []
    for preset in ALL_PRESET_FEEDS:
        fid = preset["id"]
        sec = preset["section"]
        ov = overrides.get(fid, {})

        if sec == SECTION_MOVIE:
            is_enabled = fid in enabled_movie_ids
        elif sec == SECTION_TV:
            is_enabled = (not only_movie) and (fid in enabled_tv_ids)
        else:
            is_enabled = (not only_movie) and bgm_enabled and (fid in enabled_bgm_ids)

        limit = int(ov.get("limit") or (bgm_limit if sec == SECTION_BANGUMI else preset.get("default_limit", default_limit)))
        sub = bool(ov.get("subscribe", auto_sub_default and preset.get("default_subscribe", True)))

        url = ""
        if sec != SECTION_BANGUMI:
            custom_url = (ov.get("url") or "").strip()
            if custom_url:
                url = custom_url
            else:
                url = build_worker_url(
                    worker_base,
                    preset.get("path", ""),
                    limit=limit,
                    min_score=min_score,
                    min_votes=min_votes,
                    rss_token=worker_token,
                )

        feeds.append(
            FeedConfig(
                id=fid,
                name=ov.get("name") or preset["name"],
                section=sec,
                source=preset["source"],
                media_type=preset.get("media_type", "movie"),
                url=url,
                bgm_kind=preset.get("bgm_kind", ""),
                sort_desc=preset.get("sort_desc", ""),
                enabled=is_enabled,
                subscribe=sub,
                limit=limit,
                season_mode=season_mode,
            )
        )

    # 解析用户自定义 RSS 列表（支持多行：`名称|类型(movie/tv)|来源(tmdb/douban/custom)|URL|数量|订阅(1/0)` 或 JSON）
    for idx, custom in enumerate(parse_custom_feeds(config.get("custom_feeds_text") or "")):
        if only_movie and custom.media_type == "tv":
            custom.enabled = False
        custom.id = custom.id or f"custom_{idx + 1}"
        feeds.append(custom)

    return feeds


def parse_custom_feeds(raw_text: str) -> List[FeedConfig]:
    """解析自定义 RSS 多行配置：`榜单名称|movie或tv|tmdb或douban|https://...|10|1`"""
    feeds: List[FeedConfig] = []
    if not raw_text or not raw_text.strip():
        return feeds
    for idx, line in enumerate(raw_text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 2:
            continue
        if len(parts) == 2:
            name, url = parts
            mtype, src, limit, sub = "movie", "custom", 10, True
        else:
            name = parts[0]
            mtype = parts[1].lower() if parts[1].lower() in ("movie", "tv") else "movie"
            if len(parts) >= 4 and parts[3].startswith(("http://", "https://")):
                src = parts[2].lower() or "custom"
                url = parts[3]
                limit = int(parts[4]) if len(parts) >= 5 and parts[4].isdigit() else 10
                sub = parts[5] != "0" if len(parts) >= 6 else True
            else:
                src = "custom"
                url = parts[2]
                limit = int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else 10
                sub = parts[4] != "0" if len(parts) >= 5 else True
        feeds.append(
            FeedConfig(
                id=f"custom_{idx}",
                name=name or f"自定义榜单 {idx}",
                section=SECTION_TV if mtype == "tv" else SECTION_MOVIE,
                source=src,
                media_type=mtype,
                url=url,
                sort_desc="自定义 RSS 榜单",
                enabled=True,
                subscribe=sub,
                limit=limit,
            )
        )
    return feeds


def _to_float(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        num = float(val)
        return num if num > 0 else None
    except (TypeError, ValueError):
        return None


def _to_int(val: Any) -> Optional[int]:
    if val is None or val == "":
        return None
    try:
        num = int(val)
        return num if num > 0 else None
    except (TypeError, ValueError):
        return None


def subscribe_history_keys(item: RankingItem) -> List[str]:
    """生成用于「防止取消订阅后反复回订」的唯一键（剧集带季号，避免拦截后续新季）。"""
    base_keys = item.dedup_keys()
    if item.media_type == "tv" and item.season:
        suffix = f":s{int(item.season)}"
        return [f"{k}{suffix}" for k in base_keys]
    return base_keys


class RankingSyncService:
    """核心榜单刷新与订阅编排器"""

    def __init__(
        self,
        config: Dict[str, Any],
        bridge: MediaBridge,
        http_get: Callable[..., Any],
        http_request: Callable[..., Any],
        logger: Any = None,
    ):
        self.config = config
        self.bridge = bridge
        self.http_get = http_get
        self.http_request = http_request
        self.logger = logger
        self.bgm_client = BangumiClient(
            api_base=config.get("bgm_api_base") or DEFAULT_BANGUMI_API_BASE,
            access_token=config.get("bgm_access_token") or "",
            http_request=http_request,
            timeout=int(config.get("request_timeout") or 15),
        )

    def _log(self, level: str, msg: str) -> None:
        safe = sanitize_log_text(msg)
        if self.logger and hasattr(self.logger, level):
            getattr(self.logger, level)(f"[榜单订阅助手] {safe}")

    def run_feeds(
        self,
        feeds: List[FeedConfig],
        existing_pending: Optional[List[Dict[str, Any]]] = None,
        previously_subscribed_keys: Optional[Iterable[str]] = None,
    ) -> Dict[str, Any]:
        """
        执行指定榜单列表刷新，跨榜单按优先级去重，单个榜单失败不影响其余榜单。
        """
        started_all = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        only_movie = bool(self.config.get("only_movie", False))
        min_rating = _to_float(self.config.get("min_rating"))
        min_votes = _to_int(self.config.get("min_votes"))
        bgm_min_rating = _to_float(self.config.get("bgm_min_rating")) or min_rating
        bgm_min_votes = _to_int(self.config.get("bgm_min_votes")) or min_votes
        bgm_only_anime = bool(self.config.get("bgm_only_anime", True))
        bgm_only_season = bool(self.config.get("bgm_only_current_season", False))
        timeout = int(self.config.get("request_timeout") or 15)

        # 跨榜单去重索引：dedup_key -> 已处理的 RankingItem（记录全部来源榜单）
        seen_map: Dict[str, RankingItem] = {}
        prev_sub_keys: Set[str] = set(previously_subscribed_keys or [])
        newly_sub_keys: List[str] = []
        feed_records: List[FeedRunRecord] = []
        pending_confirm: Dict[str, Dict[str, Any]] = {
            p["primary_key"]: p for p in (existing_pending or []) if isinstance(p, dict) and p.get("primary_key")
        }
        failed_items: List[Dict[str, Any]] = []

        for feed in feeds:
            t_start = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            masked = (
                f"{self.bgm_client.api_base} ({feed.bgm_kind})"
                if feed.source == SOURCE_BANGUMI
                else mask_url(feed.url)
            )
            record = FeedRunRecord(
                feed_id=feed.id,
                feed_name=feed.name,
                section=feed.section,
                source=feed.source,
                media_type=feed.media_type,
                masked_url=masked,
                started_at=t_start,
                finished_at=t_start,
            )

            try:
                if feed.source == SOURCE_BANGUMI:
                    raw_items, err = self.bgm_client.fetch_feed(
                        feed,
                        only_anime=bgm_only_anime,
                        only_current_season=bgm_only_season,
                        min_rating=bgm_min_rating,
                        min_votes=bgm_min_votes,
                    )
                else:
                    raw_items, err = fetch_rss_feed(
                        feed,
                        http_get=self.http_get,
                        timeout=timeout,
                        retries=2,
                    )

                if err:
                    record.error = err
                    record.failed_count = 1
                    record.finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    self._log("warning", f"榜单「{feed.name}」刷新失败：{err}")
                    feed_records.append(record)
                    continue

                if not raw_items:
                    record.error = "未获取到任何有效条目"
                    record.finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    feed_records.append(record)
                    continue

                raw_items = raw_items[: max(1, feed.limit)]
                record.fetched_count = len(raw_items)

                # 先并发执行媒体识别（最多 4 并发），拿到结果后再按原榜顺序去重、判定状态与创建订阅
                eff_min_rating = bgm_min_rating if feed.source == SOURCE_BANGUMI else min_rating
                eff_min_votes = bgm_min_votes if feed.source == SOURCE_BANGUMI else min_votes
                pre_recognized = self._batch_recognize_items(
                    raw_items=raw_items,
                    seen_map=seen_map,
                    only_movie=only_movie,
                    min_rating=eff_min_rating,
                    min_votes=eff_min_votes,
                )

                for idx, item in enumerate(raw_items):
                    self._process_single_item(
                        item=item,
                        feed=feed,
                        record=record,
                        seen_map=seen_map,
                        pending_confirm=pending_confirm,
                        failed_items=failed_items,
                        only_movie=only_movie,
                        min_rating=eff_min_rating,
                        min_votes=eff_min_votes,
                        prev_sub_keys=prev_sub_keys,
                        newly_sub_keys=newly_sub_keys,
                        pre_recognized=pre_recognized.get(idx),
                        has_pre_recognized=(idx in pre_recognized),
                    )
                    record.items.append(item.to_dict())

                # 仅对识别后仍缺封面的豆瓣条目做少量兜底补图，不再在识别前串行阻塞
                if feed.source == "douban":
                    missing_poster = [
                        it for it in raw_items if not it.poster and str(it.douban_id or "").strip()
                    ]
                    if missing_poster:
                        self._fill_missing_douban_posters(missing_poster, timeout=timeout)
                        for it, rec_dict in zip(raw_items, record.items):
                            if it.poster and not rec_dict.get("poster"):
                                rec_dict["poster"] = it.poster

            except Exception as exc:
                record.error = f"榜单处理异常：{sanitize_log_text(str(exc))}"
                record.failed_count += 1
                self._log("error", f"榜单「{feed.name}」异常：{exc}")

            record.finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            feed_records.append(record)

        finished_all = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        summary = {
            "started_at": started_all,
            "finished_at": finished_all,
            "feed_count": len(feed_records),
            "subscribed_count": sum(r.subscribed_count for r in feed_records),
            "exists_count": sum(r.exists_count for r in feed_records),
            "filtered_count": sum(r.filtered_count for r in feed_records),
            "pending_confirm_count": sum(r.pending_confirm_count for r in feed_records),
            "failed_count": sum(r.failed_count for r in feed_records),
            "feeds": [r.to_dict() for r in feed_records],
            "pending_confirm": list(pending_confirm.values()),
            "failed_items": failed_items,
            "newly_subscribed_keys": newly_sub_keys,
        }
        return summary

    def _batch_recognize_items(
        self,
        raw_items: List[RankingItem],
        seen_map: Dict[str, RankingItem],
        only_movie: bool,
        min_rating: Optional[float],
        min_votes: Optional[int],
    ) -> Dict[int, Optional[Dict[str, Any]]]:
        """并发调用 bridge.recognize 提速（单榜最多 4 并发），不改变后续串行去重与订阅顺序。"""
        candidates: List[Tuple[int, RankingItem]] = []
        for idx, item in enumerate(raw_items):
            if only_movie and item.media_type != "movie":
                continue
            if min_rating and item.rating is not None and item.rating < min_rating:
                continue
            if min_votes and item.rating_count is not None and item.rating_count < min_votes:
                continue
            if self._find_duplicate(item, seen_map) is not None:
                continue
            candidates.append((idx, item))

        if len(candidates) <= 1:
            return {}

        results: Dict[int, Optional[Dict[str, Any]]] = {}

        def _worker(pair: Tuple[int, RankingItem]) -> Tuple[int, Optional[Dict[str, Any]]]:
            idx, it = pair
            try:
                return idx, self.bridge.recognize(it)
            except Exception as exc:
                self._log("warning", f"并发识别「{it.title}」异常：{exc}")
                return idx, None

        workers = min(4, len(candidates))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for idx, rec in pool.map(_worker, candidates):
                results[idx] = rec
        return results

    def _fill_missing_douban_posters(self, items: List[RankingItem], timeout: int = 15) -> None:
        """为没有 poster 的豆瓣条目补取封面，失败时保留原条目继续处理。"""
        lookup_count = 0
        for item in items:
            if lookup_count >= 5:
                break
            douban_id = str(item.douban_id or "").strip()
            if item.poster or not douban_id:
                continue
            if douban_id in _DOUBAN_POSTER_CACHE:
                item.poster = _DOUBAN_POSTER_CACHE[douban_id]
                continue
            try:
                lookup_count += 1
                response = self.http_get(
                    f"https://m.douban.com/rexxar/api/v2/subject/{douban_id}",
                    timeout=min(timeout, 5),
                )
                raw = getattr(response, "text", "") or ""
                data = json.loads(raw) if raw else {}
                cover = data.get("cover") if isinstance(data, dict) else None
                poster = ""
                if isinstance(cover, dict):
                    poster = str(cover.get("url") or cover.get("normal") or "")
                poster = poster.strip()
                _DOUBAN_POSTER_CACHE[douban_id] = poster
                if poster:
                    item.poster = poster
            except Exception:
                _DOUBAN_POSTER_CACHE.setdefault(douban_id, "")

    def _process_single_item(
        self,
        item: RankingItem,
        feed: FeedConfig,
        record: FeedRunRecord,
        seen_map: Dict[str, RankingItem],
        pending_confirm: Dict[str, Dict[str, Any]],
        failed_items: List[Dict[str, Any]],
        only_movie: bool,
        min_rating: Optional[float],
        min_votes: Optional[int],
        prev_sub_keys: Optional[Set[str]] = None,
        newly_sub_keys: Optional[List[str]] = None,
        pre_recognized: Optional[Dict[str, Any]] = None,
        has_pre_recognized: bool = False,
    ) -> None:
        # 1. 类型过滤
        if only_movie and item.media_type != "movie":
            item.status = "filtered"
            item.reason = "仅处理电影模式已跳过剧集"
            record.filtered_count += 1
            return

        # 2. 评分与评分人数初筛（如果源已返回评分）
        if min_rating and item.rating is not None and item.rating < min_rating:
            item.status = "filtered"
            item.reason = f"评分 {item.rating:.1f} 低于阈值 {min_rating}"
            record.filtered_count += 1
            return
        if min_votes and item.rating_count is not None and item.rating_count < min_votes:
            item.status = "filtered"
            item.reason = f"评分人数 {item.rating_count} 低于阈值 {min_votes}"
            record.filtered_count += 1
            return

        # 3. 识别前先查跨榜单去重（继承原条目的真实状态，不强行标记为已入库）
        dup = self._find_duplicate(item, seen_map)
        if dup is not None:
            if feed.name not in dup.source_feeds:
                dup.source_feeds.append(feed.name)
            item.source_feeds = list(dup.source_feeds)
            item.status = dup.status
            item.reason = f"来自多个榜单（已在「{dup.source_feeds[0]}」处理）"
            record.exists_count += 1
            return

        # 4. 调用 MoviePilot 标准媒体识别（优先复用并发预识别结果）
        recognized = pre_recognized if has_pre_recognized else self.bridge.recognize(item)
        if not recognized:
            if feed.source == SOURCE_BANGUMI:
                item.status = "pending_confirm"
                item.reason = "未能可靠匹配 MoviePilot 媒体，已转入待确认列表"
                record.pending_confirm_count += 1
                pkey = item.primary_key()
                pending_confirm[pkey] = {
                    "primary_key": pkey,
                    "feed_id": feed.id,
                    "feed_name": feed.name,
                    "item": item.to_dict(),
                }
            else:
                item.status = "failed"
                item.reason = "无法匹配 MoviePilot 元数据"
                record.failed_count += 1
                failed_items.append({"feed_id": feed.id, "feed_name": feed.name, "item": item.to_dict()})
            return

        # 识别置信度低（如 Bangumi 无精确 ID 仅模糊匹配）进入待确认池，不创建错误订阅
        if feed.source == SOURCE_BANGUMI and not recognized.get("confident", True):
            item.status = "pending_confirm"
            item.reason = "匹配置信度不足，请手动确认后订阅"
            record.pending_confirm_count += 1
            pkey = item.primary_key()
            pending_confirm[pkey] = {
                "primary_key": pkey,
                "feed_id": feed.id,
                "feed_name": feed.name,
                "item": item.to_dict(),
                "candidate": {k: v for k, v in recognized.items() if k != "_raw_mediainfo"},
            }
            return

        record.recognized_count += 1
        self._merge_recognized(item, recognized, feed)

        # 识别后再复核一次仅电影 & 评分人数（有些 RSS 无评分人数，识别后由 TMDB 补全）
        if only_movie and item.media_type != "movie":
            item.status = "filtered"
            item.reason = "识别为剧集，已按仅电影配置过滤"
            record.filtered_count += 1
            return
        if min_rating and item.rating is not None and item.rating < min_rating:
            item.status = "filtered"
            item.reason = f"识别评分 {item.rating:.1f} 低于阈值 {min_rating}"
            record.filtered_count += 1
            return
        if min_votes and item.rating_count is not None and item.rating_count < min_votes:
            item.status = "filtered"
            item.reason = f"评分人数 {item.rating_count} 低于阈值 {min_votes}"
            record.filtered_count += 1
            return

        # 5. 识别后拿到了 TMDB/IMDb ID，再次做跨榜单去重（继承原条目的真实状态）
        dup2 = self._find_duplicate(item, seen_map)
        if dup2 is not None:
            if feed.name not in dup2.source_feeds:
                dup2.source_feeds.append(feed.name)
            item.source_feeds = list(dup2.source_feeds)
            item.status = dup2.status
            item.reason = f"来自多个榜单（已在「{dup2.source_feeds[0]}」处理）"
            record.exists_count += 1
            return

        # 注册到本轮去重索引
        for k in item.dedup_keys():
            seen_map[k] = item

        # 6. 严格区分「媒体库已入库」与「订阅列表已存在」
        media_lib_fn = getattr(self.bridge, "media_library_exists", None)
        if callable(media_lib_fn) and media_lib_fn(recognized):
            item.status = "exists"
            item.reason = "媒体库已存在"
            record.exists_count += 1
            return

        if self.bridge.subscribe_exists(recognized, item):
            item.status = "subscribed"
            item.reason = "已在订阅列表中"
            record.exists_count += 1
            return

        # 7. 若该榜单设置为“仅展示不订阅”，未存在的条目只展示，不创建订阅
        if not feed.subscribe:
            item.status = "skipped"
            item.reason = "该榜单未开启自动加入订阅"
            record.exists_count += 1
            return

        # 7.5 防止用户手动取消订阅后，定时刷新反复自动回订
        hist_keys = subscribe_history_keys(item)
        if prev_sub_keys and any(k in prev_sub_keys for k in hist_keys):
            item.status = "skipped"
            item.reason = "历史已订阅过（取消后不再自动回订）"
            record.exists_count += 1
            return

        # 8. 创建订阅
        ok, msg = self.bridge.add_subscribe(recognized, item)
        if ok:
            item.status = "subscribed"
            item.reason = msg or "新增订阅成功"
            record.subscribed_count += 1
            if prev_sub_keys is not None:
                prev_sub_keys.update(hist_keys)
            if newly_sub_keys is not None:
                newly_sub_keys.extend(hist_keys)
        else:
            item.status = "failed"
            item.reason = msg or "创建订阅失败"
            record.failed_count += 1
            failed_items.append({"feed_id": feed.id, "feed_name": feed.name, "item": item.to_dict()})

    @staticmethod
    def _find_duplicate(
        item: RankingItem, seen_map: Dict[str, RankingItem]
    ) -> Optional[RankingItem]:
        for k in item.dedup_keys():
            if k in seen_map:
                return seen_map[k]
        return None

    @staticmethod
    def _merge_recognized(
        item: RankingItem, rec: Dict[str, Any], feed: FeedConfig
    ) -> None:
        """将 MoviePilot 识别结果补全到 item（严格区分 TMDB/豆瓣/Bangumi 评分与电影/剧集类型）。"""
        if rec.get("tmdb_id"):
            item.tmdb_id = str(rec["tmdb_id"])
        if rec.get("imdb_id"):
            item.imdb_id = str(rec["imdb_id"])
        if rec.get("douban_id"):
            item.douban_id = str(rec["douban_id"])
        if rec.get("bangumi_id"):
            item.bangumi_id = str(rec["bangumi_id"])
        if rec.get("title"):
            item.title = rec["title"]
        if rec.get("original_title") and rec["original_title"] != item.title:
            item.original_title = rec["original_title"]
        if rec.get("year"):
            item.year = str(rec["year"])
        if rec.get("poster") and not item.poster:
            item.poster = rec["poster"]
        if rec.get("overview") and not item.overview:
            item.overview = rec["overview"]
        if rec.get("mp_detail_path"):
            item.mp_detail_path = rec["mp_detail_path"]
        if rec.get("airing_status") and not item.airing_status:
            item.airing_status = rec["airing_status"]

        # 剧集榜单严格保留 tv，除非 Bangumi 明确识别出动画电影
        if feed.source == SOURCE_BANGUMI and rec.get("media_type") in ("movie", "tv"):
            item.media_type = rec["media_type"]
        elif feed.media_type == "tv":
            item.media_type = "tv"
        elif rec.get("media_type") in ("movie", "tv"):
            item.media_type = rec["media_type"]

        if item.media_type == "tv" and not item.season and rec.get("season"):
            item.season = int(rec["season"])

        # 补全评分与人数（不覆盖豆瓣/Bangumi 自身评分，单独写入 tmdb_rating）
        if rec.get("vote_average") is not None:
            try:
                v = float(rec["vote_average"])
                if v > 0:
                    if item.tmdb_rating is None:
                        item.tmdb_rating = v
                    if item.rating is None:
                        item.rating = v
            except (TypeError, ValueError):
                pass
        if rec.get("vote_count") is not None and item.rating_count is None:
            try:
                item.rating_count = int(rec["vote_count"])
            except (TypeError, ValueError):
                pass


def format_summary_notification(summary: Dict[str, Any]) -> Tuple[str, str]:
    """按需求文档第 11 节生成单条汇总通知，避免刷屏。"""
    title = "榜单订阅助手刷新完成"
    lines: List[str] = []
    for f in summary.get("feeds") or []:
        if f.get("error"):
            lines.append(f"{f['feed_name']}：失败（{f['error']}）")
        else:
            extra = (
                f"，待确认 {f['pending_confirm_count']}"
                if f.get("pending_confirm_count")
                else ""
            )
            lines.append(
                f"{f['feed_name']}：新增 {f['subscribed_count']}，已存在/跳过 {f['exists_count']}，失败 {f['failed_count']}{extra}"
            )
    lines.append("")
    lines.append(f"本次新增订阅：{summary.get('subscribed_count', 0)} 部")
    if summary.get("pending_confirm_count", 0) > 0:
        lines.append(
            f"待确认项目：{summary['pending_confirm_count']} 部（请在插件首页手动确认）"
        )
    if summary.get("failed_count", 0) > 0:
        lines.append("失败项目：点击 MoviePilot 插件页面查看")
    return title, "\n".join(lines)


def append_history(
    history: List[Dict[str, Any]], new_summary: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """追加刷新记录并保留最近 30 次。"""
    updated = [new_summary] + list(history or [])
    return updated[:MAX_HISTORY_RECORDS]
