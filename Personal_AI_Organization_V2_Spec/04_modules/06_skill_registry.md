# 模块规格：Skill Registry

Skill 是稳定身份；Skill Version 不可变。Manifest 包含目的、适用/不适用范围、输入输出 Schema、前置条件、步骤、工具权限、停止条件、错误处理、风险、依赖、测试、维护者、回滚版本。

生命周期：discovered→drafted→sandbox_tested→reviewed→released→adopted→evaluated→revised/deprecated。Release 门槛：Manifest 校验、输入输出契约测试、权限匹配、脚本静态扫描、依赖锁定、正向和边界测试；高风险需人工 Review。

Adoption 固定 Skill Version；新版本只提示更新，不自动覆盖。每次调用产生 Invocation Record（版本、脱敏输入摘要、结果、质量、耗时、成本、证据）。失败反馈触发复核，不自动改 Skill。目录格式先审计现有 Skill 约定，不强制重写。
