# Phase 1 技术决策

- P1-11 2026-11-29 界面修订：聊天与成员详情的 Studio 编辑入口采用大模态弹窗，复用既有草稿、发布、校验及离开拦截；发布后关闭刷新底页。§8 原全屏交互由 [D35](../implementation/DECISIONS.md) 更新，新建向导与原 Studio 直达路由兼容保留。

- P1-01 原始 v1 JSON 保留在不可变行。新版读取按 schema_version 显式投影，授权以实际 membership 为准。迁移保存旧成员在升级时的项目范围，保留总助手的 documents 授权。旧 model_policy、capability_refs、reporting 原样可追溯，只有已核实字段进入执行配置。
- P1-02 沿用 bots.current_profile_version_id 作为发布指针，profile_drafts 保存唯一可变修订。新 Bot 首次发布前指针为空。旧 Profile PATCH、列表及回滚保留原响应形状。
- P1-03 PostgreSQL 私有库同时保存经重编码的图片二进制和绑定状态，使消息与绑定原子提交。原文本附件 API 继续使用。文本模型可显式确认仅保存图片，视觉分发须使用真实具备能力的适配器。
- P1-04 现有固定业务服务由四个种子 UUID 的既有策略注册。总助手沿用确定性业务意图和本机模型。新 Bot 使用 Model Runtime，不调用 DEMO。Provider 注册限制在回环地址，符合本地服务授权。
- P1-05 继续用现有 hash 路由体系，Studio 同时支持直接访问 /bots/:botId/studio。桌面侧栏与手机独立 Thread 借用同一会话数据。
- P1-06 模型 `top_p` 按原 JSON Schema 的开区间下限校验（0 < top_p ≤ 1）。将同目录 Schema 补全为严格字段契约，保存标准化 JSON 后再执行 Schema 校验。
- P1-07 固定服务沙盒使用数据库回退内层事务，保留试验结果。业务聊天仍按各自流程留证。视觉沙盒接收同项目已绑定图片引用。
- P1-08 旧会话以最早一条已固定的旧模型运行版本回填，缺记录时采用升级时当前版本。新会话固定创建时版本。选用 per_thread 的 Bot 在新 Thread 固定当时发布版本。读取授权与每次执行时的当前 ACL 继续生效。
- P1-09 三个显式接收者各自留一个 Invocation 和回复位置。先核实所有接收者的身份、生命周期和项目授权；执行阶段逐个记录失败，可在原消息与原 Profile 上重试。提及模型只接收当前内容和显式引用，省略历史与其他成员上下文。
- P1-10 保持旧成员建档接口与 Profile v1 投影。新版显示字段有长度上限时采用可编辑投影，历史行中的旧内容保留。Profile 校验失败返回 rejected，原草稿修订仍可编辑。
