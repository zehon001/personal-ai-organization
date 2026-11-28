# 模块规格：Memory Engine

记忆类型：Working、Episodic、Semantic、Procedural、Relationship。正式 Skill 仍在 Skill Registry。候选触发：Owner 明确要求记住/纠正、重大决策、重要成功失败、重复且影响未来的偏好/事实。普通闲聊、秘密、凭据、未经证实推测默认不保存。

字段：id、bot_id、type、statement、scope、epistemic_status(user_asserted/observed/external/inferred)、confidence、source_refs、valid_from/until、status(candidate/active/superseded/expired/rejected)、supersedes_id、timestamps。

写入：提取→敏感检查→去重冲突→来源绑定→候选→必要时人工确认→整理→索引。检索：先 ACL SQL 过滤，再关键词/向量排序；排序考虑相关性、可信度、时效、来源权威性；返回有限条并带来源状态。API：POST memory/candidates、GET bots/{id}/memories、POST memories/{id}/promote|correct|expire|reject、POST memory/retrieve。

验收：无权 Bot 不可召回；Active Memory 必有来源；冲突不覆盖；用户纠正保留旧版本关系；ACL 先于向量召回。
