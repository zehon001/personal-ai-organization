# M3 · Dolphin 只读试点

- REQ-06 / M3.1 历史、实时两条来源均实测。31 对原始报表的汇总、分类和时间窗复算一致。匿名指纹固定其中 23 组不同计数输入。20 份范围完整的原始报表导入本地 PostgreSQL；11 份缺 appname，拒绝归入已验证范围。重复导入通过来源哈希去重。
- 分别对 PP 约玩 Android 和 iOS 执行 2026-11-26 23:59:00 至 23:59:59 的五条只读模板，真实执行成功，所得 2 份实时采集报表通过窗口、应用、平台、错误率及分类校验。只持久化聚合数据与摘要。单独使用同一范围的 RDS 元数据查询确认 Asia/Shanghai。
- REQ-07 / M3.2 按项目、平台、SDK 版本核对 Owner 确认的精确问题。未匹配仅建一条去重缺口。调查可引用只读报表，留存证据、建议和未知项。验收覆盖无项目澄清、跨项目隔离、拒绝、有效期和无自动修复。
- 未完成：上游正式跨日志/源码调查编排未上线。当前可从真实统计证据发起调查，不具备自动确认根因的条件。实时采集已在两平台各测一个窗口；其他应用、长窗口和不同网络环境未做全量实测。

复现：在根目录配置 PAO_DATABASE_URL 后运行 python -m scripts.import_reports ~/.bizarch/reports/dolphin；python -m scripts.replay_golden ~/.bizarch/reports/dolphin ../bizarch-skills/bizarch-dolphin-skills；python -m pytest tests/test_pilot_changes.py。源仓、CLI 与指纹见 docs/discovery。完成任务和提案均留在本产品开发库。

日志补证使用固定 commit 62a4fe9 的现有解析器，核验脚本哈希。输入仍由 Owner 声明所属应用与平台，通过窗口、平台和模板过滤后仅存时间、事件和行号。针对已脱敏合成日志验证毫秒级边界、幂等、授权拒绝与原始标识不入库。能确认窗口内的匹配事件；上游跨源码自动根因调查仍待接入。

浏览器路径已在临时 PostgreSQL schema 上通过。Chrome 完成按秒过滤、开启调查、追加固定解析器识别的日志时间线、登记监测意见以及刷新后恢复。证据为 tests/test_pilot_browser.py 与 [调查详情](screenshots/M3-pilot.png)。
