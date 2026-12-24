# MoviePilot 榜单订阅助手（RankingSubscribe）

面向 **MoviePilot V3（`v3.0.0+`，已基于 `v3.3.9` SDK 验证）** 的完整体榜单订阅插件，聚合 **TMDB RSS、豆瓣榜单（含混合榜）与 BangumiTV 官方 API**，支持电影、电视剧、动漫与综艺的跨榜去重、识别与自动订阅。

---

## 1. 兼容版本说明

- **支持版本**：MoviePilot 官方 **V3**（推荐 `v3.3.0+`，已对照 `v3.3.9` 的 `app.sdk`、`MediaChain`、`SubscribeChain` 接口开发）。
- **不依赖外部服务**：不启动独立 Flask/FastAPI、不监听新端口、不直连核心 PostgreSQL 表、不引入外部前端框架。
- **权限保护**：`auth_level = 1`（管理员权限），配置修改、手动刷新、重试与清理记录均仅管理员可用；URL 中的 `token/api_key/password` 等敏感参数自动脱敏。

---

## 2. 安装与更新方式

### 方式 A：通过自建 GitHub 插件仓库安装（推荐，支持一键更新）
1. 在 MoviePilot V3 → **插件 → 插件市场 → 插件仓库设置** 中添加仓库地址：`https://github.com/wanpijun2/mp-custom-plugins/`。
2. 刷新插件市场后搜索 **「榜单订阅助手」** 点击安装；后续有更新直接在市场点更新即可。

### 方式 B：本地手动安装到 MoviePilot 容器
1. 将 `plugins.v3/rankingsubscribe` 整个文件夹复制到 MoviePilot 容器插件目录（或宿主机挂载的插件目录）下的 `app/plugins/rankingsubscribe/`。
2. 重启 MoviePilot 容器，在 **插件** 页面即可看到「榜单订阅助手」。

---

## 3. 核心功能

- **三大分区可折叠首页仪表盘**（点击插件卡片直接展示，不弹原始配置）：
  1. **电影榜单**：预置 19 个 TMDB 电影榜 + 9 个豆瓣电影榜 + 3 个 TMDB+豆瓣混合榜（评分分开展示，不混算）。
  2. **剧集、动漫和综艺榜单**：预置 17 个 TMDB 榜 + 12 个豆瓣榜 + 10 个 TMDB+豆瓣混合榜，按来源分组显示，严格保留剧集类型并支持季号识别、在播/完结区分。
  3. **BangumiTV**：直连官方 API（`/calendar`、`/v0/search/subjects`），内置当前季度番剧、热门动画、高评分动画、排名榜、每日放送 5 大分类；带 30 分钟 TTL 缓存与请求节流；低置信度条目自动进入 **「待确认」列表** 供手动确认后再订阅。
- **自定义 RSS 扩展**：支持任意第三方 RSS 地址，每行一条：`名称|movie或tv|tmdb或douban|完整URL|数量|是否订阅(1/0)`。
- **跨榜去重**：严格按 `TMDB ID → IMDb ID → 豆瓣 ID → Bangumi ID → 标准化标题+年份` 去重；跨榜命中自动标记「来自多个榜单」且只创建一次订阅。
- **容错与通知**：单榜超时/非 200/XML 损坏不影响其他榜单继续执行；每次刷新仅发 **1 条汇总通知**，不刷屏；自动保留最近 **30 次** 刷新历史。

---

## 4. 主要配置项说明

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| 启用插件 (`enabled`) | `false` | 插件总开关 |
| 定时刷新开关 (`schedule_enabled`) | `true` | 是否按 Cron 定时执行 |
| 定时刷新 Cron (`cron`) | `0 8 * * *` | 标准 5 位 Cron 表达式 |
| 发送汇总通知 (`notify`) | `true` | 每次刷新结束发送单条汇总消息 |
| 仅处理电影 (`only_movie`) | `false` | 开启后仅处理电影榜单，过滤剧集 |
| 每榜最多处理数 (`default_limit`) | `10` | 每个榜单默认读取条数上限 |
| 最低评分 / 最低评分人数 | 空（关闭） | 按评分与人数过滤冷门/低分片 |
| RSS Worker 基础地址 (`worker_base_url`) | 空（需自行填写） | 填写自建 Worker 域名，例如 `https://your-tmdb-rss.workers.dev` |
| 剧集订阅季策略 (`tv_season_mode`) | `auto` | 自动识别季号 / 仅第 1 季 / 最新季追更 |
| 自定义 RSS 榜单 (`custom_feeds_text`) | 空 | 多行自由添加外部 RSS |

> 插件预置已与增强版 Worker 的网页目录同步。豆瓣剧集、动漫、综艺使用 `/douban/tv`、`/douban/tv/cn`、`/douban/animation` 等路径，混合榜使用 `/mix/tv`、`/mix/tv/cn`、`/mix/anime/jp` 等路径。请使用同一份 Worker 代码和域名，旧版 Worker 不包含这些路径。
| Bangumi API 地址 / Access Token | `https://api.bgm.tv` / 空 | 官方 API 地址与可选 Token（日志脱敏） |
| Bangumi 仅处理动画 / 仅当前季度 | `true` / `false` | 控制 Bangumi 检索范围 |

---

## 5. 目录结构

```text
D:\docker\MP插件\
├── package.v3.json                     # MoviePilot V3 插件元数据
├── README.md                           # 本说明文档
├── TEST_REPORT.md                      # 自动化测试记录
├── examples/                           # 测试用 RSS XML 样例
│   ├── sample_tmdb_movie.xml
│   ├── sample_tmdb_tv.xml
│   └── sample_douban_movie.xml
├── plugins.v3/rankingsubscribe/        # 插件源码
│   ├── __init__.py                     # V3 主插件类与管理员 API
│   ├── presets.py                      # 34+ 预置 Worker 路径与 Bangumi 分类
│   ├── models.py                       # 数据模型、去重键与脱敏工具
│   ├── rss_parser.py                   # 带超时重试的 RSS/XML 解析器
│   ├── bangumi_client.py               # BangumiTV 官方 API 客户端（缓存+限流）
│   ├── service.py                      # 刷新、过滤、跨榜去重、订阅与通知引擎
│   └── ui.py                           # 三区可折叠首页仪表盘与配置表单
└── tests/
    └── test_ranking_subscribe.py       # 自动化测试套件
```
