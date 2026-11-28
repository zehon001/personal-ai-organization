# 当前数据流

1. Watchdog@8689256 _compute_window:302、_build_plan:515 将应用、平台和窗口确定为计划条目。daily 使用主机时间的昨天；weekly 选择已结束的周三、周四。
2. Dolphin@99b0dd6 dolphin_sql_pipeline.py:639 解析参数，:663 main 逐个渲染五条聚合模板。:386 _run_exec_once 将范围传到 flash-apm-rds exec。
3. RDS@85edb87 runtime/engine.py:678 生成单应用、单平台和闭合时间区间谓词。只接受只读模板。
4. pipeline.assemble_counts:536 → dolphin_analyzer.analyze:975 → _apply_result_scope:511 写应用标识。输出 counts.json、counts.result.json、Markdown。Watchdog._validate_result_scope:806 校验原计划和结果，_judge:1882 判阈值。推送入口 _push_alert:2578、_push_report:2613 不在接入链中。
5. 本产品读取最小聚合投影，保存来源 SHA-256 和过滤条件。排查可引用该报表，统计异常不推导具体故障原因。
