# BWC-7.5 文件产物与聊天回执

复用 artifacts 及旧任务交付 API。新文件登记引用已提交的 file operation、Bot、项目、Binding 代次、实际 Session/Invocation 或 Task Run、路径、版本、MIME、字节数和 SHA-256。Registry 与只读文件副本均已核验，旧 Artifact 保留原来源。Owner 的显式分享产生项目可见记录。文本预览通过 React 文本节点显示。

真实桌面 DSH 并行完成 Chat 和 Task，组织 Worker 将 agent-result.md 写入任务 output 后走公共 promotion；实测回执与任务文件内容、旧任务 API checksum 相同，重复调度没有重复交付。DEMO 和确定性服务沿用真实 Run 来源。两个 Chrome 流程验证了 Owner 文件管理、真实回复在显式保存前没有文件卡片、确认提交后出现来源／SHA-256、预览及刷新持久化。

隔离库另验证跨会话 promotion 拒绝、源与归档内容篡改拒绝、版本替代链、同一回执幂等及显式项目共享。[产物测试](../tests/test_bwc7_artifacts.py) · [真实聊天截图](bwc7/chat-artifact.png) · [原生 Task 回归](../tests/test_bwc_live.py)
