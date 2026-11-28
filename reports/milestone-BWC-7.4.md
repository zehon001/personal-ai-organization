# BWC-7.4 DSH 受限回退

桌面 /runtime/dsh/capabilities 公开 agent_file_tools=unsupported 与空 allowed_tools。受限 socket 实测仍拒绝注册、撤销；会话投影与原生 cwd 一致。PAO 仅提供 read-only 权限选项，创建和派发均检查历史权限配置。旧 Profile 保留原数据，超出权限的请求在发送前拒绝。

真实 DSH 临时 Session 探测与六项桌面适配器用例通过。Chrome 在权限页核对 unsupported 后再次完成 Owner 上传、下载及版本操作。[能力矩阵](../docs/discovery/bwc7-dsh-tool-capability.md) · [权限页](bwc7/access-mobile.png)
