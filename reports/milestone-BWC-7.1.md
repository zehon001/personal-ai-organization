# BWC-7.1 唯一绑定与执行目录

迁移 093 扩展现有 bot_workspace_bindings。每个已存在的根登记为待迁移。Studio、组织对账、沙盒及新建 Chat/Task 统一使用同一 Binding。085 的原路径只供迁移盘点，偏好设置保留。新 Chat 目录附加本次 Session 的 UUID，区分重置、独立消息和 Thread。原会话继续使用持久化 cwd，路径缺失时可见 needs_reset。重置操作只递增偏好代次。

在隔离 PostgreSQL schema 验证 Studio、组织 Binding ID 和根目录一致，同一 Conversation 的两个 epoch 各自有 input/output/tmp，重置后旧 STATE 仍存在。原有四 Bot 目录、配额、链接、归档、清理测试通过。[Resolver 验证](../tests/test_bwc7_resolver.py)
