<p align="center">
  <img src="icons/rankingsubscribe_icon.png" width="96" height="96" alt="榜单订阅助手图标" />
</p>

<h1 align="center">MoviePilot 榜单订阅助手（RankingSubscribe）</h1>

<p align="center">
  面向 <b>MoviePilot V3</b> 的原生 Vue 3 多源影视榜单聚合与自动订阅插件<br/>
  支持 <b>TMDB RSS · 豆瓣榜单 · TMDB+豆瓣混合榜 · BangumiTV 官方 API</b>
</p>

---

## 核心亮点

- **原生 Vue 3 联邦前端 + 左侧全页入口**
  - 支持 MoviePilot V3 插件弹窗与主菜单 **「发现 → 榜单订阅」** 独立全页双模式，完整适配深浅色主题。
  - 构建产物采用内容哈希目录（`dist/assets/r<hash>/` + `dist/federation.json`），更新插件后普通刷新即加载最新 UI。
- **高颜值影视海报墙与氛围顶部**
  - 桌面端 **10 列等宽海报墙**，默认整齐展示前 10 部（超过 10 部可点「查看全部」向下 10 列展开）；点击任意海报直达 MoviePilot 媒体详情页（豆瓣/Bangumi 剧集自动去季号反查 TMDB ID，完整显示季度与集数）。
  - 顶部采用 **电影氛围焦点卡 + 极简 7 天热力点阵日历 + 最近订阅**，并支持一键「收起概览」切至纯粹海报墙。
- **数据源与媒体类型清晰分组的配置页**
  - 左侧按 **TMDB / 豆瓣 / 混合榜单 / BangumiTV** 分组并实时显示已选数量；右侧按 **电影 / 电视剧 / 动漫 / 综艺** 分区，支持折叠、折叠态已选标签预览及多源运行总览仪表盘。
- **4 线程并发识别与精准状态管理**
  - 单榜识别阶段采用 **4 线程并发**（去重与订阅按原榜顺序串行执行），大幅缩短刷新耗时。
  - 严格区分 **蓝色「已入库」**（媒体库实际存在）与 **绿色「已订阅」**（已在订阅列表），打开页面按当前海报 ID/标题定向查询本地媒体库与订阅表实时校准（严格分源且剧集按季匹配）。
  - 支持 **TMDB 剧集组（Episode Group type=6）自动回退**、**电影数字/实体发行日防空挂门控**、**订阅黑名单（含海报墙即时隐藏与卡片一键屏蔽）** 及 **取消订阅不回订保护**。
- **全面覆盖 78 个预置榜单 + 自定义 RSS**
  - **TMDB（36 榜）**：19 个电影榜（全球/华语/外语/地区/院线/数字/高分/类型）+ 17 个剧集/国漫/日漫/本季新番/国产综艺榜。
  - **豆瓣（24 榜）**：9 个电影榜（热门/最新/一周口碑/热映/即将上映/Top 250/国产/欧美/日韩）+ 15 个剧集/动漫/综艺榜（含实时热门、即将上映剧集、华语口碑剧集、全球口碑剧集、各地区剧集、动画与综艺）。
  - **混合榜单（13 榜）**：TMDB 与豆瓣双源交替融合去重。
  - **BangumiTV（5 榜）**：直连官方 API（当前季度番剧、热门动画、高评分动画、排名榜、每日放送），低置信度条目自动进入「待确认」列表。
  - **自定义 RSS**：支持任意第三方 RSS 源扩展。

---

## 兼容要求

- **MoviePilot 版本**：仅支持 **MoviePilot V3（`>=3.0.0`）**。
- **安全与隐私**：
  - 管理员权限保护（`auth_level = 1`），所有接口使用 Bearer 鉴权（`auth: bear`），刷新/订阅/黑名单/清空等写操作在 MoviePilot V3 宿主中自动校验超级管理员身份，普通用户仅可只读浏览。
  - 支持自建 Cloudflare Worker 私人模式 `RSS_TOKEN`，日志与前端展示自动脱敏，不泄露任何个人域名与密钥。

---

## 安装与更新

### 方式一：通过 GitHub 插件仓库安装（推荐）
1. 在 MoviePilot V3 进入 **插件 → 插件市场 → 插件仓库设置**，添加仓库地址：
   ```text
   https://github.com/wanpijun2/mp-custom-plugins/
   ```
2. 刷新插件市场，搜索 **「榜单订阅助手」** 安装；后续发版在插件市场一键更新即可（更新 UI 后按一次 `F5` 刷新浏览器生效）。

### 方式二：手动安装
1. 将本仓库中的 `plugins.v3/rankingsubscribe`（V3 插件运行时目录）完整复制到 MoviePilot 容器/宿主的插件目录 `app/plugins/rankingsubscribe/`。
2. 重启 MoviePilot 并在插件页启用。

---

## 主要配置项

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| 启用插件 (`enabled`) | `false` | 开启后在左侧「发现」导航栏显示全页入口 |
| 允许自动订阅 (`auto_subscribe`) | `false` | 关闭时仅展示海报墙，可在海报上手动点「+ 订阅」 |
| 定时刷新 (`schedule_enabled` / `cron`) | `true` / `0 8 * * *` | 标准 5 位 Cron 定时任务 |
| 汇总通知 (`notify`) | `true` | 每次刷新仅发送 1 条汇总通知，不刷屏 |
| 仅处理电影 (`only_movie`) | `false` | 开启后跳过剧集、动漫与 BangumiTV |
| RSS Worker 基础地址 (`worker_base_url`) | 空 | 填写自建 Worker 域名（如 `https://your-worker.workers.dev`） |
| Worker RSS 令牌 (`worker_rss_token`) | 空 | 私人模式填写 Worker 的 `RSS_TOKEN`，公开模式留空 |
| 每榜条数 / 最低评分 / 最低人数 | `10` / 空 / 空 | 统一控制抓取条数与质量过滤阈值 |
| 剧集订阅季策略 (`tv_season_mode`) | `auto` | 自动识别季号 / 仅第 1 季 / 最新季追更 |
| 自定义 RSS 榜单 (`custom_feeds_text`) | 空 | 每行一条：`名称\|movie或tv\|来源\|完整URL\|数量\|订阅(1或0)` |
| BangumiTV 配置 | `https://api.bgm.tv` | 支持官方公开接口与可选 Access Token |

---

## 仓库结构

```text
mp-custom-plugins/
├── package.v3.json                     # MoviePilot V3 插件市场索引
├── README.md                           # 用户使用说明
├── MAINTENANCE.md                      # 维护与开发手册（含 MoviePilot V3 官方文档索引）
├── TEST_REPORT.md                      # 自动化测试报告
├── icons/
│   └── rankingsubscribe_icon.png       # 插件图标（256×256 透明 PNG）
├── frontend/                           # Vue 3 + Vite Module Federation 前端源码
│   └── src/components/
│       ├── Page.vue                    # 首页海报墙与焦点日历
│       ├── AppPage.vue                 # 左侧导航全页入口包装
│       └── Config.vue                  # 分数据源与媒体类型配置页 + 运行总览
├── plugins.v3/rankingsubscribe/        # MoviePilot V3 插件运行时目录
│   ├── __init__.py                     # 主插件类、V3 API 与实时媒体库校准
│   ├── api_models.py                   # 动态 API 统一响应模型
│   ├── auth_helpers.py                 # 管理员判断与多用户订阅范围
│   ├── presets.py                      # 78 个预置榜单定义（TMDB / 豆瓣 / 混合 / Bangumi）
│   ├── models.py                       # 数据模型、去重键与日志脱敏
│   ├── rss_parser.py                   # RSS/XML 解析器
│   ├── bangumi_client.py               # BangumiTV 官方 API 客户端
│   ├── service.py                      # 4 线程并发识别、跨榜去重、订阅与通知引擎
│   ├── ui.py                           # 默认配置与海报代理工具
│   └── dist/                           # 构建后的内容哈希前端联邦产物
├── tests/
│   ├── test_ranking_subscribe.py       # 自动化单元测试（19 项全覆盖）
│   └── smoke_plugin_routes.py          # 无容器时的 V3 路由契约烟测
└── .github/workflows/test.yml          # 单测、编译、烟测与前端构建 CI
```

---

## 本地开发与维护

- 详细维护约定、防坑清单、发版流程与 MoviePilot V3 官方文档索引请参阅 [MAINTENANCE.md](MAINTENANCE.md)。

```bash
# 1. 构建 Vue 3 联邦前端（自动生成带内容哈希的 dist/assets/r<hash>/ 与 federation.json）
cd frontend && npm run build

# 2. 运行 Python 单元测试
cd .. && python -m unittest discover -s tests -v

# 3. 运行无容器路由烟测
python tests/smoke_plugin_routes.py
```
