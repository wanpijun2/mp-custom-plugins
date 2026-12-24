"""
榜单订阅助手 - MoviePilot V3 原生 Vuetify 页面与表单构建器
不引入任何外部前端框架，全部使用 MoviePilot 插件原生 Vuetify Schema。
"""

from typing import Any, Dict, List, Tuple
from urllib.parse import quote

from .models import FeedConfig, mask_url
from .presets import (
    DEFAULT_BANGUMI_API_BASE,
    DEFAULT_CRON,
    DEFAULT_WORKER_BASE_URL,
    PRESET_BANGUMI_FEEDS,
    PRESET_MOVIE_FEEDS,
    PRESET_TV_FEEDS,
    SECTION_BANGUMI,
    SECTION_MOVIE,
    SECTION_TV,
)

STATUS_META: Dict[str, Tuple[str, str]] = {
    "subscribed": ("已订阅", "success"),
    "exists": ("已存在", "info"),
    "skipped": ("仅展示", "secondary"),
    "filtered": ("已过滤", "warning"),
    "pending_confirm": ("待确认", "deep-purple"),
    "failed": ("识别失败", "error"),
}

SECTION_ACCENT: Dict[str, Tuple[str, str]] = {
    SECTION_MOVIE: ("#1976D2", "primary"),
    SECTION_TV: ("#00897B", "teal"),
    SECTION_BANGUMI: ("#7E57C2", "deep-purple"),
}

SOURCE_LABELS: Dict[str, str] = {
    "tmdb": "TMDB",
    "douban": "豆瓣",
    "mix": "TMDB+豆瓣",
    "bangumi": "BangumiTV",
    "custom": "自定义 RSS",
}

SOURCE_COLORS: Dict[str, str] = {
    "tmdb": "blue-darken-1",
    "douban": "green-darken-1",
    "mix": "teal-darken-1",
    "bangumi": "pink-darken-1",
    "custom": "deep-purple",
}


def _stat_pill(label: str, value: Any, color: str = "primary") -> Dict[str, Any]:
    return {
        "component": "VChip",
        "props": {
            "color": color,
            "variant": "tonal",
            "size": "small",
            "class": "mr-2 mb-1 font-weight-medium",
        },
        "text": f"{label}：{value}",
    }


def _resolve_poster_url(poster: str) -> str:
    """豆瓣与 Bangumi 图片存在防盗链，通过 MoviePilot 内置图片代理加载并缓存。"""
    url = (poster or "").strip()
    if not url:
        return ""
    lower = url.lower()
    if any(host in lower for host in ("doubanio.com", "douban.com", "bgm.tv", "bangumi.tv")):
        return f"/api/v1/system/img/1?imgurl={quote(url, safe='')}&cache=true"
    return url


def _build_item_card(item: Dict[str, Any], rank_idx: int = 0) -> Dict[str, Any]:
    """Emby / Infuse 风格横滑海报卡片（140x210 圆角海报 + 右上评分角标 + 左下状态角标 + 极简底部两行）。"""
    status = item.get("status") or "pending"
    status_text, status_color = STATUS_META.get(status, ("未知", "secondary"))
    title = item.get("title") or "未知标题"
    year = item.get("year") or ""
    poster = _resolve_poster_url(item.get("poster") or "")

    # 评分与来源标识（严格区分 TMDB / 豆瓣 / Bangumi）
    score_badge = ""
    source_tag = SOURCE_LABELS.get(item.get("source") or "", "")
    if item.get("tmdb_rating"):
        score_badge = f"★ {float(item['tmdb_rating']):.1f}"
        source_tag = "TMDB"
    elif item.get("douban_rating"):
        score_badge = f"★ {float(item['douban_rating']):.1f}"
        source_tag = "豆瓣"
    elif item.get("bangumi_rating"):
        score_badge = f"★ {float(item['bangumi_rating']):.1f}"
        source_tag = "BGM"
    elif item.get("rating"):
        score_badge = f"★ {float(item['rating']):.1f}"

    meta_parts: List[str] = []
    if score_badge:
        meta_parts.append(score_badge)
    if year:
        meta_parts.append(str(year))
    if item.get("media_type") == "tv" and item.get("season"):
        meta_parts.append(f"S{int(item['season']):02d}")
    elif source_tag:
        meta_parts.append(source_tag)
    meta_line = " · ".join(meta_parts) if meta_parts else (source_tag or "暂无评分")

    # 组装 MoviePilot V3 内部媒体详情页 Hash 路由（media_source + media_id）
    href = item.get("mp_detail_path") or ""
    if href.startswith("/media"):
        href = f"#{href}"
    if not href:
        type_cn = "电视剧" if item.get("media_type") == "tv" else "电影"
        t_enc = quote(title)
        y_enc = quote(str(year)) if year else ""
        if item.get("tmdb_id"):
            href = f"#/media?media_source=themoviedb&media_id={item['tmdb_id']}&title={t_enc}&year={y_enc}&type={quote(type_cn)}"
        elif item.get("douban_id"):
            href = f"#/media?media_source=douban&media_id={item['douban_id']}&title={t_enc}&year={y_enc}&type={quote(type_cn)}"
        elif item.get("bangumi_id"):
            href = f"#/media?media_source=bangumi&media_id={item['bangumi_id']}&title={t_enc}&year={y_enc}&type={quote(type_cn)}"
        else:
            href = item.get("detail_url") or ""

    card_props: Dict[str, Any] = {
        "variant": "flat",
        "color": "transparent",
        "class": "pa-0 mr-3",
        "style": "width: 140px; min-width: 140px; max-width: 140px; flex: 0 0 auto; cursor: pointer;",
    }
    if href:
        card_props["href"] = href
        if href.startswith("http"):
            card_props["target"] = "_blank"

    # 海报主体（140x210，2:3 经典电影比例）
    poster_layers: List[Dict[str, Any]] = []
    if poster:
        poster_layers.append(
            {
                "component": "VImg",
                "props": {
                    "src": poster,
                    "width": 140,
                    "height": 210,
                    "cover": True,
                    "class": "bg-grey-darken-4",
                    "referrerpolicy": "no-referrer",
                },
            }
        )
    else:
        poster_layers.append(
            {
                "component": "div",
                "props": {
                    "class": "d-flex align-center justify-center bg-grey-darken-3 text-caption text-medium-emphasis pa-2 text-center",
                    "style": "width: 140px; height: 210px;",
                },
                "text": title[:18],
            }
        )

    # 右上角半透明评分悬浮角标
    if score_badge:
        poster_layers.append(
            {
                "component": "div",
                "props": {
                    "style": (
                        "position: absolute; top: 6px; right: 6px; z-index: 2; "
                        "background: rgba(15, 23, 42, 0.72); color: #FFD54F; "
                        "font-size: 11px; font-weight: 700; padding: 1px 6px; "
                        "border-radius: 6px; line-height: 1.4; backdrop-filter: blur(4px);"
                    ),
                },
                "text": score_badge,
            }
        )

    # 左下角状态悬浮角标（已订阅 / 已存在 / 待确认 / 识别失败 / 多榜）
    bottom_badges: List[Dict[str, Any]] = []
    if status in ("subscribed", "exists", "pending_confirm", "failed"):
        bottom_badges.append(
            {
                "component": "VChip",
                "props": {
                    "size": "x-small",
                    "color": status_color,
                    "variant": "flat",
                    "density": "compact",
                    "class": "mr-1 font-weight-bold",
                },
                "text": status_text,
            }
        )
    if len(item.get("source_feeds") or []) > 1:
        bottom_badges.append(
            {
                "component": "VChip",
                "props": {
                    "size": "x-small",
                    "color": "teal-darken-1",
                    "variant": "flat",
                    "density": "compact",
                },
                "text": "多榜",
            }
        )
    if bottom_badges:
        poster_layers.append(
            {
                "component": "div",
                "props": {
                    "style": (
                        "position: absolute; left: 6px; bottom: 6px; right: 6px; "
                        "z-index: 2; display: flex; flex-wrap: nowrap; align-items: center;"
                    ),
                },
                "content": bottom_badges,
            }
        )

    poster_wrap: Dict[str, Any] = {
        "component": "VCard",
        "props": {
            "rounded": "lg",
            "elevation": 2,
            "class": "overflow-hidden",
            "style": "width: 140px; height: 210px; position: relative;",
        },
        "content": poster_layers,
    }

    footer_nodes: List[Dict[str, Any]] = [
        {
            "component": "div",
            "props": {
                "class": "text-body-2 font-weight-bold mt-2",
                "style": (
                    "font-size: 13px !important; line-height: 1.3; "
                    "display: -webkit-box; -webkit-line-clamp: 2; "
                    "-webkit-box-orient: vertical; overflow: hidden;"
                ),
                "title": title,
            },
            "text": title,
        },
        {
            "component": "div",
            "props": {
                "class": "text-caption text-medium-emphasis text-truncate mt-1",
                "style": "font-size: 11px !important;",
            },
            "text": meta_line,
        },
    ]

    return {
        "component": "VCard",
        "props": card_props,
        "content": [
            poster_wrap,
            {
                "component": "div",
                "props": {"class": "px-1"},
                "content": footer_nodes,
            },
        ],
    }


def _build_feed_card(
    feed: FeedConfig,
    latest_record: Dict[str, Any],
    plugin_id: str,
) -> Dict[str, Any]:
    """单榜单横向滚动海报行（类似 Netflix / Emby / MP 发现页）。"""
    src_label = SOURCE_LABELS.get(feed.source, feed.source)
    src_color = SOURCE_COLORS.get(feed.source, "primary")
    finished_at = latest_record.get("finished_at") or ""
    fetched = latest_record.get("fetched_count", 0)
    sub_cnt = latest_record.get("subscribed_count", 0)
    err_msg = latest_record.get("error") or ""

    meta_summary = (
        f"{fetched} 项" + (f" · 新增 {sub_cnt}" if sub_cnt else "") + f" · {finished_at[5:16]}"
        if finished_at and len(finished_at) >= 16
        else (f"{fetched} 项" if finished_at else "尚未刷新")
    )

    content_blocks: List[Dict[str, Any]] = [
        {
            "component": "div",
            "props": {"class": "d-flex align-center justify-space-between mb-2"},
            "content": [
                {
                    "component": "div",
                    "props": {"class": "d-flex flex-wrap align-center"},
                    "content": [
                        {
                            "component": "span",
                            "props": {"class": "text-subtitle-2 font-weight-bold mr-2"},
                            "text": feed.name,
                        },
                        {
                            "component": "VChip",
                            "props": {
                                "size": "x-small",
                                "color": src_color,
                                "variant": "tonal",
                                "density": "compact",
                                "class": "mr-2",
                            },
                            "text": src_label,
                        },
                        {
                            "component": "span",
                            "props": {"class": "text-caption text-medium-emphasis"},
                            "text": meta_summary,
                        },
                    ],
                },
                {
                    "component": "VBtn",
                    "props": {
                        "size": "x-small",
                        "color": "primary",
                        "variant": "text",
                        "rounded": "pill",
                    },
                    "text": "刷新",
                    "events": {
                        "click": {
                            "api": f"plugin/{plugin_id}/refresh_feed?feed_id={feed.id}",
                            "method": "post",
                            "params": {"feed_id": feed.id},
                        }
                    },
                },
            ],
        }
    ]

    if err_msg:
        content_blocks.append(
            {
                "component": "VAlert",
                "props": {"type": "error", "variant": "tonal", "density": "compact", "class": "mb-2"},
                "text": f"刷新失败：{err_msg}",
            }
        )

    items = latest_record.get("items") or []
    if items:
        content_blocks.append(
            {
                "component": "VSlideGroup",
                "props": {
                    "show-arrows": True,
                    "class": "py-1",
                },
                "content": [
                    {
                        "component": "VSlideGroupItem",
                        "content": [_build_item_card(it, idx + 1)],
                    }
                    for idx, it in enumerate(items[:20])
                ],
            }
        )
    else:
        content_blocks.append(
            {
                "component": "div",
                "props": {"class": "text-caption text-medium-emphasis py-2"},
                "text": "暂无海报，点击右侧「刷新」或顶部「一键刷新」拉取。",
            }
        )

    return {
        "component": "div",
        "props": {"class": "mb-4"},
        "content": content_blocks,
    }


def _build_section_panel(
    title: str,
    section_key: str,
    feeds: List[FeedConfig],
    feed_record_map: Dict[str, Dict[str, Any]],
    plugin_id: str,
    extra_blocks: List[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    enabled_feeds = [f for f in feeds if f.enabled]
    total_sub = sum(feed_record_map.get(f.id, {}).get("subscribed_count", 0) for f in enabled_feeds)
    total_skip = sum(feed_record_map.get(f.id, {}).get("exists_count", 0) for f in enabled_feeds)
    total_fail = sum(feed_record_map.get(f.id, {}).get("failed_count", 0) for f in enabled_feeds)

    body: List[Dict[str, Any]] = []

    if not enabled_feeds:
        body.append(
            {
                "component": "VAlert",
                "props": {"type": "info", "variant": "tonal", "density": "compact"},
                "text": f"尚未启用任何{title}，请点击右下角设置开启。",
            }
        )
    else:
        for f in enabled_feeds:
            body.append(_build_feed_card(f, feed_record_map.get(f.id, {}), plugin_id))

    if extra_blocks:
        body.extend(extra_blocks)

    accent_hex, accent_color = SECTION_ACCENT.get(section_key, ("#1976D2", "primary"))
    is_bgm = section_key == SECTION_BANGUMI

    title_content: List[Dict[str, Any]] = [
        {
            "component": "span",
            "props": {
                "style": (
                    f"display: inline-block; width: 4px; height: 16px; "
                    f"border-radius: 2px; background: {accent_hex}; margin-right: 10px;"
                ),
            },
        },
        {
            "component": "span",
            "props": {
                "class": "text-subtitle-1 font-weight-bold",
                "style": f"color: {accent_hex};" if is_bgm else "",
            },
            "text": title,
        },
        {
            "component": "VChip",
            "props": {
                "size": "x-small",
                "color": accent_color,
                "variant": "tonal",
                "density": "compact",
                "class": "ml-2",
            },
            "text": f"{len(enabled_feeds)} 个榜单",
        },
    ]

    return {
        "component": "VExpansionPanel",
        "content": [
            {
                "component": "VExpansionPanelTitle",
                "props": {
                    "class": "py-2",
                    "style": "background: rgba(126, 87, 194, 0.06);" if is_bgm else "",
                },
                "content": title_content,
            },
            {
                "component": "VExpansionPanelText",
                "props": {"class": "pt-2 pb-1"},
                "content": body,
            },
        ],
    }


def build_page(
    plugin_id: str,
    feeds: List[FeedConfig],
    latest_summary: Dict[str, Any],
    history: List[Dict[str, Any]],
    pending_confirm: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """构建需求文档第 6 节与第 16.4 节要求的三区可折叠首页仪表盘。"""
    enabled_feeds = [f for f in feeds if f.enabled]
    feed_record_map: Dict[str, Dict[str, Any]] = {}
    for rec in (latest_summary or {}).get("feeds") or []:
        if isinstance(rec, dict) and rec.get("feed_id"):
            feed_record_map[rec["feed_id"]] = rec

    last_time = (latest_summary or {}).get("finished_at") or "尚未刷新"
    sub_cnt = (latest_summary or {}).get("subscribed_count", 0)
    skip_cnt = (latest_summary or {}).get("exists_count", 0) + (latest_summary or {}).get(
        "filtered_count", 0
    )
    fail_cnt = (latest_summary or {}).get("failed_count", 0)
    pending_cnt = len(pending_confirm or [])

    # 顶部极简状态栏（克制配色 + 最近一次刷新结果摘要 + 精简操作按钮）
    summary_parts = [
        f"最近刷新：{last_time}",
        f"已启用 {len(enabled_feeds)} 榜",
        f"新增 {sub_cnt}",
        f"已存在 {skip_cnt}",
    ]
    if pending_cnt:
        summary_parts.append(f"待确认 {pending_cnt}")
    if fail_cnt:
        summary_parts.append(f"失败 {fail_cnt}")

    header_card = {
        "component": "VCard",
        "props": {
            "variant": "outlined",
            "rounded": "lg",
            "class": "mb-3 px-4 py-2",
        },
        "content": [
            {
                "component": "div",
                "props": {"class": "d-flex flex-wrap align-center justify-space-between ga-2"},
                "content": [
                    {
                        "component": "div",
                        "props": {"class": "d-flex flex-wrap align-center text-body-2"},
                        "content": [
                            {
                                "component": "span",
                                "props": {"class": "text-medium-emphasis"},
                                "text": "  ·  ".join(summary_parts),
                            }
                        ],
                    },
                    {
                        "component": "div",
                        "props": {"class": "d-flex flex-wrap align-center"},
                        "content": [
                            {
                                "component": "VBtn",
                                "props": {
                                    "color": "primary",
                                    "variant": "flat",
                                    "size": "small",
                                    "rounded": "lg",
                                    "class": "mr-1",
                                },
                                "text": "全部刷新",
                                "events": {
                                    "click": {
                                        "api": f"plugin/{plugin_id}/refresh_all",
                                        "method": "post",
                                    }
                                },
                            },
                            {
                                "component": "VBtn",
                                "props": {
                                    "color": "warning" if fail_cnt else "default",
                                    "variant": "text",
                                    "size": "small",
                                    "class": "mr-1",
                                },
                                "text": "重试失败",
                                "events": {
                                    "click": {
                                        "api": f"plugin/{plugin_id}/retry_failed",
                                        "method": "post",
                                    }
                                },
                            },
                            {
                                "component": "VBtn",
                                "props": {
                                    "color": "default",
                                    "variant": "text",
                                    "size": "small",
                                },
                                "text": "清空记录",
                                "events": {
                                    "click": {
                                        "api": f"plugin/{plugin_id}/clear_history",
                                        "method": "post",
                                    }
                                },
                            },
                        ],
                    },
                ],
            }
        ],
    }

    # Bangumi 待确认列表区域
    pending_blocks: List[Dict[str, Any]] = []
    if pending_confirm:
        p_rows: List[Dict[str, Any]] = []
        for entry in pending_confirm[:20]:
            it = entry.get("item") or {}
            cand = entry.get("candidate") or {}
            cand_desc = (
                f"候选：{cand.get('title')} ({cand.get('year', '')}) [TMDB:{cand.get('tmdb_id', '-')}]"
                if cand
                else "需手动确认匹配"
            )
            p_rows.append(
                {
                    "component": "VListItem",
                    "props": {
                        "title": f"{it.get('title', '未知')} ({it.get('year', '')})",
                        "subtitle": f"来源：{entry.get('feed_name', '')} ｜ {cand_desc}",
                    },
                    "content": [
                        {
                            "component": "VBtn",
                            "props": {
                                "size": "x-small",
                                "color": "success",
                                "variant": "tonal",
                                "class": "mr-2",
                            },
                            "text": "确认订阅",
                            "events": {
                                "click": {
                                    "api": f"plugin/{plugin_id}/confirm_pending?primary_key={entry.get('primary_key', '')}",
                                    "method": "post",
                                    "params": {"primary_key": entry.get("primary_key", "")},
                                }
                            },
                        },
                        {
                            "component": "VBtn",
                            "props": {"size": "x-small", "color": "grey", "variant": "text"},
                            "text": "忽略",
                            "events": {
                                "click": {
                                    "api": f"plugin/{plugin_id}/dismiss_pending?primary_key={entry.get('primary_key', '')}",
                                    "method": "post",
                                    "params": {"primary_key": entry.get("primary_key", "")},
                                }
                            },
                        },
                    ],
                }
            )
        pending_blocks.append(
            {
                "component": "VCard",
                "props": {"variant": "outlined", "color": "purple", "class": "mt-3 pa-3"},
                "content": [
                    {
                        "component": "div",
                        "props": {"class": "text-subtitle-2 font-weight-bold mb-2"},
                        "text": f"BangumiTV 待确认列表（{len(pending_confirm)} 项，不会自动误建订阅）",
                    },
                    {"component": "VList", "props": {"density": "compact"}, "content": p_rows},
                ],
            }
        )

    movie_feeds = [f for f in feeds if f.section == SECTION_MOVIE]
    tv_feeds = [f for f in feeds if f.section == SECTION_TV]
    bgm_feeds = [f for f in feeds if f.section == SECTION_BANGUMI]

    panels = {
        "component": "VExpansionPanels",
        "props": {"multiple": True, "modelValue": [0, 1, 2]},
        "content": [
            _build_section_panel("电影榜单", SECTION_MOVIE, movie_feeds, feed_record_map, plugin_id),
            _build_section_panel("剧集、动漫和综艺榜单", SECTION_TV, tv_feeds, feed_record_map, plugin_id),
            _build_section_panel(
                "BangumiTV",
                SECTION_BANGUMI,
                bgm_feeds,
                feed_record_map,
                plugin_id,
                extra_blocks=pending_blocks,
            ),
        ],
    }

    # 最近刷新历史摘要表（最多 30 次）
    history_rows = []
    for h in (history or [])[:15]:
        history_rows.append(
            {
                "component": "tr",
                "content": [
                    {"component": "td", "text": h.get("started_at", "")},
                    {"component": "td", "text": str(h.get("feed_count", 0))},
                    {"component": "td", "text": str(h.get("subscribed_count", 0))},
                    {"component": "td", "text": str(h.get("exists_count", 0))},
                    {"component": "td", "text": str(h.get("failed_count", 0))},
                ],
            }
        )

    history_card = {
        "component": "VExpansionPanels",
        "props": {"class": "mt-3", "variant": "accordion"},
        "content": [
            {
                "component": "VExpansionPanel",
                "content": [
                    {
                        "component": "VExpansionPanelTitle",
                        "props": {"class": "text-body-2 text-medium-emphasis"},
                        "text": f"最近刷新记录（{len(history or [])} / 30）",
                    },
                    {
                        "component": "VExpansionPanelText",
                        "content": [
                            {
                                "component": "VTable",
                                "props": {"density": "compact"},
                                "content": [
                                    {
                                        "component": "thead",
                                        "content": [
                                            {
                                                "component": "tr",
                                                "content": [
                                                    {"component": "th", "text": "刷新时间"},
                                                    {"component": "th", "text": "榜单数"},
                                                    {"component": "th", "text": "新增订阅"},
                                                    {"component": "th", "text": "已存在/跳过"},
                                                    {"component": "th", "text": "失败"},
                                                ],
                                            }
                                        ],
                                    },
                                    {"component": "tbody", "content": history_rows},
                                ],
                            }
                        ],
                    },
                ],
            }
        ],
    }

    return [header_card, panels, history_card]


def build_form() -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """构建需求文档第 4 节、第 15 节与第 16.2 节的配置表单。"""
    movie_options = [
        {"title": f"{f['name']}（{f['sort_desc']}）", "value": f["id"]}
        for f in PRESET_MOVIE_FEEDS
    ]
    tv_options = [
        {"title": f"{f['name']}（{f['sort_desc']}）", "value": f["id"]}
        for f in PRESET_TV_FEEDS
    ]
    bgm_options = [
        {"title": f"{f['name']}（{f['sort_desc']}）", "value": f["id"]}
        for f in PRESET_BANGUMI_FEEDS
    ]

    default_data = {
        "enabled": False,
        "schedule_enabled": True,
        "cron": DEFAULT_CRON,
        "notify": True,
        "only_movie": False,
        "auto_subscribe": False,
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

    form = [
        {
            "component": "VForm",
            "content": [
                # 基础设置
                {
                    "component": "VRow",
                    "content": [
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 3},
                            "content": [
                                {"component": "VSwitch", "props": {"model": "enabled", "label": "启用插件"}}
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 3},
                            "content": [
                                {"component": "VSwitch", "props": {"model": "schedule_enabled", "label": "定时刷新开关"}}
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 3},
                            "content": [
                                {"component": "VSwitch", "props": {"model": "notify", "label": "发送汇总通知"}}
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 3},
                            "content": [
                                {"component": "VSwitch", "props": {"model": "only_movie", "label": "仅处理电影"}}
                            ],
                        },
                    ],
                },
                {
                    "component": "VRow",
                    "content": [
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 4},
                            "content": [
                                {
                                    "component": "VCronField",
                                    "props": {"model": "cron", "label": "定时刷新 Cron", "placeholder": "0 8 * * *"},
                                }
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 2},
                            "content": [
                                {
                                    "component": "VTextField",
                                    "props": {"model": "default_limit", "label": "每榜最多处理数", "type": "number"},
                                }
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 3},
                            "content": [
                                {
                                    "component": "VTextField",
                                    "props": {"model": "min_rating", "label": "最低评分（留空关闭）", "placeholder": "例如 7.0"},
                                }
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 3},
                            "content": [
                                {
                                    "component": "VTextField",
                                    "props": {"model": "min_votes", "label": "最低评分人数（留空关闭）", "placeholder": "例如 100"},
                                }
                            ],
                        },
                    ],
                },
                # Worker 基础地址与预置电影/剧集榜单
                {
                    "component": "VRow",
                    "content": [
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 5},
                            "content": [
                                {
                                    "component": "VTextField",
                                    "props": {
                                        "model": "worker_base_url",
                                        "label": "RSS Worker 基础地址（填写自建域名）",
                                        "placeholder": "https://your-tmdb-rss.workers.dev",
                                    },
                                }
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 4},
                            "content": [
                                {
                                    "component": "VTextField",
                                    "props": {
                                        "model": "worker_rss_token",
                                        "type": "password",
                                        "label": "Worker RSS 令牌（私人模式填 RSS_TOKEN）",
                                        "placeholder": "公开模式留空，私人模式填 RSS_TOKEN",
                                    },
                                }
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 3},
                            "content": [
                                {
                                    "component": "VSelect",
                                    "props": {
                                        "model": "tv_season_mode",
                                        "label": "剧集订阅季策略",
                                        "items": [
                                            {"title": "自动识别季号（推荐）", "value": "auto"},
                                            {"title": "仅第 1 季", "value": "first"},
                                            {"title": "最新季追更", "value": "latest"},
                                        ],
                                    },
                                }
                            ],
                        },
                    ],
                },
                {
                    "component": "VRow",
                    "content": [
                        {
                            "component": "VCol",
                            "props": {"cols": 12},
                            "content": [
                                {
                                    "component": "VSelect",
                                    "props": {
                                        "model": "enabled_movie_feeds",
                                        "label": "启用的电影榜单（TMDB / 豆瓣 / 混合）",
                                        "items": movie_options,
                                        "multiple": True,
                                        "chips": True,
                                        "closable-chips": True,
                                    },
                                }
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12},
                            "content": [
                                {
                                    "component": "VSelect",
                                    "props": {
                                        "model": "enabled_tv_feeds",
                                        "label": "启用的剧集 / 动漫 / 综艺榜单",
                                        "items": tv_options,
                                        "multiple": True,
                                        "chips": True,
                                        "closable-chips": True,
                                    },
                                }
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12},
                            "content": [
                                {
                                    "component": "VTextarea",
                                    "props": {
                                        "model": "custom_feeds_text",
                                        "label": "自定义 RSS 榜单（每行一条：名称|movie或tv|tmdb或douban|完整URL|数量|是否订阅1或0）",
                                        "rows": 3,
                                        "placeholder": "我的精选电影|movie|tmdb|https://example.com/movie.xml|10|1",
                                    },
                                }
                            ],
                        },
                    ],
                },
                # BangumiTV 独立配置
                {
                    "component": "VRow",
                    "content": [
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 4},
                            "content": [
                                {"component": "VSwitch", "props": {"model": "bgm_enabled", "label": "启用 BangumiTV 榜单"}}
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 4},
                            "content": [
                                {"component": "VSwitch", "props": {"model": "bgm_only_anime", "label": "Bangumi 仅处理动画"}}
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 4},
                            "content": [
                                {"component": "VSwitch", "props": {"model": "bgm_only_current_season", "label": "Bangumi 仅当前季度"}}
                            ],
                        },
                    ],
                },
                {
                    "component": "VRow",
                    "content": [
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 6},
                            "content": [
                                {
                                    "component": "VTextField",
                                    "props": {"model": "bgm_api_base", "label": "Bangumi API 地址", "placeholder": DEFAULT_BANGUMI_API_BASE},
                                }
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 6},
                            "content": [
                                {
                                    "component": "VTextField",
                                    "props": {
                                        "model": "bgm_access_token",
                                        "label": "Bangumi Access Token（可选，日志自动脱敏）",
                                        "type": "password",
                                    },
                                }
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 4},
                            "content": [
                                {"component": "VTextField", "props": {"model": "bgm_limit", "label": "Bangumi 每榜数量", "type": "number"}}
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 4},
                            "content": [
                                {"component": "VTextField", "props": {"model": "bgm_min_rating", "label": "Bangumi 最低评分（可选）"}}
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12, "md": 4},
                            "content": [
                                {"component": "VTextField", "props": {"model": "bgm_min_votes", "label": "Bangumi 最低评分人数（可选）"}}
                            ],
                        },
                        {
                            "component": "VCol",
                            "props": {"cols": 12},
                            "content": [
                                {
                                    "component": "VSelect",
                                    "props": {
                                        "model": "enabled_bgm_feeds",
                                        "label": "启用的 BangumiTV 分类",
                                        "items": bgm_options,
                                        "multiple": True,
                                        "chips": True,
                                        "closable-chips": True,
                                    },
                                }
                            ],
                        },
                    ],
                },
            ],
        }
    ]
    return form, default_data
