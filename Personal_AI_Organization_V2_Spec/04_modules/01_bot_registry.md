# 模块规格：Bot Registry

目标：管理稳定身份、人格、职责、能力声明、成员关系和生命周期。功能：创建草稿、Profile 编辑、版本 Diff/回滚、暂停/恢复/退役/归档、查看会话任务记忆技能采用。克隆只复制明确选择的 Profile，不复制私有记忆和权限。

Profile：identity(display_name/avatar/description)、persona(tone/style_rules)、role(responsibilities/non_responsibilities/quality_bar/escalation_rules)、expertise(domain_ids/project_ids)、behavior(proactivity/clarify_when_ambiguous)、memory_policy(read/write scopes)、capability_refs、model_policy、reporting。

规则：修改生成新版本；Session 固定 Profile Version；Bot 不可自行修改 lifecycle/grants；克隆默认无工具权限；退役不级联删除历史。API：POST/GET `/bots`、GET `/bots/{id}`、PATCH `/bots/{id}/profile`、GET `/bots/{id}/profile-versions`、POST `/bots/{id}/lifecycle`。验收：版本可比较、运行 Session 不被热修改、退役历史可读。
