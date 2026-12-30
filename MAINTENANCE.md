# 榜单订阅助手（RankingSubscribe）维护与开发手册

本手册面向本插件的日常维护、Bug 排查、版本发布与二次开发，记录了 **MoviePilot V3 官方开发文档**、本仓库架构约束、关键防坑点以及标准发版流程。

---

## 一、MoviePilot V3 官方文档与核心仓库

| 文档 / 仓库 | 地址 | 说明 |
| --- | --- | --- |
| MoviePilot V3 插件开发主指南 | https://github.com/jxxghp/MoviePilot-Plugins/blob/main/docs/Plugin_Development.md | V3 生命周期、SDK 导入、API、事件、Vue 联邦前端、通知与测试权威指南 |
| V2 → V3 插件迁移与适配指南 | https://github.com/jxxghp/MoviePilot-Plugins/blob/main/docs/V3_Plugin_Adaptation.md | 导入路径变更、数据迁移与 V3 差异说明 |
| 插件仓库与发布规范 | https://github.com/jxxghp/MoviePilot-Plugins/blob/main/docs/Repository_Guide.md | `package.v3.json` 索引格式、版本校验与发布约定 |
| 插件开发常见问题 FAQ | https://github.com/jxxghp/MoviePilot-Plugins/blob/main/docs/FAQ.md | 侧栏全页入口、暴露 API、自定义推荐源等专题示例 |
| MoviePilot 官方插件市场仓库 | https://github.com/jxxghp/MoviePilot-Plugins | 官方示例插件源码参考 |
| MoviePilot 后端主仓库 | https://github.com/jxxghp/MoviePilot | `MediaChain`、`SubscribeChain`、数据库模型与通知通道实现 |
| MoviePilot 前端主仓库 | https://github.com/jxxghp/MoviePilot-Frontend | Module Federation 宿主加载逻辑与 Vuetify 主题变量 |
| 本插件 GitHub 仓库 | https://github.com/wanpijun2/mp-custom-plugins | 当前插件代码、前端源码、测试与 `package.v3.json` |

---

## 二、目录结构与模块职责

```text
D:\docker\MP插件 (mp-custom-plugins)
├── package.v3.json                         # 插件市场元数据与版本历史（发版必改）
├── README.md                               # 用户使用说明
├── MAINTENANCE.md                          # 本维护手册
├── frontend/                               # Vue 3 + Vite Module Federation 前端源码
│   ├── vite.config.js                      # 内容哈希打包配置（自动输出 dist/federation.json）
│   └── src/components/
│       ├── Page.vue                        # 海报墙首页、7 天日历、一键订阅/屏蔽
│       ├── AppPage.vue                     # 左侧「发现 → 榜单订阅」全页包装
│       └── Config.vue                      # 分数据源配置页、黑名单管理与胶囊开关
├── plugins.v3/rankingsubscribe/            # MoviePilot V3 实际加载的运行时目录
│   ├── __init__.py                         # 插件入口、V3 API、剧集组桥接、媒体库实时校准
│   ├── api_models.py                       # 动态 API 统一响应模型
│   ├── auth_helpers.py                     # 管理员判断与多用户订阅范围
│   ├── service.py                          # 4 线程并发识别、跨榜去重、黑名单、发行日门控、订阅编排
│   ├── presets.py                          # 78 个预置榜单定义（TMDB / 豆瓣 / 混合 / BangumiTV）
│   ├── models.py                           # 数据模型、去重键与日志脱敏工具
│   ├── rss_parser.py                       # TMDB / 豆瓣 / 混合 RSS 解析器
│   ├── bangumi_client.py                   # BangumiTV 官方 API 客户端
│   ├── ui.py                               # 默认配置字典与豆瓣/Bangumi 海报代理路径
│   └── dist/                               # 构建后的前端联邦产物（assets/r<hash>/ + federation.json）
├── tests/
│   ├── test_ranking_subscribe.py           # 自动化单元测试（无外部网络依赖，全 Mock 覆盖）
│   └── smoke_plugin_routes.py              # 无容器时的 V3 路由契约烟测
└── .github/workflows/test.yml              # 单测、编译、烟测与前端构建 CI
```

---

## 三、核心设计约定与防坑清单（改代码前必看）

1. **发版版本号必须两处同步**
   - `plugins.v3/rankingsubscribe/__init__.py` 中的 `plugin_version`
   - `package.v3.json` 中的 `RankingSubscribe.version` 与 `history["vX.Y.Z"]`
   - 单元测试 `test_08_manifest_consistency_and_hashed_federation` 会自动校验一致性。

2. **前端缓存防污染机制（内容哈希目录）**
   - 每次改动 `frontend/src/` 后**必须**重新执行 `npm run build`（Windows PowerShell 下用 `npm.cmd run build`）。
   - `vite.config.js` 会把旧 `dist/assets/r<old_hash>/` 替换为新的 `dist/assets/r<new_hash>/` 并写入 `dist/federation.json`，`__init__.py` 的 `get_render_mode()` 会动态读取该路径，确保更新插件后浏览器无需强制清缓存即可加载新前端。

3. **剧集「已入库」按季精确判断（严格兼容 `int` / `str` 键）**
   - MoviePilot V3 PostgreSQL 的 `MediaServerItem.seasoninfo` 键是**字符串**（如 `{"1": [1..23], "2": [1..21]}`），而部分内存对象 `ExistMediaInfo.seasons` 可能是**整数**键（如 `{1: [...]}`）。
   - `_season_dict_has_season()` 同时兼容 `int` 和 `str` 键；且当明确指定目标 `season`（如第 2 季）时，若 `seasons` 字典中不含该季，**必须判定为未入库**，绝不能回退到 `any(seasons.values())`，否则会导致“S1 已入库时 S2 漏订”。

4. **跨平台 ID 隔离与官方批量 Oper 层访问（禁止直接依赖宿主 ORM Model）**
   - `api_state()` 统一通过 MoviePilot V3 官方批量异步 Oper（`app.db.oper.mediaserver.MediaServerOper.async_card_items()` 与 `app.db.oper.subscribe.SubscribeOper.async_card_subscriptions()`）以 2 次轻量 `IN` 查询完成全部海报状态校准（旧宿主自动降级回同步 Oper），不再直接导入 `SessionFactory` 或 `app.db.models.*`。
   - 严格按 `(media_type, media_source, media_id)` 分源比对且剧集同步校验 `season`；标题兜底仅在条目缺少 `tmdb_id` 时触发，避免不同平台纯数字 ID 撞车误判。

5. **多用户订阅范围与旧宿主降级**
   - 超级管理员才允许把 `username` 与 `owner_identity` 都设为 `None`，普通用户优先携带 `notification_identity`，再回退用户名。
   - 批量接口存在但执行失败时继续走同步 Oper 降级，且通过 `asyncio.to_thread()` 执行，不能阻塞 `api_state()` 的事件循环。
   - 旧宿主不支持带主体参数的 `list()` 时，在内存中再次按主体过滤，防止跨用户显示订阅状态。

6. **TMDB 剧集组（`Episode Group type=6`）自动回退**
   - 部分长篇番剧（如《药屋少女的呢喃》《冰之城墙》）在 TMDB 标准季表将多季合并在 S1，导致直接按 S2/S3 订阅时核心报错「未获取到第 N 季的总集数」。
   - `_MoviePilotV3Bridge.recognize()` 在目标季无集数时会自动筛选 `type == 6` 的 `Seasons` 剧集组重识别，并把 `episode_group` 透传至查重与 `SubscribeChain.add()`。

7. **订阅归属与取消保护**
   - 创建订阅时固定传 `username=self.plugin_name`（`"榜单订阅助手"`），MoviePilot V3 订阅卡片会自动展示插件专属 3D 图标。
   - 历史已订阅键（`subscribed_keys`）按剧集季号区分（`:sN`），手动取消当前季后定时刷新不再回订，但不会拦截后续新季。

8. **黑名单实时生效与解耦**
   - 自动订阅阶段命中黑名单不创建订阅、不写入取消保护池；
   - `api_state()` 每次打开海报页实时按最新 `blacklist_keywords` 计算 `blacklisted_rule`，设置页保存规则后无需重新刷新榜单即刻生效；已入库/已订阅条目保留其真实状态的同时也会挂载 `blacklisted_rule`，开启「在海报墙隐藏黑名单条目」后可一并隐藏。

9. **顶部统计数字语义**
   - 顶部「本次新增 / 本次已存在」固定记录**最近一次刷新任务**的执行结果，`_sync_current_library_status()` 实时校准卡片状态时**禁止覆写**这两项计数。

10. **汇总通知不带豆瓣外链图**
   - Telegram 等通知渠道拉取豆瓣防盗链 `.webp` 易失败降级打印裸 URL，汇总通知统一保持纯文字 + V3 结构化 `NotificationContent`。

---

## 四、标准开发、测试与发版流程

### 1. 修改前端后构建联邦产物
```powershell
cd D:\docker\MP插件\frontend
npm.cmd run build
```
> 若遇到其他工具报 `EPERM` 无法读取 `vite.config.js`，通常是外部沙箱权限限制，直接在本机终端运行 `npm.cmd run build` 即可。

### 2. 运行完整单元测试（发版前必须全绿）
```powershell
cd D:\docker\MP插件
I:\AIX\AIX24.0\AIX-24.0\python312\python.exe -m unittest discover -s tests -v
I:\AIX\AIX24.0\AIX-24.0\python312\python.exe tests\smoke_plugin_routes.py
```

### 3. 更新版本号与变更日志
- 更新 `plugins.v3/rankingsubscribe/__init__.py` → `plugin_version = "X.Y.Z"`
- 更新 `package.v3.json` → `"version": "X.Y.Z"` 及 `history["vX.Y.Z"]`

### 4. 提交并推送至 GitHub
```powershell
cd D:\docker\MP插件
git status
git add -A
git commit -m "fix(vX.Y.Z): 简述本次变更"
git push origin main
```

### 5. 在 MoviePilot 中验证
1. 打开 **插件 → 插件市场** 刷新并更新「榜单订阅助手」。
2. 若改动了前端（Vue/CSS），按 `F5` 刷新浏览器；在插件页确认版本号与界面生效。

---

## 五、常见问题排查速查

| 现象 | 排查方向 |
| --- | --- |
| 更新插件后界面还是旧样式 | 检查是否忘记跑 `npm.cmd run build`，以及 `dist/federation.json` 的哈希路径是否已提交；浏览器按 `F5` 刷新 |
| 某剧集 S2/S3 订阅失败「未获取到总集数」 | 检查 TMDB 是否把多季合并在 S1 且是否存在 `type=6` 剧集组；查看 MoviePilot 日志中 `[榜单订阅助手]` 关键字 |
| 某榜单抓取失败或 401/403 | 检查自建 Cloudflare Worker 域名与 `worker_rss_token`（`RSS_TOKEN`）是否一致；日志会自动对 token 脱敏 |
| 黑名单修改后海报还在 | 确认版本 ≥ `v3.6.2`，且已勾选「在海报墙隐藏黑名单条目」并点击「保存配置」 |
| 查看 NAS 上 MoviePilot 插件实时日志 | 在飞牛 NAS 上执行 `docker logs --since 10m moviepilot \| grep 榜单订阅助手` |
