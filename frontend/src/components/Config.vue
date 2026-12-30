<template>
  <div class="rsc-root" :class="{ 'rsc-root--dark': darkTheme }">
    <div class="rsc-header">
      <div>
        <h3 class="rsc-title">榜单订阅助手 · 配置</h3>
        <p class="rsc-sub">配置 RSS Worker 域名、私人令牌、定时计划与各数据源启用的榜单</p>
      </div>
      <div class="rsc-header-ops">
        <button type="button" class="rsc-btn rsc-btn--ghost" @click="emit('switch')">返回海报页</button>
        <button type="button" class="rsc-btn rsc-btn--icon" @click="emit('close')">✕</button>
      </div>
    </div>

    <div class="rsc-layout">
      <aside class="rsc-sidebar">
        <div class="rsc-nav-group">
          <div class="rsc-sidebar-title">常规配置</div>
          <button
            v-for="t in generalTabs"
            :key="t.key"
            type="button"
            class="rsc-nav-item"
            :class="{ 'is-active': tab === t.key }"
            @click="switchTab(t.key)"
          >
            <span class="rsc-nav-icon">{{ t.icon }}</span>
            <span class="rsc-nav-copy">
              <strong>{{ t.label }}</strong>
              <small>{{ t.sub }}</small>
            </span>
            <span v-if="t.key === 'blacklist' && blacklistRuleItems.length > 0" class="rsc-nav-count rsc-nav-count--bl">
              {{ blacklistRuleItems.length }}
            </span>
          </button>
        </div>

        <div class="rsc-nav-group">
          <div class="rsc-sidebar-title">数据源榜单</div>
          <button
            v-for="t in sourceTabs"
            :key="t.key"
            type="button"
            class="rsc-nav-item"
            :class="[`rsc-nav-item--${t.key}`, { 'is-active': tab === t.key }]"
            @click="switchTab(t.key)"
          >
            <span class="rsc-nav-dot" :class="`rsc-dot--${t.key}`"></span>
            <span class="rsc-nav-copy">
              <strong>{{ t.label }}</strong>
              <small>{{ t.sub }}</small>
            </span>
            <span v-if="sourceSelectedCount(t.key) > 0" class="rsc-nav-count">
              {{ sourceSelectedCount(t.key) }}
            </span>
          </button>
        </div>

        <div class="rsc-sidebar-note">
          <strong>配置提示</strong>
          <span>勾好榜单后点右下角「保存配置」，下次刷新即生效。</span>
        </div>
      </aside>

      <main class="rsc-main">
        <div class="rsc-section-head">
          <div class="rsc-section-top">
            <h4>{{ currentTabMeta.label }}</h4>
            <p>{{ currentTabMeta.desc }}</p>
          </div>

          <div v-if="isSourceListTab" class="rsc-cat-bar-row">
            <div class="rsc-cat-pills">
              <button
                type="button"
                class="rsc-cat-pill rsc-cat-pill--all"
                :class="{ 'is-active': activeCategory === 'all' }"
                @click="selectCategory('all')"
              >
                全部
              </button>
              <button
                v-for="cat in currentSourceCategories"
                :key="cat.key"
                type="button"
                class="rsc-cat-pill"
                :class="[`rsc-cat-pill--${cat.key}`, { 'is-active': activeCategory === cat.key }]"
                @click="selectCategory(cat.key)"
              >
                <span class="rsc-cat-pill-dot"></span>
                <span>{{ cat.label }}</span>
                <em v-if="cat.selected > 0" class="rsc-cat-pill-num">{{ cat.selected }}</em>
              </button>
            </div>
            <div class="rsc-head-right">
              <span class="rsc-selected-pill">
                已选 <b>{{ sourceSelectedCount(tab) }}</b> / {{ sourceTotalCount(tab) }}
              </span>
              <button
                v-if="activeCategory === 'all' && visibleCategoryGroups.length > 1"
                type="button"
                class="rsc-collapse-all-btn"
                @click="toggleAllCategories"
              >
                {{ allVisibleCollapsed ? '全部展开' : '全部收起' }}
              </button>
            </div>
          </div>
        </div>

        <div class="rsc-content">
          <!-- Tab 0: 运行总览（多源榜单专属仪表盘） -->
          <div v-if="tab === 'overview'" class="rsc-overview">
            <!-- 顶部状态横幅 + 核心指标 -->
            <section class="rsc-hero">
              <div class="rsc-hero-main">
                <div class="rsc-hero-status">
                  <span
                    class="rsc-hero-dot"
                    :class="{
                      'is-live': (overviewState.enabled || form.enabled) && !overviewState.refreshing,
                      'is-busy': overviewState.refreshing,
                    }"
                  ></span>
                  <span class="rsc-hero-badge">
                    {{ overviewState.refreshing ? '后台刷新中' : (overviewState.enabled || form.enabled) ? '引擎运行中' : '插件未启用' }}
                  </span>
                  <span class="rsc-hero-mode">{{ form.auto_subscribe ? '自动订阅开' : '仅展示模式' }}</span>
                </div>
                <div class="rsc-hero-time">
                  最近刷新：<b>{{ overviewState.lastTime || '尚未刷新' }}</b>
                </div>
              </div>
              <div class="rsc-hero-kpis">
                <div class="rsc-kpi">
                  <strong>{{ totalSelectedFeeds }}</strong>
                  <span>已启榜单</span>
                </div>
                <div class="rsc-kpi rsc-kpi--ok">
                  <strong>{{ overviewState.subscribedCount }}</strong>
                  <span>本次新增</span>
                </div>
                <div class="rsc-kpi">
                  <strong>{{ overviewState.existsCount }}</strong>
                  <span>已存在</span>
                </div>
                <div class="rsc-kpi" :class="{ 'rsc-kpi--err': overviewState.failedCount > 0 }">
                  <strong>{{ overviewState.failedCount }}</strong>
                  <span>识别失败</span>
                </div>
              </div>
            </section>

            <!-- 中部：四大数据源分布（点击直达对应配置） -->
            <section class="rsc-sources-block">
              <div class="rsc-block-label">
                <span>数据源分布</span>
                <small>点击任意卡片快速配置对应榜单</small>
              </div>
              <div class="rsc-source-cards">
                <button
                  v-for="s in sourceSummaryCards"
                  :key="s.key"
                  type="button"
                  class="rsc-src-card"
                  :class="`rsc-src-card--${s.key}`"
                  @click="switchTab(s.key)"
                >
                  <div class="rsc-src-card-top">
                    <span class="rsc-src-dot"></span>
                    <strong>{{ s.label }}</strong>
                    <em>{{ s.selected }} / {{ s.total }}</em>
                  </div>
                  <div class="rsc-src-bar">
                    <span :style="{ width: `${s.percent}%` }"></span>
                  </div>
                  <div class="rsc-src-tags">
                    <span v-if="s.selected === 0" class="rsc-src-empty">点击开启 →</span>
                    <span v-else v-for="t in s.breakdown" :key="t" class="rsc-src-tag">{{ t }}</span>
                  </div>
                </button>
              </div>
            </section>

            <!-- 底部：运行快照 + 保护机制 -->
            <div class="rsc-bento">
              <section class="rsc-bento-card">
                <h5>运行快照</h5>
                <div class="rsc-kv">
                  <span>Worker 连接</span>
                  <b :class="form.worker_base_url ? 'is-ok' : 'is-warn'">
                    {{ form.worker_base_url ? '已配置' : '待填写域名' }}
                  </b>
                </div>
                <div class="rsc-kv">
                  <span>定时计划</span>
                  <code>{{ form.schedule_enabled ? (form.cron || '0 8 * * *') : '仅手动刷新' }}</code>
                </div>
                <div class="rsc-kv">
                  <span>识别引擎</span>
                  <b>4 线程并发</b>
                </div>
                <div class="rsc-kv">
                  <span>累计刷新</span>
                  <b>{{ overviewState.historyCount }} 次</b>
                </div>
              </section>

              <section class="rsc-bento-card">
                <h5>防重与保护机制</h5>
                <ul class="rsc-guard-list">
                  <li>
                    <span class="rsc-guard-ico">✓</span>
                    <div><strong>跨榜自动去重</strong><small>多榜命中同一作品时自动合并，不重复创建订阅</small></div>
                  </li>
                  <li>
                    <span class="rsc-guard-ico">✓</span>
                    <div><strong>取消订阅保护</strong><small>手动取消的影片与已播季不会在定时刷新时回订</small></div>
                  </li>
                  <li>
                    <span class="rsc-guard-ico">✓</span>
                    <div><strong>媒体库实时校准</strong><small>打开海报页即刻核对媒体库与订阅表，精准区分状态</small></div>
                  </li>
                  <li>
                    <span class="rsc-guard-ico" :class="{ 'is-off': !form.movie_wait_home_release }">{{ form.movie_wait_home_release ? '✓' : '○' }}</span>
                    <div>
                      <strong>电影发行日防空挂</strong>
                      <small v-if="form.movie_wait_home_release">
                        已开启 · 数字/蓝光前 {{ Number(form.movie_release_lead_days ?? 3) }} 天自动订阅（无日期兜底 {{ Number(form.movie_release_fallback_days ?? 45) }} 天）
                      </small>
                      <small v-else>未开启 · 可在「基础与 Worker」按需开启，避免院线片提前空挂</small>
                    </div>
                  </li>
                  <li>
                    <span class="rsc-guard-ico" :class="{ 'is-off': !blacklistRuleItems.length }">{{ blacklistRuleItems.length ? '✓' : '○' }}</span>
                    <div>
                      <strong>订阅黑名单</strong>
                      <small v-if="blacklistRuleItems.length">
                        已配置 {{ blacklistRuleItems.length }} 条规则 · {{ form.blacklist_hide_cards ? '海报墙自动隐藏' : '海报墙标记「已屏蔽」' }}
                      </small>
                      <small v-else>未配置 · 可在「订阅黑名单」或海报墙卡片悬停一键屏蔽</small>
                    </div>
                  </li>
                </ul>
              </section>
            </div>
          </div>

          <!-- Tab 1: 基础与 Worker 凭证 -->
          <div v-else-if="tab === 'basic'" class="rsc-grid">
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

            <label class="rsc-switch rsc-col-2">
              <input v-model="form.movie_wait_home_release" type="checkbox" />
              <span>
                <strong>电影仅在数字/实体发行后自动订阅（防空挂）</strong>
                <small>仅作用于电影自动订阅，基于 TMDB 发行日延迟入队；剧集、动漫、综艺及卡片手动「+ 订阅」均不受影响</small>
              </span>
            </label>

            <div class="rsc-field" :class="{ 'is-muted': !form.movie_wait_home_release }">
              <label>提前订阅天数（数字/蓝光发行前 0–30 天）</label>
              <input
                v-model.number="form.movie_release_lead_days"
                type="number"
                min="0"
                max="30"
                placeholder="默认 3"
              />
            </div>

            <div class="rsc-field" :class="{ 'is-muted': !form.movie_wait_home_release }">
              <label>无数字日期兜底等待（院线后 0–180 天，0 不等待）</label>
              <input
                v-model.number="form.movie_release_fallback_days"
                type="number"
                min="0"
                max="180"
                placeholder="默认 45"
              />
            </div>

            <div class="rsc-field rsc-col-2">
              <label>RSS Worker 基础地址（填写自建域名）</label>
              <input
                v-model.trim="form.worker_base_url"
                type="text"
                autocomplete="off"
                spellcheck="false"
                data-bwignore="true"
                data-1p-ignore="true"
                data-lpignore="true"
                data-form-type="other"
                placeholder="https://your-tmdb-rss.workers.dev"
              />
            </div>

            <div class="rsc-field">
              <label>Worker RSS 令牌（私人模式填 RSS_TOKEN，公开留空）</label>
              <div class="rsc-secret-wrap">
                <input
                  v-model.trim="form.worker_rss_token"
                  type="text"
                  class="rsc-secret-input"
                  :class="{ 'is-masked': !showWorkerToken }"
                  autocomplete="off"
                  spellcheck="false"
                  data-bwignore="true"
                  data-1p-ignore="true"
                  data-lpignore="true"
                  data-form-type="other"
                  placeholder="对应 Worker 机密 RSS_TOKEN"
                />
                <button
                  type="button"
                  class="rsc-secret-toggle"
                  :title="showWorkerToken ? '隐藏令牌' : '显示令牌'"
                  @click="showWorkerToken = !showWorkerToken"
                >
                  {{ showWorkerToken ? '隐藏' : '显示' }}
                </button>
              </div>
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

          <!-- Tab 1.5: 订阅黑名单 -->
          <div v-else-if="tab === 'blacklist'" class="rsc-bl-wrap">
            <label class="rsc-switch">
              <input v-model="form.blacklist_hide_cards" type="checkbox" />
              <span>
                <strong>在海报墙隐藏黑名单条目</strong>
                <small>关闭时保留卡片并显示灰色「已屏蔽」角标（可随时取消屏蔽或手动订阅）；开启后在海报墙直接隐藏</small>
              </span>
            </label>

            <div class="rsc-bl-add-row">
              <input
                v-model.trim="blacklistDraft"
                type="text"
                class="rsc-bl-input"
                autocomplete="off"
                data-bwignore="true"
                data-1p-ignore="true"
                data-lpignore="true"
                placeholder="输入片名、关键词（空格表且条件）或 tmdb:12345，回车添加…"
                @keydown.enter.prevent="addBlacklistDraft"
              />
              <button type="button" class="rsc-btn rsc-btn--primary" :disabled="!blacklistDraft" @click="addBlacklistDraft">
                + 添加规则
              </button>
            </div>

            <section class="rsc-bl-card">
              <div class="rsc-bl-card-head">
                <div class="rsc-bl-card-title">
                  <strong>已生效黑名单规则</strong>
                  <span class="rsc-cat-meta" :class="{ 'has-selected': blacklistRuleItems.length > 0 }">
                    {{ blacklistRuleItems.length }} 条
                  </span>
                </div>
                <div class="rsc-bl-card-ops">
                  <button
                    v-if="blacklistRuleItems.length > BLACKLIST_COLLAPSE_LIMIT"
                    type="button"
                    class="rsc-bl-toggle"
                    @click="blacklistExpanded = !blacklistExpanded"
                  >
                    {{ blacklistExpanded ? '收起' : `展开全部 (${blacklistRuleItems.length})` }}
                  </button>
                  <button
                    v-if="blacklistRuleItems.length > 0"
                    type="button"
                    class="rsc-cat-clear"
                    @click="clearBlacklistRules"
                  >
                    清空全部
                  </button>
                </div>
              </div>

              <div v-if="!blacklistRuleItems.length" class="rsc-bl-empty">
                当前暂无黑名单规则。可在上方输入片名/关键词添加，或在海报墙卡片右上角直接点「屏蔽」。
              </div>
              <div v-else class="rsc-bl-tags">
                <span v-for="entry in visibleBlacklistRuleItems" :key="entry.raw" class="rsc-bl-tag" :title="entry.raw">
                  <span class="rsc-bl-tag-main">{{ entry.label }}</span>
                  <small v-if="entry.sub" class="rsc-bl-tag-sub">{{ entry.sub }}</small>
                  <button
                    type="button"
                    class="rsc-bl-tag-del"
                    aria-label="移除规则"
                    @click="removeBlacklistLine(entry.raw)"
                  >
                    ✕
                  </button>
                </span>
                <button
                  v-if="hiddenBlacklistCount > 0"
                  type="button"
                  class="rsc-bl-more"
                  @click="blacklistExpanded = true"
                >
                  +{{ hiddenBlacklistCount }} 条，展开全部
                </button>
              </div>
            </section>

            <div class="rsc-field">
              <label>批量规则编辑（每行一条，# 开头为注释，与上方标签实时同步）</label>
              <textarea
                v-model="form.blacklist_keywords"
                rows="6"
                placeholder="示例：&#10;小猪佩奇&#10;韩国 综艺&#10;tmdb:123456 # 某部不想看的剧&#10;douban:35295960&#10;regex:第[一二]季"
              ></textarea>
            </div>

            <div class="rsc-bl-guide">
              <span><b>片名 / 关键词</b>：不区分大小写，如 <code>真人秀</code></span>
              <span><b>空格「且」条件</b>：如 <code>日本 恐怖</code>（同时包含才屏蔽）</span>
              <span><b>精准 ID</b>：<code>tmdb:</code> / <code>douban:</code> / <code>bgm:</code> / <code>imdb:</code></span>
              <span><b>高级前缀</b>：<code>regex:</code> 正则 · <code>case:</code> 区分大小写</span>
            </div>
          </div>

          <!-- Tab 2/3/4: TMDB / 豆瓣 / 混合 按媒体分类展示（支持折叠与已选预览） -->
          <div v-else-if="isSourceListTab" class="rsc-feed-groups" :class="`rsc-theme--${tab}`">
            <section
              v-for="cat in visibleCategoryGroups"
              :key="cat.key"
              class="rsc-cat-panel"
              :class="[`rsc-cat--${cat.key}`, { 'is-collapsed': isCatCollapsed(cat.key) }]"
            >
              <div class="rsc-cat-head" @click="toggleCatCollapse(cat.key)">
                <div class="rsc-cat-title">
                  <span class="rsc-cat-bar"></span>
                  <strong>{{ cat.label }}</strong>
                  <span class="rsc-cat-meta" :class="{ 'has-selected': cat.selected > 0 }">
                    {{ cat.selected }} / {{ cat.items.length }}
                  </span>
                </div>

                <div v-if="isCatCollapsed(cat.key)" class="rsc-cat-preview">
                  <template v-if="cat.selectedItems.length">
                    <span
                      v-for="sel in cat.selectedItems.slice(0, 3)"
                      :key="sel.value"
                      class="rsc-preview-tag"
                    >
                      {{ sel.title }}
                    </span>
                    <span v-if="cat.selectedItems.length > 3" class="rsc-preview-more">
                      +{{ cat.selectedItems.length - 3 }}
                    </span>
                  </template>
                  <span v-else class="rsc-preview-empty">暂未启用</span>
                </div>

                <div class="rsc-cat-ops">
                  <button
                    v-if="cat.selected > 0"
                    type="button"
                    class="rsc-cat-clear"
                    @click.stop="clearCategory(cat.items)"
                  >
                    清空
                  </button>
                  <span class="rsc-cat-chevron" :class="{ 'is-collapsed': isCatCollapsed(cat.key) }" aria-hidden="true">
                    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
                      <polyline points="6 9 12 15 18 9" />
                    </svg>
                  </span>
                </div>
              </div>
              <div v-show="!isCatCollapsed(cat.key)" class="rsc-cat-body">
                <div class="rsc-check-grid">
                  <label
                    v-for="opt in cat.items"
                    :key="opt.value"
                    class="rsc-check-card"
                    :class="{ 'is-checked': isFeedSelected(opt) }"
                  >
                    <input
                      type="checkbox"
                      class="rsc-sr-checkbox"
                      :checked="isFeedSelected(opt)"
                      @change="toggleFeed(opt)"
                    />
                    <div class="rsc-check-body">
                      <div class="rsc-check-name" :title="opt.title">{{ opt.title }}</div>
                      <div class="rsc-check-desc" :title="opt.desc">{{ opt.desc }}</div>
                    </div>
                    <span class="rsc-check-circle" aria-hidden="true"></span>
                  </label>
                </div>
              </div>
            </section>
          </div>

          <!-- Tab 5: BangumiTV -->
          <div v-else-if="tab === 'bangumi'" class="rsc-theme--bangumi">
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
                <input
                  v-model.trim="form.bgm_api_base"
                  type="text"
                  autocomplete="off"
                  spellcheck="false"
                  data-bwignore="true"
                  data-1p-ignore="true"
                  data-lpignore="true"
                  data-form-type="other"
                  placeholder="https://api.bgm.tv"
                />
              </div>
              <div class="rsc-field">
                <label>Bangumi Access Token（可选）</label>
                <div class="rsc-secret-wrap">
                  <input
                    v-model.trim="form.bgm_access_token"
                    type="text"
                    class="rsc-secret-input"
                    :class="{ 'is-masked': !showBgmToken }"
                    autocomplete="off"
                    spellcheck="false"
                    data-bwignore="true"
                    data-1p-ignore="true"
                    data-lpignore="true"
                    data-form-type="other"
                    placeholder="可选，留空也可访问公开榜单"
                  />
                  <button
                    type="button"
                    class="rsc-secret-toggle"
                    :title="showBgmToken ? '隐藏令牌' : '显示令牌'"
                    @click="showBgmToken = !showBgmToken"
                  >
                    {{ showBgmToken ? '隐藏' : '显示' }}
                  </button>
                </div>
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
            <section class="rsc-cat-panel rsc-cat--anime" :class="{ 'is-collapsed': isCatCollapsed('bgm_anime') }">
              <div class="rsc-cat-head" @click="toggleCatCollapse('bgm_anime')">
                <div class="rsc-cat-title">
                  <span class="rsc-cat-bar"></span>
                  <strong>动漫番剧</strong>
                  <span class="rsc-cat-meta" :class="{ 'has-selected': form.enabled_bgm_feeds.length > 0 }">
                    {{ form.enabled_bgm_feeds.length }} / {{ presets.bangumi.length }}
                  </span>
                </div>
                <div v-if="isCatCollapsed('bgm_anime')" class="rsc-cat-preview">
                  <template v-if="selectedBgmItems.length">
                    <span v-for="sel in selectedBgmItems.slice(0, 3)" :key="sel.value" class="rsc-preview-tag">
                      {{ sel.title }}
                    </span>
                    <span v-if="selectedBgmItems.length > 3" class="rsc-preview-more">
                      +{{ selectedBgmItems.length - 3 }}
                    </span>
                  </template>
                  <span v-else class="rsc-preview-empty">暂未启用</span>
                </div>
                <div class="rsc-cat-ops">
                  <span class="rsc-cat-chevron" :class="{ 'is-collapsed': isCatCollapsed('bgm_anime') }" aria-hidden="true">
                    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
                      <polyline points="6 9 12 15 18 9" />
                    </svg>
                  </span>
                </div>
              </div>
              <div v-show="!isCatCollapsed('bgm_anime')" class="rsc-cat-body">
                <div class="rsc-check-grid">
                  <label
                    v-for="opt in presets.bangumi"
                    :key="opt.value"
                    class="rsc-check-card"
                    :class="{ 'is-checked': form.enabled_bgm_feeds.includes(opt.value) }"
                  >
                    <input v-model="form.enabled_bgm_feeds" type="checkbox" class="rsc-sr-checkbox" :value="opt.value" />
                    <div class="rsc-check-body">
                      <div class="rsc-check-name" :title="opt.title">{{ opt.title }}</div>
                      <div class="rsc-check-desc" :title="opt.desc">{{ opt.desc }}</div>
                    </div>
                    <span class="rsc-check-circle" aria-hidden="true"></span>
                  </label>
                </div>
              </div>
            </section>
          </div>
        </div>

        <div class="rsc-footer">
          <button type="button" class="rsc-btn rsc-btn--ghost" @click="emit('close')">取消</button>
          <button type="button" class="rsc-btn rsc-btn--primary" @click="handleSave">保存配置</button>
        </div>
      </main>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'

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
const activeCategory = ref('all')
const collapsedCats = reactive({})

function catCollapseKey(catKey) {
  return `${tab.value}:${catKey}`
}

function isCatCollapsed(catKey) {
  return !!collapsedCats[catCollapseKey(catKey)]
}

function toggleCatCollapse(catKey) {
  const k = catCollapseKey(catKey)
  collapsedCats[k] = !collapsedCats[k]
}

function selectCategory(catKey) {
  activeCategory.value = catKey
  if (catKey !== 'all') {
    collapsedCats[catCollapseKey(catKey)] = false
  }
}

const allVisibleCollapsed = computed(() => {
  return visibleCategoryGroups.value.length > 0 && visibleCategoryGroups.value.every(g => isCatCollapsed(g.key))
})

function toggleAllCategories() {
  const target = !allVisibleCollapsed.value
  for (const g of visibleCategoryGroups.value) {
    collapsedCats[catCollapseKey(g.key)] = target
  }
}

const generalTabs = [
  { key: 'overview', icon: '▦', label: '运行总览', sub: '运行链路与统计概览', desc: '查看榜单刷新、识别、订阅和记录写入的运行状态' },
  { key: 'basic', icon: '⚙', label: '基础与 Worker', sub: '域名、令牌与刷新计划', desc: '连接自建 RSS Worker 并配置定时刷新与筛选参数' },
  { key: 'blacklist', icon: '⊘', label: '订阅黑名单', sub: '屏蔽不想自动订阅的作品', desc: '命中黑名单的作品不会自动订阅，支持片名、关键词、平台 ID 与正则规则' },
]

const sourceTabs = [
  { key: 'tmdb', label: 'TMDB', sub: '全球影视热度与高分', desc: '按电影、电视剧、动漫、综艺分类勾选 TMDB 榜单' },
  { key: 'douban', label: '豆瓣', sub: '实时热门、口碑与待播', desc: '按电影、电视剧、动漫、综艺分类勾选豆瓣榜单' },
  { key: 'mix', label: '混合榜单', sub: 'TMDB + 豆瓣双源融合', desc: '双榜交替融合去重，保留豆瓣 ID 与 TMDB 元数据' },
  { key: 'bangumi', label: 'BangumiTV', sub: '官方番剧与每日放送', desc: '直连 Bangumi 官方 API 获取当季新番、高分榜与放送表' },
]

const categoryDefs = [
  { key: 'movie', label: '电影' },
  { key: 'tv', label: '电视剧' },
  { key: 'anime', label: '动漫' },
  { key: 'variety', label: '综艺' },
]

const currentTabMeta = computed(() => {
  return [...generalTabs, ...sourceTabs].find(item => item.key === tab.value) || generalTabs[0]
})

const isSourceListTab = computed(() => ['tmdb', 'douban', 'mix'].includes(tab.value))

function switchTab(nextKey) {
  tab.value = nextKey
  activeCategory.value = 'all'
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
  movie_wait_home_release: false,
  movie_release_lead_days: 3,
  movie_release_fallback_days: 45,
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
  blacklist_keywords: '',
  blacklist_hide_cards: false,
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

const blacklistDraft = ref('')
const BLACKLIST_COLLAPSE_LIMIT = 12
const blacklistExpanded = ref(false)
const showWorkerToken = ref(false)
const showBgmToken = ref(false)

const blacklistRuleItems = computed(() => {
  const lines = String(form.blacklist_keywords || '').split(/\r?\n/)
  const out = []
  const seen = new Set()
  for (const line of lines) {
    const raw = line.trim()
    if (!raw || raw.startsWith('#')) continue
    const idMatch = raw.match(/^(tmdb|douban|bgm|bangumi|imdb)\s*[:：]\s*([A-Za-z0-9_-]+)(?:\s+#\s*(.*))?$/i)
    let key = raw.toLowerCase()
    let label = raw
    let sub = ''
    if (idMatch) {
      const pfx = idMatch[1].toLowerCase() === 'bangumi' ? 'bgm' : idMatch[1].toLowerCase()
      const idVal = idMatch[2]
      const note = String(idMatch[3] || '').trim()
      key = `${pfx}:${idVal.toLowerCase()}`
      label = note || `${pfx}:${idVal}`
      sub = note ? `${pfx}:${idVal}` : ''
    }
    if (seen.has(key)) continue
    seen.add(key)
    out.push({ raw, label, sub, key })
  }
  return out
})

const visibleBlacklistRuleItems = computed(() => {
  if (blacklistExpanded.value || blacklistRuleItems.value.length <= BLACKLIST_COLLAPSE_LIMIT) {
    return blacklistRuleItems.value
  }
  return blacklistRuleItems.value.slice(0, BLACKLIST_COLLAPSE_LIMIT)
})

const hiddenBlacklistCount = computed(() => {
  return Math.max(0, blacklistRuleItems.value.length - visibleBlacklistRuleItems.value.length)
})

function addBlacklistDraft() {
  const val = blacklistDraft.value.trim()
  if (!val) return
  const exists = blacklistRuleItems.value.some(it => it.raw.toLowerCase() === val.toLowerCase())
  if (!exists) {
    const cur = String(form.blacklist_keywords || '').replace(/\s+$/, '')
    form.blacklist_keywords = cur ? `${cur}\n${val}` : val
  }
  blacklistDraft.value = ''
}

function removeBlacklistLine(rawRule) {
  const target = String(rawRule || '').trim()
  const lines = String(form.blacklist_keywords || '').split(/\r?\n/)
  form.blacklist_keywords = lines.filter(line => line.trim() !== target).join('\n').replace(/^\n+|\n+$/g, '')
}

function clearBlacklistRules() {
  form.blacklist_keywords = ''
}

function inferCategory(item, bucket) {
  if (item.category) return item.category
  if (bucket === 'movie') return 'movie'
  const id = String(item.value || '').toLowerCase()
  if (id.includes('variety')) return 'variety'
  if (id.includes('anime') || id.includes('animation') || id.includes('bgm_')) return 'anime'
  return 'tv'
}

const allSourceFeeds = computed(() => {
  const movies = (presets.movie || []).map(item => ({
    ...item,
    bucket: item.bucket || 'movie',
    category: inferCategory(item, 'movie'),
  }))
  const tvs = (presets.tv || []).map(item => ({
    ...item,
    bucket: item.bucket || 'tv',
    category: inferCategory(item, 'tv'),
  }))
  return [...movies, ...tvs]
})

function isFeedSelected(opt) {
  const list = opt.bucket === 'movie' ? form.enabled_movie_feeds : form.enabled_tv_feeds
  return list.includes(opt.value)
}

function toggleFeed(opt) {
  const key = opt.bucket === 'movie' ? 'enabled_movie_feeds' : 'enabled_tv_feeds'
  const list = form[key]
  const idx = list.indexOf(opt.value)
  if (idx >= 0) list.splice(idx, 1)
  else list.push(opt.value)
}

function clearCategory(items) {
  for (const opt of items || []) {
    const key = opt.bucket === 'movie' ? 'enabled_movie_feeds' : 'enabled_tv_feeds'
    const idx = form[key].indexOf(opt.value)
    if (idx >= 0) form[key].splice(idx, 1)
  }
}

function sourceItems(sourceKey) {
  if (sourceKey === 'bangumi') return presets.bangumi || []
  return allSourceFeeds.value.filter(item => item.source === sourceKey)
}

function sourceTotalCount(sourceKey) {
  return sourceItems(sourceKey).length
}

function sourceSelectedCount(sourceKey) {
  if (sourceKey === 'bangumi') return form.enabled_bgm_feeds.length
  return sourceItems(sourceKey).filter(item => isFeedSelected(item)).length
}

const selectedBgmItems = computed(() => {
  return (presets.bangumi || []).filter(item => form.enabled_bgm_feeds.includes(item.value))
})

const totalSelectedFeeds = computed(() => {
  return (
    form.enabled_movie_feeds.length +
    form.enabled_tv_feeds.length +
    (form.bgm_enabled ? form.enabled_bgm_feeds.length : 0)
  )
})

const sourceSummaryCards = computed(() => {
  return sourceTabs.map(st => {
    const items = sourceItems(st.key)
    const total = items.length
    const selected = sourceSelectedCount(st.key)
    const percent = total > 0 ? Math.min(100, Math.round((selected / total) * 100)) : 0
    const breakdown = []
    if (st.key === 'bangumi') {
      if (selected > 0) breakdown.push(`番剧 ${selected}`)
    } else {
      for (const def of categoryDefs) {
        const cnt = items.filter(it => it.category === def.key && isFeedSelected(it)).length
        if (cnt > 0) breakdown.push(`${def.label} ${cnt}`)
      }
    }
    return {
      key: st.key,
      label: st.label,
      selected,
      total,
      percent,
      breakdown,
    }
  })
})

const currentSourceCategories = computed(() => {
  const items = sourceItems(tab.value)
  return categoryDefs
    .map(def => {
      const catItems = items.filter(item => item.category === def.key)
      const selectedItems = catItems.filter(item => isFeedSelected(item))
      return {
        ...def,
        items: catItems,
        selectedItems,
        selected: selectedItems.length,
      }
    })
    .filter(group => group.items.length > 0)
})

const visibleCategoryGroups = computed(() => {
  if (activeCategory.value === 'all') return currentSourceCategories.value
  return currentSourceCategories.value.filter(group => group.key === activeCategory.value)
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
  --rs-muted: rgba(var(--v-theme-on-surface, 24, 24, 27), 0.58);
  --rs-border: rgba(var(--v-theme-on-surface, 24, 24, 27), 0.10);
  --rs-soft: rgba(var(--v-theme-on-surface, 24, 24, 27), 0.04);
  --rs-primary: rgb(var(--v-theme-primary, 99, 102, 241));
  --accent: var(--rs-primary);
  background: var(--rs-bg);
  color: var(--rs-fg);
  padding: 18px 22px;
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
}

.rsc-theme--tmdb { --accent: #2563eb; }
.rsc-theme--douban { --accent: #059669; }
.rsc-theme--mix { --accent: #7c3aed; }
.rsc-theme--bangumi { --accent: #7e57c2; }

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

.rsc-layout { display: grid; grid-template-columns: 216px minmax(0, 1fr); gap: 22px; padding-top: 16px; }
.rsc-sidebar { border-right: 1px solid var(--rs-border); padding: 2px 16px 0 0; display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.rsc-nav-group { display: flex; flex-direction: column; gap: 4px; }
.rsc-sidebar-title { font-size: 11px; font-weight: 700; letter-spacing: 0.4px; color: var(--rs-muted); margin: 0 10px 4px; }

.rsc-nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  border: 1px solid transparent;
  background: transparent;
  color: var(--rs-fg);
  text-align: left;
  border-radius: 11px;
  padding: 9px 11px;
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease, color 0.15s ease;
}
.rsc-nav-item:hover { background: var(--rs-soft); }
.rsc-nav-item.is-active {
  background: color-mix(in srgb, var(--rs-primary) 13%, var(--rs-bg));
  border-color: color-mix(in srgb, var(--rs-primary) 24%, transparent);
  color: var(--rs-primary);
}
.rsc-nav-item--tmdb.is-active { background: rgba(37, 99, 235, 0.10); border-color: rgba(37, 99, 235, 0.24); color: #2563eb; }
.rsc-nav-item--douban.is-active { background: rgba(5, 150, 105, 0.10); border-color: rgba(5, 150, 105, 0.24); color: #059669; }
.rsc-nav-item--mix.is-active { background: rgba(124, 58, 237, 0.10); border-color: rgba(124, 58, 237, 0.24); color: #7c3aed; }
.rsc-nav-item--bangumi.is-active { background: rgba(126, 87, 194, 0.11); border-color: rgba(126, 87, 194, 0.25); color: #7e57c2; }

.rsc-nav-icon { width: 20px; text-align: center; font-size: 16px; line-height: 1; opacity: 0.82; flex: 0 0 20px; }
.rsc-nav-dot { width: 9px; height: 9px; border-radius: 50%; flex: 0 0 9px; margin: 0 5px; }
.rsc-dot--tmdb { background: #2563eb; box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.16); }
.rsc-dot--douban { background: #059669; box-shadow: 0 0 0 3px rgba(5, 150, 105, 0.16); }
.rsc-dot--mix { background: #7c3aed; box-shadow: 0 0 0 3px rgba(124, 58, 237, 0.16); }
.rsc-dot--bangumi { background: #7e57c2; box-shadow: 0 0 0 3px rgba(126, 87, 194, 0.18); }

.rsc-nav-copy { display: flex; flex-direction: column; gap: 2px; min-width: 0; flex: 1; }
.rsc-nav-copy strong { font-size: 13px; line-height: 1.28; }
.rsc-nav-copy small { color: var(--rs-muted); font-size: 10px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.rsc-nav-count {
  font-size: 11px;
  font-weight: 700;
  min-width: 20px;
  height: 20px;
  padding: 0 6px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--rs-soft);
  color: currentColor;
}

.rsc-sidebar-note { margin-top: auto; padding: 11px 12px; border: 1px solid var(--rs-border); border-radius: 11px; display: flex; flex-direction: column; gap: 4px; background: var(--rs-soft); }
.rsc-sidebar-note strong { font-size: 11px; }
.rsc-sidebar-note span { color: var(--rs-muted); font-size: 10px; line-height: 1.5; }

.rsc-main { min-width: 0; display: flex; flex-direction: column; }
.rsc-section-head {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0 0 12px;
  padding-right: 12px;
}
.rsc-section-top {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.rsc-section-head h4 { margin: 0; font-size: 17px; font-weight: 700; line-height: 1.25; }
.rsc-section-head p { margin: 0; color: var(--rs-muted); font-size: 12px; }

.rsc-cat-bar-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.rsc-head-right { display: flex; align-items: center; gap: 8px; flex-shrink: 0; margin-left: auto; }
.rsc-collapse-all-btn {
  border: 1px solid var(--rs-border);
  background: var(--rs-bg);
  color: var(--rs-muted);
  font-size: 12px;
  font-weight: 600;
  height: 32px;
  padding: 0 12px;
  border-radius: 9px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  transition: all 0.15s ease;
}
.rsc-collapse-all-btn:hover { color: var(--rs-fg); border-color: color-mix(in srgb, var(--rs-fg) 24%, transparent); background: var(--rs-soft); }
.rsc-cat-pills {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  background: var(--rs-soft);
  padding: 3px;
  border-radius: 10px;
  border: 1px solid var(--rs-border);
}
.rsc-cat-pill {
  --pill-color: var(--rs-primary);
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--rs-muted);
  font-size: 12px;
  font-weight: 600;
  height: 26px;
  padding: 0 11px;
  border-radius: 7px;
  cursor: pointer;
  transition: all 0.16s ease;
}
.rsc-cat-pill--movie { --pill-color: #3b82f6; }
.rsc-cat-pill--tv { --pill-color: #0d9488; }
.rsc-cat-pill--anime { --pill-color: #8b5cf6; }
.rsc-cat-pill--variety { --pill-color: #f59e0b; }
.rsc-cat-pill-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--pill-color);
  opacity: 0.8;
}
.rsc-cat-pill-num {
  font-style: normal;
  font-size: 10px;
  font-weight: 700;
  padding: 0 5px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--pill-color) 16%, transparent);
  color: var(--pill-color);
}
.rsc-cat-pill:hover { color: var(--rs-fg); background: color-mix(in srgb, var(--pill-color) 8%, transparent); }
.rsc-cat-pill.is-active {
  background: var(--rs-bg);
  color: var(--pill-color);
  border-color: color-mix(in srgb, var(--pill-color) 32%, transparent);
  box-shadow: 0 1px 3px color-mix(in srgb, var(--pill-color) 14%, rgba(15, 23, 42, 0.08));
}
.rsc-cat-pill--all.is-active { color: var(--rs-fg); border-color: var(--rs-border); }
.rsc-selected-pill {
  font-size: 12px;
  color: var(--rs-muted);
  height: 32px;
  padding: 0 11px;
  border-radius: 9px;
  background: var(--rs-soft);
  border: 1px solid var(--rs-border);
  display: inline-flex;
  align-items: center;
  gap: 3px;
}
.rsc-selected-pill b { color: var(--rs-fg); }

.rsc-content {
  height: 500px;
  max-height: calc(100vh - 280px);
  box-sizing: border-box;
  overflow-y: auto;
  padding: 2px 12px 4px 0;
  scrollbar-gutter: stable;
}

.rsc-feed-groups { display: flex; flex-direction: column; gap: 11px; }
.rsc-cat-panel {
  --cat-color: var(--accent);
  border: 1px solid var(--rs-border);
  border-radius: 14px;
  background: var(--rs-bg);
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.035);
  overflow: hidden;
  transition: border-color 0.16s ease, box-shadow 0.16s ease;
}
.rsc-cat-panel:hover {
  border-color: color-mix(in srgb, var(--cat-color) 28%, var(--rs-border));
}
.rsc-cat--movie { --cat-color: #3b82f6; }
.rsc-cat--tv { --cat-color: #0d9488; }
.rsc-cat--anime { --cat-color: #8b5cf6; }
.rsc-cat--variety { --cat-color: #f59e0b; }

.rsc-cat-head {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 13px 15px;
  cursor: pointer;
  user-select: none;
  transition: background 0.15s ease;
}
.rsc-cat-head:hover { background: var(--rs-soft); }
.rsc-cat-title { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
.rsc-cat-bar { width: 3.5px; height: 15px; border-radius: 999px; background: var(--cat-color); }
.rsc-cat-title strong { font-size: 14px; font-weight: 700; color: var(--rs-fg); }
.rsc-cat-meta {
  font-size: 11px;
  font-weight: 600;
  color: var(--rs-muted);
  padding: 1px 8px;
  border-radius: 999px;
  background: var(--rs-soft);
  border: 1px solid var(--rs-border);
}
.rsc-cat-meta.has-selected {
  color: var(--cat-color);
  border-color: color-mix(in srgb, var(--cat-color) 32%, transparent);
  background: color-mix(in srgb, var(--cat-color) 10%, var(--rs-bg));
}

.rsc-cat-preview {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex: 1;
  overflow: hidden;
}
.rsc-preview-tag {
  font-size: 11px;
  font-weight: 600;
  color: var(--cat-color);
  background: color-mix(in srgb, var(--cat-color) 9%, var(--rs-bg));
  border: 1px solid color-mix(in srgb, var(--cat-color) 24%, transparent);
  padding: 2px 9px;
  border-radius: 999px;
  white-space: nowrap;
  max-width: 150px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.rsc-preview-more {
  font-size: 11px;
  font-weight: 700;
  color: var(--rs-muted);
  white-space: nowrap;
}
.rsc-preview-empty {
  font-size: 11px;
  color: var(--rs-muted);
  opacity: 0.72;
}

.rsc-cat-ops { display: flex; align-items: center; gap: 6px; margin-left: auto; flex-shrink: 0; }
.rsc-cat-clear {
  border: 0;
  background: transparent;
  color: var(--rs-muted);
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
  padding: 3px 8px;
  border-radius: 6px;
}
.rsc-cat-clear:hover { color: #ef4444; background: rgba(239, 68, 68, 0.08); }
.rsc-cat-chevron {
  width: 26px;
  height: 26px;
  border-radius: 8px;
  color: var(--rs-muted);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: transform 0.2s ease, background 0.15s ease, color 0.15s ease;
}
.rsc-cat-head:hover .rsc-cat-chevron { background: var(--rs-bg); color: var(--rs-fg); }
.rsc-cat-chevron.is-collapsed { transform: rotate(-90deg); }

.rsc-cat-body {
  padding: 12px 14px 14px;
  border-top: 1px solid var(--rs-border);
  background: var(--rs-soft);
}

.rsc-check-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  align-content: start;
}

.rsc-check-card {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 58px;
  box-sizing: border-box;
  padding: 11px 13px;
  border-radius: 12px;
  border: 1px solid var(--rs-border);
  background: var(--rs-bg);
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
  cursor: pointer;
  overflow: hidden;
  transition: border-color 0.18s ease, background 0.18s ease, box-shadow 0.18s ease, transform 0.18s ease;
}
.rsc-check-card::before {
  content: '';
  position: absolute;
  left: 0;
  top: 10px;
  bottom: 10px;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: var(--cat-color);
  opacity: 0;
  transition: opacity 0.18s ease;
}
.rsc-check-card:hover {
  border-color: color-mix(in srgb, var(--cat-color) 42%, var(--rs-border));
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.06);
  transform: translateY(-1px);
}
.rsc-check-card.is-checked {
  border-color: color-mix(in srgb, var(--cat-color) 52%, var(--rs-border));
  background: linear-gradient(135deg, color-mix(in srgb, var(--cat-color) 9%, var(--rs-bg)), var(--rs-bg) 72%);
  box-shadow: 0 4px 14px color-mix(in srgb, var(--cat-color) 14%, transparent);
}
.rsc-check-card.is-checked::before { opacity: 1; }
.rsc-sr-checkbox {
  position: absolute;
  opacity: 0;
  width: 1px;
  height: 1px;
  pointer-events: none;
}
.rsc-check-circle {
  flex: 0 0 20px;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  border: 1.6px solid color-mix(in srgb, var(--rs-fg) 22%, transparent);
  background: var(--rs-bg);
  position: relative;
  transition: all 0.16s ease;
}
.rsc-check-card:hover .rsc-check-circle {
  border-color: color-mix(in srgb, var(--cat-color) 55%, transparent);
}
.rsc-check-card.is-checked .rsc-check-circle {
  border-color: var(--cat-color);
  background: var(--cat-color);
  box-shadow: 0 2px 6px color-mix(in srgb, var(--cat-color) 38%, transparent);
}
.rsc-check-card.is-checked .rsc-check-circle::after {
  content: '';
  position: absolute;
  width: 5px;
  height: 9px;
  left: 6.5px;
  top: 3px;
  border: solid #fff;
  border-width: 0 2px 2px 0;
  transform: rotate(45deg);
}
.rsc-check-body { min-width: 0; flex: 1; }
.rsc-check-name {
  font-size: 13px;
  font-weight: 650;
  line-height: 1.32;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  transition: color 0.15s ease;
}
.rsc-check-card.is-checked .rsc-check-name { color: color-mix(in srgb, var(--cat-color) 78%, var(--rs-fg)); }
.rsc-check-desc {
  font-size: 11px;
  color: var(--rs-muted);
  margin-top: 3px;
  line-height: 1.3;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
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
  gap: 11px;
  font-size: 13px;
  cursor: pointer;
  min-height: 50px;
  box-sizing: border-box;
  padding: 11px 14px;
  border: 1px solid var(--rs-border);
  border-radius: 12px;
  background: var(--rs-soft);
  transition: border-color 0.16s ease, background 0.16s ease, box-shadow 0.16s ease;
}
.rsc-switch:hover {
  border-color: color-mix(in srgb, var(--rs-primary) 42%, var(--rs-border));
}
.rsc-switch:has(input:checked) {
  border-color: color-mix(in srgb, var(--rs-primary) 45%, var(--rs-border));
  background: color-mix(in srgb, var(--rs-primary) 7%, var(--rs-bg));
}
.rsc-switch span { display: flex; flex-direction: column; gap: 3px; line-height: 1.35; }
.rsc-switch small { color: var(--rs-muted); font-size: 11px; }
.rsc-switch--action { border-color: color-mix(in srgb, #8b5cf6 34%, var(--rs-border)); }
.rsc-switch input[type='checkbox'] {
  appearance: none;
  -webkit-appearance: none;
  position: relative;
  flex: 0 0 38px;
  width: 38px;
  height: 22px;
  margin: 0;
  border: none;
  border-radius: 999px;
  background: #e2e8f0;
  cursor: pointer;
  outline: none;
  transition: background-color 0.2s ease, box-shadow 0.2s ease;
}
.rsc-switch input[type='checkbox']::after {
  content: '';
  position: absolute;
  top: 3px;
  left: 3px;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: #ffffff;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.22);
  transition: transform 0.2s cubic-bezier(0.22, 1, 0.36, 1);
}
.rsc-switch input[type='checkbox']:checked {
  background: var(--rs-primary);
  box-shadow: 0 2px 6px color-mix(in srgb, var(--rs-primary) 34%, transparent);
}
.rsc-switch input[type='checkbox']:checked::after {
  transform: translateX(16px);
}
.rsc-switch input[type='checkbox']:focus-visible {
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--rs-primary) 26%, transparent);
}
.rsc-root.rsc-root--dark .rsc-switch input[type='checkbox'] {
  background: rgba(148, 163, 184, 0.28);
}
.rsc-root.rsc-root--dark .rsc-switch input[type='checkbox']:checked {
  background: var(--rs-primary);
}

.rsc-field { display: flex; flex-direction: column; gap: 5px; transition: opacity 0.16s ease; }
.rsc-field.is-muted { opacity: 0.56; }
.rsc-field label { font-size: 12px; font-weight: 600; color: var(--rs-muted); }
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
.rsc-field textarea:focus { border-color: var(--rs-primary); }

.rsc-secret-wrap {
  position: relative;
  display: flex;
  align-items: center;
}
.rsc-secret-input {
  width: 100%;
  padding-right: 52px !important;
}
.rsc-secret-input.is-masked {
  -webkit-text-security: disc;
}
.rsc-secret-toggle {
  position: absolute;
  right: 6px;
  border: 0;
  background: transparent;
  color: var(--rs-muted);
  font-size: 11px;
  font-weight: 600;
  padding: 4px 7px;
  border-radius: 6px;
  cursor: pointer;
}
.rsc-secret-toggle:hover {
  color: var(--rs-fg);
  background: var(--rs-soft);
}

.rsc-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 14px;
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

@media (max-width: 980px) {
  .rsc-layout { grid-template-columns: 184px minmax(0, 1fr); gap: 16px; }
  .rsc-check-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}

@media (max-width: 600px) {
  .rsc-root { padding: 14px; }
  .rsc-layout { display: block; }
  .rsc-sidebar { border-right: 0; padding: 0; margin-bottom: 14px; flex-direction: row; overflow-x: auto; gap: 6px; }
  .rsc-nav-group { flex-direction: row; }
  .rsc-sidebar-title, .rsc-sidebar-note, .rsc-nav-copy small { display: none; }
  .rsc-nav-item { width: auto; white-space: nowrap; padding: 7px 10px; }
  .rsc-check-grid { grid-template-columns: 1fr; }
  .rsc-content { height: clamp(380px, 58vh, 520px); }
}

/* 深色主题适配 */
:global(html.v-theme--dark) .rsc-root,
:global(html[data-color-scheme="dark"]) .rsc-root,
:global(html[data-theme="dark"]) .rsc-root,
:global(body.dark) .rsc-root,
.rsc-root.rsc-root--dark {
  --rs-bg: #151922;
  --rs-fg: #eef2f7;
  --rs-muted: #9aa5b5;
  --rs-border: rgba(226, 232, 240, 0.13);
  --rs-soft: rgba(148, 163, 184, 0.09);
  color-scheme: dark;
  background: var(--rs-bg);
}
.rsc-root.rsc-root--dark .rsc-cat-panel { background: #1a2130; border-color: rgba(226, 232, 240, 0.12); }
.rsc-root.rsc-root--dark .rsc-cat-body { background: rgba(15, 23, 42, 0.45); border-top-color: rgba(226, 232, 240, 0.10); }
.rsc-root.rsc-root--dark .rsc-check-card { background: #1d2432; border-color: rgba(226, 232, 240, 0.12); color: #eef2f7; }
.rsc-root.rsc-root--dark .rsc-check-card.is-checked { background: linear-gradient(135deg, color-mix(in srgb, var(--cat-color) 20%, #1d2432), #1d2432 76%); border-color: color-mix(in srgb, var(--cat-color) 62%, rgba(226, 232, 240, 0.2)); }
.rsc-root.rsc-root--dark .rsc-check-circle { background: #242c3d; border-color: rgba(226, 232, 240, 0.24); }
.rsc-root.rsc-root--dark .rsc-check-desc { color: #9aa5b5; }
.rsc-root.rsc-root--dark .rsc-field input,
.rsc-root.rsc-root--dark .rsc-field select,
.rsc-root.rsc-root--dark .rsc-field textarea { background: #1d2430; color: #eef2f7; border-color: rgba(226, 232, 240, 0.16); }

/* 运行总览（多源榜单专属仪表盘） */
.rsc-overview { display: flex; flex-direction: column; gap: 14px; }

.rsc-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 16px 18px;
  border-radius: 14px;
  border: 1px solid color-mix(in srgb, var(--rs-primary) 22%, var(--rs-border));
  background: linear-gradient(125deg, color-mix(in srgb, var(--rs-primary) 9%, var(--rs-bg)), var(--rs-bg) 58%, color-mix(in srgb, #10b981 6%, var(--rs-bg)));
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
}
.rsc-hero-main { display: flex; flex-direction: column; gap: 7px; min-width: 0; }
.rsc-hero-status { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.rsc-hero-dot { width: 8px; height: 8px; border-radius: 50%; background: #94a3b8; }
.rsc-hero-dot.is-live { background: #10b981; box-shadow: 0 0 0 4px rgba(16, 185, 129, 0.18); }
.rsc-hero-dot.is-busy { background: var(--rs-primary); box-shadow: 0 0 0 4px rgba(99, 102, 241, 0.22); }
.rsc-hero-badge { font-size: 14px; font-weight: 700; color: var(--rs-fg); }
.rsc-hero-mode {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--rs-soft);
  color: var(--rs-muted);
  border: 1px solid var(--rs-border);
}
.rsc-hero-time { font-size: 12px; color: var(--rs-muted); }
.rsc-hero-time b { color: var(--rs-fg); font-weight: 600; }

.rsc-hero-kpis {
  display: grid;
  grid-template-columns: repeat(4, minmax(64px, auto));
  gap: 0;
  flex-shrink: 0;
  background: var(--rs-bg);
  border: 1px solid var(--rs-border);
  border-radius: 12px;
  padding: 8px 4px;
}
.rsc-kpi {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 2px 14px;
  border-right: 1px solid var(--rs-border);
}
.rsc-kpi:last-child { border-right: 0; }
.rsc-kpi strong { font-size: 20px; font-weight: 750; line-height: 1.15; color: var(--rs-fg); }
.rsc-kpi span { font-size: 10px; color: var(--rs-muted); margin-top: 2px; white-space: nowrap; }
.rsc-kpi--ok strong { color: #10b981; }
.rsc-kpi--err strong { color: #ef4444; }

.rsc-sources-block { display: flex; flex-direction: column; gap: 9px; }
.rsc-block-label { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
.rsc-block-label span { font-size: 13px; font-weight: 700; color: var(--rs-fg); }
.rsc-block-label small { font-size: 11px; color: var(--rs-muted); }

.rsc-source-cards { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
.rsc-src-card {
  --src-c: var(--rs-primary);
  display: flex;
  flex-direction: column;
  gap: 8px;
  text-align: left;
  padding: 12px 13px;
  border-radius: 12px;
  border: 1px solid var(--rs-border);
  background: var(--rs-bg);
  cursor: pointer;
  transition: border-color 0.16s ease, transform 0.16s ease, box-shadow 0.16s ease;
}
.rsc-src-card--tmdb { --src-c: #2563eb; }
.rsc-src-card--douban { --src-c: #059669; }
.rsc-src-card--mix { --src-c: #7c3aed; }
.rsc-src-card--bangumi { --src-c: #7e57c2; }
.rsc-src-card:hover {
  border-color: color-mix(in srgb, var(--src-c) 50%, var(--rs-border));
  box-shadow: 0 4px 12px color-mix(in srgb, var(--src-c) 12%, transparent);
  transform: translateY(-1px);
}
.rsc-src-card-top { display: flex; align-items: center; gap: 7px; }
.rsc-src-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--src-c); flex: 0 0 8px; }
.rsc-src-card-top strong { font-size: 13px; font-weight: 700; color: var(--rs-fg); flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.rsc-src-card-top em { font-style: normal; font-size: 11px; font-weight: 600; color: var(--rs-muted); }
.rsc-src-bar { height: 4px; border-radius: 999px; background: var(--rs-soft); overflow: hidden; }
.rsc-src-bar span { display: block; height: 100%; border-radius: 999px; background: var(--src-c); transition: width 0.25s ease; }
.rsc-src-tags { display: flex; flex-wrap: wrap; gap: 4px; min-height: 20px; align-items: center; }
.rsc-src-tag {
  font-size: 10px;
  font-weight: 600;
  color: var(--src-c);
  background: color-mix(in srgb, var(--src-c) 10%, var(--rs-bg));
  padding: 1px 6px;
  border-radius: 5px;
}
.rsc-src-empty { font-size: 11px; color: var(--rs-muted); }

.rsc-bento { display: grid; grid-template-columns: 0.9fr 1.1fr; gap: 12px; }
.rsc-bento-card {
  border: 1px solid var(--rs-border);
  border-radius: 13px;
  background: var(--rs-bg);
  padding: 14px 16px;
}
.rsc-bento-card h5 { margin: 0 0 10px; font-size: 13px; font-weight: 700; color: var(--rs-fg); }
.rsc-kv {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 0;
  border-bottom: 1px solid var(--rs-border);
  font-size: 12px;
  color: var(--rs-muted);
}
.rsc-kv:last-child { border-bottom: 0; padding-bottom: 0; }
.rsc-kv b { color: var(--rs-fg); font-weight: 600; }
.rsc-kv b.is-ok { color: #059669; }
.rsc-kv b.is-warn { color: #d97706; }
.rsc-kv code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11px;
  padding: 2px 7px;
  border-radius: 6px;
  background: var(--rs-soft);
  color: var(--rs-fg);
}

.rsc-guard-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 9px; }
.rsc-guard-list li { display: flex; align-items: flex-start; gap: 9px; }
.rsc-guard-ico {
  flex: 0 0 18px;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: rgba(16, 185, 129, 0.13);
  color: #059669;
  font-size: 11px;
  font-weight: 800;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  margin-top: 1px;
}
.rsc-guard-ico.is-off {
  background: var(--rs-soft);
  color: var(--rs-muted);
}
.rsc-guard-list strong { display: block; font-size: 12px; font-weight: 650; color: var(--rs-fg); line-height: 1.3; }
.rsc-guard-list small { display: block; font-size: 11px; color: var(--rs-muted); margin-top: 2px; line-height: 1.4; }

.rsc-root.rsc-root--dark .rsc-hero {
  background: linear-gradient(125deg, rgba(99, 102, 241, 0.16), #1a2130 58%, rgba(16, 185, 129, 0.10));
}
.rsc-root.rsc-root--dark .rsc-hero-kpis,
.rsc-root.rsc-root--dark .rsc-src-card,
.rsc-root.rsc-root--dark .rsc-bento-card,
.rsc-root.rsc-root--dark .rsc-bl-card { background: #1a2130; border-color: rgba(226, 232, 240, 0.12); }

/* 订阅黑名单 */
.rsc-nav-count--bl { background: rgba(239, 68, 68, 0.14); color: #dc2626; }
.rsc-bl-wrap { display: flex; flex-direction: column; gap: 13px; }
.rsc-bl-add-row { display: flex; gap: 10px; align-items: center; }
.rsc-bl-input {
  flex: 1;
  min-width: 0;
  border: 1px solid var(--rs-border);
  background: var(--rs-soft);
  color: var(--rs-fg);
  border-radius: 9px;
  padding: 9px 12px;
  font-size: 13px;
  outline: none;
}
.rsc-bl-input:focus { border-color: var(--rs-primary); }
.rsc-root.rsc-root--dark .rsc-bl-input { background: #1d2430; color: #eef2f7; border-color: rgba(226, 232, 240, 0.16); }

.rsc-bl-card {
  border: 1px solid var(--rs-border);
  border-radius: 13px;
  background: var(--rs-bg);
  padding: 13px 15px;
}
.rsc-bl-card-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 10px; }
.rsc-bl-card-title { display: flex; align-items: center; gap: 8px; }
.rsc-bl-card-title strong { font-size: 13px; font-weight: 700; }
.rsc-bl-card-ops { display: flex; align-items: center; gap: 10px; flex-shrink: 0; }
.rsc-bl-toggle {
  border: 0;
  background: transparent;
  color: var(--rs-primary);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  padding: 2px 4px;
  border-radius: 6px;
}
.rsc-bl-toggle:hover { background: color-mix(in srgb, var(--rs-primary) 10%, transparent); }
.rsc-bl-more {
  display: inline-flex;
  align-items: center;
  padding: 4px 11px;
  border-radius: 999px;
  border: 1px dashed color-mix(in srgb, var(--rs-primary) 42%, var(--rs-border));
  background: color-mix(in srgb, var(--rs-primary) 7%, var(--rs-bg));
  color: var(--rs-primary);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease;
}
.rsc-bl-more:hover {
  background: color-mix(in srgb, var(--rs-primary) 13%, var(--rs-bg));
  border-color: var(--rs-primary);
}
.rsc-bl-empty { font-size: 12px; color: var(--rs-muted); padding: 6px 0 2px; }
.rsc-bl-tags { display: flex; flex-wrap: wrap; gap: 7px; }
.rsc-bl-tag {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  padding: 4px 8px 4px 10px;
  border-radius: 999px;
  border: 1px solid color-mix(in srgb, #ef4444 26%, var(--rs-border));
  background: color-mix(in srgb, #ef4444 7%, var(--rs-bg));
  font-size: 12px;
}
.rsc-bl-tag-main { font-weight: 600; color: var(--rs-fg); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 190px; }
.rsc-bl-tag-sub { font-size: 10px; color: var(--rs-muted); font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
.rsc-bl-tag-del {
  border: 0;
  background: transparent;
  color: var(--rs-muted);
  cursor: pointer;
  font-size: 11px;
  line-height: 1;
  padding: 2px 3px;
  border-radius: 50%;
}
.rsc-bl-tag-del:hover { color: #dc2626; background: rgba(239, 68, 68, 0.14); }
.rsc-bl-guide {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px 14px;
  padding: 10px 13px;
  border-radius: 10px;
  background: var(--rs-soft);
  border: 1px solid var(--rs-border);
  font-size: 11px;
  color: var(--rs-muted);
}
.rsc-bl-guide b { color: var(--rs-fg); font-weight: 650; }
.rsc-bl-guide code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 10.5px;
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--rs-bg);
  border: 1px solid var(--rs-border);
  color: var(--rs-fg);
}

@media (max-width: 960px) {
  .rsc-hero { flex-direction: column; align-items: stretch; }
  .rsc-source-cards { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 600px) {
  .rsc-bento { grid-template-columns: 1fr; }
  .rsc-hero-kpis { grid-template-columns: repeat(2, 1fr); gap: 8px; }
  .rsc-kpi { border-right: 0; }
}
</style>
