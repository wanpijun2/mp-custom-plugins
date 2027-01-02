"""
榜单订阅助手 - 核心刷新、过滤、去重、媒体识别与订阅引擎
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
import json
import re
import threading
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

    # 解析用户自定义 RSS 列表（支持多行：`名称|类型(movie/tv)|来源(tmdb/douban/custom)|URL|数量|订阅(1/0)`）
    for idx, custom in enumerate(parse_custom_feeds(config.get("custom_feeds_text") or "")):
        if only_movie and custom.media_type == "tv":
            custom.enabled = False
        # 全局关闭「允许自动订阅」时，自定义 RSS 同样只展示不自动创建订阅
        custom.subscribe = bool(auto_sub_default and custom.subscribe)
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


def _parse_int_clamped(val: Any, default: int, min_val: int, max_val: int) -> int:
    if val is None or val == "":
        return default
    try:
        num = int(val)
    except (TypeError, ValueError):
        return default
    return max(min_val, min(max_val, num))


def _parse_iso_date(raw: Any) -> Optional[date]:
    text = str(raw or "").strip()
    if len(text) < 10:
        return None
    prefix = text[:10]
    try:
        parsed = datetime.strptime(prefix, "%Y-%m-%d").date()
        if parsed.year < 1900 or parsed.year > 2100:
            return None
        return parsed
    except ValueError:
        return None


def parse_tmdb_release_dates(payload: Any) -> Dict[str, str]:
    """
    解析 TMDB `/3/movie/{id}/release_dates` 响应，提取全球最早的数字发行(type=4)、
    实体/蓝光发行(type=5)与院线上映(type=3/2)日期，并计算最早可出源日期 home_release_date。
    """
    digital_dates: List[date] = []
    physical_dates: List[date] = []
    theatrical_dates: List[date] = []

    results = payload.get("results") if isinstance(payload, dict) else None
    if isinstance(results, list):
        for country in results:
            if not isinstance(country, dict):
                continue
            entries = country.get("release_dates")
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                try:
                    rtype = int(entry.get("type") or 0)
                except (TypeError, ValueError):
                    continue
                dt = _parse_iso_date(entry.get("release_date"))
                if dt is None:
                    continue
                if rtype == 4:
                    digital_dates.append(dt)
                elif rtype == 5:
                    physical_dates.append(dt)
                elif rtype in (3, 2):
                    theatrical_dates.append(dt)

    digital_str = min(digital_dates).isoformat() if digital_dates else ""
    physical_str = min(physical_dates).isoformat() if physical_dates else ""
    theatrical_str = min(theatrical_dates).isoformat() if theatrical_dates else ""

    home_str = ""
    home_type = ""
    if digital_str and physical_str:
        if digital_str <= physical_str:
            home_str, home_type = digital_str, "digital"
        else:
            home_str, home_type = physical_str, "physical"
    elif digital_str:
        home_str, home_type = digital_str, "digital"
    elif physical_str:
        home_str, home_type = physical_str, "physical"

    return {
        "digital_release_date": digital_str,
        "physical_release_date": physical_str,
        "theatrical_release_date": theatrical_str,
        "home_release_date": home_str,
        "home_release_type": home_type,
    }


def evaluate_movie_release_gate(
    item: RankingItem,
    today: Optional[date] = None,
    lead_days: int = 3,
    fallback_days: int = 45,
) -> Tuple[bool, str]:
    """
    判断电影是否满足“数字/实体发行后自动订阅”放行条件。
    返回 (是否允许自动订阅, 未放行时的原因文案)；任何信息缺失时默认 fail-open 放行。
    """
    if item.media_type != "movie":
        return True, ""

    cur_day = today or datetime.now().date()
    lead = max(0, min(30, int(lead_days)))
    fallback = max(0, min(180, int(fallback_days)))

    home_dt = _parse_iso_date(item.home_release_date)
    if home_dt is not None:
        trigger_dt = home_dt - timedelta(days=lead)
        if cur_day >= trigger_dt:
            return True, ""
        kind_cn = "蓝光/实体" if item.home_release_type == "physical" else "数字"
        if lead > 0:
            return (
                False,
                f"预计 {home_dt.isoformat()} {kind_cn}发行（提前 {lead} 天即 {trigger_dt.isoformat()} 起自动订阅）",
            )
        return False, f"预计 {home_dt.isoformat()} {kind_cn}发行（到期自动订阅）"

    # 无数字/实体日期（常见于国产院线片）时，按院线上映日 + 兜底天数放行；fallback=0 时直接放行
    if fallback <= 0:
        return True, ""

    theatrical_dt = _parse_iso_date(item.theatrical_release_date) or _parse_iso_date(item.air_date)
    if theatrical_dt is not None:
        trigger_dt = theatrical_dt + timedelta(days=fallback)
        if cur_day >= trigger_dt:
            return True, ""
        return (
            False,
            f"暂无数字发行日（院线 {theatrical_dt.isoformat()}，满 {fallback} 天即 {trigger_dt.isoformat()} 起自动订阅）",
        )

    # 无法获取任何发行日期时 fail-open，绝不误拦截
    return True, ""


def prune_release_cache(
    cache: Dict[str, Dict[str, Any]], max_entries: int = 2000
) -> Dict[str, Dict[str, Any]]:
    """限制电影发行日缓存体积，按 fetched_at 保留最近 max_entries 条。"""
    if not isinstance(cache, dict) or len(cache) <= max_entries:
        return dict(cache) if isinstance(cache, dict) else {}
    ordered = sorted(
        ((str(k), v) for k, v in cache.items() if isinstance(v, dict)),
        key=lambda kv: str(kv[1].get("fetched_at") or ""),
        reverse=True,
    )
    return dict(ordered[:max_entries])


DEFAULT_RECOGNIZE_FAIL_COOLDOWN_HOURS = 24


def prune_recognize_fail_cache(
    cache: Dict[str, Dict[str, Any]], max_entries: int = 1000
) -> Dict[str, Dict[str, Any]]:
    """限制识别失败冷却缓存体积，按 failed_at 保留最近 max_entries 条。"""
    if not isinstance(cache, dict) or len(cache) <= max_entries:
        return dict(cache) if isinstance(cache, dict) else {}
    ordered = sorted(
        ((str(k), v) for k, v in cache.items() if isinstance(v, dict)),
        key=lambda kv: str(kv[1].get("failed_at") or ""),
        reverse=True,
    )
    return dict(ordered[:max_entries])


_ID_RULE_RE = re.compile(
    r"^(tmdb|douban|bgm|bangumi|imdb)\s*[:：]\s*([A-Za-z0-9_-]+)(?:\s+#.*)?$",
    re.IGNORECASE,
)
MAX_BLACKLIST_REGEX_LEN = 200
_UNSAFE_NESTED_QUANTIFIER_RE = re.compile(r"\((?:[^()\\]|\\.)*[+*](?:[^()\\]|\\.)*\)\s*[+*{]")


def _is_safe_blacklist_regex(pattern: str) -> bool:
    """限制黑名单正则长度并拦截典型嵌套量词（防 ReDoS 卡死刷新线程）。"""
    if not pattern or len(pattern) > MAX_BLACKLIST_REGEX_LEN:
        return False
    if _UNSAFE_NESTED_QUANTIFIER_RE.search(pattern):
        return False
    return True


def parse_blacklist_rules(raw_text: str) -> List[str]:
    """解析多行黑名单规则（跳过空行与 # 注释行，按规则核心去重保序）。"""
    if not raw_text or not str(raw_text).strip():
        return []
    rules: List[str] = []
    seen: Set[str] = set()
    for line in str(raw_text).splitlines():
        cleaned = line.strip()
        if not cleaned or cleaned.startswith("#"):
            continue
        core = blacklist_rule_core(cleaned)
        if not core or core in seen:
            continue
        seen.add(core)
        rules.append(cleaned)
    return rules


def blacklist_rule_core(line: str) -> str:
    """提取单条黑名单规则的规范化核心键，用于去重与精准移除。"""
    cleaned = str(line or "").strip()
    if not cleaned or cleaned.startswith("#"):
        return ""
    m_id = _ID_RULE_RE.match(cleaned)
    if m_id:
        prefix = m_id.group(1).lower()
        if prefix == "bangumi":
            prefix = "bgm"
        return f"{prefix}:{m_id.group(2).lower()}"
    if cleaned.lower().startswith("case:"):
        return cleaned
    return cleaned.lower()


def match_blacklist_item(item: RankingItem, rules: Iterable[str]) -> Optional[str]:
    """
    判断榜单条目是否命中黑名单规则。命中返回首条匹配规则原文，否则返回 None。
    支持：
    - 精准 ID：tmdb:12345 / douban:35295960 / bgm:5001 / imdb:tt1234567（允许行尾 ` # 片名` 注释）
    - 关键词与空格「且」条件：如 `小猪佩奇` 或 `韩国 综艺`（默认不区分大小写）
    - 高级前缀：`case:`（区分大小写）、`regex:`（正则表达式，非法正则安全回退子串匹配）
    """
    rule_list = [str(r).strip() for r in (rules or []) if str(r or "").strip()]
    if not rule_list:
        return None

    item_tmdb = str(item.tmdb_id or "").strip().lower()
    item_douban = str(item.douban_id or "").strip().lower()
    item_bgm = str(item.bangumi_id or "").strip().lower()
    item_imdb = str(item.imdb_id or "").strip().lower()

    haystack_parts = [
        str(item.title or ""),
        str(item.original_title or ""),
        str(item.overview or ""),
        str(item.detail_url or ""),
    ]
    if item_tmdb:
        haystack_parts.append(f"tmdb:{item_tmdb}")
    if item_douban:
        haystack_parts.append(f"douban:{item_douban}")
    if item_bgm:
        haystack_parts.append(f"bgm:{item_bgm} bangumi:{item_bgm}")
    if item_imdb:
        haystack_parts.append(f"imdb:{item_imdb}")
    haystack = "\n".join(p for p in haystack_parts if p)
    haystack_lower = haystack.lower()

    for raw_rule in rule_list:
        if raw_rule.startswith("#"):
            continue
        m_id = _ID_RULE_RE.match(raw_rule)
        if m_id:
            kind = m_id.group(1).lower()
            val = m_id.group(2).strip().lower()
            if kind == "tmdb" and item_tmdb and item_tmdb == val:
                return raw_rule
            if kind == "douban" and item_douban and item_douban == val:
                return raw_rule
            if kind in ("bgm", "bangumi") and item_bgm and item_bgm == val:
                return raw_rule
            if kind == "imdb" and item_imdb and item_imdb == val:
                return raw_rule
            continue

        rule = raw_rule
        case_sensitive = False
        if rule.lower().startswith("case:"):
            case_sensitive = True
            rule = rule[5:].strip()
        if not rule:
            continue

        if rule.lower().startswith("regex:"):
            pattern = rule[6:].strip()
            if pattern and _is_safe_blacklist_regex(pattern):
                flags = 0 if case_sensitive else re.IGNORECASE
                try:
                    if re.search(pattern, haystack, flags):
                        return raw_rule
                    continue
                except re.error:
                    rule = pattern
            elif pattern:
                rule = pattern

        target_text = haystack if case_sensitive else haystack_lower
        tokens = [tok for tok in re.split(r"\s+", rule) if tok]
        if not tokens:
            continue
        if not case_sensitive:
            tokens = [tok.lower() for tok in tokens]
        if all(tok in target_text for tok in tokens):
            return raw_rule

    return None


def build_blacklist_rule_from_payload(payload: Dict[str, Any]) -> str:
    """根据前端卡片信息生成最精准且易读的黑名单规则（优先带片名注释的平台 ID）。"""
    title = re.sub(r"[\r\n#]+", " ", str(payload.get("title") or "")).strip()[:60]
    tmdb_id = str(payload.get("tmdb_id") or "").strip()
    douban_id = str(payload.get("douban_id") or "").strip()
    bangumi_id = str(payload.get("bangumi_id") or "").strip()
    imdb_id = str(payload.get("imdb_id") or "").strip()

    if tmdb_id and tmdb_id.isdigit():
        return f"tmdb:{tmdb_id} # {title}" if title else f"tmdb:{tmdb_id}"
    if douban_id and douban_id.isdigit():
        return f"douban:{douban_id} # {title}" if title else f"douban:{douban_id}"
    if bangumi_id and bangumi_id.isdigit():
        return f"bgm:{bangumi_id} # {title}" if title else f"bgm:{bangumi_id}"
    if imdb_id:
        return f"imdb:{imdb_id} # {title}" if title else f"imdb:{imdb_id}"
    return title


def add_blacklist_rule_text(raw_text: str, new_rule: str) -> Tuple[str, bool]:
    """向多行黑名单文本中追加规则（按核心键去重），返回 (新文本, 是否发生新增)。"""
    cleaned = str(new_rule or "").strip()
    core = blacklist_rule_core(cleaned)
    if not core:
        return str(raw_text or ""), False
    existing_cores = {blacklist_rule_core(r) for r in parse_blacklist_rules(raw_text)}
    if core in existing_cores:
        return str(raw_text or ""), False
    base = str(raw_text or "").rstrip("\r\n")
    updated = f"{base}\n{cleaned}" if base else cleaned
    return updated, True


def remove_blacklist_rules_text(
    raw_text: str,
    target_rule: str = "",
    item: Optional[RankingItem] = None,
) -> Tuple[str, List[str]]:
    """从多行黑名单文本中移除匹配指定规则或条目的行，保留注释与其他规则。"""
    if not raw_text:
        return "", []
    target_core = blacklist_rule_core(target_rule) if target_rule else ""
    kept_lines: List[str] = []
    removed: List[str] = []
    for line in str(raw_text).splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            kept_lines.append(line)
            continue
        matched = False
        if target_core and blacklist_rule_core(stripped) == target_core:
            matched = True
        elif item is not None and match_blacklist_item(item, [stripped]):
            matched = True
        if matched:
            removed.append(stripped)
        else:
            kept_lines.append(line)
    return "\n".join(kept_lines).strip("\n"), removed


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
        release_cache: Optional[Dict[str, Dict[str, Any]]] = None,
        tmdb_release_fetcher: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None,
        today_fn: Optional[Callable[[], date]] = None,
        stop_event: Optional[threading.Event] = None,
        recognize_fail_cache: Optional[Dict[str, Dict[str, Any]]] = None,
        bypass_fail_cooldown: bool = False,
        now_fn: Optional[Callable[[], datetime]] = None,
    ):
        self.config = config
        self.bridge = bridge
        self.http_get = http_get
        self.http_request = http_request
        self.logger = logger
        self.release_cache: Dict[str, Dict[str, Any]] = (
            dict(release_cache) if isinstance(release_cache, dict) else {}
        )
        self.release_cache_dirty: bool = False
        self._release_cache_lock = threading.Lock()
        self.recognize_fail_cache: Dict[str, Dict[str, Any]] = (
            dict(recognize_fail_cache) if isinstance(recognize_fail_cache, dict) else {}
        )
        self.recognize_fail_cache_dirty: bool = False
        self.bypass_fail_cooldown: bool = bool(bypass_fail_cooldown)
        self.fail_cooldown_hours: int = _parse_int_clamped(
            config.get("recognize_fail_cooldown_hours"),
            default=DEFAULT_RECOGNIZE_FAIL_COOLDOWN_HOURS,
            min_val=0,
            max_val=168,
        )
        self.tmdb_release_fetcher = tmdb_release_fetcher
        self.today_fn = today_fn
        self.now_fn = now_fn
        self.stop_event = stop_event
        self.bgm_client = BangumiClient(
            api_base=config.get("bgm_api_base") or DEFAULT_BANGUMI_API_BASE,
            access_token=config.get("bgm_access_token") or "",
            http_request=http_request,
            timeout=int(config.get("request_timeout") or 15),
        )

    def _current_dt(self) -> datetime:
        if callable(self.now_fn):
            return self.now_fn()
        return datetime.now()

    def _is_fail_entry_cooling(self, entry: Any) -> bool:
        if self.fail_cooldown_hours <= 0 or not isinstance(entry, dict):
            return False
        failed_raw = str(entry.get("failed_at") or "").strip()
        if not failed_raw:
            return False
        try:
            failed_dt = datetime.strptime(failed_raw, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return False
        age_hours = (self._current_dt() - failed_dt).total_seconds() / 3600.0
        return 0 <= age_hours < self.fail_cooldown_hours

    def _find_fail_cooldown(self, item: RankingItem) -> Optional[Dict[str, Any]]:
        if self.bypass_fail_cooldown or self.fail_cooldown_hours <= 0 or not self.recognize_fail_cache:
            return None
        for k in item.dedup_keys():
            entry = self.recognize_fail_cache.get(k)
            if self._is_fail_entry_cooling(entry):
                return entry
        return None

    def _record_recognize_failure(self, item: RankingItem, reason: str = "") -> None:
        if self.fail_cooldown_hours <= 0:
            return
        keys = item.dedup_keys()
        if not keys:
            return
        now_str = self._current_dt().strftime("%Y-%m-%d %H:%M:%S")
        for k in keys:
            prev = self.recognize_fail_cache.get(k)
            prev_cnt = int(prev.get("count") or 0) if isinstance(prev, dict) else 0
            self.recognize_fail_cache[k] = {
                "failed_at": now_str,
                "title": str(item.title or "")[:80],
                "source": str(item.source or ""),
                "reason": str(reason or "")[:120],
                "count": prev_cnt + 1,
            }
        self.recognize_fail_cache_dirty = True

    def _clear_recognize_failure(self, item: RankingItem) -> None:
        if not self.recognize_fail_cache:
            return
        removed = False
        for k in item.dedup_keys():
            if k in self.recognize_fail_cache:
                self.recognize_fail_cache.pop(k, None)
                removed = True
        if removed:
            self.recognize_fail_cache_dirty = True

    @staticmethod
    def _register_seen(item: RankingItem, seen_map: Dict[str, RankingItem]) -> None:
        for k in item.dedup_keys():
            seen_map[k] = item

    def _is_stopped(self) -> bool:
        return bool(self.stop_event is not None and self.stop_event.is_set())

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
        blacklist_rules = parse_blacklist_rules(self.config.get("blacklist_keywords") or "")

        # 跨榜单去重索引：dedup_key -> 已处理的 RankingItem（记录全部来源榜单）
        seen_map: Dict[str, RankingItem] = {}
        prev_sub_keys: Set[str] = set(previously_subscribed_keys or [])
        newly_sub_keys: List[str] = []
        newly_sub_items: List[Dict[str, Any]] = []
        feed_records: List[FeedRunRecord] = []
        pending_confirm: Dict[str, Dict[str, Any]] = {
            p["primary_key"]: p for p in (existing_pending or []) if isinstance(p, dict) and p.get("primary_key")
        }
        failed_items: List[Dict[str, Any]] = []

        for feed in feeds:
            if self._is_stopped():
                self._log("info", "收到插件停止信号，已中止剩余榜单刷新任务")
                break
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
                    if self._is_stopped():
                        break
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
                        newly_sub_items=newly_sub_items,
                        pre_recognized=pre_recognized.get(idx),
                        has_pre_recognized=(idx in pre_recognized),
                        blacklist_rules=blacklist_rules,
                    )
                    record.items.append(item.to_dict())

                # 仅对识别后仍缺封面的豆瓣/混合榜条目做少量兜底补图，不再在识别前串行阻塞
                if feed.source in ("douban", "mix"):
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
            "newly_subscribed_items": newly_sub_items,
            "aborted": self._is_stopped(),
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
        batch_seen_keys: Set[str] = set()
        for idx, item in enumerate(raw_items):
            if only_movie and item.media_type != "movie":
                continue
            if min_rating and item.rating is not None and item.rating < min_rating:
                continue
            if min_votes and item.rating_count is not None and item.rating_count < min_votes:
                continue
            if self._find_duplicate(item, seen_map) is not None:
                continue
            if self._find_fail_cooldown(item) is not None:
                continue
            keys = item.dedup_keys()
            if keys and any(k in batch_seen_keys for k in keys):
                continue
            batch_seen_keys.update(keys)
            candidates.append((idx, item))

        if len(candidates) <= 1:
            return {}

        results: Dict[int, Optional[Dict[str, Any]]] = {}

        def _worker(pair: Tuple[int, RankingItem]) -> Tuple[int, Optional[Dict[str, Any]]]:
            idx, it = pair
            if self._is_stopped():
                return idx, None
            try:
                rec = self.bridge.recognize(it)
                if not self._is_stopped() and rec and rec.get("media_type") == "movie" and rec.get("tmdb_id"):
                    self._fetch_movie_release_info(str(rec["tmdb_id"]))
                return idx, rec
            except Exception as exc:
                self._log("warning", f"并发识别「{it.title}」异常：{exc}")
                return idx, None

        workers = min(4, len(candidates))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for idx, rec in pool.map(_worker, candidates):
                results[idx] = rec
        return results

    def _is_release_cache_fresh(self, entry: Dict[str, Any]) -> bool:
        fetched_raw = str(entry.get("fetched_at") or "").strip()
        if not fetched_raw:
            return False
        try:
            fetched_dt = datetime.strptime(fetched_raw, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return False
        now_dt = datetime.now()
        age_hours = (now_dt - fetched_dt).total_seconds() / 3600.0
        if age_hours < 0:
            return True
        home_dt = _parse_iso_date(entry.get("home_release_date"))
        today_val = self.today_fn() if callable(self.today_fn) else now_dt.date()
        # 已发行超过 30 天的老电影缓存 30 天，未出源/近期影片每 24 小时刷新一次
        if home_dt is not None and home_dt <= (today_val - timedelta(days=30)):
            return age_hours < 24 * 30
        return age_hours < 24

    def _fetch_movie_release_info(self, tmdb_id: str) -> Optional[Dict[str, str]]:
        tid = str(tmdb_id or "").strip()
        if not tid or not tid.isdigit():
            return None
        with self._release_cache_lock:
            cached = self.release_cache.get(tid)
            if isinstance(cached, dict) and self._is_release_cache_fresh(cached):
                return cached
        if not callable(self.tmdb_release_fetcher):
            return None
        try:
            payload = self.tmdb_release_fetcher(tid)
        except Exception as exc:
            self._log("debug", f"获取电影 TMDB({tid}) 发行日期失败：{exc}")
            return None
        if not isinstance(payload, dict):
            return None
        parsed = parse_tmdb_release_dates(payload)
        entry = dict(parsed)
        entry["fetched_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._release_cache_lock:
            self.release_cache[tid] = entry
            self.release_cache_dirty = True
        return entry

    def _apply_movie_release_info(self, item: RankingItem) -> None:
        if item.media_type != "movie" or not item.tmdb_id:
            return
        info = self._fetch_movie_release_info(item.tmdb_id)
        if not info:
            return
        item.digital_release_date = str(info.get("digital_release_date") or "")
        item.physical_release_date = str(info.get("physical_release_date") or "")
        item.theatrical_release_date = str(info.get("theatrical_release_date") or "")
        item.home_release_date = str(info.get("home_release_date") or "")
        item.home_release_type = str(info.get("home_release_type") or "")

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
                cached_poster = _DOUBAN_POSTER_CACHE[douban_id]
                if cached_poster:
                    item.poster = cached_poster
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
                if poster:
                    _DOUBAN_POSTER_CACHE[douban_id] = poster
                    item.poster = poster
            except Exception:
                pass

    @staticmethod
    def _inherit_duplicate_metadata(item: RankingItem, dup: RankingItem) -> None:
        """跨榜去重命中时，继承原条目已识别到的海报、TMDB ID 与详情路径，避免「多榜」卡片缺封面。"""
        if not item.poster and dup.poster:
            item.poster = dup.poster
        if not item.tmdb_id and dup.tmdb_id:
            item.tmdb_id = dup.tmdb_id
        if not item.imdb_id and dup.imdb_id:
            item.imdb_id = dup.imdb_id
        if not item.douban_id and dup.douban_id:
            item.douban_id = dup.douban_id
        if not item.bangumi_id and dup.bangumi_id:
            item.bangumi_id = dup.bangumi_id
        if not item.mp_detail_path and dup.mp_detail_path:
            item.mp_detail_path = dup.mp_detail_path
        if not item.overview and dup.overview:
            item.overview = dup.overview
        if not item.year and dup.year:
            item.year = dup.year
        if item.media_type == "tv" and not item.season and dup.season:
            item.season = dup.season
        if item.media_type == "tv" and not item.episode_group and dup.episode_group:
            item.episode_group = dup.episode_group
        if item.tmdb_rating is None and dup.tmdb_rating is not None:
            item.tmdb_rating = dup.tmdb_rating
        if item.rating is None and dup.rating is not None:
            item.rating = dup.rating
        if item.rating_count is None and dup.rating_count is not None:
            item.rating_count = dup.rating_count
        if not item.airing_status and dup.airing_status:
            item.airing_status = dup.airing_status
        if not item.digital_release_date and dup.digital_release_date:
            item.digital_release_date = dup.digital_release_date
        if not item.physical_release_date and dup.physical_release_date:
            item.physical_release_date = dup.physical_release_date
        if not item.theatrical_release_date and dup.theatrical_release_date:
            item.theatrical_release_date = dup.theatrical_release_date
        if not item.home_release_date and dup.home_release_date:
            item.home_release_date = dup.home_release_date
        if not item.home_release_type and dup.home_release_type:
            item.home_release_type = dup.home_release_type
        if not item.release_gate and dup.release_gate:
            item.release_gate = dup.release_gate
        if not item.blacklisted_rule and dup.blacklisted_rule:
            item.blacklisted_rule = dup.blacklisted_rule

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
        newly_sub_items: Optional[List[Dict[str, Any]]] = None,
        pre_recognized: Optional[Dict[str, Any]] = None,
        has_pre_recognized: bool = False,
        blacklist_rules: Optional[List[str]] = None,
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

        # 3. 识别前先查跨榜单去重（继承原条目的真实状态与已识别元数据，避免多榜卡片丢海报）
        dup = self._find_duplicate(item, seen_map)
        if dup is not None:
            if feed.name not in dup.source_feeds:
                dup.source_feeds.append(feed.name)
            item.source_feeds = list(dup.source_feeds)
            item.status = dup.status
            self._inherit_duplicate_metadata(item, dup)
            item.reason = f"来自多个榜单（已在「{dup.source_feeds[0]}」处理）"
            record.exists_count += 1
            return

        # 3.5 跨天识别失败冷却（定时刷新跳过近期持续无法识别的条目，手动刷新自动穿透重试）
        cooldown_entry = self._find_fail_cooldown(item)
        if cooldown_entry is not None:
            bl_hit = match_blacklist_item(item, blacklist_rules or [])
            if bl_hit:
                item.status = "filtered"
                item.blacklisted_rule = bl_hit
                item.reason = f"命中黑名单：{bl_hit}"
                record.filtered_count += 1
                self._register_seen(item, seen_map)
                return
            if feed.source == SOURCE_BANGUMI:
                item.status = "pending_confirm"
                item.reason = f"近期未能可靠匹配 MoviePilot 媒体，{self.fail_cooldown_hours} 小时内冷却跳过（手动刷新可重试）"
                record.pending_confirm_count += 1
                pkey = item.primary_key()
                pending_confirm.setdefault(
                    pkey,
                    {
                        "primary_key": pkey,
                        "feed_id": feed.id,
                        "feed_name": feed.name,
                        "item": item.to_dict(),
                    },
                )
            else:
                item.status = "skipped"
                item.reason = f"近期识别失败，{self.fail_cooldown_hours} 小时内冷却跳过（手动刷新可重试）"
                record.exists_count += 1
            self._register_seen(item, seen_map)
            return

        # 4. 调用 MoviePilot 标准媒体识别（优先复用并发预识别结果）
        recognized = pre_recognized if has_pre_recognized else self.bridge.recognize(item)
        if not recognized:
            bl_hit = match_blacklist_item(item, blacklist_rules or [])
            if bl_hit:
                item.status = "filtered"
                item.blacklisted_rule = bl_hit
                item.reason = f"命中黑名单：{bl_hit}"
                record.filtered_count += 1
                self._register_seen(item, seen_map)
                return
            self._record_recognize_failure(item, "无法匹配 MoviePilot 元数据")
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
            self._register_seen(item, seen_map)
            return

        # 识别置信度低（如 Bangumi 无精确 ID 仅模糊匹配）进入待确认池，不创建错误订阅
        if feed.source == SOURCE_BANGUMI and not recognized.get("confident", True):
            bl_hit = match_blacklist_item(item, blacklist_rules or [])
            if bl_hit:
                item.status = "filtered"
                item.blacklisted_rule = bl_hit
                item.reason = f"命中黑名单：{bl_hit}"
                record.filtered_count += 1
                self._register_seen(item, seen_map)
                return
            self._record_recognize_failure(item, "匹配置信度不足")
            item.status = "pending_confirm"
            item.reason = "匹配置信度不足，请手动确认后订阅"
            record.pending_confirm_count += 1
            pkey = item.primary_key()
            pending_confirm[pkey] = {
                "primary_key": pkey,
                "feed_id": feed.id,
                "feed_name": feed.name,
                "item": item.to_dict(),
                "candidate": {k: v for k, v in recognized.items() if not str(k).startswith("_")},
            }
            self._register_seen(item, seen_map)
            return

        # 识别成功时清理可能残留的历史失败冷却记录（识别前与合并后双键清理），
        # 同时记录合并前的原始去重键（例如豆瓣条目识别前未带 season），避免跨榜同条目重复触发识别。
        pre_merge_keys = item.dedup_keys()
        self._clear_recognize_failure(item)
        record.recognized_count += 1
        self._merge_recognized(item, recognized, feed)
        self._clear_recognize_failure(item)
        if item.media_type == "movie" and item.tmdb_id:
            self._apply_movie_release_info(item)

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

        # 5. 识别后拿到了 TMDB/IMDb ID，再次做跨榜单去重（继承原条目的真实状态与元数据）
        dup2 = self._find_duplicate(item, seen_map)
        if dup2 is not None:
            if feed.name not in dup2.source_feeds:
                dup2.source_feeds.append(feed.name)
            item.source_feeds = list(dup2.source_feeds)
            item.status = dup2.status
            self._inherit_duplicate_metadata(item, dup2)
            item.reason = f"来自多个榜单（已在「{dup2.source_feeds[0]}」处理）"
            record.exists_count += 1
            return

        # 注册到本轮去重索引（同时登记合并前与合并后键，防止无季号原始条目跨榜重复识别）
        for k in pre_merge_keys:
            seen_map.setdefault(k, item)
        for k in item.dedup_keys():
            seen_map[k] = item

        # 6. 严格区分「媒体库已入库」与「订阅列表已存在」
        # 若同时命中黑名单，保留其真实入库/订阅状态，并附加 blacklisted_rule 以便海报墙按需隐藏或取消屏蔽
        bl_hit = match_blacklist_item(item, blacklist_rules or [])
        media_lib_fn = getattr(self.bridge, "media_library_exists", None)
        if callable(media_lib_fn) and media_lib_fn(recognized):
            item.status = "exists"
            item.reason = "媒体库已存在"
            if bl_hit:
                item.blacklisted_rule = bl_hit
            record.exists_count += 1
            return

        if self.bridge.subscribe_exists(recognized, item):
            item.status = "subscribed"
            item.reason = "已在订阅列表中"
            if bl_hit:
                item.blacklisted_rule = bl_hit
            record.exists_count += 1
            return

        # 6.5 订阅黑名单拦截（命中黑名单绝不自动订阅，也不写入取消保护池）
        if bl_hit:
            item.status = "filtered"
            item.blacklisted_rule = bl_hit
            item.reason = f"命中黑名单：{bl_hit}"
            record.filtered_count += 1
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

        # 7.6 电影数字/实体发行日防空挂门控（可选开关，仅作用于电影，不影响剧集与手动订阅）
        if (
            bool(self.config.get("movie_wait_home_release", False))
            and item.media_type == "movie"
        ):
            lead_days = _parse_int_clamped(
                self.config.get("movie_release_lead_days"),
                default=3,
                min_val=0,
                max_val=30,
            )
            fallback_days = _parse_int_clamped(
                self.config.get("movie_release_fallback_days"),
                default=45,
                min_val=0,
                max_val=180,
            )
            today_val = self.today_fn() if callable(self.today_fn) else None
            allow_sub, gate_reason = evaluate_movie_release_gate(
                item,
                today=today_val,
                lead_days=lead_days,
                fallback_days=fallback_days,
            )
            if not allow_sub:
                item.status = "skipped"
                item.release_gate = "waiting"
                item.reason = gate_reason
                record.exists_count += 1
                return
            item.release_gate = "ready"

        # 7.7 剧集目标季集数预检：若 TMDB 标准季表与剧集组均尚未录入目标季集数，先跳过等待建季，
        # 不强行调核心订阅接口报「未获取到总集数」失败，也不写入取消保护池，待 TMDB 建季后自动重试。
        if item.media_type == "tv" and recognized.get("season_episodes_ready") is False:
            item.status = "skipped"
            s_label = f"第 {int(item.season)} 季" if item.season else "目标季"
            item.reason = f"TMDB 尚未录入{s_label}集数，等待建季后自动重试"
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
            if newly_sub_items is not None:
                newly_sub_items.append({
                    "title": item.title,
                    "year": item.year,
                    "season": item.season if item.media_type == "tv" else None,
                    "media_type": item.media_type,
                    "rating": item.rating,
                    "poster": item.poster,
                    "feed_name": feed.name,
                })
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
        if item.media_type == "tv" and rec.get("episode_group"):
            item.episode_group = str(rec["episode_group"])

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


def _calc_duration_seconds(started_at: str, finished_at: str) -> Optional[int]:
    """计算本次刷新的耗时（秒）。"""
    try:
        t0 = datetime.strptime(str(started_at or "").strip(), "%Y-%m-%d %H:%M:%S")
        t1 = datetime.strptime(str(finished_at or "").strip(), "%Y-%m-%d %H:%M:%S")
        return max(0, int((t1 - t0).total_seconds()))
    except Exception:
        return None


def _format_subscribed_item_line(index: int, item: Dict[str, Any]) -> str:
    """格式化单条新增订阅清单行。"""
    title = str(item.get("title") or "").strip()
    parts: List[str] = [f"{index}. 《{title}》"]
    if item.get("media_type") == "tv" and item.get("season"):
        try:
            parts.append(f"S{int(item['season']):02d}")
        except (TypeError, ValueError):
            pass
    if item.get("year"):
        parts.append(f"({item['year']})")
    head = " ".join(parts)
    meta: List[str] = []
    if item.get("rating") is not None:
        try:
            rv = float(item["rating"])
            if rv > 0:
                meta.append(f"★ {rv:.1f}")
        except (TypeError, ValueError):
            pass
    feed_name = str(item.get("feed_name") or "").strip()
    if feed_name:
        meta.append(feed_name)
    return f"{head} · {' · '.join(meta)}" if meta else head


def _pick_notification_poster(newly_items: List[Dict[str, Any]]) -> Optional[str]:
    """汇总通知固定不附带海报图片，避免豆瓣等防盗链或 .webp 地址在 Telegram 等渠道降级为裸链接。"""
    return None


def build_notification_payload(summary: Dict[str, Any]) -> Dict[str, Any]:
    """构建 MoviePilot V3 通用结构化通知、纯文本回退与模板变量。"""
    title = "🎬 榜单订阅助手 · 刷新完成"
    feeds = list(summary.get("feeds") or [])
    feed_count = int(summary.get("feed_count") or len(feeds))
    sub_count = int(summary.get("subscribed_count") or 0)
    exists_count = int(summary.get("exists_count") or 0)
    filtered_count = int(summary.get("filtered_count") or 0)
    pending_count = int(summary.get("pending_confirm_count") or 0)
    failed_count = int(summary.get("failed_count") or 0)
    duration_sec = _calc_duration_seconds(
        summary.get("started_at", ""), summary.get("finished_at", "")
    )
    finished_at = str(summary.get("finished_at") or "").strip()
    short_time = finished_at[11:19] if len(finished_at) >= 19 else finished_at

    newly_items = [
        it for it in (summary.get("newly_subscribed_items") or [])
        if isinstance(it, dict) and str(it.get("title") or "").strip()
    ]
    image = _pick_notification_poster(newly_items)

    # 结构化字段（两两并排）
    fields: List[Dict[str, Any]] = [
        {"label": "新增订阅", "value": f"{sub_count} 部", "full_width": False},
        {"label": "已存在 / 跳过", "value": f"{exists_count} 部", "full_width": False},
        {"label": "刷新榜单", "value": f"{feed_count} 个", "full_width": False},
        {"label": "失败", "value": f"{failed_count} 部", "full_width": False},
    ]
    if pending_count > 0:
        fields.append({"label": "待确认", "value": f"{pending_count} 部", "full_width": False})

    # 分类汇总各榜单
    active_lines: List[str] = []
    error_lines: List[str] = []
    quiet_names: List[str] = []
    all_feed_lines: List[str] = []

    for f in feeds:
        fname = str(f.get("feed_name") or "未命名榜单")
        f_sub = int(f.get("subscribed_count") or 0)
        f_ex = int(f.get("exists_count") or 0)
        f_fail = int(f.get("failed_count") or 0)
        f_pend = int(f.get("pending_confirm_count") or 0)
        if f.get("error"):
            line = f"🔴 {fname}：失败（{f['error']}）"
            error_lines.append(line)
            all_feed_lines.append(line)
        elif f_sub > 0 or f_fail > 0 or f_pend > 0:
            parts = []
            if f_sub > 0:
                parts.append(f"+{f_sub}")
            if f_ex > 0:
                parts.append(f"跳过 {f_ex}")
            if f_fail > 0:
                parts.append(f"失败 {f_fail}")
            if f_pend > 0:
                parts.append(f"待确认 {f_pend}")
            icon = "🟠" if f_fail > 0 else "🟢"
            line = f"{icon} {fname}　{' · '.join(parts)}"
            active_lines.append(line)
            all_feed_lines.append(line)
        else:
            quiet_names.append(fname)
            all_feed_lines.append(f"⚪ {fname}　无新增（跳过 {f_ex}）")

    detail_lines: List[str] = []
    detail_lines.extend(active_lines)
    detail_lines.extend(error_lines)
    if quiet_names:
        detail_lines.append(f"⚪ 无新增：{'、'.join(quiet_names)}")

    # 结构化段落（blocks）
    blocks: List[Dict[str, Any]] = []
    sub_list_lines: List[str] = []
    if newly_items:
        max_show = 12
        for idx, it in enumerate(newly_items[:max_show], start=1):
            sub_list_lines.append(_format_subscribed_item_line(idx, it))
        if len(newly_items) > max_show:
            sub_list_lines.append(f"… 等共 {len(newly_items)} 部新增订阅")
        blocks.append({
            "title": "✨ 本次新增订阅",
            "text": "\n".join(sub_list_lines),
            "collapsed": False,
        })

    if pending_count > 0:
        blocks.append({
            "title": "⏳ 待确认条目",
            "text": f"共 {pending_count} 部待确认，请打开 MoviePilot「榜单订阅助手」手动确认。",
            "collapsed": False,
        })

    if failed_count > 0 and not error_lines:
        blocks.append({
            "title": "⚠️ 失败提醒",
            "text": f"共 {failed_count} 项识别或订阅失败，请打开插件页面查看详情。",
            "collapsed": False,
        })

    if detail_lines:
        blocks.append({
            "title": f"📋 榜单明细（共 {feed_count} 个）",
            "text": "\n".join(detail_lines),
            "collapsed": bool(newly_items or len(detail_lines) >= 4),
        })

    footer_parts = ["榜单订阅助手"]
    if duration_sec is not None:
        footer_parts.append(f"耗时 {duration_sec}s")
    if short_time:
        footer_parts.append(short_time)
    footer = " · ".join(footer_parts)

    # 纯文本回退（同时保持易读美观）
    plain_lines: List[str] = [
        f"📊 新增 {sub_count} 部 ｜ 跳过 {exists_count} 部 ｜ 失败 {failed_count} 部"
    ]
    if sub_list_lines:
        plain_lines.append("")
        plain_lines.append("✨ 本次新增订阅")
        plain_lines.extend(sub_list_lines)
    if detail_lines:
        plain_lines.append("")
        plain_lines.append(f"📋 榜单明细（共 {feed_count} 个）")
        plain_lines.extend(detail_lines)
    if pending_count > 0:
        plain_lines.append("")
        plain_lines.append(f"⏳ 待确认项目：{pending_count} 部（请在插件首页手动确认）")
    if failed_count > 0:
        plain_lines.append("⚠️ 失败项目：点击 MoviePilot 插件页面查看")
    plain_lines.append("")
    plain_lines.append(f"⏱ {footer}")
    text = "\n".join(plain_lines)

    # 供 MoviePilot V3 官方插件通知模板使用的纯 JSON 顶层变量（规避保留名与下划线前缀）
    template_vars: Dict[str, Any] = {
        "feed_count": feed_count,
        "subscribed_count": sub_count,
        "exists_count": exists_count,
        "filtered_count": filtered_count,
        "pending_confirm_count": pending_count,
        "failed_count": failed_count,
        "duration_seconds": duration_sec if duration_sec is not None else 0,
        "finished_at": finished_at,
        "subscribed_titles": [str(it.get("title") or "") for it in newly_items],
        "subscribed_items": [
            {
                "title": str(it.get("title") or ""),
                "year": str(it.get("year") or ""),
                "season": it.get("season"),
                "media_type": str(it.get("media_type") or ""),
                "rating": it.get("rating"),
                "feed_name": str(it.get("feed_name") or ""),
            }
            for it in newly_items[:20]
        ],
        "feed_lines": all_feed_lines,
    }

    return {
        "title": title,
        "text": text,
        "image": image,
        "fields": fields,
        "blocks": blocks,
        "footer": footer,
        "template_vars": template_vars,
    }


def format_summary_notification(summary: Dict[str, Any]) -> Tuple[str, str]:
    """兼容接口：返回 (标题, 纯文本正文)。"""
    payload = build_notification_payload(summary)
    return payload["title"], payload["text"]


def append_history(
    history: List[Dict[str, Any]], new_summary: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """追加刷新记录并保留最近 30 次。"""
    updated = [new_summary] + list(history or [])
    return updated[:MAX_HISTORY_RECORDS]
