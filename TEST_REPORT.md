# 榜单订阅助手 - 自动化测试记录

- **最近验证日期**：2027-01-02（对应版本 `v3.6.9`）
- **测试环境**：Windows 本地离线测试（Python 3.12 `unittest` + Vite 5.4 前端生产构建），全程未修改生产 NAS。
- **执行命令**：
  ```powershell
  cd D:\docker\MP插件\frontend; npm.cmd run build
  cd D:\docker\MP插件; I:\AIX\AIX24.0\AIX-24.0\python312\python.exe -m unittest discover -s tests -v
  cd D:\docker\MP插件; I:\AIX\AIX24.0\AIX-24.0\python312\python.exe tests\smoke_plugin_routes.py
  ```

## 测试用例与结果（20/20 全部通过）

| 编号 | 测试场景 | 验证内容 | 结果 |
| --- | --- | --- | --- |
| `test_01` | 敏感信息脱敏 | URL 中 `token`/`api_key` 与日志敏感字段自动替换为 `***` | **PASS** |
| `test_02` | TMDB 电影 & 剧集 RSS 解析 | 解析电影/剧集 RSS，提取 `tmdb_id`、年份、评分、人数、季号与播映状态 | **PASS** |
| `test_03` | 跨榜去重与过滤 | 多榜同片合并来源不重复订阅；评分过滤；二次刷新新增为 0 | **PASS** |
| `test_04` | RSS 失败容错与单榜隔离 | 503/损坏 XML 榜单独立报错，不影响其余榜单继续执行 | **PASS** |
| `test_05` | BangumiTV API、缓存与待确认 | `/calendar` 与搜索接口解析、低置信度入待确认池、缓存命中 | **PASS** |
| `test_06` | 历史上限、汇总通知与 UI 构建 | 历史截断保留 30 条、汇总通知格式与默认表单配置 | **PASS** |
| `test_07` | 插件生命周期、Cron 与 API 路由 | `init_plugin`、`auth_level == 1`、`get_service` 与全部 13 个 V3 API 端点 | **PASS** |
| `test_08` | 清单一致性与内容哈希联邦 | `package.v3.json`、`plugin_version` 与 `dist/federation.json` 哈希目录一致 | **PASS** |
| `test_09` | 媒体库与订阅状态分离 | 区分蓝色「已入库」与绿色「已订阅」 | **PASS** |
| `test_10` | 取消订阅不自动回订 | 手动取消当前季不再回订，不拦截后续新季 | **PASS** |
| `test_11` | 多榜海报继承与 V3 富通知 | 跨榜去重继承海报/TMDB 元数据，汇总通知纯文字无外链图 | **PASS** |
| `test_12` | `/permissions` 与电影发行日门控 | 数字/蓝光提前窗口、院线兜底等待、报错 fail-open 与缓存裁剪 | **PASS** |
| `test_13` | 混合榜解析与豆瓣封面兜底 | 双源评分/中文票数/RFC2822 日期解析及纯豆瓣无图兜底补图 | **PASS** |
| `test_14` | 停用旧榜缓存清理 | 单榜/全量刷新自动清理已停用榜单的历史残留 | **PASS** |
| `test_15` | TMDB 剧集组（type=6）回退 | 《药屋少女的呢喃 S3》《冰之城墙 S2》剧集组查重与建订阅 | **PASS** |
| `test_16` | 订阅黑名单规则、实时匹配与 API | 关键词/空格且/ID/正则/大小写匹配、配置保存即刻生效与一键屏蔽 API | **PASS** |
| `test_17` | 季键类型、官方批量 Oper 校准与待确认查重 | 兼容 `str`/`int` 季键、优先调用官方 `async_card_items`/`async_card_subscriptions` 批量校准（2 次查询零 N+1）、跨源 ID 防撞车与待确认查重 | **PASS** |
| `test_18` | 代数锁快照、自定义 RSS、fail-closed 权限、响应模型与资源防护 | `run_scheduled_sync` 原子锁代数、重载竞态隔离、自定义 RSS 全局约束、权限 fail-closed 403、13 路由 `response_model`、RSS 体积/实体与 ReDoS 防护 | **PASS** |
| `test_19` | 多用户状态隔离与同步 fallback | 普通用户只在深拷贝视图上校准，不写回全局 `latest_summary`，不占用管理员节流时间戳；批量接口失败后通过线程池进入同步 fallback | **PASS** |
| `test_20` | 分割放送季号、未建季预检与失败冷却 | 排除「第N部分 / Part N」误判并支持 `3rd Season` / `Ⅱ/Ⅲ`；TMDB 目标季无集数时预检等待建季不报失败；失败条目同轮跨榜去重、24h 冷却跳过与手动刷新穿透恢复 | **PASS** |

## 总结

全部 20 组离线自动化测试、路由烟测与 Vue 3 联邦前端生产构建均以 **0 错误**通过。
