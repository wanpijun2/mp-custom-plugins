<template>
  <div class="rs-root" :class="{ 'rs-root--full': appPage, 'rs-root--dark': darkTheme }">
    <!-- 顶部命令栏 -->
    <header class="rs-header">
      <div class="rs-header-left">
        <div class="rs-title-row">
          <span class="rs-logo-dot" :class="{ 'is-spinning': state.refreshing }"></span>
          <h2 class="rs-title">榜单订阅助手</h2>
          <span v-if="state.refreshing" class="rs-live-badge">后台刷新中…</span>
          <span v-else-if="state.auto_subscribe" class="rs-mode-badge rs-mode-badge--on">自动订阅开</span>
          <span v-else class="rs-mode-badge">仅展示模式</span>
        </div>
        <div class="rs-meta-line">
          <span>最近刷新：{{ state.last_time || '尚未刷新' }}</span>
          <span class="rs-sep">·</span>
          <span>已启用 <b>{{ state.stats.enabled_feeds }}</b> 榜</span>
          <span class="rs-sep">·</span>
          <span class="rs-text-ok">本次新增 <b>{{ state.stats.subscribed_count }}</b></span>
          <span class="rs-sep">·</span>
          <span>本次已存在 <b>{{ state.stats.exists_count }}</b></span>
          <template v-if="state.stats.pending_count">
            <span class="rs-sep">·</span>
            <span class="rs-text-purple">待确认 <b>{{ state.stats.pending_count }}</b></span>
          </template>
          <template v-if="state.stats.failed_count">
            <span class="rs-sep">·</span>
            <span class="rs-text-err" title="未能匹配到 MoviePilot 媒体">识别失败 <b>{{ state.stats.failed_count }}</b> 项</span>
          </template>
        </div>
      </div>

      <div class="rs-header-actions">
        <button
          v-if="activeTab === 'overview'"
          type="button"
          class="rs-btn rs-btn--ghost rs-btn--compact"
          :title="overviewCollapsed ? '展开顶部焦点与日历' : '收起顶部概览，专注海报墙'"
          @click="toggleOverviewCollapsed"
        >
          {{ overviewCollapsed ? '展开概览' : '收起概览' }}
        </button>
        <button
          v-if="state.can_manage"
          type="button"
          class="rs-btn rs-btn--primary"
          :disabled="busy || state.refreshing"
          @click="triggerRefresh('refresh_all')"
        >
          {{ state.refreshing ? '刷新中…' : '全部刷新' }}
        </button>
        <button
          v-if="state.can_manage && state.stats.failed_count > 0"
          type="button"
          class="rs-btn rs-btn--warn"
          :disabled="busy || state.refreshing"
          @click="triggerRefresh('retry_failed')"
        >
          重试失败
        </button>
        <button
          v-if="state.can_manage && show_switch && !appPage"
          type="button"
          class="rs-btn rs-btn--ghost"
          title="插件设置"
          @click="emit('switch')"
        >
          ⚙ 设置
        </button>
        <button
          v-if="!appPage"
          type="button"
          class="rs-btn rs-btn--icon"
          title="关闭"
          @click="emit('close')"
        >
          ✕
        </button>
      </div>
    </header>

    <!-- 标签页 + 搜索筛选栏 -->
    <div class="rs-nav-bar">
      <div class="rs-tabs">
        <button
          v-for="tab in tabs"
          :key="tab.key"
          type="button"
          class="rs-tab"
          :class="{
            'is-active': activeTab === tab.key,
            'is-purple': tab.key === 'bangumi' || tab.key === 'pending',
          }"
          @click="activeTab = tab.key"
        >
          <span>{{ tab.label }}</span>
          <span v-if="tab.badge" class="rs-tab-badge">{{ tab.badge }}</span>
        </button>
      </div>

      <div v-if="activeTab !== 'history' && activeTab !== 'pending'" class="rs-filters">
        <div class="rs-source-pills">
          <button
            v-for="src in sourceFilters"
            :key="src.key"
            type="button"
            class="rs-pill"
            :class="[`rs-pill--${src.key}`, { 'is-active': activeSource === src.key }]"
            @click="activeSource = src.key"
          >
            <span v-if="src.key !== 'all'" class="rs-pill-dot"></span>
            <span>{{ src.label }}</span>
          </button>
        </div>
        <div class="rs-search-wrap">
          <input
            v-model.trim="searchQuery"
            type="search"
            class="rs-search"
            autocomplete="off"
            data-bwignore="true"
            data-1p-ignore="true"
            data-lpignore="true"
            data-form-type="other"
            placeholder="搜索片名 / 年份…"
          />
        </div>
      </div>
    </div>

    <!-- 提示条 -->
    <div v-if="toast.text" class="rs-toast" :class="`rs-toast--${toast.type}`">
      {{ toast.text }}
    </div>

    <!-- 主内容区 -->
    <div v-if="loading && !loadedOnce" class="rs-loading">
      <div class="rs-spinner"></div>
      <span>正在加载榜单数据…</span>
    </div>

    <div v-else class="rs-body">
      <!-- 未配置 Worker 提示 -->
      <div v-if="!state.worker_configured && activeTab !== 'bangumi' && activeTab !== 'history'" class="rs-banner">
        <span>尚未配置 RSS Worker 域名，TMDB / 豆瓣榜单将无法抓取。</span>
        <button v-if="state.can_manage && show_switch && !appPage" type="button" class="rs-btn rs-btn--sm rs-btn--primary" @click="emit('switch')">
          前往设置
        </button>
      </div>

      <!-- 首页顶部：电影氛围焦点卡 + 极简 7 天点阵日历 + 最近订阅（支持一键收起） -->
      <div v-if="activeTab === 'overview' && !overviewCollapsed" class="rs-dashboard">
        <section class="rs-dashboard-card rs-hero-card">
          <div
            v-if="featuredItem?.poster_url"
            class="rs-hero-backdrop"
            :style="{ backgroundImage: `url(${featuredItem.poster_url})` }"
          ></div>
          <div class="rs-hero-scrim"></div>

          <div class="rs-hero-body">
            <!-- 焦点作品展示 -->
            <div v-if="featuredItem" class="rs-hero-spotlight" @click="openDetail(featuredItem)">
              <img
                v-if="featuredItem.poster_url"
                :src="featuredItem.poster_url"
                :alt="featuredItem.title"
                class="rs-hero-poster"
                loading="lazy"
                referrerpolicy="no-referrer"
              />
              <div class="rs-hero-info">
                <div class="rs-hero-eyebrow">
                  <span class="rs-hero-tag">{{ featuredItem._isRecentSub ? '最新订阅' : '榜单焦点' }}</span>
                  <span v-if="featuredItem.source" class="rs-src-tag" :class="`rs-src--${featuredItem.source}`">
                    {{ sourceLabel(featuredItem.source) }}
                  </span>
                  <span v-if="itemScore(featuredItem)" class="rs-hero-rating">★ {{ itemScore(featuredItem) }}</span>
                  <span v-if="featuredItem.year" class="rs-hero-year">{{ featuredItem.year }}</span>
                </div>
                <div class="rs-hero-title" :title="featuredItem.title">{{ featuredItem.title }}</div>
                <div class="rs-hero-meta">
                  {{ featuredItem.feed_name ? `来自「${featuredItem.feed_name}」` : '点击进入 MoviePilot 媒体详情' }}
                  <template v-if="featuredItem.subscribed_at"> · {{ compactDate(featuredItem.subscribed_at) }}</template>
                </div>
              </div>
              <button
                v-if="featuredItem.mp_href"
                type="button"
                class="rs-hero-cta"
                @click.stop="openDetail(featuredItem)"
              >
                详情 →
              </button>
            </div>
            <div v-else class="rs-hero-empty">
              <strong>多源影视榜单订阅</strong>
              <span>点击右上角「全部刷新」拉取 TMDB、豆瓣与 BangumiTV 最新海报</span>
            </div>

            <!-- 底部极简 7 天热力点阵日历 -->
            <div class="rs-mini-cal">
              <div class="rs-mini-days">
                <button
                  v-for="day in calendarDays"
                  :key="day.key"
                  type="button"
                  class="rs-mini-day"
                  :class="{
                    'is-active': selectedCalendarDay === day.key || (!selectedCalendarDay && day.key === calendarDays[calendarDays.length - 1]?.key),
                    'has-new': day.newCount > 0,
                    'has-exists': day.newCount === 0 && day.existsCount > 0,
                  }"
                  :title="`${day.week} ${day.label}：新增 ${day.newCount} 部 · 已存在 ${day.existsCount} 部`"
                  @click="selectCalendarDay(day.key)"
                >
                  <span class="rs-mini-date">{{ day.label }}</span>
                  <span class="rs-mini-dot"></span>
                </button>
              </div>
              <div class="rs-mini-summary">
                <span class="rs-mini-stat">
                  {{ selectedCalendarLabel }} · <b class="rs-text-ok">+{{ selectedCalendarNewCount }}</b> / 已存在 {{ selectedCalendarExistsCount }}
                </span>
                <button
                  v-if="state.can_manage && selectedCalendarFailedCount"
                  type="button"
                  class="rs-btn rs-btn--sm rs-btn--warn"
                  :disabled="busy || state.refreshing"
                  @click="triggerRefresh('retry_failed')"
                >
                  重试失败 ({{ selectedCalendarFailedCount }})
                </button>
                <button
                  type="button"
                  class="rs-link-btn rs-calendar-runs-toggle"
                  @click="showCalendarRuns = !showCalendarRuns"
                >
                  {{ showCalendarRuns ? '收起明细' : `明细 (${selectedCalendarEntries.length})` }}
                </button>
              </div>
            </div>

            <!-- 展开后的当天运行明细 -->
            <div v-if="showCalendarRuns" class="rs-calendar-runs">
              <div v-if="!selectedCalendarEntries.length" class="rs-calendar-runs-empty">当天暂无刷新记录</div>
              <div
                v-for="(run, index) in selectedCalendarEntries.slice(0, 4)"
                :key="`${run.finished_at || run.started_at || index}-${index}`"
                class="rs-calendar-run"
              >
                <span class="rs-calendar-run-time">{{ compactDate(run.finished_at || run.started_at) }}</span>
                <span class="rs-calendar-run-source" :title="calendarRunTitle(run)">{{ calendarRunLabel(run) }}</span>
                <span class="rs-calendar-run-counts"><b>+{{ Number(run.subscribed_count || 0) }}</b> · 已存在 {{ Number(run.exists_count || 0) }}<em v-if="Number(run.failed_count || 0)"> · 失败 {{ Number(run.failed_count || 0) }}</em></span>
              </div>
            </div>
          </div>
        </section>

        <section class="rs-dashboard-card rs-subscribe-card">
          <div class="rs-dashboard-head">
            <div>
              <div class="rs-dashboard-title">最近订阅</div>
              <div class="rs-dashboard-sub">点击条目直达媒体详情</div>
            </div>
            <button type="button" class="rs-link-btn" @click="activeTab = 'history'">查看全部</button>
          </div>
          <div v-if="!state.subscription_history.length" class="rs-dashboard-empty">完成首次新增订阅后，这里会显示订阅条目。</div>
          <div v-else class="rs-subscription-list">
            <div
              v-for="(item, i) in state.subscription_history.slice(0, showCalendarRuns ? 5 : 3)"
              :key="`${item.primary_key || item.title}-${i}`"
              class="rs-subscription-row"
              :class="{ 'is-clickable': !!item.mp_href }"
              @click="openDetail(item)"
            >
              <img v-if="item.poster_url" class="rs-subscription-poster" :src="item.poster_url" :alt="item.title" loading="lazy" />
              <div class="rs-subscription-main">
                <strong>{{ item.title }}</strong>
                <span>{{ item.subscribed_at ? compactDate(item.subscribed_at) : '最近' }} · {{ item.feed_name || '榜单' }}</span>
              </div>
            </div>
          </div>
        </section>
      </div>

      <!-- 1. 榜单视图（总览 / 电影 / 剧集与动漫 / BangumiTV） -->
      <template v-if="['overview', 'movie', 'tv', 'bangumi'].includes(activeTab)">
        <div v-for="sec in visibleSections" :key="sec.key" class="rs-section" :class="`rs-section--${sec.key}`">
          <div class="rs-section-head" @click="toggleSection(sec.key)">
            <div class="rs-section-title-wrap">
              <span class="rs-accent-bar" :class="`rs-accent--${sec.key}`"></span>
              <h3 class="rs-section-title">{{ sec.title }}</h3>
              <span class="rs-section-count">{{ sec.feeds.length }} 个榜单</span>
            </div>
            <div class="rs-section-actions">
              <button
                v-if="state.can_manage"
                type="button"
                class="rs-btn rs-btn--sm rs-btn--ghost"
                :disabled="busy || state.refreshing"
                @click.stop="triggerRefresh('refresh_section', { section: sec.key })"
              >
                刷新本区
              </button>
              <button type="button" class="rs-section-toggle" :aria-label="collapsedSections[sec.key] ? '展开分区' : '折叠分区'" @click.stop="toggleSection(sec.key)">
                {{ collapsedSections[sec.key] ? '⌄' : '⌃' }}
              </button>
            </div>
          </div>

          <div v-show="!collapsedSections[sec.key]" class="rs-section-content">
            <div v-if="!sec.feeds.length" class="rs-empty">
              尚未启用任何{{ sec.title }}，请在插件设置中勾选开启。
            </div>

            <div v-for="feed in sec.feeds" :key="feed.id" class="rs-feed">
            <div class="rs-feed-head">
              <div class="rs-feed-meta">
                <span class="rs-feed-name">{{ feed.name }}</span>
                <span class="rs-src-tag" :class="`rs-src--${feed.source}`">{{ sourceLabel(feed.source) }}</span>
                <span class="rs-feed-sub">
                  {{ feed.filteredItems.length }} 项
                  <template v-if="feed.finished_at"> · {{ feed.finished_at.slice(5, 16) }}</template>
                </span>
              </div>
              <div class="rs-feed-ops">
                <button
                  v-if="feed.filteredItems.length > 10"
                  type="button"
                  class="rs-link-btn"
                  @click="toggleExpand(feed.id)"
                >
                  {{ expandedFeeds[feed.id] ? '收起' : `查看全部 (${feed.filteredItems.length})` }}
                </button>
                <button
                  v-if="state.can_manage"
                  type="button"
                  class="rs-link-btn"
                  :disabled="busy || state.refreshing"
                  @click="triggerRefresh('refresh_feed', { feed_id: feed.id })"
                >
                  刷新
                </button>
              </div>
            </div>

            <div v-if="feed.error" class="rs-feed-err">
              刷新失败：{{ feed.error }}
            </div>

            <div v-if="!feed.filteredItems.length" class="rs-feed-empty">
              {{
                searchQuery
                  ? '无匹配搜索条件的条目'
                  : (feed.items?.length && state.blacklist_hide_cards
                      ? '当前榜单条目均已被黑名单隐藏'
                      : '暂无海报数据，点击右侧「刷新」拉取。')
              }}
            </div>

            <!-- 默认 10 列完整展示，超出 10 项可点「查看全部」展开 -->
            <div v-else class="rs-rail-wrap">
              <div :class="expandedFeeds[feed.id] ? 'rs-grid' : 'rs-rail'">
                <div
                  v-for="(item, idx) in (expandedFeeds[feed.id] ? feed.filteredItems : feed.filteredItems.slice(0, 10))"
                  :key="item.primary_key || `${feed.id}-${idx}`"
                  class="rs-card"
                >
                  <div class="rs-poster-box" @click="openDetail(item)">
                    <img
                      v-if="item.poster_url"
                      :src="item.poster_url"
                      :alt="item.title"
                      class="rs-poster-img"
                      loading="lazy"
                      referrerpolicy="no-referrer"
                    />
                    <div v-else class="rs-poster-fallback">
                      <span>{{ item.title }}</span>
                    </div>

                    <!-- 左上角排名 -->
                    <span class="rs-rank" :class="{ 'rs-rank--top': idx < 3 }">#{{ idx + 1 }}</span>

                    <!-- 右上角评分（悬停时让位给快捷屏蔽按钮） -->
                    <span v-if="itemScore(item)" class="rs-score">★ {{ itemScore(item) }}</span>

                    <!-- 悬停右上角：一键屏蔽 / 取消屏蔽 -->
                    <button
                      v-if="state.can_manage"
                      type="button"
                      class="rs-block-btn"
                      :class="{ 'is-blocked': !!item.blacklisted_rule }"
                      :disabled="blockingKey === itemKey(item)"
                      :title="item.blacklisted_rule ? `已屏蔽（${item.blacklisted_rule}），点击取消屏蔽` : '加入订阅黑名单（不再自动订阅，开启隐藏后从海报墙移除）'"
                      @click.stop="toggleBlacklistCard(item)"
                    >
                      {{ blockingKey === itemKey(item) ? '…' : item.blacklisted_rule ? '取消屏蔽' : '⊘ 屏蔽' }}
                    </button>

                    <!-- 左下角状态 -->
                    <div class="rs-badges">
                      <span
                        v-if="statusBadge(item)"
                        class="rs-status-chip"
                        :class="statusBadgeClass(item)"
                        :title="itemSubTooltip(item)"
                      >
                        {{ statusBadge(item) }}
                      </span>
                      <span
                        v-if="item.blacklisted_rule && (item.status === 'exists' || item.status === 'subscribed')"
                        class="rs-status-chip rs-status--blocked"
                        :title="itemSubTooltip(item)"
                      >
                        已屏蔽
                      </span>
                      <span v-if="(item.source_feeds || []).length > 1" class="rs-status-chip rs-status--multi">
                        多榜
                      </span>
                    </div>

                    <!-- 悬停操作层 -->
                    <div class="rs-hover-overlay" @click.stop>
                      <button type="button" class="rs-ov-btn rs-ov-btn--detail" @click="openDetail(item)">
                        详情
                      </button>
                      <button
                        v-if="state.can_manage && item.status !== 'subscribed' && item.status !== 'exists'"
                        type="button"
                        class="rs-ov-btn rs-ov-btn--sub"
                        :disabled="subscribingKey === itemKey(item)"
                        @click="subscribeCard(item)"
                      >
                        {{ subscribingKey === itemKey(item) ? '订阅中…' : '+ 订阅' }}
                      </button>
                      <span v-else-if="item.status === 'subscribed' || item.status === 'exists'" class="rs-ov-done" :class="{ 'rs-ov-done--exists': item.status === 'exists' }">
                        {{ item.status === 'exists' ? '已入库' : '已订阅' }}
                      </span>
                    </div>
                  </div>

                  <div class="rs-card-info" @click="openDetail(item)">
                    <div class="rs-card-title" :title="item.title">{{ item.title }}</div>
                    <div class="rs-card-sub" :title="itemSubTooltip(item)">{{ itemMeta(item) }}</div>
                  </div>
                </div>
              </div>
            </div>
            </div>
          </div>
        </div>
      </template>

      <!-- 2. BangumiTV 待确认列表 -->
      <template v-else-if="activeTab === 'pending'">
        <div class="rs-panel">
          <div class="rs-section-head">
            <div class="rs-section-title-wrap">
              <span class="rs-accent-bar rs-accent--bangumi"></span>
              <h3 class="rs-section-title">BangumiTV 待确认项目</h3>
              <span class="rs-section-count">{{ state.pending_confirm.length }} 项</span>
            </div>
          </div>

          <div v-if="!state.pending_confirm.length" class="rs-empty">
            当前没有待确认的低置信度条目。
          </div>

          <div v-else class="rs-pending-list">
            <div v-for="entry in state.pending_confirm" :key="entry.primary_key" class="rs-pending-row">
              <div class="rs-pending-info">
                <div class="rs-pending-title">
                  {{ entry.item?.title || '未知条目' }}
                  <span v-if="entry.item?.year" class="rs-pending-year">({{ entry.item.year }})</span>
                </div>
                <div class="rs-pending-sub">
                  来源：{{ entry.feed_name || 'BangumiTV' }}
                  <template v-if="entry.candidate">
                    · 候选：{{ entry.candidate.title }} ({{ entry.candidate.year || '-' }}) [TMDB: {{ entry.candidate.tmdb_id || '-' }}]
                  </template>
                </div>
              </div>
              <div v-if="state.can_manage" class="rs-pending-ops">
                <button type="button" class="rs-btn rs-btn--sm rs-btn--primary" @click="handlePending('confirm_pending', entry.primary_key)">
                  确认订阅
                </button>
                <button type="button" class="rs-btn rs-btn--sm rs-btn--ghost" @click="handlePending('dismiss_pending', entry.primary_key)">
                  忽略
                </button>
              </div>
            </div>
          </div>
        </div>
      </template>

      <!-- 3. 订阅历史与刷新记录 -->
      <template v-else-if="activeTab === 'history'">
        <div class="rs-panel">
          <div class="rs-section-head">
            <div class="rs-section-title-wrap">
              <span class="rs-accent-bar rs-accent--movie"></span>
              <h3 class="rs-section-title">订阅历史</h3>
            <span class="rs-section-count">{{ state.subscription_history.length }} 项</span>
            </div>
            <button
              v-if="state.can_manage && (state.history.length || state.subscription_history.length)"
              type="button"
              class="rs-btn rs-btn--sm rs-btn--ghost"
              @click="clearHistory"
            >
              清空记录
            </button>
          </div>

          <div v-if="!state.subscription_history.length" class="rs-empty">
            暂无订阅条目。开启自动订阅或在榜单卡片上点击「订阅」后，这里会显示海报历史。
          </div>

          <div v-else class="rs-history-list">
            <button
              v-for="(item, i) in state.subscription_history"
              :key="`${item.primary_key || item.title}-${item.subscribed_at || i}`"
              type="button"
              class="rs-history-item"
              @click="openDetail(item)"
            >
              <div class="rs-history-poster-wrap">
                <img v-if="item.poster_url" class="rs-history-poster" :src="item.poster_url" :alt="item.title" loading="lazy" />
                <div v-else class="rs-history-poster rs-history-poster--empty">暂无海报</div>
                <span class="rs-history-status">已订阅</span>
              </div>
              <strong class="rs-history-title">{{ item.title }}</strong>
              <span class="rs-history-meta">{{ item.year || '年份未知' }} · {{ item.feed_name || '榜单订阅' }}</span>
              <span class="rs-history-time">{{ compactDate(item.subscribed_at) }}</span>
            </button>
          </div>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'

const darkTheme = ref(false)
let themeObserver

function syncDarkTheme() {
  const nodes = [document.documentElement, document.body].filter(Boolean)
  const classes = nodes.map(node => String(node.className || '')).join(' ')
  const attrs = nodes.map(node => `${node.getAttribute('data-theme') || ''} ${node.getAttribute('data-color-scheme') || ''}`).join(' ')
  const bg = getComputedStyle(document.body).backgroundColor || ''
  const rgb = bg.match(/\d+/g)?.map(Number) || []
  const darkBackground = rgb.length >= 3 && (rgb[0] + rgb[1] + rgb[2]) < 300
  darkTheme.value = /dark|v-theme--dark/i.test(`${classes} ${attrs}`) || darkBackground
}

const props = defineProps({
  api: { type: [Object, Function], required: true },
  initialConfig: { type: Object, default: () => ({}) },
  appPage: { type: Boolean, default: false },
  show_switch: { type: Boolean, default: true },
})

const emit = defineEmits(['close', 'switch'])

const activeTab = ref('overview')
const activeSource = ref('all')
const searchQuery = ref('')
const loading = ref(false)
const loadedOnce = ref(false)
const busy = ref(false)
const subscribingKey = ref('')
const blockingKey = ref('')
const expandedFeeds = reactive({})
const collapsedSections = reactive({})
const showCalendarRuns = ref(false)
const overviewCollapsed = ref(false)
try {
  overviewCollapsed.value = window.localStorage?.getItem('rs_overview_collapsed') === '1'
} catch (e) {}

function toggleOverviewCollapsed() {
  overviewCollapsed.value = !overviewCollapsed.value
  try {
    window.localStorage?.setItem('rs_overview_collapsed', overviewCollapsed.value ? '1' : '0')
  } catch (e) {}
}

const toast = reactive({ text: '', type: 'info' })
let toastTimer = null
let pollTimer = null

const state = reactive({
  can_manage: true,
  refreshing: false,
  enabled: true,
  auto_subscribe: false,
  worker_configured: true,
  blacklist_count: 0,
  blacklist_hide_cards: false,
  last_time: '',
  stats: {
    enabled_feeds: 0,
    subscribed_count: 0,
    exists_count: 0,
    pending_count: 0,
    failed_count: 0,
  },
  sections: {
    movie: [],
    tv: [],
    bangumi: [],
  },
  pending_confirm: [],
  history: [],
  subscription_history: [],
})

const sourceFilters = [
  { key: 'all', label: '全部' },
  { key: 'tmdb', label: 'TMDB' },
  { key: 'douban', label: '豆瓣' },
  { key: 'mix', label: '混合' },
  { key: 'bangumi', label: 'Bangumi' },
]

const tabs = computed(() => [
  { key: 'overview', label: '总览', badge: 0 },
  { key: 'movie', label: '电影', badge: state.sections.movie.length },
  { key: 'tv', label: '剧集与动漫', badge: state.sections.tv.length },
  { key: 'bangumi', label: 'BangumiTV', badge: state.sections.bangumi.length },
  { key: 'pending', label: '待确认', badge: state.pending_confirm.length },
  { key: 'history', label: '订阅历史', badge: 0 },
])

function historyDate(value) {
  const match = String(value || '').match(/^(\d{4}-\d{2}-\d{2})/)
  return match ? match[1] : ''
}

function formatDay(date) {
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

const calendarDays = computed(() => {
  const now = new Date()
  const weekdays = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
  return Array.from({ length: 7 }, (_, index) => {
    const date = new Date(now)
    date.setHours(0, 0, 0, 0)
    date.setDate(now.getDate() - (6 - index))
    const key = formatDay(date)
    const entries = state.history.filter(run => historyDate(run.finished_at || run.started_at) === key)
    return {
      key,
      week: weekdays[date.getDay()],
      label: `${date.getMonth() + 1}/${date.getDate()}`,
      count: entries.length,
      newCount: entries.reduce((sum, run) => sum + Number(run.subscribed_count || 0), 0),
      existsCount: entries.reduce((sum, run) => sum + Number(run.exists_count || 0), 0),
      entries,
    }
  })
})

const selectedCalendarDay = ref('')
const selectedCalendarEntries = computed(() => {
  const fallback = calendarDays.value[calendarDays.value.length - 1]?.key || ''
  const key = selectedCalendarDay.value || fallback
  return state.history.filter(run => historyDate(run.finished_at || run.started_at) === key)
})
const selectedCalendarLabel = computed(() => {
  const fallback = calendarDays.value[calendarDays.value.length - 1]
  const day = calendarDays.value.find(item => item.key === (selectedCalendarDay.value || fallback?.key))
  return day ? `${day.week} ${day.label}` : '最近 7 天'
})
const selectedCalendarNewCount = computed(() => selectedCalendarEntries.value.reduce((sum, run) => sum + Number(run.subscribed_count || 0), 0))
const selectedCalendarExistsCount = computed(() => selectedCalendarEntries.value.reduce((sum, run) => sum + Number(run.exists_count || 0), 0))
const selectedCalendarFailedCount = computed(() => selectedCalendarEntries.value.reduce((sum, run) => sum + Number(run.failed_count || 0), 0))

const featuredItem = computed(() => {
  const recent = (state.subscription_history || []).find(it => it && it.poster_url)
  if (recent) return { ...recent, _isRecentSub: true }
  for (const key of ['movie', 'tv', 'bangumi']) {
    for (const feed of state.sections[key] || []) {
      const first = (feed.items || []).find(
        it => it && it.poster_url && !(state.blacklist_hide_cards && it.blacklisted_rule)
      )
      if (first) return { ...first, feed_name: feed.name, _isRecentSub: false }
    }
  }
  return null
})

function selectCalendarDay(key) {
  const current = selectedCalendarDay.value || calendarDays.value[calendarDays.value.length - 1]?.key || ''
  if (current === key) {
    showCalendarRuns.value = !showCalendarRuns.value
  } else {
    selectedCalendarDay.value = key
  }
}

function compactDate(value) {
  const text = String(value || '')
  return text.length >= 16 ? text.slice(5, 16) : text || '—'
}

function calendarRunLabel(run) {
  if (run?.feed_name || run?.source_name) return run.feed_name || run.source_name
  const feeds = Array.isArray(run?.feeds) ? run.feeds : []
  if (feeds.length === 1) return feeds[0]?.feed_name || '单榜刷新'
  if (feeds.length > 1) {
    const first = feeds[0]?.feed_name || '榜单'
    return `${first} 等 ${feeds.length} 榜`
  }
  const cnt = Number(run?.feed_count || 0)
  return cnt > 0 ? `刷新 ${cnt} 个榜单` : '榜单刷新'
}

function calendarRunTitle(run) {
  const feeds = Array.isArray(run?.feeds) ? run.feeds : []
  const names = feeds.map(f => f?.feed_name).filter(Boolean)
  return names.length ? names.join('、') : calendarRunLabel(run)
}

function showToast(text, type = 'info') {
  toast.text = text
  toast.type = type
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => {
    toast.text = ''
  }, 3200)
}

function unwrapData(res) {
  if (!res) return null
  if (res.data && typeof res.data === 'object' && 'sections' in res.data) return res.data
  if ('sections' in res) return res
  return res.data || res
}

async function fetchState(silent = false) {
  if (!silent) loading.value = true
  try {
    const res = await props.api.get('plugin/RankingSubscribe/state')
    const d = unwrapData(res)
    if (d && d.sections) {
      state.can_manage = d.can_manage !== false
      state.refreshing = !!d.refreshing
      state.enabled = !!d.enabled
      state.auto_subscribe = !!d.auto_subscribe
      state.worker_configured = !!d.worker_configured
      state.blacklist_count = Number(d.blacklist_count || 0)
      state.blacklist_hide_cards = !!d.blacklist_hide_cards
      state.last_time = d.last_time || ''
      Object.assign(state.stats, d.stats || {})
      state.sections.movie = d.sections.movie || []
      state.sections.tv = d.sections.tv || []
      state.sections.bangumi = d.sections.bangumi || []
      state.pending_confirm = d.pending_confirm || []
      state.history = d.history || []
      state.subscription_history = d.subscription_history || []
      loadedOnce.value = true
      if (state.refreshing) {
        startPolling()
      } else {
        stopPolling()
      }
    }
  } catch (e) {
    if (!silent) showToast('加载榜单状态失败，请稍后重试', 'error')
  } finally {
    if (!silent) loading.value = false
  }
}

function startPolling() {
  if (pollTimer) return
  pollTimer = setInterval(async () => {
    const wasRefreshing = state.refreshing
    await fetchState(true)
    if (wasRefreshing && !state.refreshing) {
      showToast('榜单刷新完成，已自动更新最新海报', 'success')
      stopPolling()
    }
  }, 1200)
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

async function triggerRefresh(action, payload = undefined) {
  busy.value = true
  try {
    const url =
      action === 'refresh_feed' && payload?.feed_id
        ? `plugin/RankingSubscribe/refresh_feed?feed_id=${encodeURIComponent(payload.feed_id)}`
        : action === 'refresh_section' && payload?.section
        ? `plugin/RankingSubscribe/refresh_section?section=${encodeURIComponent(payload.section)}`
        : `plugin/RankingSubscribe/${action}`
    await props.api.post(url, payload || {})
    state.refreshing = true
    showToast('已在后台开始刷新，完成后将自动更新画面…', 'info')
    startPolling()
  } catch (e) {
    showToast('触发刷新失败，请检查网络连接', 'error')
  } finally {
    busy.value = false
  }
}

async function subscribeCard(item) {
  const key = itemKey(item)
  subscribingKey.value = key
  try {
    const res = await props.api.post('plugin/RankingSubscribe/subscribe_item', {
      primary_key: item.primary_key || '',
      title: item.title,
      original_title: item.original_title || '',
      year: item.year || '',
      media_type: item.media_type || 'movie',
      source: item.source || 'tmdb',
      tmdb_id: item.tmdb_id || '',
      imdb_id: item.imdb_id || '',
      douban_id: item.douban_id || '',
      bangumi_id: item.bangumi_id || '',
      season: item.season || null,
      poster_url: item.poster_url || '',
    })
    const status = res?.status || res?.data?.status || 'subscribed'
    item.status = status
    if (status === 'subscribed' || status === 'exists') {
      item.release_gate = ''
      item.blacklisted_rule = ''
    }
    showToast(`已订阅《${item.title}》`, 'success')
  } catch (e) {
    showToast(`订阅《${item.title}》失败，可点「详情」手动订阅`, 'error')
  } finally {
    subscribingKey.value = ''
  }
}

async function toggleBlacklistCard(item) {
  const key = itemKey(item)
  blockingKey.value = key
  const removing = !!item.blacklisted_rule
  try {
    const endpoint = removing
      ? 'plugin/RankingSubscribe/blacklist_remove'
      : 'plugin/RankingSubscribe/blacklist_add'
    const res = await props.api.post(endpoint, {
      rule: removing ? item.blacklisted_rule : '',
      blacklisted_rule: item.blacklisted_rule || '',
      title: item.title,
      original_title: item.original_title || '',
      year: item.year || '',
      media_type: item.media_type || 'movie',
      tmdb_id: item.tmdb_id || '',
      imdb_id: item.imdb_id || '',
      douban_id: item.douban_id || '',
      bangumi_id: item.bangumi_id || '',
    })
    const payload = res?.data || res || {}
    if (removing) {
      item.blacklisted_rule = ''
      if (item.status === 'filtered') {
        item.status = 'skipped'
        item.reason = '已移出黑名单'
      }
      showToast(`已取消屏蔽《${item.title}》`, 'success')
    } else {
      const rule = payload.rule || item.title
      item.blacklisted_rule = rule
      if (item.status !== 'exists' && item.status !== 'subscribed') {
        item.status = 'filtered'
        item.reason = `命中黑名单：${rule}`
      }
      showToast(`已将《${item.title}》加入黑名单`, 'info')
    }
    if (payload.blacklist_count !== undefined) {
      state.blacklist_count = Number(payload.blacklist_count || 0)
    }
  } catch (e) {
    showToast(removing ? `取消屏蔽《${item.title}》失败` : `屏蔽《${item.title}》失败`, 'error')
  } finally {
    blockingKey.value = ''
  }
}

async function handlePending(action, pk) {
  try {
    await props.api.post(`plugin/RankingSubscribe/${action}?primary_key=${encodeURIComponent(pk)}`, {
      primary_key: pk,
    })
    showToast(action === 'confirm_pending' ? '已确认并添加订阅' : '已忽略该条目', 'success')
    await fetchState(true)
  } catch (e) {
    showToast('操作失败，请稍后重试', 'error')
  }
}

async function clearHistory() {
  try {
    await props.api.post('plugin/RankingSubscribe/clear_history', {})
    state.history = []
    state.subscription_history = []
    showToast('刷新记录已清空', 'success')
  } catch (e) {
    showToast('清空失败', 'error')
  }
}

function openDetail(item) {
  const href = item.mp_href || ''
  if (!href) return
  if (href.startsWith('http')) {
    window.open(href, '_blank', 'noopener,noreferrer')
    return
  }
  let hash = href.startsWith('#') ? href : `#${href}`
  // 兼容旧缓存中的 mediaid=tmdb:123 格式，统一转换为 MoviePilot V3 路由。
  const legacy = hash.match(/([?&])mediaid=(tmdb|douban|bangumi):([^&]+)/i)
  if (legacy) {
    const source = { tmdb: 'themoviedb', douban: 'douban', bangumi: 'bangumi' }[legacy[2].toLowerCase()]
    hash = hash.replace(legacy[0], `${legacy[1]}media_source=${source}&media_id=${legacy[3]}`)
  }
  // 弹窗模式下正常关闭弹窗再跳转，彻底避免隐藏 overlay 导致的中间白线与滚动锁残留；
  // 左侧导航全页模式（appPage=true）直接跳转，点浏览器返回即可直达本全页。
  if (!props.appPage) {
    emit('close')
  }
  if (window.location.hash === hash) {
    window.dispatchEvent(new HashChangeEvent('hashchange'))
  } else {
    window.location.hash = hash
  }
}

function toggleExpand(id) {
  expandedFeeds[id] = !expandedFeeds[id]
}

function toggleSection(key) {
  collapsedSections[key] = !collapsedSections[key]
}

function filterFeedItems(items) {
  const q = searchQuery.value.toLowerCase()
  return (items || []).filter(it => {
    if (state.blacklist_hide_cards && it.blacklisted_rule) return false
    if (!q) return true
    const hay = `${it.title || ''} ${it.original_title || ''} ${it.year || ''}`.toLowerCase()
    return hay.includes(q)
  })
}

const visibleSections = computed(() => {
  const defs = [
    { key: 'movie', title: '电影榜单' },
    { key: 'tv', title: '剧集、动漫与综艺' },
    { key: 'bangumi', title: 'BangumiTV' },
  ]
  const chosen = activeTab.value === 'overview' ? defs : defs.filter(d => d.key === activeTab.value)
  return chosen.map(d => {
    const rawFeeds = state.sections[d.key] || []
    const feeds = rawFeeds
      .filter(f => activeSource.value === 'all' || f.source === activeSource.value)
      .map(f => ({ ...f, filteredItems: filterFeedItems(f.items) }))
    return { ...d, feeds }
  })
})

function sourceLabel(src) {
  return { tmdb: 'TMDB', douban: '豆瓣', mix: 'TMDB+豆瓣', bangumi: 'BangumiTV', custom: '自定义' }[src] || src
}

function itemKey(it) {
  return it.primary_key || `${it.title}-${it.year}`
}

function itemScore(it) {
  const v = it.tmdb_rating || it.douban_rating || it.bangumi_rating || it.rating
  return v ? Number(v).toFixed(1) : ''
}

function statusBadge(it) {
  if (it.status === 'exists') return '已入库'
  if (it.status === 'subscribed') return '已订阅'
  if (it.blacklisted_rule) {
    return '已屏蔽'
  }
  if (it.status === 'skipped' && it.release_gate === 'waiting') {
    return '待出源'
  }
  return {
    pending_confirm: '待确认',
    failed: '识别失败',
  }[it.status] || ''
}

function statusBadgeClass(it) {
  if (it.status === 'exists' || it.status === 'subscribed') {
    return `rs-status--${it.status}`
  }
  if (it.blacklisted_rule) {
    return 'rs-status--blocked'
  }
  if (it.status === 'skipped' && it.release_gate === 'waiting') {
    return 'rs-status--waiting'
  }
  return `rs-status--${it.status}`
}

function formatShortReleaseDate(isoStr) {
  const m = String(isoStr || '').match(/^(\d{4})-(\d{2})-(\d{2})/)
  if (!m) return ''
  const curYear = String(new Date().getFullYear())
  return m[1] === curYear ? `${m[2]}-${m[3]}` : `${m[1].slice(2)}-${m[2]}-${m[3]}`
}

function isoDateOffset(days) {
  const d = new Date()
  d.setHours(0, 0, 0, 0)
  d.setDate(d.getDate() + days)
  return formatDay(d)
}

function movieReleaseHint(it) {
  if (it.media_type !== 'movie') return ''
  const todayIso = isoDateOffset(0)
  const cutoffRecent = isoDateOffset(-180)
  const cutoffTheater = isoDateOffset(-60)

  if (it.home_release_date && it.home_release_date >= cutoffRecent) {
    const label = it.home_release_type === 'physical' ? '蓝光' : '数字'
    const shortDt = formatShortReleaseDate(it.home_release_date)
    if (shortDt) return `${label} ${shortDt}`
  }
  if (it.release_gate === 'waiting') {
    return it.theatrical_release_date ? '院线中' : '待出源'
  }
  if (it.theatrical_release_date) {
    if (it.theatrical_release_date > todayIso) {
      const shortDt = formatShortReleaseDate(it.theatrical_release_date)
      if (shortDt) return `院线 ${shortDt}`
    } else if (it.theatrical_release_date >= cutoffTheater && !it.home_release_date) {
      return '院线中'
    }
  }
  return ''
}

function itemSubTooltip(it) {
  const lines = []
  if (it.blacklisted_rule) lines.push(it.reason || `命中黑名单：${it.blacklisted_rule}`)
  if (it.digital_release_date) lines.push(`数字发行：${it.digital_release_date}`)
  if (it.physical_release_date) lines.push(`实体蓝光：${it.physical_release_date}`)
  if (it.theatrical_release_date) lines.push(`院线上映：${it.theatrical_release_date}`)
  if (it.release_gate === 'waiting' && it.reason) lines.push(it.reason)
  return lines.join(' · ') || itemMeta(it)
}

function itemMeta(it) {
  const parts = []
  if (it.year) parts.push(it.year)
  if (it.media_type === 'tv' && it.season) {
    parts.push(`S${String(it.season).padStart(2, '0')}`)
  } else {
    const relHint = movieReleaseHint(it)
    parts.push(relHint || sourceLabel(it.source))
  }
  return parts.join(' · ')
}

onMounted(() => {
  syncDarkTheme()
  themeObserver = new MutationObserver(syncDarkTheme)
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['class', 'data-theme', 'data-color-scheme'] })
  themeObserver.observe(document.body, { attributes: true, attributeFilter: ['class', 'data-theme', 'data-color-scheme'] })
  fetchState(false)
})

onBeforeUnmount(() => {
  themeObserver?.disconnect()
  stopPolling()
  clearTimeout(toastTimer)
})
</script>

<style>
.rs-root {
  --rs-bg: rgb(var(--v-theme-surface, 255, 255, 255));
  --rs-fg: rgb(var(--v-theme-on-surface, 24, 24, 27));
  --rs-muted: rgba(var(--v-theme-on-surface, 24, 24, 27), 0.6);
  --rs-border: rgba(var(--v-theme-on-surface, 24, 24, 27), 0.1);
  --rs-soft: rgba(var(--v-theme-on-surface, 24, 24, 27), 0.045);
  --rs-primary: rgb(var(--v-theme-primary, 99, 102, 241));
  --rs-purple: #7e57c2;
  background: var(--rs-bg);
  color: var(--rs-fg);
  padding: 18px 22px 26px;
  min-height: 460px;
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
}

.rs-root--full {
  max-width: 1520px;
  margin: 0 auto;
  padding: 20px 26px 40px;
  background: transparent;
}

.rs-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--rs-border);
}

.rs-title-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.rs-logo-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--rs-primary);
  box-shadow: 0 0 0 4px rgba(99, 102, 241, 0.16);
}

.rs-logo-dot.is-spinning {
  animation: rs-pulse 1s ease-in-out infinite;
}

@keyframes rs-pulse {
  0%, 100% { transform: scale(1); opacity: 1; }
  50% { transform: scale(1.35); opacity: 0.5; }
}

.rs-title {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  letter-spacing: 0.2px;
}

.rs-live-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 9px;
  border-radius: 999px;
  background: rgba(99, 102, 241, 0.14);
  color: var(--rs-primary);
}

.rs-mode-badge {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--rs-soft);
  color: var(--rs-muted);
}

.rs-mode-badge--on {
  background: rgba(16, 185, 129, 0.14);
  color: #10b981;
}

.rs-meta-line {
  margin-top: 4px;
  font-size: 12px;
  color: var(--rs-muted);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.rs-sep { opacity: 0.4; }
.rs-text-ok { color: #10b981; }
.rs-text-purple { color: var(--rs-purple); }
.rs-text-err { color: #ef4444; }

.rs-header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.rs-btn {
  border: 1px solid transparent;
  border-radius: 9px;
  padding: 6px 14px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.18s ease;
  background: var(--rs-soft);
  color: var(--rs-fg);
}

.rs-btn:disabled { opacity: 0.55; cursor: not-allowed; }
.rs-btn--sm { padding: 4px 10px; font-size: 12px; }
.rs-btn--primary { background: var(--rs-primary); color: #fff; }
.rs-btn--primary:hover:not(:disabled) { filter: brightness(1.08); }
.rs-btn--warn { background: rgba(245, 158, 11, 0.15); color: #d97706; }
.rs-btn--ghost { background: transparent; border-color: var(--rs-border); color: var(--rs-fg); }
.rs-btn--ghost:hover:not(:disabled) { background: var(--rs-soft); }
.rs-btn--icon { width: 32px; height: 32px; padding: 0; border-radius: 50%; background: transparent; color: var(--rs-muted); }
.rs-btn--icon:hover { background: var(--rs-soft); color: var(--rs-fg); }

/* 导航栏 */
.rs-nav-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 14px 0 18px;
}

.rs-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  background: var(--rs-soft);
  padding: 4px;
  border-radius: 11px;
}

.rs-tab {
  border: none;
  background: transparent;
  color: var(--rs-muted);
  font-size: 13px;
  font-weight: 600;
  padding: 6px 13px;
  border-radius: 8px;
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 6px;
  transition: all 0.18s ease;
}

.rs-tab:hover { color: var(--rs-fg); }
.rs-tab.is-active {
  background: var(--rs-bg);
  color: var(--rs-fg);
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}
.rs-tab.is-active.is-purple { color: var(--rs-purple); }

.rs-tab-badge {
  font-size: 11px;
  padding: 0 6px;
  border-radius: 999px;
  background: var(--rs-soft);
  color: var(--rs-muted);
}

.rs-filters {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.rs-source-pills {
  display: flex;
  gap: 4px;
}

.rs-pill {
  --pill-c: var(--rs-primary);
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border: 1px solid var(--rs-border);
  background: transparent;
  color: var(--rs-muted);
  font-size: 12px;
  font-weight: 600;
  padding: 4px 10px;
  border-radius: 999px;
  cursor: pointer;
  transition: all 0.16s ease;
}
.rs-pill--tmdb { --pill-c: #2563eb; }
.rs-pill--douban { --pill-c: #059669; }
.rs-pill--mix { --pill-c: #7c3aed; }
.rs-pill--bangumi { --pill-c: #7e57c2; }
.rs-pill-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--pill-c);
  opacity: 0.85;
}
.rs-pill:hover { color: var(--rs-fg); border-color: color-mix(in srgb, var(--pill-c) 38%, var(--rs-border)); }
.rs-pill.is-active {
  background: var(--pill-c);
  border-color: var(--pill-c);
  color: #fff;
}
.rs-pill.is-active .rs-pill-dot { background: #fff; opacity: 1; }
.rs-btn--compact { padding: 6px 11px; font-size: 12px; }

.rs-search {
  border: 1px solid var(--rs-border);
  background: var(--rs-soft);
  color: var(--rs-fg);
  border-radius: 999px;
  padding: 5px 13px;
  font-size: 12px;
  width: 170px;
  outline: none;
  transition: border-color 0.16s ease, width 0.2s ease;
}

.rs-search:focus {
  border-color: var(--rs-primary);
  width: 210px;
}

.rs-toast {
  margin-bottom: 14px;
  padding: 9px 14px;
  border-radius: 10px;
  font-size: 13px;
  font-weight: 500;
}
.rs-toast--info { background: rgba(99, 102, 241, 0.12); color: var(--rs-primary); }
.rs-toast--success { background: rgba(16, 185, 129, 0.14); color: #059669; }
.rs-toast--error { background: rgba(239, 68, 68, 0.14); color: #dc2626; }

.rs-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  border-radius: 10px;
  background: rgba(245, 158, 11, 0.12);
  color: #b45309;
  font-size: 13px;
  margin-bottom: 16px;
}

.rs-loading {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 64px 0;
  gap: 12px;
  color: var(--rs-muted);
}

.rs-spinner {
  width: 28px;
  height: 28px;
  border: 3px solid var(--rs-border);
  border-top-color: var(--rs-primary);
  border-radius: 50%;
  animation: rs-spin 0.8s linear infinite;
}

@keyframes rs-spin {
  to { transform: rotate(360deg); }
}

/* 首页仪表盘：电影氛围焦点卡 + 极简 7 天点阵日历 + 最近订阅 */
.rs-dashboard {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(270px, 0.72fr);
  gap: 12px;
  margin-bottom: 14px;
}
.rs-dashboard-card {
  min-width: 0;
  border: 1px solid var(--rs-border);
  border-radius: 15px;
  background: var(--rs-panel, rgba(255, 255, 255, 0.82));
  padding: 13px 15px;
}
.rs-hero-card {
  position: relative;
  overflow: hidden;
  padding: 0;
  display: flex;
  flex-direction: column;
}
.rs-hero-backdrop {
  position: absolute;
  inset: -24px;
  background-size: cover;
  background-position: center 22%;
  filter: blur(26px) saturate(1.25);
  opacity: 0.22;
  transform: scale(1.06);
  pointer-events: none;
}
.rs-hero-scrim {
  position: absolute;
  inset: 0;
  background: linear-gradient(105deg, rgba(255, 255, 255, 0.88) 0%, rgba(255, 255, 255, 0.72) 55%, rgba(255, 255, 255, 0.86) 100%);
  pointer-events: none;
}
.rs-hero-body {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px 12px;
  height: 100%;
  box-sizing: border-box;
}
.rs-hero-spotlight {
  display: flex;
  align-items: center;
  gap: 13px;
  cursor: pointer;
}
.rs-hero-poster {
  width: 56px;
  height: 82px;
  flex: 0 0 56px;
  border-radius: 9px;
  object-fit: cover;
  box-shadow: 0 6px 16px rgba(15, 23, 42, 0.20);
  transition: transform 0.2s ease;
}
.rs-hero-spotlight:hover .rs-hero-poster { transform: scale(1.04); }
.rs-hero-info { min-width: 0; flex: 1; display: flex; flex-direction: column; gap: 5px; }
.rs-hero-eyebrow { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.rs-hero-tag {
  font-size: 10px;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--rs-primary) 14%, var(--rs-bg));
  color: var(--rs-primary);
}
.rs-hero-rating { font-size: 11px; font-weight: 700; color: #d97706; }
.rs-hero-year { font-size: 11px; color: var(--rs-muted); }
.rs-hero-title {
  font-size: 16px;
  font-weight: 750;
  line-height: 1.25;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.rs-hero-meta {
  font-size: 12px;
  color: var(--rs-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.rs-hero-cta {
  flex: 0 0 auto;
  border: 1px solid var(--rs-border);
  background: rgba(255, 255, 255, 0.82);
  color: var(--rs-fg);
  font-size: 12px;
  font-weight: 650;
  padding: 6px 12px;
  border-radius: 999px;
  cursor: pointer;
  backdrop-filter: blur(6px);
  transition: all 0.16s ease;
}
.rs-hero-cta:hover {
  border-color: var(--rs-primary);
  color: var(--rs-primary);
  background: #fff;
}
.rs-hero-empty { display: flex; flex-direction: column; gap: 4px; padding: 14px 0; }
.rs-hero-empty strong { font-size: 15px; }
.rs-hero-empty span { font-size: 12px; color: var(--rs-muted); }

/* 底部极简 7 天点阵日历 */
.rs-mini-cal {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 10px;
  border-top: 1px solid var(--rs-border);
}
.rs-mini-days { display: flex; align-items: center; gap: 4px; }
.rs-mini-day {
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  min-width: 44px;
  padding: 4px 6px;
  border-radius: 8px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--rs-muted);
  cursor: pointer;
  transition: all 0.15s ease;
}
.rs-mini-day:hover { background: var(--rs-soft); color: var(--rs-fg); }
.rs-mini-day.is-active {
  background: rgba(255, 255, 255, 0.88);
  border-color: color-mix(in srgb, var(--rs-primary) 42%, var(--rs-border));
  color: var(--rs-fg);
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.06);
}
.rs-mini-date { font-size: 11px; font-weight: 600; line-height: 1; }
.rs-mini-dot { width: 6px; height: 6px; border-radius: 50%; background: rgba(148, 163, 184, 0.35); }
.rs-mini-day.has-new .rs-mini-dot { background: #10b981; box-shadow: 0 0 0 2px rgba(16, 185, 129, 0.22); }
.rs-mini-day.has-exists .rs-mini-dot { background: #3b82f6; box-shadow: 0 0 0 2px rgba(59, 130, 246, 0.18); }

.rs-mini-summary { display: flex; align-items: center; gap: 8px; margin-left: auto; }
.rs-mini-stat { font-size: 11px; color: var(--rs-muted); white-space: nowrap; }
.rs-calendar-runs-toggle { font-size: 11px; }
.rs-calendar-runs { margin-top: 2px; padding-top: 8px; border-top: 1px solid var(--rs-border); }
.rs-calendar-run { display: grid; grid-template-columns: 62px minmax(0, 1fr) auto; align-items: center; gap: 8px; padding: 5px 0; border-bottom: 1px solid var(--rs-border); font-size: 11px; }
.rs-calendar-run:last-child { border-bottom: 0; }
.rs-calendar-run-time, .rs-calendar-run-source { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--rs-muted); }
.rs-calendar-run-source { color: inherit; font-weight: 650; }
.rs-calendar-run-counts { white-space: nowrap; color: var(--rs-muted); }
.rs-calendar-run-counts b { color: #059669; }
.rs-calendar-run-counts em { color: #dc2626; font-style: normal; }
.rs-calendar-runs-empty { padding: 6px 0 2px; color: var(--rs-muted); font-size: 11px; }

.rs-dashboard-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; }
.rs-dashboard-title { font-size: 14px; font-weight: 800; }
.rs-dashboard-sub { color: var(--rs-muted); font-size: 11px; }
.rs-subscribe-card { display: flex; flex-direction: column; }
.rs-subscription-list { margin-top: 6px; }
.rs-subscription-row { display: flex; align-items: center; gap: 8px; padding: 4px 4px; border-bottom: 1px solid var(--rs-border); border-radius: 6px; transition: background 0.15s ease; }
.rs-subscription-row.is-clickable { cursor: pointer; }
.rs-subscription-row.is-clickable:hover { background: var(--rs-soft); }
.rs-subscription-row:last-child { border-bottom: 0; }
.rs-subscription-poster { width: 24px; height: 34px; flex: 0 0 24px; border-radius: 4px; object-fit: cover; background: var(--rs-soft); }
.rs-subscription-main { min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.rs-subscription-main strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; }
.rs-subscription-main span { color: var(--rs-muted); font-size: 10px; }
.rs-dashboard-empty { margin-top: 12px; color: var(--rs-muted); font-size: 12px; }

/* 分区 */
.rs-section {
  margin-bottom: 18px;
  padding: 14px 16px 8px;
  border: 1px solid var(--rs-border);
  border-radius: 16px;
  background: var(--rs-soft);
}

.rs-section--bangumi {
  background: rgba(126, 87, 194, 0.055);
  border-color: rgba(126, 87, 194, 0.18);
}

.rs-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
  cursor: pointer;
}
.rs-section-toggle { border: 0; background: transparent; color: var(--rs-primary); font-size: 12px; cursor: pointer; padding: 5px 8px; }
.rs-section-actions { display: flex; align-items: center; gap: 8px; margin-left: auto; }

.rs-section-title-wrap {
  display: flex;
  align-items: center;
  gap: 9px;
}

.rs-accent-bar {
  width: 4px;
  height: 18px;
  border-radius: 2px;
}
.rs-accent--movie { background: #2563eb; }
.rs-accent--tv { background: #0d9488; }
.rs-accent--bangumi { background: #7e57c2; }

.rs-section-title {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
}

.rs-section--bangumi .rs-section-title {
  color: var(--rs-purple);
}

.rs-section-count {
  font-size: 12px;
  color: var(--rs-muted);
}

/* 单榜行 */
.rs-feed {
  margin-bottom: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--rs-border);
}

.rs-feed:first-of-type { border-top: 0; padding-top: 0; }

.rs-feed-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
  gap: 8px;
}

.rs-feed-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.rs-feed-name {
  font-size: 14px;
  font-weight: 700;
}

.rs-src-tag {
  font-size: 11px;
  font-weight: 600;
  padding: 1px 7px;
  border-radius: 6px;
}
.rs-src--tmdb { background: rgba(37, 99, 235, 0.12); color: #2563eb; }
.rs-src--douban { background: rgba(22, 163, 74, 0.12); color: #16a34a; }
.rs-src--mix { background: rgba(13, 148, 136, 0.12); color: #0d9488; }
.rs-src--bangumi { background: rgba(126, 87, 194, 0.14); color: #7e57c2; }
.rs-src--custom { background: var(--rs-soft); color: var(--rs-muted); }

.rs-feed-sub {
  font-size: 12px;
  color: var(--rs-muted);
}

.rs-feed-ops {
  display: flex;
  align-items: center;
  gap: 10px;
}

.rs-link-btn {
  border: none;
  background: transparent;
  color: var(--rs-primary);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  padding: 2px 4px;
}
.rs-link-btn:hover { text-decoration: underline; }
.rs-link-btn:disabled { opacity: 0.45; cursor: not-allowed; }

.rs-feed-err {
  font-size: 12px;
  color: #dc2626;
  background: rgba(239, 68, 68, 0.1);
  padding: 7px 12px;
  border-radius: 8px;
  margin-bottom: 10px;
}

.rs-feed-empty, .rs-empty {
  font-size: 13px;
  color: var(--rs-muted);
  padding: 18px 0;
}

/* 10 列海报墙（默认完整显示 10 张不截断） */
.rs-rail-wrap {
  position: relative;
}

.rs-rail {
  display: grid;
  grid-template-columns: repeat(10, minmax(0, 1fr));
  gap: 10px;
  padding: 4px 0 6px;
}

.rs-grid {
  display: grid;
  grid-template-columns: repeat(10, minmax(0, 1fr));
  gap: 12px 10px;
  padding: 4px 0 8px;
}

/* 海报卡片 */
.rs-card {
  width: 100%;
  min-width: 0;
  transition: transform 0.22s ease;
}

.rs-card:hover {
  transform: translateY(-4px);
}

.rs-poster-box {
  position: relative;
  width: 100%;
  aspect-ratio: 2 / 3;
  border-radius: 12px;
  overflow: hidden;
  background: #1e293b;
  box-shadow: 0 6px 16px rgba(15, 23, 42, 0.14);
  cursor: pointer;
}

.rs-poster-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  transition: transform 0.35s ease;
}

.rs-card:hover .rs-poster-img {
  transform: scale(1.06);
}

.rs-poster-fallback {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 12px;
  text-align: center;
  font-size: 12px;
  color: rgba(255, 255, 255, 0.72);
  background: linear-gradient(145deg, #1e293b, #334155);
}

.rs-rank {
  position: absolute;
  top: 6px;
  left: 6px;
  z-index: 2;
  font-size: 10px;
  font-weight: 700;
  padding: 1px 5px;
  border-radius: 5px;
  background: rgba(15, 23, 42, 0.68);
  color: rgba(255, 255, 255, 0.88);
  backdrop-filter: blur(4px);
}

.rs-rank--top {
  background: linear-gradient(135deg, #f59e0b, #d97706);
  color: #fff;
}

.rs-score {
  position: absolute;
  top: 6px;
  right: 6px;
  z-index: 2;
  font-size: 10px;
  font-weight: 700;
  padding: 1px 5px;
  border-radius: 5px;
  background: rgba(15, 23, 42, 0.72);
  color: #ffd54f;
  backdrop-filter: blur(4px);
  transition: opacity 0.18s ease;
}

.rs-card:has(.rs-block-btn):hover .rs-score {
  opacity: 0;
}

.rs-block-btn {
  position: absolute;
  top: 6px;
  right: 6px;
  z-index: 4;
  border: 1px solid rgba(255, 255, 255, 0.22);
  border-radius: 6px;
  padding: 2px 6px;
  font-size: 10px;
  font-weight: 700;
  line-height: 1.3;
  background: rgba(15, 23, 42, 0.84);
  color: rgba(255, 255, 255, 0.92);
  backdrop-filter: blur(6px);
  cursor: pointer;
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.18s ease, background 0.15s ease, border-color 0.15s ease;
}

.rs-card:hover .rs-block-btn,
.rs-block-btn:focus-visible {
  opacity: 1;
  pointer-events: auto;
}

.rs-block-btn:hover {
  background: rgba(220, 38, 38, 0.92);
  border-color: rgba(248, 113, 113, 0.7);
  color: #fff;
}

.rs-block-btn.is-blocked {
  background: rgba(15, 23, 42, 0.88);
  border-color: rgba(148, 163, 184, 0.55);
}

.rs-block-btn.is-blocked:hover {
  background: rgba(16, 185, 129, 0.92);
  border-color: rgba(110, 231, 183, 0.75);
}

.rs-block-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.rs-badges {
  position: absolute;
  left: 7px;
  bottom: 7px;
  right: 7px;
  z-index: 2;
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
  transition: opacity 0.2s ease;
}

.rs-card:hover .rs-badges {
  opacity: 0;
}

.rs-status-chip {
  font-size: 10px;
  font-weight: 700;
  padding: 2px 6px;
  border-radius: 5px;
  color: #fff;
}
.rs-status--subscribed { background: #10b981; }
.rs-status--exists { background: #3b82f6; }
.rs-status--waiting { background: #d97706; }
.rs-status--blocked { background: #64748b; }
.rs-status--pending_confirm { background: #7e57c2; }
.rs-status--failed { background: #ef4444; }
.rs-status--multi { background: #0d9488; }

.rs-hover-overlay {
  position: absolute;
  inset: auto 0 0 0;
  z-index: 3;
  padding: 28px 8px 8px;
  background: linear-gradient(to top, rgba(15, 23, 42, 0.92), rgba(15, 23, 42, 0.4) 65%, transparent);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  opacity: 0;
  transition: opacity 0.2s ease;
}

.rs-card:hover .rs-hover-overlay {
  opacity: 1;
}

.rs-ov-btn {
  flex: 1;
  border: none;
  border-radius: 7px;
  padding: 5px 6px;
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
  transition: filter 0.15s ease;
}

.rs-ov-btn:hover { filter: brightness(1.1); }
.rs-ov-btn--detail { background: rgba(255, 255, 255, 0.2); color: #fff; backdrop-filter: blur(4px); }
.rs-ov-btn--sub { background: var(--rs-primary); color: #fff; }
.rs-ov-btn:disabled { opacity: 0.6; cursor: not-allowed; }
.rs-ov-done { flex: 1; text-align: center; font-size: 11px; font-weight: 700; color: #34d399; }

.rs-card-info {
  padding: 8px 2px 0;
  cursor: pointer;
}

.rs-card-title {
  font-size: 13px;
  font-weight: 700;
  line-height: 1.32;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.rs-card-sub {
  margin-top: 3px;
  font-size: 11px;
  color: var(--rs-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 待确认与历史 */
.rs-panel {
  border: 1px solid var(--rs-border);
  border-radius: 14px;
  padding: 16px 18px;
}

.rs-pending-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.rs-pending-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--rs-soft);
}

.rs-pending-title { font-size: 14px; font-weight: 700; }
.rs-pending-year { font-weight: 400; color: var(--rs-muted); margin-left: 4px; }
.rs-pending-sub { font-size: 12px; color: var(--rs-muted); margin-top: 2px; }
.rs-pending-ops { display: flex; gap: 8px; flex-shrink: 0; }

.rs-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.rs-table th, .rs-table td {
  text-align: left;
  padding: 9px 10px;
  border-bottom: 1px solid var(--rs-border);
}

.rs-table th {
  font-size: 12px;
  color: var(--rs-muted);
  font-weight: 600;
}
.rs-history-list { display: grid; grid-template-columns: repeat(8, minmax(0, 1fr)); gap: 16px 12px; }
.rs-history-item { min-width: 0; display: flex; flex-direction: column; align-items: stretch; gap: 5px; padding: 0; border: 1px solid transparent; border-radius: 10px; background: var(--rs-soft); color: inherit; text-align: left; cursor: pointer; overflow: hidden; transition: transform .15s ease, border-color .15s ease; }
.rs-history-item:hover { border-color: var(--rs-primary); background: rgba(124, 104, 238, 0.08); }
.rs-history-item:hover { transform: translateY(-2px); }
.rs-history-poster-wrap { position: relative; aspect-ratio: 2 / 3; overflow: hidden; background: var(--rs-soft); }
.rs-history-poster { width: 100%; height: 100%; display: block; object-fit: cover; background: #e5e7eb; }
.rs-history-poster--empty { display: flex; align-items: center; justify-content: center; color: var(--rs-muted); font-size: 10px; text-align: center; }
.rs-history-status { position: absolute; left: 7px; bottom: 7px; padding: 3px 7px; border-radius: 999px; color: #fff; background: #10b981; font-size: 10px; white-space: nowrap; }
.rs-history-title, .rs-history-meta, .rs-history-time { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; padding: 0 9px; }
.rs-history-title { font-size: 12px; }
.rs-history-meta, .rs-history-time { color: var(--rs-muted); font-size: 10px; }
.rs-history-time { padding-bottom: 9px; }

@media (max-width: 1100px) {
  .rs-history-list { grid-template-columns: repeat(6, minmax(0, 1fr)); }
  .rs-rail { grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px 10px; }
  .rs-grid { grid-template-columns: repeat(5, minmax(0, 1fr)); }
}

@media (max-width: 900px) {
  .rs-history-list { grid-template-columns: repeat(5, minmax(0, 1fr)); }
  .rs-dashboard { grid-template-columns: 1fr; }
  .rs-rail { grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px 10px; }
  .rs-grid { grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px 10px; }
  .rs-section { padding: 12px 12px 6px; }
}

@media (max-width: 620px) {
  .rs-history-list { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px 9px; }
  .rs-rail { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px 9px; }
  .rs-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px 9px; }
  .rs-header-actions { width: 100%; }
  .rs-header-actions .rs-btn--primary { flex: 1; }
  .rs-tabs { width: 100%; overflow-x: auto; flex-wrap: nowrap; }
  .rs-tab { white-space: nowrap; }
}

/* MoviePilot 深色主题适配。面板、日历和历史卡片跟随主题，海报与状态色保持不变。 */
html.v-theme--dark .rs-root,
html[data-color-scheme="dark"] .rs-root,
html[data-theme="dark"] .rs-root,
body.dark .rs-root {
  --rs-bg: #151922;
  --rs-fg: #eef2f7;
  --rs-muted: #9aa5b5;
  --rs-border: rgba(226, 232, 240, .14);
  --rs-soft: rgba(148, 163, 184, .10);
  --rs-panel: #1b2230;
  color-scheme: dark;
}
html.v-theme--dark .rs-dashboard-card,
html[data-color-scheme="dark"] .rs-dashboard-card,
html[data-theme="dark"] .rs-dashboard-card,
body.dark .rs-dashboard-card { background: #1b2230; border-color: rgba(226, 232, 240, .14); }
body.v-theme--dark .rs-dashboard-card,
.v-theme--dark .rs-dashboard-card,
body.theme--dark .rs-dashboard-card,
.theme--dark .rs-dashboard-card { background: #1b2230; border-color: rgba(226, 232, 240, .14); }
html.v-theme--dark .rs-calendar-day,
html[data-color-scheme="dark"] .rs-calendar-day,
html[data-theme="dark"] .rs-calendar-day,
body.dark .rs-calendar-day { background: #202735; border-color: rgba(226, 232, 240, .14); }
html.v-theme--dark .rs-calendar-day:hover,
html.v-theme--dark .rs-calendar-day.is-active,
html[data-color-scheme="dark"] .rs-calendar-day:hover,
html[data-color-scheme="dark"] .rs-calendar-day.is-active,
html[data-theme="dark"] .rs-calendar-day:hover,
html[data-theme="dark"] .rs-calendar-day.is-active,
body.dark .rs-calendar-day:hover,
body.dark .rs-calendar-day.is-active { background: rgba(124, 104, 238, .22); }
html.v-theme--dark .rs-section,
html[data-color-scheme="dark"] .rs-section,
html[data-theme="dark"] .rs-section,
body.dark .rs-section { background: rgba(148, 163, 184, .075); border-color: rgba(226, 232, 240, .14); }
html.v-theme--dark .rs-section--bangumi,
html[data-color-scheme="dark"] .rs-section--bangumi,
html[data-theme="dark"] .rs-section--bangumi,
body.dark .rs-section--bangumi { background: rgba(126, 87, 194, .14); border-color: rgba(167, 139, 250, .26); }
html.v-theme--dark .rs-subscription-row,
html.v-theme--dark .rs-run-row,
html[data-color-scheme="dark"] .rs-subscription-row,
html[data-color-scheme="dark"] .rs-run-row,
html[data-theme="dark"] .rs-subscription-row,
html[data-theme="dark"] .rs-run-row,
body.dark .rs-subscription-row,
body.dark .rs-run-row { border-color: rgba(226, 232, 240, .12); }
body.v-theme--dark .rs-subscription-row,
.v-theme--dark .rs-subscription-row,
body.theme--dark .rs-subscription-row,
.theme--dark .rs-subscription-row,
body.v-theme--dark .rs-run-row,
.v-theme--dark .rs-run-row,
body.theme--dark .rs-run-row,
.theme--dark .rs-run-row { border-color: rgba(226, 232, 240, .12); }
html.v-theme--dark .rs-tab.is-active,
html[data-color-scheme="dark"] .rs-tab.is-active,
html[data-theme="dark"] .rs-tab.is-active,
body.dark .rs-tab.is-active { background: #252d3d; }

/* 状态与日历微调 */
.rs-calendar-card { background: linear-gradient(135deg, rgba(99, 102, 241, .035), transparent 58%); }
.rs-calendar-summary .rs-text-err { padding: 2px 8px; border-radius: 999px; background: rgba(239, 68, 68, .10); }
.rs-calendar-help { color: var(--rs-muted); font-size: 10px; }
.rs-dashboard-total { padding: 3px 9px; border-radius: 999px; background: var(--rs-soft); }
.rs-subscription-row { min-height: 40px; }
.rs-root.rs-root--dark .rs-dashboard-card,
.rs-root.rs-root--dark .rs-subscribe-card { background: #1b2230 !important; border-color: rgba(226, 232, 240, .14) !important; color: #eef2f7; }
.rs-root.rs-root--dark .rs-hero-scrim { background: linear-gradient(105deg, rgba(21, 27, 39, 0.90) 0%, rgba(21, 27, 39, 0.72) 55%, rgba(21, 27, 39, 0.88) 100%); }
.rs-root.rs-root--dark .rs-hero-cta { background: rgba(30, 38, 54, 0.85); color: #eef2f7; border-color: rgba(226, 232, 240, 0.18); }
.rs-root.rs-root--dark .rs-mini-day.is-active { background: rgba(37, 46, 66, 0.92); color: #eef2f7; }
.rs-root.rs-root--dark .rs-subscription-row { border-color: rgba(226, 232, 240, .12); }
.rs-root.rs-root--dark .rs-subscription-main span { color: #aeb8c8; }
</style>

