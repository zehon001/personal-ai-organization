# 来源字段与 Golden 对照

Dolphin@99b0dd6 SKILL.md:60-112、pipeline._parser:639、analyzer.analyze:975。输入 appname、app_label、平台 android/ios、起止墙钟 YYYY-MM-DD HH:MM:SS。阈值默认十分钟、窗口/实体 20，实体结果上限 5000。RDS@85edb87 engine.py:678 使用 >= 和 <=；toDateTime 未显式指定时区，以同一应用、平台和一分钟窗口执行带 scope 的 SELECT timezone()，源端返回 Asia/Shanghai。原时间窗按字面回显。
结果使用 period、platform、appname、app_label、overview.event_total/error_total/error_rate、breakdown、validation.all_pass。报告文件修改时间单独表示产物写入时间。不上载设备、会话、原始行或日志。
本机 ~/.bizarch/reports/dolphin 下 31 对 counts 文件，用当前审计的 analyze(counts) 复算，31 对的 overview、period、breakdown 均一致。20 个有完整应用代码，11 个旧格式缺 appname。应用的回放测试另用公开合成数量，不复制原始业务资料。
