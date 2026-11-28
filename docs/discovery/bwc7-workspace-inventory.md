# 四名 Bot 的本机工作区盘点

2026-11-29 在基线 `5afb093` 读取开发库迁移 092、组织目录、085 的 default/active/built 指针、桌面工作区登记和受限 socket 的逐会话投影。四个 Binding 均为 ready，源目录属本机 Owner，根权限 0700。所有常规文件均为单链接，逐文件大小、mode、mtime 和 SHA-256 已登记。[只读清单](bwc7-inventory.json)

|成员|组织文件 / 字节|Studio 文件 / 字节|原生引用|已有 Artifact|
|---|---:|---:|---|---:|
|总助手|2 / 822|目录缺失|8 条历史引用在当前桌面登记中缺失，投影返回 session-scope|3|
|Dolphin 排查|4 / 3889|目录缺失|0|0|
|Dolphin 报表|7 / 4191|11 / 844|2 个 Chat、1 个 Task 逐一匹配数据库 cwd、原生工作区和 Session ID；另一个旧 Chat 与桌面登记匹配|16|
|SDK 客服|2 / 863|目录缺失|0|0|

仅报表 Bot 有 085 设置，未选择自定义 parent，active、built 均为 Studio 默认目录。组织侧有 Profile 版本和执行进度，Studio 有身份、任务说明、进度和记忆文件。19 个历史 Artifact 的 PostgreSQL 内容全部复算 SHA-256，与原记录一致。三名成员缺失的 Studio 路径按缺失记录。8 条历史引用保留原值。

085 的 view/save/build/prepare/reset 及运行结束写入曾自行解析路径，reset 会清空旧文件。086 的对账、备份、Agent allocate 与 088 的 Task plan 使用组织绑定。两个目录仅在 Studio 界面并列，原生运行绑定从未以 Studio 的选择作为权威。后续采用 086 作唯一定位，085 保留偏好和历史定位证据。盘点命令为 `.venv/bin/python -m scripts.bwc7_inventory`。
