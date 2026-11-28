# Dolphin Skill 与分发

bizarch-dolphin-skills@99b0dd6 的 skills/manifest.json 为 dolphin-error-analysis 声明 bizarch-workspace、bizarch-app-description、flash-apm-rds；skills/dependencies.lock.json 固定 general@85edb87。pipeline._resolve_rds_skill（:602）接受显式目录或安装索引。源码 checkout 与 ~/.bizarch/skill-sources 下的缓存有不同版本，不能互换。本实现提取已审计 commit 的代码运行；历史工作区只读。
distribute@7e2986f script/lib/host_install.py:118、:149、:175 生成安装索引和链接。Codex 宿主可见编排入口、workspace 和应用描述。orchestration@8689256 的 bizarch-nl-orchestrator/references/skill-registry.md:40 明确正式问题调查编排未上线。本机独立行为语义 Skill 仅处理 Dolphin 日志时间线。
