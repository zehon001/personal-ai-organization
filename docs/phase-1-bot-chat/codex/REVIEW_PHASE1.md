# 独立代码审查提示词 — Bot & Chat Phase 1

审查当前 Phase 1 固定提交。不要修改代码。先核对 Git commit、工作区和阶段报告。

检查：
1. 现有四个 Bot、ID、slug、membership 和业务行为是否兼容。
2. Profile Schema 是否完整、结构化、可校验；旧 Profile 是否无损迁移。
3. Draft 与 Published 是否隔离；发布版本是否不可变；回滚是否生成新版本。
4. Bot Studio 的 15 个分区是否真实保存/回显；是否存在假按钮和无效字段。
5. Model/Provider/Runtime 是否分离；Secret 是否泄漏。
6. Tool/Permission 是否由服务端校验；默认权限是否最小。
7. Demo Chat 和 LocalChat 是否明确隔离；正式聊天是否真实持久化。
8. 图片是否真二进制存储，是否做 MIME/签名/大小/像素/ACL 校验。
9. @Bot 是否结构化，是否仅路由给明确 Mention 且权限过滤。
10. Reply/Thread 是否持久化并隔离上下文。
11. SSE 重连、重复消息、部分失败和取消是否正确。
12. Profile 更新是否影响正在运行的 Session。
13. 是否误改 Task/Knowledge/Dolphin 等非本阶段模块。
14. 测试是否有真实数据库和浏览器证据，而非只测纯函数。

每项缺陷提供严重级别、文件与行号、需求章节、复现方法、风险和修复建议。
最终给出 PASS / PASS WITH GAPS / FAIL。不得只凭构建成功判定通过。
