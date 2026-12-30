"""
榜单订阅助手 - BangumiTV 官方 API 客户端
遵循 Bangumi 官方 API 规范：
- /calendar（每日放送）
- /v0/search/subjects（当前季度番剧 / 热门动画 / 高评分动画 / 排名榜）
严格遵守请求限制：内存 TTL 缓存、请求超时、退避重试、绝不在单次刷新中无间隔循环请求每个条目详情接口。
"""

from datetime import datetime
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from .models import FeedConfig, RankingItem, extract_season_from_text, sanitize_log_text
from .presets import DEFAULT_BANGUMI_API_BASE

USER_AGENT = "MoviePilot-RankingSubscribe/3.5.10 (https://github.com/jxxghp/MoviePilot)"


def current_anime_quarter_range(now: Optional[datetime] = None) -> Tuple[str, str]:
    """返回当前季度（冬/春/夏/秋）的起止日期 YYYY-MM-DD。"""
    dt = now or datetime.now()
    q = (dt.month - 1) // 3
    starts = [(1, 1), (4, 1), (7, 1), (10, 1)]
    ends = [(3, 31), (6, 30), (9, 30), (12, 31)]
    sm, sd = starts[q]
    em, ed = ends[q]
    return f"{dt.year}-{sm:02d}-{sd:02d}", f"{dt.year}-{em:02d}-{ed:02d}"


class BangumiClient:
    """带缓存、限流与重试的 Bangumi 官方 API 客户端"""

    def __init__(
        self,
        api_base: str = DEFAULT_BANGUMI_API_BASE,
        access_token: str = "",
        http_request: Optional[Callable[..., Any]] = None,
        timeout: int = 15,
        cache_ttl_seconds: int = 1800,
        min_interval_seconds: float = 0.6,
    ):
        self.api_base = (api_base or DEFAULT_BANGUMI_API_BASE).rstrip("/")
        self.access_token = (access_token or "").strip()
        self.http_request = http_request
        self.timeout = timeout
        self.cache_ttl_seconds = cache_ttl_seconds
        self.min_interval_seconds = min_interval_seconds
        self._cache: Dict[str, Tuple[float, Any]] = {}
        self._last_req_ts: float = 0.0

    def _headers(self) -> Dict[str, str]:
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        return headers

    def _throttle(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_req_ts
        if self._last_req_ts > 0 and elapsed < self.min_interval_seconds:
            time.sleep(self.min_interval_seconds - elapsed)
        self._last_req_ts = time.monotonic()

    def _request_json(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
        retries: int = 2,
    ) -> Tuple[Optional[Any], str]:
        if not self.http_request:
            return None, "未配置 HTTP 请求器"

        cache_key = f"{method}:{path}:{params}:{json_body}"
        cached = self._cache.get(cache_key)
        if cached and (time.time() - cached[0]) < self.cache_ttl_seconds:
            return cached[1], ""

        url = f"{self.api_base}{path}"
        last_err = ""
        for attempt in range(retries + 1):
            try:
                self._throttle()
                resp = self.http_request(
                    method=method,
                    url=url,
                    headers=self._headers(),
                    params=params,
                    json=json_body,
                    timeout=self.timeout,
                )
                if resp is None:
                    last_err = "Bangumi API 无响应（超时或网络异常）"
                elif getattr(resp, "status_code", 0) == 429:
                    last_err = "Bangumi API 触发限流（HTTP 429）"
                elif getattr(resp, "status_code", 0) != 200:
                    last_err = f"Bangumi API 返回异常状态码（HTTP {getattr(resp, 'status_code', '未知')}）"
                else:
                    data = resp.json()
                    self._cache[cache_key] = (time.time(), data)
                    return data, ""
            except TimeoutError:
                last_err = f"Bangumi API 请求超时（>{self.timeout}s）"
            except Exception as exc:
                last_err = f"Bangumi API 请求失败：{sanitize_log_text(str(exc))}"

            if attempt < retries:
                time.sleep(1.0 * (attempt + 1))

        return None, last_err or "Bangumi API 请求失败"

    @staticmethod
    def _subject_to_item(subj: Dict[str, Any], feed: FeedConfig) -> RankingItem:
        bgm_id = str(subj.get("id") or "")
        name_cn = (subj.get("name_cn") or "").strip()
        name_orig = (subj.get("name") or "").strip()
        title = name_cn or name_orig or f"Bangumi-{bgm_id}"

        air_date = (subj.get("date") or subj.get("air_date") or "").strip()
        year = air_date[:4] if len(air_date) >= 4 and air_date[:4].isdigit() else ""

        images = subj.get("images") or {}
        poster = (
            images.get("large")
            or images.get("common")
            or images.get("medium")
            or ""
        )

        rating_obj = subj.get("rating") or {}
        score = rating_obj.get("score")
        if score is None:
            score = subj.get("score")
        try:
            score_val = float(score) if score is not None and float(score) > 0 else None
        except (TypeError, ValueError):
            score_val = None

        total_votes = rating_obj.get("total")
        try:
            votes_val = int(total_votes) if total_votes is not None else None
        except (TypeError, ValueError):
            votes_val = None

        rank = rating_obj.get("rank") or subj.get("rank")
        try:
            rank_val = int(rank) if rank and int(rank) > 0 else None
        except (TypeError, ValueError):
            rank_val = None

        # 判断动画电影 vs 番剧（剧集）
        platform = str(subj.get("platform") or "").strip()
        tags = [str(t.get("name") or "") for t in (subj.get("tags") or []) if isinstance(t, dict)]
        is_movie = (
            platform in ("剧场版", "Movie", "movie")
            or "剧场版" in tags
            or "剧场版" in title
            or "剧场版" in name_orig
        )
        media_type = "movie" if is_movie else "tv"

        season = None
        if media_type == "tv":
            season = extract_season_from_text(title) or extract_season_from_text(name_orig) or 1

        return RankingItem(
            title=title,
            original_title=name_orig if name_orig != title else "",
            year=year,
            media_type=media_type,
            season=season,
            airing_status="airing" if feed.bgm_kind in ("season", "calendar") else "",
            poster=poster,
            overview=(subj.get("summary") or "").strip()[:240],
            source="bangumi",
            rating=score_val,
            rating_count=votes_val,
            bangumi_rating=score_val,
            rank=rank_val,
            air_date=air_date,
            bangumi_id=bgm_id or None,
            detail_url=f"https://bgm.tv/subject/{bgm_id}" if bgm_id else "",
            guid=f"bangumi-{bgm_id}" if bgm_id else "",
            source_feeds=[feed.name],
        )

    def fetch_feed(
        self,
        feed: FeedConfig,
        only_anime: bool = True,
        only_current_season: bool = False,
        min_rating: Optional[float] = None,
        min_votes: Optional[int] = None,
    ) -> Tuple[List[RankingItem], str]:
        """根据 feed.bgm_kind 调用官方 Bangumi API 拉取榜单条目。"""
        kind = (feed.bgm_kind or "season").lower()
        limit = max(1, min(int(feed.limit or 10), 50))

        if kind == "calendar":
            data, err = self._request_json("GET", "/calendar")
            if err:
                return [], err
            items: List[RankingItem] = []
            if isinstance(data, list):
                today_wd = datetime.now().isoweekday()  # 1=Mon..7=Sun
                # 优先排今日放送，其次按周几顺排
                ordered = sorted(
                    data,
                    key=lambda d: (
                        0 if (d.get("weekday") or {}).get("id") == today_wd else 1,
                        (d.get("weekday") or {}).get("id") or 9,
                    ),
                )
                for day_block in ordered:
                    for subj in day_block.get("items") or []:
                        if isinstance(subj, dict):
                            items.append(self._subject_to_item(subj, feed))
                            if len(items) >= limit:
                                break
                    if len(items) >= limit:
                        break
            return items, ""

        # /v0/search/subjects
        sort_map = {
            "season": "heat",
            "hot": "heat",
            "score": "score",
            "rank": "rank",
        }
        sort_by = sort_map.get(kind, "heat")

        flt: Dict[str, Any] = {}
        if only_anime:
            flt["type"] = [2]  # 2 = 动画
        if kind == "season" or only_current_season:
            start_d, end_d = current_anime_quarter_range()
            flt["air_date"] = [f">={start_d}", f"<={end_d}"]
        if min_rating and min_rating > 0:
            flt["rating"] = [f">={min_rating}"]
        if kind == "rank":
            flt["rank"] = [">=1"]

        payload = {
            "keyword": "",
            "sort": sort_by,
            "filter": flt,
        }
        data, err = self._request_json(
            "POST",
            "/v0/search/subjects",
            params={"limit": limit, "offset": 0},
            json_body=payload,
        )
        if err:
            return [], err

        raw_list = data.get("data") if isinstance(data, dict) else []
        items = [
            self._subject_to_item(subj, feed)
            for subj in (raw_list or [])
            if isinstance(subj, dict)
        ]
        if min_votes and min_votes > 0:
            items = [
                it for it in items if (it.rating_count or 0) >= min_votes
            ]
        return items[:limit], ""
