# 实施决策

- D01 采用 React、TypeScript、Vite、FastAPI、psycopg、PostgreSQL 与独立 Worker。开发库使用项目私有目录的 Unix socket，可复用外部 PostgreSQL DSN。组织事实及版本不依赖 DSH 插件存储。
- D02 桌面以单 Owner 环回服务开发，演示和服务模式显式切换。外部监听部署需要单独鉴权、TLS、隔离与备份验收。
- D03 报表先支持已核实格式的本地历史产物，读取白名单字段，重复归档用内容摘要去重。旧结果缺少 appname 不能严格证明范围，跳过并记录。真实采集单独验证。
- D04 采用基线中更严格的业务语义。版本、事件和字段差异见 CONTRACTS.md。原始文档中的“M0 后停下”等执行节奏以本次目标文件为准。
- D05 基础设施采用本机环回 API 8875 和前端 5173。默认端口 8787 被用户既有程序占用。Worker 与 API 共享 PostgreSQL，模型服务只使用私有 Unix socket。
- D06 自由文本对话选择可选的 Qwen2.5-0.5B-Instruct、固定量化文件和 llama.cpp。用于检验真实本地推理、流式事件、取消与恢复；模型不能使用文件、Shell、外部 URL 或业务工具。受验证的知识和统计由独立服务产生。源为 https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67 。固定权重不纳入 Git。

- D07 Bot & Chat Phase 1 的契约差异、旧版本读取、图片存储和本机 Provider 见 [Phase 1 技术决策](../phase-1-bot-chat/DECISIONS.md)。
- D08 Studio 两层标签用于在原 15 个分区间定位，职责、人设和上下文的整段编辑映射到原有结构化字段。整段格式错误时暂停保存与切换，修正或在模式切换时确认丢弃。
- D09 使用私有 DSH Web 的原生 Workspace 和 Session RPC。Blueprint Studio 的编排示例可创建会话，其接口未在创建时应用预设权限。PAO 在组织 ACL 后创建以项目隔离的工作区，通过专用 Agent 预设和原生投影读回只读权限与工作目录。授权在队列执行和完成时重新检查，DSH 生成接入既有消息状态和 SSE。
- D10 DSHAgent 模型目录、启用状态和默认选择在插件页管理，建聊时固定模型选择并沿用发布的 Profile。PAO 的业务服务按原回复策略执行。DSH 延续自身会话历史，PAO 负责本轮指令与引用的预算，在关闭历史、显式提及及 Thread 等范围生成独立 DSH 会话。DSH 支持文字推理，图片由 PAO 保存和展示。
- D11 支持公开 GitHub 仓库或 DSH format 1 索引。保存来源只读取清单，安装固定名称、版本和提交，使用 DSH 原生管理器。安装默认停用，启用和卸载由所有者确认。
- D12 全站采用一套深色语义变量，DEMO 和本地共享。三个一级类别各自拥有二级分区并记住当前访问的分区。正文和列表在同一张卡内直接编辑，空的可选节通过添加按钮打开。
- D13 DSHAgent Provider 由 PAO 私有 DSH 的可路由模型目录提供。Bot 可选择跟随 DSH 默认或保留具体模型引用。迁移 083 注册原生 Runtime。沙盒快照保存实际 DSH 模型，发布后的会话创建时固定该选择并核对项目与只读权限。`pao-local` 是开发联调 Provider，使用 `PAO_DSH_LOCAL_MODEL=1` 显式启动。DeepSeek 账号和 API Key 由私有 DSH 自己管理。
- D14 迁移 084 将当前模型配置切换到桌面 DSH 默认，历史 Profile、消息和附件可继续查看。PAO 通过本机用户专用 Unix socket 访问同一个桌面 DSH 的真实目录、项目工作区及只读会话。模型管理在桌面 DSH 中完成。项目报表和其他确定性业务回复使用各自的业务服务。
- D15 Bot Studio 保留「跟随 DSH 默认」并允许从实时目录选择具体模型。已发布 Profile 和沙盒使用所选模型，具体型号只写入目标会话。现有 `dsh-agent-bridge` 提供私有 Unix socket，源码在 [dsh-plugins](https://github.com/zehon001/dsh-plugins)。
