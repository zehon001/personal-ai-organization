# Runtime 审计

2026-11-29 已对本机 `0.2.2-rc.5` 重新执行 Headless、原生 Session 和权限探针。最新兼容性和模型认证状态见 [BWC-0 Headless 实测](dsh-headless-spike.md)。下文为较早版本的审计记录。

/usr/local/bin/dsh 指向本机 DeepSeek Harness.app。dsh --version 为 0.2.2-rc.1，--help 展示 headless 一次任务与 tui --resume。程序存在本身不足以验收结构化输出、工具隔离、中断回执和幂等恢复。此版本的组织级 Runtime 契约兼容性为 UNKNOWN。
../aurabot-lite @ 5dd29dc08128a23a99732c001d6562a2d86778fd README.md:62、:88 描述 OneBot 配置与插件专有记忆存储。未读取用户凭据或复制会话。核心保持独立，演示 Runtime 的结果带 DEMO 标识。

另实查 dsh headless --help。该入口支持 --json NDJSON、--session-id、--permission-mode 与 --approval-policy。未对真实业务上下文执行 DSH 模型调用。固定版本本机文本模型和受控只读 Runtime 已单独验收，参见 M2 与 M7。
