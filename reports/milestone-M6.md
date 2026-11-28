# M6 · 反思、独立评估与成长记录

2026-11-28。M6.1 / REQ-11 已验证 SDK 客服、文档摘录和固定 Skill 的本地评估链路。控制台「成长评估」支持按项目与套件登记独立标注、运行套件、查看逐样本期望/实际结果、证据来源与耗时。运行快照固定 Profile 或 Skill 版本。样本集合摘要不同的运行分别展示；少于五个独立样本时显示趋势数据不足。

完成后的任务和评估运行可产生关联实际 Run、Artifact 或样本的反思候选。SDK 评估调用实际受限检索，使用保存点回滚评估期间产生的知识缺口。Skill 留出用例绑定稳定资产，独立于 Manifest 测试。存在该资产独立样本时，每个固定版本必须通过当前完整样本集才可发布。重大拒绝事件与已结束 UTC 日期的反思还会生成可追溯的复盘候选，重启重扫保持幂等。每个项目的检索与评估都执行服务端授权。

`tests/test_growth_automation.py` 中的 QA 测试运行两个合成样本，预期得到一项通过、一项失败，检查失败案例明细、跨角色拒绝、重跑同样本签名以及零知识缺口污染。Skill 测试对确切版本执行新的数值输入，与独立预期比对。

```sh
export PAO_DATABASE_URL="$(scripts/db.sh url)"
.venv/bin/python -m pytest -q tests/test_growth_automation.py
.venv/bin/python -m apps.api.tests.capture_growth
```

浏览器截图见 [独立评估明细](screenshots/M6-evaluation.png)。脚本需事先构建 Web，启动真实 API、独立 Worker 和 Chrome，在临时 PostgreSQL schema 内操作「保存样本 → 运行套件 → 查看逐项结果」。375px 宽度检查无横向滚动。

验收样本用于检验评估机制。长期真实 SDK 支持准确率、误报漏报和人工纠正率需要 Owner 提供持续标注的业务样本，尚无生产能力提升结论。

M6/M7 联合定向测试共 6 项通过。重复输入不能以不同样本名称增加样本数。已结束日期可在 Worker 重启后补做每日整理；失败事件与原始来源均有稳定关联。
