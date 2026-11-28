# M7 · 自动化与第二个业务域

2026-11-28。M7.1 / REQ-12 已验证手动触发、周期窗口、订阅事件、停止开关和第二域的真实只读任务。首批仍为原四个成员。Personal Assistant 可以处理「个人文档」项目，Dolphin 报表 Bot 可以处理已导入的结构化统计。文档摘录返回来源的前两句，附固定来源 ID 与校验和。报表快照只读取已导入的源记录。

新规则默认关闭。每个触发写 Run Record，绑定幂等键、可选来源事件和生成的 Task。Worker 重新检查授权、累计运行预算、UTC 日内 Owner、Project 和 Bot 上限、规则并发与 Task 执行时间。运行固定文档或导入报表。漏过多个定时窗口时合并成一个，重启从持久游标续订。停用规则或全局停止会取消其尚未交付的本地任务。规则派生的任务只能通过规则重新触发，直接重开会被拒绝，防止绕过每日限额。当前模板的模型费用、Token 和外部工具调用均为零。

```sh
export PAO_DATABASE_URL="$(scripts/db.sh url)"
.venv/bin/python -m pytest -q tests/test_growth_automation.py
.venv/bin/python -m apps.api.tests.capture_growth
```

定向测试验证了同键重放、累计预算、事件去重、定时恢复、运行中停止、派发前撤权、文档实际摘录、证据关联。浏览器验证在临时 schema 中保存合成文档，创建、启用、触发规则并进入完成的任务。见 [规则与运行记录](screenshots/M7-automation.png)。实际检查桌面布局和 375px 窄屏溢出。

当前可运行模板限本机读取。外部通知、真实业务写入和计费模型调度均未执行。需要更多业务域时，新增已审计的固定模板及独立权限契约。
