# 调查与修复决策工作流

QA 无记录≠应该修复；发现异常≠根因已确认；根因成立≠批准修改；批准修复≠允许生产发布。

Finding 字段：summary、affected_scope、symptoms、evidence_refs、root_cause、certainty、alternative_hypotheses、ruled_out、unresolved、recommendation、repair_needed(yes/no/unknown)。

Finding 决策：no_change / monitor / need_more_evidence / propose_change / unknown。

Change Proposal：change_summary、reason、benefit、impact_scope、affected_resources、risk、validation_plan、rollback_plan、proposed_window、cost、required_capabilities、approval_status。

流程：调查→Finding→建议→Owner 批准/拒绝/暂缓→执行 Task→按风险动态调用写入 Runtime/测试/Review→验证→回滚或交付→经验候选。Dolphin M0-M3 只读。
