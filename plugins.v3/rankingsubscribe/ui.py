"""
榜单订阅助手 - MoviePilot V3 原生 Vuetify 页面与表单构建器
不引入任何外部前端框架，全部使用 MoviePilot 插件原生 Vuetify Schema。
"""

from typing import Any, Dict, List, Tuple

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
    "subscribed": ("新增订阅", "success"),
    "exists": ("已存在", "info"),
    "skipped": ("仅展示", "secondary"),
    "filtered": ("已过滤", "warning"),
    "pending_confirm": ("待确认", "purple"),
    "failed": ("失败", "error"),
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


def _build_item_card(item: Dict[str, Any]) -> Dict[str, Any]:
    status = item.get("status") or "pending"
    status_text, status_color = STATUS_META.get(status, ("未知", "secondary"))
    title = item.get("title") or "未知标题"
    year = item.get("year") or ""
    poster = item.get("poster") or ""
    mtype_label = "剧集" if item.get("media_type") == "tv" else "电影"
    if item.get("media_type") == "tv" and item.get("season"):
        mtype_label = f"S{int(item['season']):02d}"

    # 评分展示：TMDB / 豆瓣 / Bangumi 分开标明，不混为一个评分
    rating_parts: List[str] = []
    if item.get("tmdb_rating"):
        rating_parts.append(f"★ {float(item['tmdb_rating']):.1f}")
    if item.get("douban_rating"):
        rating_parts.append(f"豆 {float(item['douban_rating']):.1f}")
    if item.get("bangumi_rating"):
        rating_parts.append(f"BGM {float(item['bangumi_rating']):.1f}")
    if not rating_parts and item.get("rating"):
        rating_parts.append(f"★ {float(item['rating']):.1f}")
    if year:
        rating_parts.append(str(year))
    meta_line = " · ".join(rating_parts) if rating_parts else (str(year) or "暂无评分")

    source_feeds = item.get("source_feeds") or []
    multi_badge = len(source_feeds) > 1

    href = item.get("mp_detail_path") or item.get("detail_url") or ""
    card_props: Dict[str, Any] = {
        "rounded": "lg",
        "elevation": 2,
        "class": "h-100 d-flex flex-column overflow-hidden",
    }
    if href:
        card_props["href"] = href
        if href.startswith("http"):
            card_props["target"] = "_blank"

    chips: List[Dict[str, Any]] = [
        {
            "component": "VChip",
            "props": {"size": "x-small", "color": status_color, "variant": "flat", "class": "mr-1"},
            "text": status_text,
        },
        {
            "component": "VChip",
            "props": {"size": "x-small", "variant": "tonal", "class": "mr-1"},
            "text": mtype_label,
        },
    ]
    if multi_badge:
        chips.append(
            {
                "component": "VChip",
                "props": {"size": "x-small", "color": "teal", "variant": "tonal", "class": "mr-1"},
                "text": "多榜",
            }
        )
    if item.get("airing_status") == "airing":
        chips.append(
            {
                "component": "VChip",
                "props": {"size": "x-small", "color": "indigo", "variant": "tonal"},
                "text": "在播",
            }
        )

    poster_block: Dict[str, Any]
    if poster:
        poster_block = {
            "component": "VImg",
            "props": {
                "src": poster,
                "aspect-ratio": "2/3",
                "cover": True,
                "class": "bg-grey-darken-4",
                "referrerpolicy": "no-referrer",
            },
        }
    else:
        poster_block = {
            "component": "div",
            "props": {
                "class": "d-flex align-center justify-center bg-grey-darken-3 text-caption text-medium-emphasis",
                "style": "aspect-ratio: 2 / 3;",
            },
            "text": title[:12],
        }

    return {
        "component": "VCol",
        "props": {"cols": 6, "sm": 4, "md": 3, "lg": 2},
        "content": [
            {
                "component": "VCard",
                "props": card_props,
                "content": [
                    poster_block,
                    {
                        "component": "div",
                        "props": {"class": "pa-2 flex-grow-1 d-flex flex-column justify-space-between"},
                        "content": [
                            {
                                "component": "div",
                                "content": [
                                    {
                                        "component": "div",
                                        "props": {
                                            "class": "text-body-2 font-weight-bold text-truncate",
                                            "title": title,
                                        },
                                        "text": title,
                                    },
                                    {
                                        "component": "div",
                                        "props": {"class": "text-caption text-amber-darken-2 mt-1 text-truncate"},
                                        "text": meta_line,
                                    },
                                ],
                            },
                            {
                                "component": "div",
                                "props": {"class": "mt-2 d-flex flex-wrap align-center"},
                                "content": chips,
                            },
                        ],
                    },
                ],
            }
        ],
    }


def _build_feed_card(
    feed: FeedConfig,
    latest_record: Dict[str, Any],
    plugin_id: str,
) -> Dict[str, Any]:
    src_label = SOURCE_LABELS.get(feed.source, feed.source)
    src_color = SOURCE_COLORS.get(feed.source, "primary")
    finished_at = latest_record.get("finished_at") or ""
    fetched = latest_record.get("fetched_count", 0)
    sub_cnt = latest_record.get("subscribed_count", 0)
    ex_cnt = latest_record.get("exists_count", 0)
    fail_cnt = latest_record.get("failed_count", 0)
    err_msg = latest_record.get("error") or ""

    meta_summary = (
        f"{finished_at} · {fetched} 项 · 新增 {sub_cnt} · 已存在 {ex_cnt}"
        + (f" · 失败 {fail_cnt}" if fail_cnt else "")
        if finished_at
        else "尚未刷新"
    )

    content_blocks: List[Dict[str, Any]] = [
        {
            "component": "div",
            "props": {"class": "d-flex flex-wrap align-center justify-space-between mb-3"},
            "content": [
                {
                    "component": "div",
                    "props": {"class": "d-flex flex-wrap align-center"},
                    "content": [
                        {
                            "component": "span",
                            "props": {"class": "text-subtitle-1 font-weight-bold mr-2"},
                            "text": feed.name,
                        },
                        {
                            "component": "VChip",
                            "props": {"size": "x-small", "color": src_color, "variant": "flat", "class": "mr-2"},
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
                        "variant": "tonal",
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
                "props": {"type": "error", "variant": "tonal", "density": "compact", "class": "mb-3"},
                "text": f"刷新失败：{err_msg}",
            }
        )

    items = latest_record.get("items") or []
    if items:
        content_blocks.append(
            {
                "component": "VRow",
                "props": {"dense": True},
                "content": [_build_item_card(it) for it in items[:12]],
            }
        )
    else:
        content_blocks.append(
            {
                "component": "div",
                "props": {"class": "text-caption text-medium-emphasis py-2"},
                "text": "暂无海报数据，点击右侧「刷新」或顶部「一键刷新全部」拉取最新榜单。",
            }
        )

    return {
        "component": "VCard",
        "props": {"variant": "tonal", "rounded": "lg", "class": "mb-3 pa-3"},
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

    body: List[Dict[str, Any]] = [
        {
            "component": "div",
            "props": {"class": "d-flex flex-wrap align-center justify-space-between mb-3"},
            "content": [
                {
                    "component": "div",
                    "props": {"class": "text-body-2 text-medium-emphasis"},
                    "text": f"已启用 {len(enabled_feeds)} 个榜单 ｜ 新增 {total_sub} ｜ 跳过/已存在 {total_skip} ｜ 失败 {total_fail}",
                },
                {
                    "component": "VBtn",
                    "props": {"size": "small", "color": "primary", "variant": "flat"},
                    "text": f"刷新{title}",
                    "events": {
                        "click": {
                            "api": f"plugin/{plugin_id}/refresh_section?section={section_key}",
                            "method": "post",
                            "params": {"section": section_key},
                        }
                    },
                },
            ],
        }
    ]

    if not enabled_feeds:
        body.append(
            {
                "component": "VAlert",
                "props": {"type": "info", "variant": "tonal", "density": "compact"},
                "text": f"尚未启用任何{title}，请点击右上角插件设置开启。",
            }
        )
    else:
        for f in enabled_feeds:
            body.append(_build_feed_card(f, feed_record_map.get(f.id, {}), plugin_id))

    if extra_blocks:
        body.extend(extra_blocks)

    return {
        "component": "VExpansionPanel",
        "content": [
            {
                "component": "VExpansionPanelTitle",
                "text": f"{title}（已启用 {len(enabled_feeds)} 个）",
            },
            {
                "component": "VExpansionPanelText",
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

    # 顶部合并概览与操作栏（精简紧凑，突出海报主体）
    header_card = {
        "component": "VCard",
        "props": {"variant": "tonal", "color": "primary", "rounded": "lg", "class": "mb-4 pa-3"},
        "content": [
            {
                "component": "div",
                "props": {"class": "d-flex flex-wrap align-center justify-space-between ga-2"},
                "content": [
                    {
                        "component": "div",
                        "props": {"class": "d-flex flex-wrap align-center"},
                        "content": [
                            _stat_pill("已启用榜单", len(enabled_feeds), "primary"),
                            _stat_pill("最近刷新", last_time, "info"),
                            _stat_pill("新增订阅", sub_cnt, "success"),
                            _stat_pill("已存在/跳过", skip_cnt, "secondary"),
                            _stat_pill("待确认", pending_cnt, "purple"),
                            _stat_pill("失败", fail_cnt, "error" if fail_cnt else "grey"),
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
                                    "rounded": "pill",
                                    "class": "mr-2",
                                },
                                "text": "一键刷新全部",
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
                                    "color": "warning",
                                    "variant": "tonal",
                                    "size": "small",
                                    "rounded": "pill",
                                    "class": "mr-2",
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
                                    "color": "error",
                                    "variant": "text",
                                    "size": "small",
                                    "rounded": "pill",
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
        "component": "VCard",
        "props": {"variant": "outlined", "class": "mt-4 pa-3"},
        "content": [
            {
                "component": "div",
                "props": {"class": "text-subtitle-2 font-weight-bold mb-2"},
                "text": f"最近刷新记录（共保存 {len(history or [])} / 30 次）",
            },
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
            },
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
