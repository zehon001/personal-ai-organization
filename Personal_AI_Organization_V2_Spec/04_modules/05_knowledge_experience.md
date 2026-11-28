# 模块规格：Knowledge Registry & Experience Cards

Knowledge 类型：Fact、Reference、Decision、Experience、Guide。Experience Card 强制字段：具体标题、一句话结论、问题背景、观察证据、根因解释及 certainty、推荐步骤、适用条件、不适用条件、风险、验证记录、来源贡献者、版本状态、关联 Skill。

可读性规则：首屏结论/范围/状态/步骤；证据折叠；不复制大段日志；超长拆卡片与附件；标题具体、步骤可执行、适用范围明确；未经证实内容不得写成事实。

生命周期：captured→candidate→validating→validated→proposed_for_sharing→approved→published→adopted→iterating→deprecated；可 rejected/withdrawn。状态变化保存 actor、reason、evidence_refs、timestamp。单次模型推断不能 Validated；跨项目泛化需不同项目真实验证。冲突建立 conflicts_with/supersedes/derived_from 关系；时效知识设 review_after/valid_until。
