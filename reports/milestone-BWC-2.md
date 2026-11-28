# BWC-2 · 桌面 Adapter 与 Session Registry

迁移 087 保存版本化 Runtime Binding、主绑定、模型与权限快照、独占租约、调用摘要与顺序事件。仅 PAO 受限 socket 接收操作。

## 验收记录

PAO_BWC_LIVE=1 pytest tests/test_bwc_live.py 在隔离 PostgreSQL schema 通过。真实 Flash 两次回忆随机口令，第二个调用在第一把租约持有时被拒绝。收到原生 turn.started 后执行 session/cancel 并归档。BWC-0 单独验证了跨客户端接续。

## 实施决定

采用 pao-chat、read-only、空工具集，固定具体模型及推理强度。桌面只提供轮次事件和最终文本，不合成 token 流。恢复按原 requestId 查找已确认的结束记录，未知结果禁止自动重发。
