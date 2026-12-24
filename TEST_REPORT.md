# 榜单订阅助手 - 自动化测试记录

- **测试时间**：2026-12-24
- **测试环境**：Windows 本地离线测试（Python 3.13.14，`py_compile` + `unittest`），全程未修改生产 NAS。
- **执行命令**：
  ```powershell
  I:\AIX\AIX24.0\AIX-24.0\python312\python.exe -m py_compile plugins.v3\rankingsubscribe\*.py
  I:\AIX\AIX24.0\AIX-24.0\python312\python.exe tests\test_ranking_subscribe.py
  ```

## 测试用例与结果（7/7 全部通过）

| 编号 | 测试场景 | 验证内容 | 结果 |
| --- | --- | --- | --- |
| `test_01` | 敏感信息脱敏 | URL 中的 `token`/`api_key` 与日志中的 `token`/`password` 均自动替换为 `***`，非敏感参数如 `limit=10` 保留 | **PASS** |
| `test_02` | TMDB 电影 & 剧集 RSS 解析 | 解析 `sample_tmdb_movie.xml` 与 `sample_tmdb_tv.xml`；正确识别 `tmdb_id`、年份、评分、人数、剧集季号（`S02`/`S01`）与在播/完结状态 | **PASS** |
| `test_03` | 跨榜去重与防重复订阅 | 同时启用 TMDB 电影榜与豆瓣电影榜：《沙丘2》仅创建 1 次订阅，豆瓣榜自动标记「来自多个榜单」并记录全部来源；低分测试片被过滤；二次刷新全部识别为已存在，新增为 0 | **PASS** |
| `test_04` | RSS 失败容错与单榜隔离 | 模拟 HTTP 503 故障榜 + XML 损坏榜 + 正常剧集榜：前 2 个榜记录可读错误，第 3 个剧集榜继续正常执行并创建 2 条剧集订阅 | **PASS** |
| `test_05` | BangumiTV API、缓存与待确认池 | 模拟 `/calendar` 与 `/v0/search/subjects`：正常番剧（tv）与动画电影（movie）分别进入对应类型订阅；低置信度条目自动转入 `pending_confirm` 不误建订阅；二次拉取命中内存缓存不重复发 HTTP 请求 | **PASS** |
| `test_06` | 30 次历史上限、汇总通知与首页 UI | 连续写入 35 次记录自动截断保留最新 30 次；汇总通知格式与需求文档第 11 节一致；首页 `build_page()` 正确生成 3 个可折叠分区（电影 / 剧集动漫综艺 / BangumiTV） | **PASS** |
| `test_07` | 插件生命周期、Cron 定时与管理员 API | 验证 `RankingSubscribe.init_plugin()`、`auth_level == 1`、`get_service()` 注册 Cron 定时服务、`get_api()` 暴露全部 7 个管理端点、`get_form()` 与 `get_page()` 正常返回 | **PASS** |

## 总结

全部 7 组自动化测试与所有 `.py` 文件的语法编译检查均以 **0 错误**通过，满足需求文档第 13 节验收标准与第 14 节全部交付项要求。
