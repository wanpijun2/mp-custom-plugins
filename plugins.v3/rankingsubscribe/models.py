"""
榜单订阅助手 - 数据模型、去重键构建与敏感信息脱敏工具
"""

from dataclasses import dataclass, field, asdict
import re
import unicodedata
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SENSITIVE_QUERY_KEYS = frozenset(
    {
        "token",
        "access_token",
        "api_key",
        "apikey",
        "key",
        "secret",
        "password",
        "pwd",
        "passkey",
        "auth",
        "cookie",
        "sign",
        "sig",
    }
)


def mask_url(raw_url: str) -> str:
    """对 URL 中的敏感查询参数（token/api_key/cookie/password 等）进行脱敏，仅用于日志和界面展示。"""
    if not raw_url:
        return ""
    try:
        parts = urlsplit(raw_url.strip())
        if not parts.scheme or not parts.netloc:
            return "***"
        masked_query = []
        for k, v in parse_qsl(parts.query, keep_blank_values=True):
            if k.lower() in SENSITIVE_QUERY_KEYS or any(
                s in k.lower() for s in ("token", "key", "secret", "pass", "cookie")
            ):
                masked_query.append((k, "***"))
            else:
                masked_query.append((k, v))
        netloc = parts.netloc
        if "@" in netloc:
            netloc = "***@" + netloc.split("@", 1)[1]
        return urlunsplit(
            (
                parts.scheme,
                netloc,
                parts.path,
                urlencode(masked_query, doseq=True),
                "",
            )
        )
    except Exception:
        return "***"


def sanitize_log_text(text: str) -> str:
    """清理日志中可能泄露的敏感参数值。"""
    if not text:
        return ""
    pattern = re.compile(
        r"(?i)((?:token|access_token|api_key|apikey|secret|password|passkey|cookie|authorization)\s*[=:]\s*)([^\s&;,\"']+)"
    )
    return pattern.sub(r"\1***", text)


def normalize_title(title: str) -> str:
    """标准化标题，用于跨榜单去重（去标点、去空白、统一小写、去除末尾年份括号）。"""
    if not title:
        return ""
    cleaned = re.sub(r"[\(\[（【]\s*(?:19|20)\d{2}\s*[\)\]）】]", "", title)
    cleaned = re.sub(r"[\s\-_:：·•.,，。!！?？'\"`~()（）\[\]【】/\\]+", "", cleaned)
    return cleaned.strip().lower()


def extract_season_from_text(text: str) -> Optional[int]:
    """
    从标题/简介中提取季号，如 S02 / 第2季 / Season 3 / 3rd Season / Ⅱ / Ⅲ。
    明确排除分割放送的「第N部分 / Part N / 前篇 / 后篇」，避免误判为独立新季。
    """
    if not text:
        return None
    patterns = [
        r"(?i)\bS0?(\d{1,2})\b",
        r"(?i)\bSeason\s*0?(\d{1,2})\b",
        r"(?i)\b0?(\d{1,2})(?:st|nd|rd|th)\s+Season\b",
        r"第\s*0?(\d{1,2})\s*(?:季|部(?!分))",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            val = int(m.group(1))
            if 1 <= val <= 50:
                return val
    cn_map = {
        "一": 1,
        "二": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
        "十": 10,
    }
    m_cn = re.search(r"第([一二三四五六七八九十])(?:季|部(?!分))", text)
    if m_cn:
        return cn_map.get(m_cn.group(1))
    # 兼容日漫常见 Unicode 罗马数字季号（如 Ⅱ / Ⅲ / Ⅳ），仅匹配结尾或分隔符前的位置
    m_roman = re.search(
        r"([\u2160-\u216b\u2170-\u217b])(?=\s*(?:[~～:：—\-（(\[]|$))",
        text,
    )
    if m_roman:
        try:
            r_val = int(unicodedata.numeric(m_roman.group(1)))
            if 1 <= r_val <= 12:
                return r_val
        except (TypeError, ValueError):
            pass
    return None


@dataclass
class FeedConfig:
    """单个榜单配置"""

    id: str
    name: str
    section: str  # movie / tv / bangumi
    source: str  # tmdb / douban / mix / bangumi / custom
    media_type: str = "movie"  # movie / tv / auto
    url: str = ""
    bgm_kind: str = ""  # season / hot / score / rank / calendar
    sort_desc: str = ""
    enabled: bool = False
    subscribe: bool = True
    limit: int = 10
    season_mode: str = "auto"  # auto / all / latest / first


@dataclass
class RankingItem:
    """解析并标准化后的单条榜单影视项"""

    title: str
    original_title: str = ""
    year: str = ""
    media_type: str = "movie"  # movie / tv
    season: Optional[int] = None
    episode_group: str = ""
    airing_status: str = ""  # airing / ended / upcoming / ""
    poster: str = ""
    overview: str = ""
    # 分开保存 TMDB / 豆瓣 / Bangumi 评分，绝不混用
    source: str = "tmdb"
    rating: Optional[float] = None
    rating_count: Optional[int] = None
    tmdb_rating: Optional[float] = None
    douban_rating: Optional[float] = None
    bangumi_rating: Optional[float] = None
    rank: Optional[int] = None
    air_date: str = ""
    digital_release_date: str = ""
    physical_release_date: str = ""
    theatrical_release_date: str = ""
    home_release_date: str = ""
    home_release_type: str = ""  # digital / physical / ""
    release_gate: str = ""  # waiting / ready / ""
    tmdb_id: Optional[str] = None
    imdb_id: Optional[str] = None
    douban_id: Optional[str] = None
    bangumi_id: Optional[str] = None
    detail_url: str = ""
    mp_detail_path: str = ""
    guid: str = ""
    # 追踪来源与处理结果
    source_feeds: List[str] = field(default_factory=list)
    status: str = "pending"  # subscribed / exists / filtered / failed / pending_confirm / skipped
    reason: str = ""
    blacklisted_rule: str = ""

    def dedup_keys(self) -> List[str]:
        """
        按需求文档第 10 节优先级生成去重键：
        1. TMDB ID
        2. IMDb ID
        3. 豆瓣 ID
        4. Bangumi ID
        5. 标准化标题 + 年份
        电影和剧集用 media_type 前缀隔离，剧集如有明确季号则拼入季号。
        """
        mtype = (self.media_type or "movie").lower()
        season_suffix = f":s{self.season}" if (mtype == "tv" and self.season) else ""
        keys: List[str] = []
        if self.tmdb_id:
            keys.append(f"{mtype}:tmdb:{self.tmdb_id}{season_suffix}")
        if self.imdb_id:
            keys.append(f"{mtype}:imdb:{self.imdb_id.lower()}{season_suffix}")
        if self.douban_id:
            keys.append(f"{mtype}:douban:{self.douban_id}{season_suffix}")
        if self.bangumi_id:
            keys.append(f"{mtype}:bangumi:{self.bangumi_id}{season_suffix}")
        norm = normalize_title(self.title or self.original_title)
        if norm:
            keys.append(f"{mtype}:title:{norm}:{self.year or ''}{season_suffix}")
        return keys

    def primary_key(self) -> str:
        keys = self.dedup_keys()
        return keys[0] if keys else f"{self.media_type}:raw:{self.title}"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class FeedRunRecord:
    """单个榜单的单次刷新记录"""

    feed_id: str
    feed_name: str
    section: str
    source: str
    media_type: str
    masked_url: str
    started_at: str
    finished_at: str
    fetched_count: int = 0
    recognized_count: int = 0
    subscribed_count: int = 0
    exists_count: int = 0
    filtered_count: int = 0
    pending_confirm_count: int = 0
    failed_count: int = 0
    error: str = ""
    items: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
