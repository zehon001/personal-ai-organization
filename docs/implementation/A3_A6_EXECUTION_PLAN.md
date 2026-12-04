# A3–A6 详细实施任务书

状态：Owner 审阅后开工。本文件细化 PLAN.md 中已冻结的 A3–A6 顺序。每阶段独立分支、独立验收、提交并推送；Owner 审查合并后再进入下一阶段。

## 开发阶段最高约束

PAO 仍处于开发阶段，不是生产维护阶段。不得为旧代码、旧 API、旧 Schema 或假想外部用户保留不必要的兼容逻辑、新旧双轨、双读双写或永久投影。允许重构、删除、重建开发迁移基线。必须保护有价值的 Bot、Profile 历史、聊天、任务、待核验调用、知识、记忆、Skill、Workspace、Artifact、Evidence 和审计事实；数据保全通过明确的一次性离线导入/转换完成，不通过永久兼容层完成。

保持模块化单体、FastAPI、PostgreSQL、Worker、Web。没有数据和性能证据，不拆微服务、不新增基础设施。PAO Core 不得出现厂商或领域特判。Adapter 和 Extension 各自封装差异。能力不足明确 unsupported/unknown，不伪造能力。

## 总体阶段与完成定义

| 阶段 | 唯一主要结果 | 不得提前做 |
|---|---|---|
| A3 | Profile 与 Adapter 原生配置所有权分离 | 领域迁移、空白安装、Codex |
| A4 | Domain Capability 注册、授权和执行闭环；试点业务移出 Core | Demo Pack、Codex |
| A5 | 空白安装、核心引导、Demo Pack 生命周期、通用 UI | Codex |
| A6 | Codex 第二个真实 Adapter，与 DSH 并存验收 | 第三个 Agent、新领域 |

每阶段必须有实现、定向测试、真实本地 API/Worker/浏览器/Agent 证据（按阶段适用）、迁移与数据对账、依赖方向检查、旧代码删除检查、STATUS/TRACEABILITY/DECISIONS 更新和验收报告。阶段完成后提交并推送，等待 Owner 审查；不得自动合并 main。Codex 可在一个连续会话或 /goal 中推进，但每阶段必须留下独立提交。遇到数据丢失风险、权限/安全问题、未知外部副作用或缺少 Owner 凭据时停止。

---

# A3 · Profile 与 Adapter 原生配置分离

## A3.0 最终数据所有权

Profile 表达“这个 Bot 是谁、如何工作”，只包含：
- Role Card：身份、职责、专业范围、目标。
- Behavior Norms：表达方式、工作方法、协作和拒绝规则。
- Organization Context：组织稳定上下文。
- Memory Policy：记忆读取/写入策略。
- Organization Permissions：PAO 项目、Capability、动作和审批策略。
- 不可变 Profile Version、修订说明和内容摘要。

Profile 禁止包含 Provider、Agent Type、模型名、Thinking Level、DSH Permission、原生工具清单和 Session 参数等厂商/运行器字段。

Runtime Binding Version 表达“由哪个 Runtime/Adapter，以什么原生配置执行”，包含：
- Runtime Instance、Agent Type、Adapter。
- Provider/连接引用（只存 Secret Reference，不存明文）。
- Model、Thinking Level、原生 Permission Mode。
- Adapter 工具配置、Session 参数和运行参数。
- Adapter Config Schema/Contract Version。
- 用途、组织/项目作用域、启停状态和不可变版本。

PAO 授权是上限。Adapter 原生权限不得扩大 PAO 的项目、文件、Capability 或审批授权。Session 固定 Profile Version、Binding Version、Adapter Contract Version 和有效权限快照。

## A3.1 盘点、Schema 与迁移设计

1. 审查 Profile Schema、Draft/Publish/Sandbox API、Bot Studio、Profile Version、Binding/Binding Version、DSH 配置解析、Session selection snapshot、AGENTS.md 生成及测试。
2. 列出混入 Profile 的原生字段、Binding 重复保存的组织字段、所有依赖旧 Profile 原生值的调用点。
3. 冻结目标 ERD、JSON Schema、API、发布事务和版本规则。Profile 与 Binding 独立发布、回滚。
4. 显式换绑只改变 Binding/新 Session 代次，沿用仍有效的固定 Profile Version；不得隐式采用最新 Profile。Profile 升级必须是明确操作。
5. 为历史 Profile、Binding、草稿、Session、原生指令文件、权限快照和 Invocation 制定一次性离线映射。无法无损映射的条目标记 Owner 处理，不猜测、不静默丢弃。
6. Owner 审阅 Schema 和转换清单后再改应用代码。

出口：两套独立 Schema、ERD、API 契约、会话版本固定规则、迁移/数据保全计划和旧字段删除清单。

## A3.2 数据模型与服务切换

1. Profile Version 只保存组织字段；Binding Version 保存 Adapter 专属配置和配置 Schema 版本。必要时重整开发迁移基线，不追加永久兼容字段。
2. 运行一次性离线转换，保留有效历史版本及其原始摘要。逐条报告源数量、目标数量、ID 关系、checksum 和人工处理项。
3. 历史 Session/Invocation 保留原 Profile Version、Binding Version、原生配置摘要、权限快照、原始回执和文件指纹；不得指向当前最新配置。
4. Profile Validator 不认识 Adapter；Adapter Config Validator 由 Adapter/Agent Type 提供；Binding Publisher 校验 Instance、用途、范围、Secret Reference 和能力。
5. 删除 Profile 中原生字段及其读写 API、同步投影、兼容 DTO、旧配置解析分支。正式执行只从固定 Binding Version 解析原生配置。
6. DSH Adapter 从固定 Binding Version 读取 Model、Permission、工具和 Session 配置；PAO Profile 只生成角色、行为和组织指令。
7. 权限撤销仍即时阻止后续执行；配置版本不可原地修改。

## A3.3 Studio、Sandbox 与真实 DSH 验收

1. Bot Studio 明确分为组织 Profile 编辑区与 Runtime Binding 管理区。
2. Profile 编辑器只展示角色卡、行为规范、组织上下文、记忆策略、组织权限。
3. Binding 编辑器根据 Adapter Schema 展示 Model、Thinking Level、原生权限、工具和 Session 参数；切换 Adapter 不得残留旧字段。
4. Sandbox 分别固定 Profile Version 和 Binding Version，展示实际生效版本、能力及权限摘要。
5. Profile 与 Binding 分别发布、回滚、审计和显示差异。
6. 浏览器实测桌面和窄屏：创建、编辑、发布、回滚、换绑、旧会话、权限收窄、Sandbox、错误和空状态。
7. 真实 DSH 验证模型、Thinking、权限、稳定指令文件和摘要均与 Binding Version 一致。

A3 出口：
- Profile Schema 不含厂商字段，服务端拒绝此类输入。
- Binding Version 完整持有 DSH 原生配置。
- Profile/Binding 独立版本、发布、回滚。
- Session 固定两个版本；显式换绑不升级 Profile。
- 旧 Session 不因新配置发布改变。
- 无旧 Profile 原生配置读写入口、双轨或兼容投影。
- 数据转换和历史关联校验有报告及证据。

---

# A4 · Domain Capability 插件化

## A4.0 最终边界与契约

PAO Core 只提供 Bot、Conversation、Task、Session、Invocation、ACL、Approval、Workspace、Artifact、Evidence、Event、Budget 等通用组织能力。领域知识和业务处理由静态注册的 Domain Capability Extension 提供。

Capability 必须声明：
- 稳定 ID、不可变 Version、名称和领域分类。
- Handler、输入 Schema、输出 Schema。
- 支持用途：Chat、Task、Automation 等。
- 资源类型、作用域、允许动作、风险和审批要求。
- Evidence 类型与验证器。
- 可选 UI Entry。
- Handler 版本及依赖。

Bot 通过 Capability Binding 获得能力。Binding 明确 Bot、项目/组织范围、Capability Version、动作和有效状态。不得通过 Bot slug、Bot UUID、Project ID 或客户端字段隐式授权。

## A4.1 Registry 与可信调用

1. API/Worker 共用静态 Capability Manifest Registry；启动时校验重复 ID、版本、Schema、Handler、依赖和 UI Entry。禁止数据库动态代码加载。
2. Capability Binding 版本化，由 Owner 显式创建、发布、撤销。
3. PAO 在调用前注入可信上下文：Owner、真实 Bot、Project ACL、Capability ID/Version、Binding Version、允许动作、Invocation ID/attempt、调用来源和审批引用。
4. Handler 不得信任 Agent/客户端自报身份，不得创建绕过 PAO 的数据库连接。
5. 先校验 Owner、Bot、Project ACL、Capability Binding、动作、审批和资源版本；敏感查询在授权后执行，撤权后领取和实际操作前再次核验。
6. 统一结果：handled、needs_input、not_applicable、blocked、failed；含结构化数据、文本、Evidence 引用和状态。仅明确 not_applicable 且策略允许时转入普通 Agent 回复。
7. 短小同库操作可在一个事务提交数据和事件；耗时/外部副作用使用 Task/Worker/Invocation、幂等和对账。
8. 业务结果通过 PAO Artifact/Evidence/Outbox 服务登记。

## A4.2 迁移领域业务

### Dolphin Extension
- dolphin.reports.latest：查询已导入报表。
- dolphin.reports.snapshot：按平台、应用、时间窗生成统计快照，保留来源和质量校验。
- dolphin.investigations.from_report：从授权报告发起调查，管理日志证据、Finding、假设和未知项。
- 修复决策、执行窗口、回滚和发布仍是独立治理能力；QA 未命中不得直接触发修复。

### SDK Support Extension
- sdk.qa.lookup：跨 SDK 项目查询已确认知识。
- 项目缺失或歧义先澄清；未命中生成去重 Knowledge Gap，不生成虚假答案。
- 知识版本、来源、有效期、确认者和项目范围可追溯。
- 转交排查 Bot 或创建 Task 必须经过通用委派/任务授权。

### Document Extension
- 文档摘录/解析成为独立 Capability。
- 文件经 Workspace Gateway 授权视图读取。
- 结果带原文位置、文件版本和 checksum Evidence。
- 不将文件解析写死在 Task Core。

迁移步骤：
1. 盘点 core.py、main.py、worker.py、gates.py、apps/extensions 和前端中的试点 slug、固定 UUID、项目 ID、报表/QA/调查判断。
2. 为现有行为建立 Golden Fixture：输入、项目范围、权限、输出、来源、错误、Evidence 和副作用。
3. 将领域数据模型、Handler、Schema、Evidence Validator、查询和专属 UI 移入对应 Extension。
4. 用 Capability Registry 取代 Core 固定业务分支。
5. Task Gate 只处理通用依赖、输入、审批、窗口、预算和授权；领域前置条件由 Capability 声明式校验器提供。
6. 前端按已授权 Capability Manifest 和 UI Entry 渲染扩展入口。
7. 切换后删除旧固定路由、slug 分支、重复 Handler 和过渡兼容入口。
8. 历史业务数据保留原 ID/证据归属；一次性转换建立新的 Capability Binding，不扩大旧授权。

## A4.3 共享、审批和验收

1. 不同 Bot 显式绑定后可使用同一 Capability；未授权、撤权、跨项目和过期版本在检索前拒绝。
2. QA 未命中只创建去重 Knowledge Gap；调查结论必须有 Evidence；修复、执行窗口和发布各自需要 Approval。
3. Approval 绑定执行主体、Capability Version、资源、动作、参数摘要、有效期和窗口；批准不能扩大 Project ACL。
4. 实际 API/Worker 验证 Dolphin 报表过滤、调查证据、Finding、修复决策、回滚和发布回执。
5. 验证 SDK 确认记录、未命中、歧义澄清、缺口去重和撤权。
6. 验证 Document 的 Workspace 权限、来源位置、文件版本和 checksum。
7. 两个不同 Bot 使用同一 Capability 时，权限和证据必须分别归属。

A4 出口：
- Core 不含试点 slug、固定 Bot UUID/Project ID 或领域查询分支。
- API 和 Worker 使用同一 Registry。
- 所有调用有服务端可信主体和 Capability Version。
- 未授权/撤权在领域检索前拒绝。
- 三个扩展分别独立测试。
- 通用 Chat/Task/Approval 不依赖具体领域。
- 旧固定业务路径删除，历史证据可追溯。

---

# A5 · 空白安装、可选 Demo Pack 与通用 UI

## A5.0 默认安装结果

全新安装默认只创建 Owner 身份、PAO 组织核心设置及必需的系统级权限基础。不得创建 Dolphin/SDK 项目、示例 Bot/团队、试点报表/Finding/Knowledge Gap、领域 Binding、Runtime Instance、示例 Conversation/Task/Memory/Skill。

Demo Pack 是 Owner 显式安装的可选资源集合。Capability Extension 启用与 Pack 安装是两个独立动作。Pack 不自动授予 Runtime 或项目 ACL。

## A5.1 单一开发迁移基线与空库引导

1. 审计 SQL Migration、启动 seed、fixture 和首次运行脚本，分类为 Core Schema、系统必需数据、领域数据、Demo Seed。
2. 制定单一、可重建的开发迁移基线；删除已无外部部署价值的旧迁移链和重复兼容 Schema。保留一次性离线导入工具和校验报告。
3. 离线导入保护 Owner、Bot、Profile/Binding 版本、Project ACL、Conversation/Message/Thread、Task/Run、Session/Invocation、待核验状态、Workspace 元数据、Artifact、Evidence、Knowledge/Memory/Skill 和审计事实。
4. 对无法安全映射的数据不得静默丢弃或伪造终态；unknown_outcome 不得改成失败或重试。
5. 新库只执行 Core Bootstrap；重复启动不得重复创建资源。
6. 在全新隔离库连续启动两次，核对无 Demo 资源。
7. 从空库通过公开 API 创建项目、Bot、Profile、ACL、Conversation、Task、Workspace；无 Runtime Binding 时显示明确未配置状态。

## A5.2 Demo Pack 生命周期

1. Manifest 包含 Pack ID/Version、稳定资源键、Capability 依赖、资源定义和可选合成数据。
2. 安装前完整冲突预检；同名冲突交 Owner 处理。
3. 安装记录版本、稳定键、资源 ID、状态、审计事件和幂等回执。
4. 同版本重复安装回读原回执，不重复创建、不覆盖 Owner 修改。
5. 升级先展示差异，经 Owner 批准后应用；不覆盖 Owner 修改。
6. 停用关闭 Pack 自有入口/调度，不删除组织资源。
7. 卸载移除 Pack 管理关系和可安全移除的未修改资源；已使用或被 Owner 修改的 Bot、项目、消息、Artifact、Evidence 保留并转为普通组织资源。
8. 安装/升级/停用/卸载均有审计和幂等回执。

## A5.3 通用 UI 与验收

1. 首页、组织、团队、Bot Studio、Chat、Task、Workspace、Capability、Runtime、Approval 均按真实数据和授权渲染。
2. 无项目/Bot/Capability/Runtime/Binding/Task 时提供明确空状态和下一步入口，不显示写死的 Dolphin/SDK 示例。
3. Demo Pack 安装后的示例走与普通 Bot 相同的 Profile、Binding、Capability、Task 流程，不得有特殊后门。
4. 领域页面只从 Capability UI Entry 注册；禁用/撤权后入口消失且 API 同样拒绝。
5. 全新隔离 PostgreSQL + 空 Workspace 根进行完整浏览器验收并截图。
6. 另一隔离库安装 Demo Pack，验证重复安装、升级、停用、卸载。
7. 对当前开发数据执行离线导入演练，比对 ID、关联、原文、权限、待核验状态、Artifact/Evidence 指纹。

A5 出口：
- 新安装只有 Owner 和组织核心。
- 无隐式 Demo/领域/Runtime 数据。
- 空库可创建通用组织资源。
- Demo Pack 生命周期完整、幂等、不覆盖 Owner 修改。
- 已使用资源卸载后不丢组织事实。
- 导入有逐类对账、关联校验和文件 checksum。
- 空白库和已配置库均有真实浏览器证据。

---

# A6 · Codex 第二种真实 Agent

## A6.0 协议 Spike

1. 核对本机 Codex CLI/App Server 版本、正式协议、启动、认证和权限模型；不得假设不同版本接口一致。
2. 首选本机私有 App Server 正式接入路径；不得把 Codex UI 内部会话数据库当稳定公共 API。
3. 实测 initialize、thread/session 创建、turn 启动、事件流、终态、resume、interrupt、模型/推理、sandbox/approval、cwd/workspace 和 usage。
4. 每项能力标 supported/unsupported/unknown，保留可重复的脱敏协议记录。
5. 凭据由 Adapter 管理，不写入数据库、日志、Snapshot 或浏览器。
6. 验证进程崩溃、断连、超时、App Server 重启的原请求对账；终态不明必须 unknown_outcome，禁止重复派发。

出口：Spike 报告、版本锁定、能力矩阵、权限威胁模型、契约映射和 unsupported 项。Spike 不修改 PAO Core。

## A6.1 Codex Adapter

1. 注册 Codex Provider、Agent Type、Runtime Instance 和静态 Adapter。
2. 复用 A1 Registry/Binding、A2 Execution Service、Session Registry、Invocation Ledger 和 Runtime Events。
3. Codex 原生 Thread/Session ID 映射 PAO Session；连续轮次复用原生 Thread。
4. Resume、Interrupt、Streaming、Tool Events、File Input、Workspace、Model/Reasoning、Permission Mode、Usage 分别按实测声明。
5. Codex 配置 Schema 放在 Adapter/Binding Version，不向 PAO Profile 添加厂商字段。
6. Codex Sandbox/Approval 不得扩大 PAO ACL。若无法映射 PAO 只读/工作区写入/完全控制边界，拒绝相应绑定或能力，不得只靠 Prompt 限制。
7. 工作目录由 PAO Workspace 管理并按 Bot/Project/Session 隔离；Adapter 不得任意访问 Owner 其他目录。
8. 原生事件保留 Event ID、Turn ID、调用 ID和顺序，映射到 A2 Event/Outbox。
9. Usage 只记录 Codex 实际返回的数据，不支持的统计保持 unknown。

## A6.2 Chat 与 Task

1. 同一组织、同一数据库中建立 DSH Bot 和 Codex Bot；再验证同一 Bot 不同 Session 代次显式切换 DSH/Codex。
2. Chat 验证多轮、Thread、文件输入（仅限实测支持）、Streaming、停止、刷新、Worker 重启、原生恢复和版本固定。
3. Task 验证显式 Binding、审批、只读/工作区写入边界、Artifact、Evidence、失败和 unknown_outcome 对账。
4. 并行运行时 Session、Workspace、Invocation、Event、Usage、Artifact、权限和审计完全隔离。
5. 显式换 Agent 创建新 Native Session 映射和 PAO Session 代次；Bot Identity、Profile、Memory、Knowledge、Skill、Workspace 资产及历史 Artifact 仍归 PAO。不得读取另一 Adapter 私有 Session 状态。
6. App Server 不可用、进程退出、协议不支持、权限不匹配、凭据失效时给出真实错误；不得降级为不受控 Shell 或其他执行路径。
7. Codex Adapter 不得直接写 PAO 数据库或绕过 Invocation Ledger/Workspace Gateway。

## A6.3 双真实 Agent 联合验收

同一 PAO 组织、同一 PostgreSQL 实测：
- DSH 与 Codex 分别创建、复用、恢复原生 Session。
- 同一 Bot 显式 DSH→Codex→DSH 换代，映射正确、历史可查。
- 两个 Agent 并行 Chat/Task，无跨会话、文件、事件和权限泄漏。
- Profile 更新不修改既有 Session；Binding 更新不修改固定版本。
- 两者 Artifact/Evidence 的来源、checksum、Workspace 和 Invocation 可追溯。
- Worker 重启、Adapter 断连、Session 失效、停止、超时、重复事件和 unknown_outcome 按原请求处理。
- 不支持能力显示 unsupported/unknown，不伪造按钮和成功状态。
- Core 无厂商分支；新增 Codex 只改 Adapter/Registry/Binding 配置。

A6 出口：两个真实 Agent 在同一 PAO 组织完成正式 Chat、Task、Session、Worker、Event、Workspace、Artifact 和权限验收；无 Codex 专属 Core 分支。

---

# 每阶段统一交付与检查点

每个阶段必须交付：
1. 实施报告：目标、实际变更、删除的旧实现、数据迁移、未完成项。
2. 更新数据模型/API/依赖图。
3. DECISIONS 只记录真正的新架构决策。
4. TRACEABILITY 每项需求对应代码、测试和证据。
5. STATUS/PLAN 与真实完成情况一致。
6. 定向后端、Adapter Contract、数据库迁移测试。
7. 真实 API/Worker/浏览器验收；需要真实 Agent 的阶段提供真实回执。
8. 权限负例：未授权、撤权、跨项目、过期版本、审批不足。
9. Git diff、依赖方向、静态检查和旧符号/旧路由残留搜索。
10. 独立阶段分支、提交、推送，等待 Owner 审查后合并。

禁止用报告代替实现、用 Mock 代替真实 Agent、用单元测试代替端到端验收。只运行受影响的定向测试，不运行无关全量测试。所有失败如实报告，不得删除失败测试或放宽断言制造通过。
