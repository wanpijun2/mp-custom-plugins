<template>
  <div class="rsc-root" :class="{ 'rsc-root--dark': darkTheme }">
    <div class="rsc-header">
      <div>
        <h3 class="rsc-title">榜单订阅助手 · 配置</h3>
        <p class="rsc-sub">配置 RSS Worker 域名、私人令牌、定时计划与启用的榜单范围</p>
      </div>
      <div class="rsc-header-ops">
        <button class="rsc-btn rsc-btn--ghost" @click="emit('switch')">返回海报页</button>
        <button class="rsc-btn rsc-btn--icon" @click="emit('close')">✕</button>
      </div>
    </div>

    <div class="rsc-layout">
      <aside class="rsc-sidebar">
        <div class="rsc-sidebar-title">插件设置</div>
        <button v-for="t in tabList" :key="t.key" class="rsc-nav-item" :class="{ 'is-active': tab === t.key }" @click="tab = t.key">
          <span class="rsc-nav-icon">{{ t.key === 'overview' ? '▦' : t.key === 'basic' ? '⚙' : t.key === 'movie' ? '▣' : t.key === 'tv' ? '◈' : '◉' }}</span>
          <span class="rsc-nav-copy"><strong>{{ t.label }}</strong><small>{{ t.key === 'overview' ? '运行链路与统计概览' : t.key === 'basic' ? '通用参数与刷新计划' : t.key === 'movie' ? '电影榜单选择' : t.key === 'tv' ? '剧集、动漫与综艺' : 'BangumiTV 官方榜单' }}</small></span>
        </button>
        <div class="rsc-sidebar-note"><strong>配置提示</strong><span>选择榜单后点击保存，下一次刷新时生效。</span></div>
      </aside>
      <main class="rsc-main">
        <div class="rsc-section-head"><div><h4>{{ tabList.find(item => item.key === tab)?.label }}</h4><p>{{ tab === 'overview' ? '查看榜单刷新、识别、订阅和记录写入的运行状态' : tab === 'basic' ? '连接 Worker 并设置刷新与筛选规则' : '选择需要加入订阅助手的榜单' }}</p></div></div>
        <div class="rsc-content">
      <!-- Tab 0: 运行总览 -->
      <div v-if="tab === 'overview'" class="rsc-overview">
        <section class="rsc-overview-flow">
          <div class="rsc-overview-heading"><strong>运行链路</strong><span>{{ overviewState.refreshing ? '后台刷新进行中' : '当前运行正常' }}</span></div>
          <div class="rsc-flow-title">榜单订阅</div>
          <div class="rsc-flow-row"><span>榜单刷新</span><b>→</b><span>订阅观察</span><b>→</b><span>媒体识别</span><b>→</b><span>自动订阅</span><b>→</b><span>记录写入</span></div>
          <div class="rsc-flow-title">定时任务</div>
          <div class="rsc-flow-row"><span>定时触发</span><b>→</b><span>读取榜单</span><b>→</b><span>跨榜去重</span><b>→</b><span>识别匹配</span><b>→</b><span>创建订阅</span></div>
        </section>
        <div class="rsc-overview-stats">
          <div class="rsc-overview-stat rsc-overview-stat--green"><small>榜单订阅</small><strong>{{ overviewState.enabledFeeds }}<em> 个</em></strong><span>{{ overviewState.enabled ? '已启用' : '已停用' }}</span></div>
          <div class="rsc-overview-stat rsc-overview-stat--purple"><small>新增订阅</small><strong>{{ overviewState.subscribedCount }}<em> 部</em></strong><span>最近一次刷新</span></div>
          <div class="rsc-overview-stat rsc-overview-stat--blue"><small>已存在</small><strong>{{ overviewState.existsCount }}<em> 部</em></strong><span>跳过重复订阅</span></div>
          <div class="rsc-overview-stat rsc-overview-stat--orange"><small>识别失败</small><strong>{{ overviewState.failedCount }}<em> 项</em></strong><span>可回到首页重试</span></div>
        </div>
        <div class="rsc-overview-panels">
          <section class="rsc-overview-panel"><h5>最近运行</h5><div class="rsc-overview-line"><span>最后刷新</span><b>{{ overviewState.lastTime || '尚未刷新' }}</b></div><div class="rsc-overview-line"><span>运行记录</span><b>{{ overviewState.historyCount }} 次</b></div><div class="rsc-overview-line"><span>刷新模式</span><b>{{ form.schedule_enabled ? '定时刷新已开启' : '手动刷新' }}</b></div></section>
          <section class="rsc-overview-panel"><h5>处理说明</h5><p>插件先抓取榜单，再进行跨榜去重和 MoviePilot 媒体识别。已存在的订阅会自动跳过，识别失败的条目不会创建错误订阅。</p><p>修改榜单范围后点击底部“保存配置”，下一次刷新时生效。</p></section>
        </div>
      </div>
      <!-- Tab 1: 基础与 Worker 凭证 -->
      <div v-if="tab === 'basic'" class="rsc-grid">
        <label class="rsc-switch">
          <input v-model="form.enabled" type="checkbox" />
          <span>启用插件（开启后会在左侧「发现」导航栏显示入口）</span>
        </label>
        <label class="rsc-switch">
          <input v-model="form.auto_subscribe" type="checkbox" />
          <span>允许自动订阅（关闭时仅展示海报墙，可在海报上点「+ 订阅」）</span>
        </label>
        <label class="rsc-switch">
          <input v-model="form.schedule_enabled" type="checkbox" />
          <span>启用定时刷新</span>
        </label>
        <label class="rsc-switch">
          <input v-model="form.notify" type="checkbox" />
          <span>每次刷新发送 1 条汇总通知</span>
        </label>
        <label class="rsc-switch">
          <input v-model="form.only_movie" type="checkbox" />
          <span>仅处理电影榜单（关闭剧集、动漫与 BangumiTV）</span>
        </label>
        <label class="rsc-switch rsc-switch--action">
          <input v-model="form.run_once_after_save" type="checkbox" />
          <span><strong>保存后立即运行一次</strong><small>保存配置后立即刷新已启用榜单，不等待定时任务</small></span>
        </label>

        <div class="rsc-field rsc-col-2">
          <label>RSS Worker 基础地址（填写自建域名）</label>
          <input v-model.trim="form.worker_base_url" type="text" placeholder="https://your-tmdb-rss.workers.dev" />
        </div>

        <div class="rsc-field">
          <label>Worker RSS 令牌（私人模式填 RSS_TOKEN，公开留空）</label>
          <input v-model.trim="form.worker_rss_token" type="password" placeholder="对应 Worker 机密 RSS_TOKEN" />
        </div>

        <div class="rsc-field">
          <label>定时刷新 Cron（5 位表达式）</label>
          <input v-model.trim="form.cron" type="text" placeholder="0 8 * * *" />
        </div>

        <div class="rsc-field">
          <label>每榜默认条数上限</label>
          <input v-model.number="form.default_limit" type="number" min="1" max="50" />
        </div>

        <div class="rsc-field">
          <label>最低评分（留空不限）</label>
          <input v-model.trim="form.min_rating" type="text" placeholder="例如 7.0" />
        </div>

        <div class="rsc-field">
          <label>最低评分人数（留空不限）</label>
          <input v-model.trim="form.min_votes" type="text" placeholder="例如 100" />
        </div>

        <div class="rsc-field">
          <label>剧集订阅季策略</label>
          <select v-model="form.tv_season_mode">
            <option value="auto">自动识别季号（推荐）</option>
            <option value="first">仅第 1 季</option>
            <option value="latest">最新季追更</option>
          </select>
        </div>

        <div class="rsc-field">
          <label>请求超时（秒）</label>
          <input v-model.number="form.request_timeout" type="number" min="5" max="60" />
        </div>

        <div class="rsc-field rsc-col-2">
          <label>自定义 RSS 榜单（每行一条：名称|movie或tv|来源|完整URL|数量|订阅1或0）</label>
          <textarea
            v-model="form.custom_feeds_text"
            rows="3"
            placeholder="例如：我的精选电影|movie|tmdb|https://example.com/rss.xml|10|1"
          ></textarea>
        </div>
      </div>

      <!-- Tab 2: 电影榜单 -->
      <div v-else-if="tab === 'movie'" class="rsc-feed-groups">
        <section v-for="group in groupedPresets(presets.movie)" :key="group.key" class="rsc-feed-group" :class="`rsc-feed-group--${group.key}`">
          <div class="rsc-group-title"><strong>{{ group.label }}</strong><span>{{ group.items.length }} 个榜单</span></div>
          <div class="rsc-check-grid">
            <label v-for="opt in group.items" :key="opt.value" class="rsc-check-card">
              <input v-model="form.enabled_movie_feeds" type="checkbox" :value="opt.value" />
              <div><div class="rsc-check-name">{{ opt.title }}</div><div class="rsc-check-desc">{{ opt.desc }}</div></div>
            </label>
          </div>
        </section>
      </div>

      <!-- Tab 3: 剧集与动漫 -->
      <div v-else-if="tab === 'tv'" class="rsc-feed-groups">
        <section v-for="group in groupedPresets(presets.tv)" :key="group.key" class="rsc-feed-group" :class="`rsc-feed-group--${group.key}`">
          <div class="rsc-group-title"><strong>{{ group.label }}</strong><span>{{ group.items.length }} 个榜单</span></div>
          <div class="rsc-check-grid">
            <label v-for="opt in group.items" :key="opt.value" class="rsc-check-card">
              <input v-model="form.enabled_tv_feeds" type="checkbox" :value="opt.value" />
              <div><div class="rsc-check-name">{{ opt.title }}</div><div class="rsc-check-desc">{{ opt.desc }}</div></div>
            </label>
          </div>
        </section>
      </div>

      <!-- Tab 4: BangumiTV -->
      <div v-else-if="tab === 'bangumi'">
        <div class="rsc-grid" style="margin-bottom: 14px">
          <label class="rsc-switch">
            <input v-model="form.bgm_enabled" type="checkbox" />
            <span>启用 BangumiTV 官方 API 榜单</span>
          </label>
          <label class="rsc-switch">
            <input v-model="form.bgm_only_anime" type="checkbox" />
            <span>仅处理动画条目</span>
          </label>
          <div class="rsc-field">
            <label>Bangumi API 地址</label>
            <input v-model.trim="form.bgm_api_base" type="text" placeholder="https://api.bgm.tv" />
          </div>
          <div class="rsc-field">
            <label>Bangumi Access Token（可选）</label>
            <input v-model.trim="form.bgm_access_token" type="password" placeholder="可选，留空也可访问公开榜单" />
          </div>
          <div class="rsc-field">
            <label>每榜条数上限</label>
            <input v-model.number="form.bgm_limit" type="number" min="1" max="50" />
          </div>
          <div class="rsc-field">
            <label>最低评分（留空不限）</label>
            <input v-model.trim="form.bgm_min_rating" type="text" placeholder="例如 7.0" />
          </div>
        </div>
        <div class="rsc-check-grid">
          <label v-for="opt in presets.bangumi" :key="opt.value" class="rsc-check-card">
            <input v-model="form.enabled_bgm_feeds" type="checkbox" :value="opt.value" />
            <div>
              <div class="rsc-check-name">{{ opt.title }}</div>
              <div class="rsc-check-desc">{{ opt.desc }}</div>
            </div>
          </label>
        </div>
      </div>
    </div>

        <div class="rsc-footer">
      <button class="rsc-btn rsc-btn--ghost" @click="emit('close')">取消</button>
      <button class="rsc-btn rsc-btn--primary" @click="handleSave">保存配置</button>
        </div>
      </main>
    </div>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'

const darkTheme = ref(false)
let themeObserver

function syncDarkTheme() {
  const nodes = [document.documentElement, document.body].filter(Boolean)
  const classes = nodes.map(node => String(node.className || '')).join(' ')
  const attrs = nodes.map(node => `${node.getAttribute('data-theme') || ''} ${node.getAttribute('data-color-scheme') || ''}`).join(' ')
  const bg = getComputedStyle(document.body).backgroundColor || ''
  const rgb = bg.match(/\d+/g)?.map(Number) || []
  darkTheme.value = /dark|v-theme--dark/i.test(`${classes} ${attrs}`) || (rgb.length >= 3 && (rgb[0] + rgb[1] + rgb[2]) < 300)
}

const props = defineProps({
  api: { type: [Object, Function], required: true },
  initialConfig: { type: Object, default: () => ({}) },
})

const emit = defineEmits(['save', 'close', 'switch'])

const tab = ref('overview')
const tabList = [
  { key: 'overview', label: '运行总览' },
  { key: 'basic', label: '基础与 Worker' },
  { key: 'movie', label: '电影榜单' },
  { key: 'tv', label: '剧集与动漫' },
  { key: 'bangumi', label: 'BangumiTV' },
]
const sourceLabels = { tmdb: 'TMDB 榜单', douban: '豆瓣榜单', mix: 'TMDB + 豆瓣混合榜', bangumi: 'BangumiTV' }
function groupedPresets(items) {
  const groups = []
  for (const item of items || []) {
    const key = item.source || 'other'
    let group = groups.find(entry => entry.key === key)
    if (!group) {
      group = { key, label: sourceLabels[key] || '其他榜单', items: [] }
      groups.push(group)
    }
    group.items.push(item)
  }
  return groups
}

const presets = reactive({
  movie: [],
  tv: [],
  bangumi: [],
})

const overviewState = reactive({
  enabled: false,
  refreshing: false,
  enabledFeeds: 0,
  subscribedCount: 0,
  existsCount: 0,
  failedCount: 0,
  lastTime: '',
  historyCount: 0,
})

const form = reactive({
  enabled: false,
  schedule_enabled: true,
  cron: '0 8 * * *',
  notify: true,
  only_movie: false,
  run_once_after_save: false,
  auto_subscribe: false,
  default_limit: 10,
  min_rating: '',
  min_votes: '',
  request_timeout: 15,
  tv_season_mode: 'auto',
  worker_base_url: '',
  worker_rss_token: '',
  enabled_movie_feeds: [],
  enabled_tv_feeds: [],
  custom_feeds_text: '',
  bgm_enabled: true,
  bgm_api_base: 'https://api.bgm.tv',
  bgm_access_token: '',
  bgm_limit: 10,
  bgm_min_rating: '',
  bgm_min_votes: '',
  bgm_only_anime: true,
  bgm_only_current_season: false,
  enabled_bgm_feeds: [],
})

function syncFromInitial(cfg) {
  if (!cfg || typeof cfg !== 'object') return
  Object.keys(form).forEach(k => {
    if (cfg[k] !== undefined) {
      form[k] = Array.isArray(cfg[k]) ? [...cfg[k]] : cfg[k]
    }
  })
}

watch(
  () => props.initialConfig,
  val => syncFromInitial(val),
  { immediate: true, deep: true }
)

async function loadPresets() {
  try {
    const res = await props.api.get('plugin/RankingSubscribe/presets')
    const d = res?.data && 'movie' in res.data ? res.data : res
    if (d) {
      presets.movie = d.movie || []
      presets.tv = d.tv || []
      presets.bangumi = d.bangumi || []
    }
  } catch (e) {
    // 静默忽略
  }
}

async function loadOverview() {
  try {
    const res = await props.api.get('plugin/RankingSubscribe/state')
    const d = res?.data && 'stats' in res.data ? res.data : res
    if (!d) return
    overviewState.enabled = !!d.enabled
    overviewState.refreshing = !!d.refreshing
    overviewState.enabledFeeds = Number(d.stats?.enabled_feeds || 0)
    overviewState.subscribedCount = Number(d.stats?.subscribed_count || 0)
    overviewState.existsCount = Number(d.stats?.exists_count || 0)
    overviewState.failedCount = Number(d.stats?.failed_count || 0)
    overviewState.lastTime = d.last_time || ''
    overviewState.historyCount = Array.isArray(d.history) ? d.history.length : 0
  } catch (e) {
    // 总览为辅助信息，接口失败时保留默认值，不影响配置。
  }
}

function handleSave() {
  const runNow = Boolean(form.run_once_after_save)
  const payload = JSON.parse(JSON.stringify(form))
  // 这是一次性动作，不把开关状态持久化，避免下次保存再次自动运行。
  payload.run_once_after_save = false
  emit('save', payload)
  if (runNow) {
    window.setTimeout(async () => {
      try {
        await props.api.post('plugin/RankingSubscribe/refresh_all', {})
      } catch (e) {
        // 保存动作已经完成，刷新失败由首页运行状态和失败榜单展示。
      }
    }, 700)
  }
}

onMounted(() => {
  syncDarkTheme()
  themeObserver = new MutationObserver(syncDarkTheme)
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['class', 'data-theme', 'data-color-scheme'] })
  themeObserver.observe(document.body, { attributes: true, attributeFilter: ['class', 'data-theme', 'data-color-scheme'] })
  loadPresets()
  loadOverview()
})

onBeforeUnmount(() => themeObserver?.disconnect())
</script>

<style scoped>
.rsc-root {
  --rs-bg: rgb(var(--v-theme-surface, 255, 255, 255));
  --rs-fg: rgb(var(--v-theme-on-surface, 24, 24, 27));
  --rs-muted: rgba(var(--v-theme-on-surface, 24, 24, 27), 0.6);
  --rs-border: rgba(var(--v-theme-on-surface, 24, 24, 27), 0.12);
  --rs-soft: rgba(var(--v-theme-on-surface, 24, 24, 27), 0.045);
  --rs-primary: rgb(var(--v-theme-primary, 99, 102, 241));
  background: var(--rs-bg);
  color: var(--rs-fg);
  padding: 18px 22px;
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
}

.rsc-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--rs-border);
}

.rsc-title { margin: 0; font-size: 17px; font-weight: 700; }
.rsc-sub { margin: 3px 0 0; font-size: 12px; color: var(--rs-muted); }
.rsc-header-ops { display: flex; gap: 8px; align-items: center; }

.rsc-layout { display: grid; grid-template-columns: 220px minmax(0, 1fr); gap: 24px; padding-top: 18px; }
.rsc-sidebar { border-right: 1px solid var(--rs-border); padding: 4px 18px 0 0; display: flex; flex-direction: column; min-width: 0; }
.rsc-sidebar-title { font-size: 14px; font-weight: 700; margin: 0 10px 14px; }
.rsc-nav-item { display: flex; align-items: center; gap: 11px; width: 100%; border: 0; background: transparent; color: var(--rs-fg); text-align: left; border-radius: 12px; padding: 11px 12px; cursor: pointer; }
.rsc-nav-item + .rsc-nav-item { margin-top: 5px; }
.rsc-nav-item:hover { background: var(--rs-soft); }
.rsc-nav-item.is-active { background: color-mix(in srgb, var(--rs-primary) 16%, var(--rs-bg)); color: var(--rs-primary); }
.rsc-nav-icon { width: 25px; text-align: center; font-size: 18px; line-height: 1; opacity: .8; }
.rsc-nav-copy { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.rsc-nav-copy strong { font-size: 13px; line-height: 1.3; }
.rsc-nav-copy small { color: var(--rs-muted); font-size: 10px; white-space: nowrap; }
.rsc-sidebar-note { margin: auto 10px 4px; padding: 12px; border: 1px solid var(--rs-border); border-radius: 12px; display: flex; flex-direction: column; gap: 5px; }
.rsc-sidebar-note strong { font-size: 12px; }
.rsc-sidebar-note span { color: var(--rs-muted); font-size: 10px; line-height: 1.45; }
.rsc-main { min-width: 0; display: flex; flex-direction: column; }
.rsc-section-head { display: flex; align-items: center; margin: 2px 0 12px; }
.rsc-section-head h4 { margin: 0; font-size: 18px; }
.rsc-section-head p { margin: 4px 0 0; color: var(--rs-muted); font-size: 12px; }
.rsc-feed-groups { display: flex; flex-direction: column; gap: 18px; }
.rsc-feed-group { --group-color: #64748b; --group-bg: #f8fafc; --group-border: #e2e8f0; padding: 11px 12px 12px; border: 1px solid var(--group-border); border-radius: 14px; background: var(--group-bg); }
.rsc-feed-group--tmdb { --group-color: #2563eb; --group-bg: #eff6ff; --group-border: #bfdbfe; }
.rsc-feed-group--douban { --group-color: #059669; --group-bg: #ecfdf5; --group-border: #a7f3d0; }
.rsc-feed-group--mix { --group-color: #7c3aed; --group-bg: #f5f3ff; --group-border: #ddd6fe; }
.rsc-group-title { display: flex; align-items: center; gap: 9px; margin-bottom: 11px; }
.rsc-group-title::before { content: ''; width: 4px; height: 18px; border-radius: 999px; background: var(--group-color); }
.rsc-group-title strong { color: var(--group-color); font-size: 14px; }
.rsc-group-title span { color: var(--rs-muted); font-size: 11px; }

.rsc-content {
  /* 各分类内容量不同，固定可视高度，切换时弹窗不再上下跳动。 */
  height: 520px;
  max-height: calc(100vh - 260px);
  box-sizing: border-box;
  overflow-y: auto;
  padding: 2px 4px 4px 0;
  scrollbar-gutter: stable;
}

.rsc-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 16px;
}

.rsc-col-2 { grid-column: span 2; }

.rsc-switch {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  cursor: pointer;
  min-height: 48px;
  box-sizing: border-box;
  padding: 10px 12px;
  border: 1px solid var(--rs-border);
  border-radius: 12px;
  background: var(--rs-soft);
  transition: border-color .15s ease, background .15s ease, transform .15s ease;
}
.rsc-switch:hover {
  border-color: color-mix(in srgb, var(--rs-primary) 42%, var(--rs-border));
  background: color-mix(in srgb, var(--rs-primary) 6%, var(--rs-bg));
}
.rsc-switch:has(input:checked) {
  border-color: color-mix(in srgb, var(--rs-primary) 45%, var(--rs-border));
  background: color-mix(in srgb, var(--rs-primary) 9%, var(--rs-bg));
}
.rsc-switch span { display: flex; flex-direction: column; gap: 3px; line-height: 1.3; }
.rsc-switch small { color: var(--rs-muted); font-size: 10px; }
.rsc-switch--action { border-color: color-mix(in srgb, #8b5cf6 34%, var(--rs-border)); }

.rsc-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.rsc-field label {
  font-size: 12px;
  font-weight: 600;
  color: var(--rs-muted);
}

.rsc-field input,
.rsc-field select,
.rsc-field textarea {
  border: 1px solid var(--rs-border);
  background: var(--rs-soft);
  color: var(--rs-fg);
  border-radius: 8px;
  padding: 8px 10px;
  font-size: 13px;
  outline: none;
}

.rsc-field input:focus,
.rsc-field select:focus,
.rsc-field textarea:focus {
  border-color: var(--rs-primary);
}

.rsc-check-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
  align-content: start;
}

.rsc-check-card { 
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 58px;
  box-sizing: border-box;
  padding: 9px 10px;
  border-radius: 12px;
  border: 1px solid var(--rs-border);
  background: rgba(255, 255, 255, .78);
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease, box-shadow 0.15s ease;
}

.rsc-check-card:hover, .rsc-check-card:has(input:checked) {
  border-color: color-mix(in srgb, var(--group-color, var(--rs-primary)) 55%, var(--rs-border));
  background: color-mix(in srgb, var(--group-color, var(--rs-primary)) 9%, #fff);
}
.rsc-check-card:has(input:checked) {
  box-shadow: 0 3px 10px color-mix(in srgb, var(--group-color, var(--rs-primary)) 16%, transparent);
}
.rsc-check-card input[type='checkbox'], .rsc-switch input[type='checkbox'] {
  flex: 0 0 auto;
}
.rsc-check-card input[type='checkbox'] { appearance: none; width: 18px; height: 18px; margin: 0 2px 0 0; border: 2px solid #94a3b8; border-radius: 5px; background: #fff; position: relative; cursor: pointer; }
.rsc-check-card input[type='checkbox']:checked { border-color: var(--group-color, var(--rs-primary)); background: var(--group-color, var(--rs-primary)); }
.rsc-check-card input[type='checkbox']:checked::after { content: ''; position: absolute; width: 5px; height: 9px; left: 5px; top: 1px; border: solid #fff; border-width: 0 2px 2px 0; transform: rotate(45deg); }
.rsc-switch input[type='checkbox'] { accent-color: var(--rs-primary); }
.rsc-check-name { font-size: 12px; font-weight: 700; line-height: 1.3; }
.rsc-check-desc { font-size: 10px; color: var(--rs-muted); margin-top: 3px; line-height: 1.3; }

.rsc-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--rs-border);
}

.rsc-btn {
  border: 1px solid transparent;
  border-radius: 9px;
  padding: 7px 16px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.rsc-btn--primary { background: var(--rs-primary); color: #fff; }
.rsc-btn--ghost { background: transparent; border-color: var(--rs-border); color: var(--rs-fg); }
.rsc-btn--icon { width: 32px; height: 32px; padding: 0; border-radius: 50%; background: transparent; color: var(--rs-muted); }

@media (max-width: 900px) {
  .rsc-layout { grid-template-columns: 180px minmax(0, 1fr); gap: 16px; }
  .rsc-check-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}

@media (min-width: 901px) and (max-width: 1200px) {
  .rsc-check-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }
}

@media (max-width: 560px) {
  .rsc-root { padding: 14px; }
  .rsc-layout { display: block; }
  .rsc-sidebar { border-right: 0; padding: 0; margin-bottom: 14px; }
  .rsc-sidebar-title, .rsc-sidebar-note { display: none; }
  .rsc-nav-item { display: none; }
  .rsc-nav-item.is-active { display: flex; }
  .rsc-check-grid { grid-template-columns: 1fr; }
  .rsc-content { height: clamp(380px, 58vh, 520px); }
}

/* MoviePilot 深色主题。显式覆盖浅色榜单卡片，避免主题变量与白色背景冲突。 */
:global(html.v-theme--dark) .rsc-root,
:global(html[data-color-scheme="dark"]) .rsc-root,
:global(html[data-theme="dark"]) .rsc-root,
:global(body.dark) .rsc-root {
  --rs-bg: #151922;
  --rs-fg: #eef2f7;
  --rs-muted: #9aa5b5;
  --rs-border: rgba(226, 232, 240, .14);
  --rs-soft: rgba(148, 163, 184, .10);
  color-scheme: dark;
  background: var(--rs-bg);
}
:global(html.v-theme--dark) .rsc-feed-group,
:global(html[data-color-scheme="dark"]) .rsc-feed-group,
:global(html[data-theme="dark"]) .rsc-feed-group,
:global(body.dark) .rsc-feed-group { --group-bg: rgba(148, 163, 184, .08); --group-border: rgba(226, 232, 240, .14); }
:global(html.v-theme--dark) .rsc-feed-group--tmdb,
:global(html[data-color-scheme="dark"]) .rsc-feed-group--tmdb,
:global(html[data-theme="dark"]) .rsc-feed-group--tmdb,
:global(body.dark) .rsc-feed-group--tmdb { --group-bg: rgba(37, 99, 235, .13); --group-border: rgba(96, 165, 250, .30); }
:global(html.v-theme--dark) .rsc-feed-group--douban,
:global(html[data-color-scheme="dark"]) .rsc-feed-group--douban,
:global(html[data-theme="dark"]) .rsc-feed-group--douban,
:global(body.dark) .rsc-feed-group--douban { --group-bg: rgba(5, 150, 105, .13); --group-border: rgba(52, 211, 153, .28); }
:global(html.v-theme--dark) .rsc-feed-group--mix,
:global(html[data-color-scheme="dark"]) .rsc-feed-group--mix,
:global(html[data-theme="dark"]) .rsc-feed-group--mix,
:global(body.dark) .rsc-feed-group--mix { --group-bg: rgba(124, 58, 237, .14); --group-border: rgba(167, 139, 250, .30); }
/* MoviePilot 也可能把深色主题类挂在 body 或应用根节点，而不是 html。 */
:global(body.v-theme--dark) .rsc-feed-group,
:global(.v-theme--dark) .rsc-feed-group,
:global(body.theme--dark) .rsc-feed-group,
:global(.theme--dark) .rsc-feed-group { --group-bg: rgba(30, 36, 48, .88); --group-border: rgba(226, 232, 240, .14); }
:global(body.v-theme--dark) .rsc-feed-group--tmdb,
:global(.v-theme--dark) .rsc-feed-group--tmdb { --group-bg: rgba(37, 99, 235, .16); --group-border: rgba(96, 165, 250, .34); }
:global(body.v-theme--dark) .rsc-feed-group--douban,
:global(.v-theme--dark) .rsc-feed-group--douban { --group-bg: rgba(5, 150, 105, .16); --group-border: rgba(52, 211, 153, .32); }
:global(body.v-theme--dark) .rsc-feed-group--mix,
:global(.v-theme--dark) .rsc-feed-group--mix { --group-bg: rgba(124, 58, 237, .17); --group-border: rgba(167, 139, 250, .34); }
:global(html.v-theme--dark) .rsc-check-card,
:global(html[data-color-scheme="dark"]) .rsc-check-card,
:global(html[data-theme="dark"]) .rsc-check-card,
:global(body.dark) .rsc-check-card { background: rgba(30, 36, 48, .88); border-color: rgba(226, 232, 240, .14); }
 :global(body.v-theme--dark) .rsc-check-card,
:global(.v-theme--dark) .rsc-check-card,
:global(body.theme--dark) .rsc-check-card,
:global(.theme--dark) .rsc-check-card { background: rgba(30, 36, 48, .88); border-color: rgba(226, 232, 240, .14); color: #eef2f7; }
:global(html.v-theme--dark) .rsc-check-card:hover,
:global(html.v-theme--dark) .rsc-check-card:has(input:checked),
:global(html[data-color-scheme="dark"]) .rsc-check-card:hover,
:global(html[data-color-scheme="dark"]) .rsc-check-card:has(input:checked),
:global(html[data-theme="dark"]) .rsc-check-card:hover,
:global(html[data-theme="dark"]) .rsc-check-card:has(input:checked),
:global(body.dark) .rsc-check-card:hover,
:global(body.dark) .rsc-check-card:has(input:checked) { background: color-mix(in srgb, var(--group-color, var(--rs-primary)) 16%, #1e2430); }
:global(html.v-theme--dark) .rsc-check-card input[type='checkbox'],
:global(html[data-color-scheme="dark"]) .rsc-check-card input[type='checkbox'],
:global(html[data-theme="dark"]) .rsc-check-card input[type='checkbox'],
:global(body.dark) .rsc-check-card input[type='checkbox'] { background: #202735; border-color: #64748b; }
.rsc-root.rsc-root--dark .rsc-feed-group { --group-bg: rgba(30, 36, 48, .88); --group-border: rgba(226, 232, 240, .14); color: #eef2f7; }
.rsc-root.rsc-root--dark .rsc-check-card { background: rgba(30, 36, 48, .88) !important; border-color: rgba(226, 232, 240, .14) !important; color: #eef2f7; }
.rsc-root.rsc-root--dark .rsc-check-card:has(input:checked) { background: color-mix(in srgb, var(--group-color, #8b5cf6) 18%, #1e2430) !important; }
.rsc-root.rsc-root--dark .rsc-check-desc { color: #aeb8c8; }
:global(html.v-theme--dark) .rsc-field input,
:global(html.v-theme--dark) .rsc-field select,
:global(html.v-theme--dark) .rsc-field textarea,
:global(html[data-color-scheme="dark"]) .rsc-field input,
:global(html[data-color-scheme="dark"]) .rsc-field select,
:global(html[data-color-scheme="dark"]) .rsc-field textarea,
:global(html[data-theme="dark"]) .rsc-field input,
:global(html[data-theme="dark"]) .rsc-field select,
:global(html[data-theme="dark"]) .rsc-field textarea,
:global(body.dark) .rsc-field input,
:global(body.dark) .rsc-field select,
:global(body.dark) .rsc-field textarea { background: #1d2430; color: #eef2f7; border-color: rgba(226, 232, 240, .16); }

/* 运行总览，参考 MoviePilot 原生插件的流程卡片布局。 */
.rsc-overview { display: flex; flex-direction: column; gap: 14px; }
.rsc-overview-flow, .rsc-overview-panel { border: 1px solid var(--rs-border); border-radius: 14px; background: var(--rs-soft); padding: 15px 16px; }
.rsc-overview-heading { display: flex; align-items: center; justify-content: space-between; color: var(--rs-primary); font-size: 16px; font-weight: 700; }
.rsc-overview-heading span { color: #059669; font-size: 11px; font-weight: 600; padding: 4px 9px; border-radius: 999px; background: rgba(16, 185, 129, .10); }
.rsc-flow-title { margin-top: 13px; margin-bottom: 7px; color: var(--rs-primary); font-size: 12px; font-weight: 700; }
.rsc-flow-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.rsc-flow-row span { padding: 7px 12px; border: 1px solid var(--rs-border); border-radius: 999px; background: var(--rs-bg); color: var(--rs-fg); font-size: 12px; }
.rsc-flow-row b { color: var(--rs-muted); font-size: 17px; font-weight: 500; }
.rsc-overview-stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.rsc-overview-stat { min-height: 96px; border: 1px solid var(--rs-border); border-radius: 13px; padding: 13px 14px; background: var(--rs-bg); box-shadow: 0 2px 8px rgba(15, 23, 42, .035); }
.rsc-overview-stat small, .rsc-overview-stat span { display: block; color: var(--rs-muted); font-size: 11px; }
.rsc-overview-stat strong { display: block; margin: 7px 0 3px; color: var(--rs-fg); font-size: 24px; line-height: 1; }
.rsc-overview-stat strong em { font-size: 11px; font-style: normal; font-weight: 500; }
.rsc-overview-stat--green { border-top: 3px solid #10b981; }
.rsc-overview-stat--purple { border-top: 3px solid #8b5cf6; }
.rsc-overview-stat--blue { border-top: 3px solid #3b82f6; }
.rsc-overview-stat--orange { border-top: 3px solid #f59e0b; }
.rsc-overview-panels { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.rsc-overview-panel { background: var(--rs-bg); }
.rsc-overview-panel h5 { margin: 0 0 10px; color: var(--rs-primary); font-size: 14px; }
.rsc-overview-panel p { margin: 6px 0; color: var(--rs-muted); font-size: 11px; line-height: 1.6; }
.rsc-overview-line { display: flex; justify-content: space-between; gap: 12px; padding: 8px 0; border-bottom: 1px solid var(--rs-border); color: var(--rs-muted); font-size: 11px; }
.rsc-overview-line:last-child { border-bottom: 0; }
.rsc-overview-line b { color: var(--rs-fg); font-weight: 600; text-align: right; }
@media (max-width: 850px) { .rsc-overview-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 560px) { .rsc-overview-stats, .rsc-overview-panels { grid-template-columns: 1fr; } .rsc-flow-row { gap: 5px; } .rsc-flow-row span { padding: 6px 9px; } }
</style>
