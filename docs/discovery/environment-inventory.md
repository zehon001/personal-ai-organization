# 本机环境 · 2026-11-28

新根目录仅含设计包和 Finder 元数据，无已有 Git 或应用。基线首提交 a2774d0。适用上级及包内未发现 AGENTS.md。相邻仓库独立。
已运行 Node 24、Python 3.12 venv、Homebrew PostgreSQL 17.12、Chrome。原有系统 Python 3.14 的 ensurepip 在该宿主解析 macOS 版本失败，实际虚拟环境用 Codex 随附的 3.12。PostgreSQL 经 Homebrew 安装，依赖随之更新。应用开发集群在 .local，通过私有 socket 访问，未注册系统启动服务。
