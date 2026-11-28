# BWC-7.3 Owner 文件网关

Owner 在 Chrome 中上传 Markdown 到隔离区，预览原文、导入收件箱、下载、提交第二版、移入回收站并恢复成功。390px 视口可浏览活动记录。预览将 HTML 和文件内的指令作为文本。文件路径逐级通过目录描述符打开，macOS 上使用 O_NOFOLLOW 与 renameatx_np(RENAME_EXCL)，提交时复核文件类型、链接、容量、指纹和代次。替换保留前版本。

隔离 PostgreSQL 用例覆盖暂存、取消/提交协议、幂等冲突、Owner/Bot/Project/Session 范围、挂起、撤销、受保护目录、路径分量、Unicode、FIFO、socket、设备类型、软硬链接、以 fd 固定父目录后的切换、配额和拒绝审计。capability 的发放仅为内部授权契约，没有 DSH 传输入口。

[网关测试](../tests/test_bwc7_files.py) · [浏览器操作](../apps/web/tests/bwc7.spec.ts) · [Owner 文件预览](bwc7/owner-files.png) · [窄屏活动](bwc7/owner-activity-mobile.png)
