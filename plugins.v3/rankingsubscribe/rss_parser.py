"""
榜单订阅助手 - RSS 请求与解析器
支持 TMDB Worker、豆瓣 RSS Worker 及任意标准 RSS 2.0 / Atom 源。
"""

from email.utils import parsedate_to_datetime
import html
import re
import time
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from .models import (
    FeedConfig,
    RankingItem,
    extract_season_from_text,
    mask_url,
    sanitize_log_text,
)


MAX_RSS_BYTES = 5 * 1024 * 1024  # 5 MB 单次 RSS 响应上限
MAX_RSS_ITEMS = 500  # 单次解析最大条目上限
_XML_UNSAFE_DECL_RE = re.compile(r"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)


def validate_rss_url(url: str) -> Tuple[bool, str]:
    """校验 RSS URL 合法性"""
    if not url or not url.strip():
        return False, "RSS 地址为空"
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False, f"RSS 地址格式无效：{mask_url(url)}"
    return True, ""


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1].lower()
    return tag.lower()


def _child_text(elem: ET.Element, names: Tuple[str, ...]) -> str:
    for child in elem:
        if _local_tag(child.tag) in names and child.text:
            return child.text.strip()
    return ""


def _extract_ids_and_type(
    guid: str, link: str, raw_type: str, feed: FeedConfig
) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str], str]:
    """
    从 guid / link / <type> / feed.media_type 提取各平台 ID 与确定媒体类型（movie/tv）。
    严格区分电影和剧集，避免剧集被误识成电影。
    """
    tmdb_id: Optional[str] = None
    imdb_id: Optional[str] = None
    douban_id: Optional[str] = None
    bangumi_id: Optional[str] = None
    detected_type: str = ""

    combined = f"{guid} {link}"

    # 1. GUID 优先：tmdb-movie-123 / tmdb-tv-456 / douban-123456 / bgm-12345
    m_tmdb_guid = re.search(r"tmdb[-_:](movie|tv)[-_: ](\d+)", guid, re.I)
    if m_tmdb_guid:
        detected_type = m_tmdb_guid.group(1).lower()
        tmdb_id = m_tmdb_guid.group(2)

    if not tmdb_id:
        m_tmdb_url = re.search(r"themoviedb\.org/(movie|tv)/(\d+)", link, re.I)
        if m_tmdb_url:
            detected_type = m_tmdb_url.group(1).lower()
            tmdb_id = m_tmdb_url.group(2)

    m_douban = re.search(r"douban[-_:](\d+)", guid, re.I) or re.search(
        r"movie\.douban\.com/subject/(\d+)", link, re.I
    )
    if m_douban:
        douban_id = m_douban.group(1)

    m_imdb = re.search(r"\b(tt\d{5,10})\b", combined, re.I)
    if m_imdb:
        imdb_id = m_imdb.group(1).lower()

    m_bgm = re.search(r"(?:bgm|bangumi)[-_:](\d+)", guid, re.I) or re.search(
        r"(?:bgm\.tv|bangumi\.tv)/subject/(\d+)", link, re.I
    )
    if m_bgm:
        bangumi_id = m_bgm.group(1)

    # 2. 媒体类型综合判定
    raw_t = (raw_type or "").strip().lower()
    if raw_t in ("tv", "series", "show", "anime", "variety", "电视剧", "剧集", "动漫", "综艺"):
        media_type = "tv"
    elif raw_t in ("movie", "film", "电影"):
        media_type = "movie"
    elif detected_type in ("movie", "tv"):
        media_type = detected_type
    elif feed.media_type in ("movie", "tv"):
        media_type = feed.media_type
    elif "/tv" in (feed.url or "").lower():
        media_type = "tv"
    else:
        media_type = "movie"

    return tmdb_id, imdb_id, douban_id, bangumi_id, media_type


def _parse_description_fields(
    desc_html: str, source: str
) -> Dict[str, Any]:
    """从 description HTML/CDATA 提取海报、评分（区分 TMDB/豆瓣）、评分人数、简介与播映状态。"""
    result: Dict[str, Any] = {
        "poster": "",
        "rating": None,
        "rating_count": None,
        "tmdb_rating": None,
        "douban_rating": None,
        "overview": "",
        "air_date": "",
        "airing_status": "",
    }
    if not desc_html:
        return result

    # 海报
    m_img = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', desc_html, re.I)
    if m_img:
        src = m_img.group(1).strip()
        if src and not src.endswith("/null") and "null" != src.rsplit("/", 1)[-1]:
            result["poster"] = src

    plain = html.unescape(re.sub(r"<[^>]+>", " ", desc_html))
    plain = re.sub(r"\s+", " ", plain).strip()

    # 分开解析 TMDB 评分与豆瓣评分（支持 "TMDB 7.8（123 票）" 与 "TMDB评分：7.8" 两种格式）
    m_tmdb_score = re.search(r"TMDB\s*(?:评分)?[：:\s⭐★]*([0-9]+(?:\.[0-9]+)?)", plain, re.I)
    m_douban_score = re.search(r"豆瓣\s*(?:评分)?[：:\s⭐★]*([0-9]+(?:\.[0-9]+)?)", plain, re.I)
    if m_tmdb_score:
        result["tmdb_rating"] = float(m_tmdb_score.group(1))
    if m_douban_score:
        result["douban_rating"] = float(m_douban_score.group(1))

    m_gen_score = re.search(
        r"(?:评分|Rating)[：:\s⭐★]*([0-9]+(?:\.[0-9]+)?)", plain, re.I
    )
    if m_gen_score:
        val = float(m_gen_score.group(1))
        result["rating"] = val
        if source == "tmdb" and result["tmdb_rating"] is None:
            result["tmdb_rating"] = val
        elif source == "douban" and result["douban_rating"] is None:
            result["douban_rating"] = val
    elif result["tmdb_rating"] is not None:
        result["rating"] = result["tmdb_rating"]
    elif result["douban_rating"] is not None:
        result["rating"] = result["douban_rating"]

    # 评分人数（兼容“评分人数：123”以及 Worker 混合/双源格式“TMDB 7.8（123 票） · 豆瓣 8.1（4567 票）”）
    m_votes = re.search(
        r"(?:评分人数|评价人数|人数|votes?)[：:\s]*([0-9,]+)", plain, re.I
    )
    if m_votes:
        try:
            result["rating_count"] = int(m_votes.group(1).replace(",", ""))
        except ValueError:
            pass
    else:
        ticket_votes = [
            int(v.replace(",", ""))
            for v in re.findall(r"[（(]\s*([0-9,]+)\s*票\s*[）)]", plain)
            if v.replace(",", "").isdigit()
        ]
        if ticket_votes:
            result["rating_count"] = max(ticket_votes)

    # 发布 / 首播日期（兼容“上映：2026-04-10”与 Worker 的“2026-04-10 · 简介”）
    m_date = re.search(r"(?:发布|首播|上映|日期)[：:\s]*(\d{4}-\d{2}-\d{2})", plain)
    if not m_date:
        m_date = re.search(r"(?:^|\s)((?:19|20)\d{2}-\d{2}-\d{2})(?=\s*[·•]|$)", plain)
    if m_date:
        result["air_date"] = m_date.group(1)

    # 在播 / 完结状态
    if any(k in plain for k in ("连载中", "在播", "Returning Series", "更新中")):
        result["airing_status"] = "airing"
    elif any(k in plain for k in ("已完结", "完结", "Ended")):
        result["airing_status"] = "ended"

    # 剧情简介
    m_ov = re.search(r"(?:剧情|简介|Overview)[：:\s]*(.+)$", plain, re.I)
    if m_ov:
        result["overview"] = m_ov.group(1).strip()[:300]
    else:
        result["overview"] = plain[:240]

    return result


def _parse_pub_date_iso(pub_date: str) -> str:
    """将 RSS pubDate（ISO 或 RFC 2822）规范化为 YYYY-MM-DD，避免截取无效前缀。"""
    raw = str(pub_date or "").strip()
    if not raw:
        return ""
    m_iso = re.match(r"^((?:19|20)\d{2}-\d{2}-\d{2})", raw)
    if m_iso:
        return m_iso.group(1)
    try:
        dt = parsedate_to_datetime(raw)
        if dt is not None:
            return dt.strftime("%Y-%m-%d")
    except Exception:
        pass
    return ""


def parse_rss_xml(xml_text: str, feed: FeedConfig) -> Tuple[List[RankingItem], str]:
    """
    解析 RSS 2.0 / Atom XML 文本为 RankingItem 列表。
    返回 (items, error_message)。
    """
    if not xml_text or not xml_text.strip():
        return [], "RSS 返回内容为空"

    stripped = xml_text.strip()
    if len(stripped.encode("utf-8", errors="ignore")) > MAX_RSS_BYTES:
        return [], f"RSS 内容超过大小限制（>{MAX_RSS_BYTES // (1024 * 1024)} MB）"
    if _XML_UNSAFE_DECL_RE.search(stripped[:4096]):
        return [], "RSS 包含不安全的 XML 实体或 DOCTYPE 声明，已拒绝解析"

    try:
        root = ET.fromstring(stripped)
    except ET.ParseError as exc:
        return [], f"XML 解析失败：{sanitize_log_text(str(exc))}"

    items_nodes: List[ET.Element] = []
    root_tag = _local_tag(root.tag)
    if root_tag == "rss":
        channel = None
        for ch in root:
            if _local_tag(ch.tag) == "channel":
                channel = ch
                break
        if channel is not None:
            items_nodes = [c for c in channel if _local_tag(c.tag) == "item"]
    elif root_tag == "feed":
        items_nodes = [c for c in root if _local_tag(c.tag) == "entry"]
    else:
        items_nodes = [c for c in root.iter() if _local_tag(c.tag) in ("item", "entry")]

    items_nodes = items_nodes[:MAX_RSS_ITEMS]

    parsed_items: List[RankingItem] = []
    for node in items_nodes:
        raw_title = _child_text(node, ("title",))
        if not raw_title:
            continue
        link = _child_text(node, ("link",))
        if not link:
            for c in node:
                if _local_tag(c.tag) == "link" and c.attrib.get("href"):
                    link = c.attrib["href"].strip()
                    break
        guid = _child_text(node, ("guid", "id"))
        desc = _child_text(node, ("description", "summary", "content"))
        raw_year = _child_text(node, ("year",))
        raw_type = _child_text(node, ("type", "mediatype", "media_type"))
        pub_date = _child_text(node, ("pubdate", "published", "updated"))
        raw_rating = _child_text(node, ("rating", "score", "vote_average"))
        raw_votes = _child_text(node, ("votes", "vote_count", "rating_count"))
        raw_poster = _child_text(node, ("poster", "image", "thumbnail"))

        # 从标题拆出年份，如 "沙丘2 (2024)"
        year = raw_year
        clean_title = raw_title
        m_y = re.search(r"[\(\[（【]\s*((?:19|20)\d{2})\s*[\)\]）】]", raw_title)
        if m_y:
            if not year:
                year = m_y.group(1)
            clean_title = re.sub(
                r"\s*[\(\[（【]\s*(?:19|20)\d{2}\s*[\)\]）】]\s*", " ", raw_title
            ).strip()

        tmdb_id, imdb_id, douban_id, bangumi_id, media_type = _extract_ids_and_type(
            guid, link, raw_type, feed
        )
        desc_info = _parse_description_fields(desc, feed.source)

        if not year and desc_info["air_date"]:
            year = desc_info["air_date"][:4]
        if not year and pub_date:
            m_py = re.search(r"\b((?:19|20)\d{2})\b", pub_date)
            if m_py:
                year = m_py.group(1)

        rating = desc_info["rating"]
        if raw_rating:
            try:
                rating = float(raw_rating)
            except ValueError:
                pass

        rating_count = desc_info["rating_count"]
        if raw_votes:
            try:
                rating_count = int(raw_votes.replace(",", ""))
            except ValueError:
                pass

        season = None
        if media_type == "tv":
            season = extract_season_from_text(clean_title) or extract_season_from_text(
                desc_info["overview"]
            )

        poster = raw_poster or desc_info["poster"]
        item = RankingItem(
            title=clean_title,
            original_title="",
            year=year or "",
            media_type=media_type,
            season=season,
            airing_status=desc_info["airing_status"],
            poster=poster,
            overview=desc_info["overview"],
            source=feed.source,
            rating=rating,
            rating_count=rating_count,
            tmdb_rating=desc_info["tmdb_rating"]
            if desc_info["tmdb_rating"] is not None
            else (rating if feed.source == "tmdb" else None),
            douban_rating=desc_info["douban_rating"]
            if desc_info["douban_rating"] is not None
            else (rating if feed.source == "douban" else None),
            air_date=desc_info["air_date"] or _parse_pub_date_iso(pub_date),
            tmdb_id=tmdb_id,
            imdb_id=imdb_id,
            douban_id=douban_id,
            bangumi_id=bangumi_id,
            detail_url=link,
            guid=guid,
            source_feeds=[feed.name],
        )
        parsed_items.append(item)

    return parsed_items, ""


def fetch_rss_feed(
    feed: FeedConfig,
    http_get: Callable[..., Any],
    timeout: int = 15,
    retries: int = 2,
    retry_delay: float = 1.0,
) -> Tuple[List[RankingItem], str]:
    """
    带超时与异常重试的 RSS 拉取与解析。
    http_get 需支持 http_get(url, timeout=timeout) 并返回带 status_code 与 text 的响应对象（或 None）。
    """
    ok, err = validate_rss_url(feed.url)
    if not ok:
        return [], err

    last_err = ""
    for attempt in range(retries + 1):
        try:
            resp = http_get(feed.url, timeout=timeout)
            if resp is None:
                last_err = f"请求无响应（超时或网络异常）：{mask_url(feed.url)}"
            elif getattr(resp, "status_code", 0) != 200:
                code = getattr(resp, "status_code", "未知")
                last_err = f"RSS 返回非 200 状态码（HTTP {code}）"
            else:
                items, parse_err = parse_rss_xml(getattr(resp, "text", ""), feed)
                if parse_err:
                    return [], parse_err
                return items, ""
        except TimeoutError:
            last_err = f"请求超时（>{timeout}s）：{mask_url(feed.url)}"
        except Exception as exc:
            last_err = f"请求异常：{sanitize_log_text(str(exc))}"

        if attempt < retries:
            time.sleep(retry_delay * (attempt + 1))

    return [], last_err or "RSS 拉取失败"
