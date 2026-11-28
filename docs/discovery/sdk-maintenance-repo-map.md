# SDK 维护仓库地图

相对应用根目录，下列为只读 checkout。git ls-remote origin HEAD 已确认 Dolphin Skill 与两个客户端源仓均可读，未执行 fetch/checkout/push。

|仓库|本机 HEAD|证据与用途|
|---|---|---|
|../bizarch-skills/bizarch-dolphin-skills|99b0dd6e7e2b1f532c87dceae1784035b3389a6a|skills/manifest.json，报表分析入口|
|../bizarch-skills/bizarch-general-skills|85edb872b5734e74e740a540dff0443af611de3e|skills/retrieval/flash-apm-rds/runtime/engine.py:678，只读取数|
|../bizarch-skills/bizarch-orchestration-skills|86892567fb145295b8914053a819ccb376c23914|skills/orchestration/bizarch-stability-watchdog/scripts/bizarch_stability_watchdog.py:515，计划与汇总|
|../bizarch-skills/bizarch-distribute-skills|7e2986f7ae98ff17a1cabb85644d7c5b8798c806|script/lib/host_install.py:175 apply_install，分发与索引|
|../../Android/dolphin_android|f6fe792477cfe5220a37ab141e9f73f0ec6809a5|本机 master 与远端 HEAD 相同|
|../../iOS/dolphin_ios|5d7d3a20b8582d7cf17faeb388c36729746ca637|本机 feature_heiye_adapt；远端默认 HEAD 为 7ae2771640925fdc69196f271ec814dba7ae7702|
|../dolphin-behavior-analysis|62a4fe97090d18d39ae32983d7248648075a1f9e|SKILL.md:36，语义时间线输出|
