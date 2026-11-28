# 复用决定

|对象|实施决定|依据|
|---|---|---|
|Dolphin 统计与严格过滤|固定上游版本、复用独立命令；适配输出并复核|dolphin-as-is-flow 第 2–4 步|
|历史报告|只取校验后的聚合结果和来源摘要|dolphin-data-contract|
|现有安装、分发和 Watchdog 推送|读取契约；由其原系统维护|dolphin-skill-dependency-map|
|Blueprint 人员/项目与 DSH 插件记忆|只借鉴职责与交互，组织数据自持|blueprint-studio-audit、dsh-runtime-audit|
|真实业务代码修改、对外通知和发布|不接入本地写执行器|规格 05/03、08/02 与本次授权|
