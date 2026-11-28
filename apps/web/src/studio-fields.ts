import type { StudioOption } from "./StudioSelect";

export type Value =
  string | number | boolean | null | Value[] | { [key: string]: Value };
export type Values = Record<string, Value>;
export type FieldSpec = {
  key: string;
  label: string;
  kind?:
    | "multiline"
    | "lines"
    | "flag"
    | "number"
    | "choice"
    | "multi"
    | "object"
    | "rows"
    | "nullable";
  options?: StudioOption[];
  fields?: FieldSpec[];
  initial?: Values;
  hint?: string;
  readonly?: boolean;
};
const pairs = (values: string[]): [string, string][] =>
  values.map((value) => [value, value]);
const f = (
  key: string,
  label: string,
  kind?: FieldSpec["kind"],
  options?: FieldSpec["options"],
): FieldSpec => ({ key, label, kind, options });
const choice = (key: string, label: string, values: string[]) =>
  f(key, label, "choice", pairs(values));
export const sections = [
  {
    id: "identity",
    name: "身份",
    english: "Identity",
    description: "设置成员名称、稳定标识和默认语言。",
    fields: [
      f("display_name", "显示名称"),
      { ...f("slug", "稳定标识"), readonly: true },
      f("description", "简介", "multiline"),
      f("avatar_asset_id", "头像资产引用", "nullable"),
      f("tags", "标签", "lines"),
      f("language", "语言"),
      f("timezone", "时区", "nullable"),
    ],
  },
  {
    id: "role",
    name: "职责",
    english: "Role",
    description: "定义使命、职责边界和可核验的产出要求。",
    fields: [
      f("mission", "使命", "multiline"),
      f("responsibilities", "职责", "lines"),
      f("non_responsibilities", "职责边界", "lines"),
      f("goals", "目标", "lines"),
      f("quality_standards", "质量标准", "lines"),
      f("escalation_rules", "升级规则", "lines"),
      {
        ...f("output_preferences", "输出偏好", "object"),
        fields: [
          f("format", "默认格式", "choice", [
            ["markdown", "Markdown"],
            ["report", "报告"],
          ]),
          f("report_structure", "报告结构", "lines"),
        ],
      },
    ],
  },
  {
    id: "persona",
    name: "人设",
    english: "Persona",
    description: "设置语气、沟通规则和表达示例。",
    fields: [
      f("summary", "人设摘要", "multiline"),
      f("traits", "特征", "lines"),
      f("tone", "沟通风格"),
      f("communication_rules", "沟通规则", "lines"),
      f("response_structure", "回复结构", "multiline"),
      f("good_examples", "正向示例", "lines"),
      f("bad_examples", "反向示例", "lines"),
      f("forbidden_behaviors", "禁止行为", "lines"),
      f("greeting_style", "问候风格", "multiline"),
      f("emoji_policy", "Emoji 偏好", "choice", [
        ["off", "关闭"],
        ["minimal", "少量"],
        ["natural", "自然"],
      ]),
    ],
  },
  {
    id: "model",
    name: "模型",
    english: "Model",
    description:
      "配置 Bot 沙盒和发布后新会话使用的平台、大模型、思考强度与权限。",
    fields: [
      {
        ...f("provider_connection_id", "平台", "choice"),
        readonly: true,
        hint: "目前仅支持 DSH",
      },
      { ...f("model_profile_id", "大模型", "choice"), hint: "新建会话时应用" },
      {
        ...f("reasoning_effort", "思考强度", "choice"),
        hint: "空 = 跟随 DSH 默认",
      },
      {
        ...f("dsh_permission", "权限", "choice"),
        hint: "DSH 原生文件权限。发布后供新会话使用，已有会话沿用权限快照。",
      },
    ],
  },
  {
    id: "workspace",
    name: "工作区",
    english: "Workspace",
    description: "选择 Studio 沙盒所用的资料目录，管理会话标题、复用和归档。",
    fields: [],
  },
  {
    id: "sessions",
    name: "Agent 会话",
    english: "Sessions",
    description: "按项目查看聊天和任务的独立执行记录。",
    fields: [],
  },
  {
    id: "bindings",
    name: "运行绑定",
    english: "Runtime Bindings",
    description: "每次会话固定建立时的模型与权限版本。",
    fields: [],
  },
  {
    id: "runtime",
    name: "运行时",
    english: "Runtime",
    description: "设置回复策略和会话版本固定方式。",
    fields: [
      f("response_mode", "回复策略", "choice", [
        ["model_runtime", "模型回复"],
        ["deterministic_service", "固定业务服务"],
        ["hybrid", "固定服务与模型"],
      ]),
      { ...f("runtime_adapter_id", "Runtime 适配器"), readonly: true },
      f("session_policy", "会话版本策略", "choice", [
        ["per_conversation", "整个会话"],
        ["per_thread", "每个 Thread"],
      ]),
      f("resume_policy", "恢复策略", "choice", [["snapshot", "固定快照"]]),
      f("tool_gateway_profile_id", "工具网关", "choice", [
        ["", "默认"],
        ["builtin.context", "项目上下文"],
      ]),
    ],
  },
  {
    id: "context",
    name: "上下文",
    english: "Context",
    description: "控制模型能看到的对话内容、顺序和预算。",
    fields: [
      {
        ...f("system_instruction", "系统指令", "multiline"),
        hint: "变量支持 {{bot_name}}、{{project_id}} 和 {{language}}。",
      },
      {
        ...f("context_sections", "上下文分区顺序", "lines"),
        hint: "role、persona、project_context、knowledge、skills、memory、conversation_summary、recent_messages、current_user_message",
      },
      f("history_strategy", "历史策略", "choice", [
        ["last_n", "最近消息"],
        ["token_budget", "按预算裁剪"],
        ["summary_plus_recent", "摘要与最近消息 · 摘要未接入"],
      ]),
      f("max_history_messages", "历史消息上限", "number"),
      f("context_token_budget", "上下文 token 预算", "number"),
      f("compression_enabled", "保存压缩偏好", "flag"),
      f("include_tool_results", "包含授权工具结果", "flag"),
      f("include_images", "包含图片", "flag"),
    ],
  },
  {
    id: "memory_policy",
    name: "记忆策略",
    english: "Memory Policy",
    description: "保存记忆策略。Phase 1 聊天尚未接入长期记忆。",
    future: true,
    fields: [
      f("enabled", "保存启用偏好", "flag"),
      f(
        "allowed_types",
        "允许的记忆类型",
        "multi",
        pairs([
          "working",
          "episodic",
          "semantic",
          "procedural",
          "relationship",
        ]),
      ),
      f("read_scope_refs", "读取范围引用", "lines"),
      f("write_scope_refs", "写入范围引用", "lines"),
      choice("auto_capture", "自动收集策略", [
        "off",
        "important_events",
        "task_end",
      ]),
      f("confirmation_required_for", "需要确认的情形", "lines"),
      f("retrieval_top_k", "检索条数上限", "number"),
      f("retention_policy_ref", "保留策略引用", "nullable"),
    ],
  },
  {
    id: "knowledge_policy",
    name: "知识与技能",
    english: "Knowledge & Skills",
    description: "登记版本与范围引用。这些引用尚未接入聊天上下文。",
    future: true,
    fields: [
      f("knowledge_scope_refs", "知识范围引用", "lines"),
      f("knowledge_type_allowlist", "允许的知识类型", "lines"),
      f("excluded_tags", "排除标签", "lines"),
      f("discovery_enabled", "保存发现偏好", "flag"),
      f("adoption_requests_enabled", "保存采用申请偏好", "flag"),
      f("keep_unconnected_refs", "保留未接入引用", "flag"),
    ],
  },
  {
    id: "tools",
    name: "工具",
    english: "Tools",
    description: "配置已登记的项目上下文工具。授权在权限分区独立确认。",
    fields: [],
  },
  {
    id: "permissions",
    name: "权限",
    english: "Permissions",
    description: "授权变更在发布时生效。禁止规则优先。",
    fields: [
      f("project_allowlist", "项目授权", "multi"),
      f("domain_allowlist", "领域范围", "lines"),
      f("action_allowlist", "允许的动作", "multi", [
        ["chat.respond", "聊天回复"],
        ["project.read", "读取项目元数据"],
      ]),
      f("action_denylist", "禁止的动作", "lines"),
      f("tool_grants", "工具 Grant", "multi", [
        ["project.context", "项目上下文"],
      ]),
      choice("file_access_policy", "文件访问策略 · 保存偏好", [
        "none",
        "workspace_readonly",
      ]),
      f("network_policy_ref", "网络策略引用", "nullable"),
      f("risk_policy_ref", "风险策略引用", "nullable"),
      {
        ...f("approval_rules", "审批规则 · 保存偏好", "rows"),
        initial: { action: "", require_confirmation: true },
        fields: [
          f("action", "动作"),
          f("require_confirmation", "要求确认", "flag"),
        ],
      },
    ],
  },
  {
    id: "behavior",
    name: "行为",
    english: "Behavior",
    description: "配置澄清、输出总结和正在运行的回复处理方式。",
    fields: [
      choice("proactive_mode", "主动行为策略", ["disabled", "user_requested"]),
      f("clarify_when_ambiguous", "歧义时先澄清", "flag"),
      f("report_progress", "展示生成状态", "flag"),
      f("summarize_on_completion", "回复末尾总结", "flag"),
      f("failure_escalation", "失败升级对象 · 保存偏好"),
      {
        ...f("max_autonomous_steps", "单次调用步数", "number"),
        readonly: true,
      },
      f("interruption_policy", "中断策略", "choice", [
        ["owner_can_interrupt", "允许停止 / 暂停时中断"],
        ["finish_running", "已开始的回复可完成"],
      ]),
    ],
  },
  {
    id: "notifications",
    name: "通知",
    english: "Notifications",
    description: "保存站内偏好。通知投递尚未接入。",
    future: true,
    fields: [
      f("in_app_enabled", "保存站内通知偏好", "flag"),
      f("events", "事件", "lines"),
      {
        ...f("quiet_hours", "免打扰时段", "object"),
        initial: { start: "22:00", end: "08:00", timezone: null },
        fields: [
          f("start", "开始时间（HH:MM）"),
          f("end", "结束时间（HH:MM）"),
          f("timezone", "时区", "nullable"),
        ],
      },
      f("severity_filter", "接收级别", "lines"),
    ],
  },
  {
    id: "appearance",
    name: "外观",
    english: "Appearance",
    description: "设置头像主题、聊天显示标签和模型徽标。",
    fields: [
      f("avatar_asset_id", "头像资产引用", "nullable"),
      f("accent_color", "主题色", "choice", [
        ["blue", "蓝色"],
        ["violet", "紫色"],
        ["jade", "翠绿"],
        ["amber", "琥珀"],
        ["rose", "玫瑰"],
        ["slate", "石板灰"],
      ]),
      f("display_label", "聊天显示标签"),
      f("show_model_badge", "显示模型徽标", "flag"),
    ],
  },
  {
    id: "advanced",
    name: "高级",
    english: "Advanced",
    description: "调整提示词附录和调试偏好。平台权限规则照常生效。",
    fields: [
      f("custom_prompt_appendix", "提示词附录", "multiline"),
      f("debug_context_preview", "显示沙盒输入预览", "flag"),
      f("experimental_flags", "实验标记 · 保存偏好", "lines"),
      f("notes", "备注", "multiline"),
    ],
  },
  {
    id: "history",
    name: "版本历史",
    english: "Version History",
    description: "查看发布记录、比较变化或从旧版本创建新版本。",
    fields: [],
  },
];
export const skillField: FieldSpec = {
  ...f("skill_refs", "Skill 版本引用", "rows"),
  initial: { skill_id: "", version_id: "", enabled: false },
  fields: [
    f("skill_id", "Skill ID"),
    f("version_id", "版本 ID"),
    f("enabled", "保存启用偏好", "flag"),
  ],
};
export const toolField: FieldSpec = {
  ...f("tools", "项目上下文工具", "rows"),
  initial: {
    tool_id: "project.context",
    enabled: false,
    config_ref: null,
    parameter_overrides: { include_title: true },
    max_calls_per_session: 1,
    timeout_seconds: 5,
    execution_mode: "dry_run",
  },
  fields: [
    f("tool_id", "已登记工具", "choice", [
      ["project.context", "项目上下文 · project.context"],
    ]),
    f("enabled", "启用工具", "flag"),
    f("config_ref", "配置引用（使用此表单参数时留空）", "nullable"),
    {
      ...f("parameter_overrides", "参数", "object"),
      fields: [f("include_title", "包含项目名称", "flag")],
    },
    f("max_calls_per_session", "每个会话调用上限", "number"),
    f("timeout_seconds", "超时（秒）", "number"),
    f("execution_mode", "执行模式", "choice", [
      ["dry_run", "仅预演"],
      ["live", "读取已授权的项目元数据"],
    ]),
  ],
};
