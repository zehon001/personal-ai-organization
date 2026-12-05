import {
  Activity,
  Aperture,
  AudioLines,
  BookOpen,
  Boxes,
  CalendarClock,
  ChartNoAxesColumnIncreasing,
  ClipboardCheck,
  Database,
  Fingerprint,
  FolderOpen,
  GitBranch,
  Headphones,
  LayoutDashboard,
  ListTodo,
  MessagesSquare,
  Puzzle,
  Radar,
  Settings2,
  Workflow,
  type LucideIcon,
} from "lucide-react";

export const nav: {
  id: string;
  label: string;
  icon: LucideIcon;
  group: string;
}[] = [
  { id: "overview", label: "组织总览", icon: LayoutDashboard, group: "工作台" },
  { id: "chat", label: "聊天", icon: MessagesSquare, group: "工作台" },
  { id: "tasks", label: "需求与任务", icon: ListTodo, group: "工作台" },
  { id: "organization", label: "组织成员", icon: Boxes, group: "工作台" },
  { id: "projects", label: "项目", icon: FolderOpen, group: "工作台" },
  { id: "knowledge", label: "知识进化", icon: BookOpen, group: "组织资产" },
  { id: "memory", label: "私有记忆", icon: Database, group: "组织资产" },
  {
    id: "growth",
    label: "成长评估",
    icon: ChartNoAxesColumnIncreasing,
    group: "组织资产",
  },
  { id: "approvals", label: "审批中心", icon: ClipboardCheck, group: "管理" },
  { id: "automations", label: "自动化", icon: CalendarClock, group: "管理" },
  { id: "activity", label: "组织动态", icon: Activity, group: "管理" },
  { id: "plugins", label: "插件", icon: Puzzle, group: "管理" },
  { id: "settings", label: "设置", icon: Settings2, group: "管理" },
];
export interface Bot {
  id: string;
  slug: string;
  name: string;
  short: string;
  icon: LucideIcon;
  avatarSrc?: string;
  color: string;
  role: string;
  state: string;
  work: string;
  project: string;
}
export const bots: Bot[] = [
  {
    id: "pa",
    slug: "personal-assistant",
    name: "Personal Assistant",
    short: "总助手",
    icon: Aperture,
    color: "jade",
    role: "需求理解、分派与进度跟踪",
    state: "在线",
    work: "跟进修复决策",
    project: "个人组织",
  },
  {
    id: "di",
    slug: "dolphin-investigator",
    name: "Dolphin 问题排查 Bot",
    short: "问题排查",
    icon: Radar,
    color: "blue",
    role: "收集证据并核对根因假设",
    state: "执行中",
    work: "核查异常样本",
    project: "Dolphin",
  },
  {
    id: "dr",
    slug: "dolphin-reporter",
    name: "Dolphin 错误报表 Bot",
    short: "错误报表",
    icon: AudioLines,
    color: "amber",
    role: "校验过滤口径与生成统计报表",
    state: "执行中",
    work: "核对报表口径",
    project: "Dolphin",
  },
  {
    id: "qa",
    slug: "sdk-qa",
    name: "SDK 客服 QA Bot",
    short: "SDK 客服",
    icon: Headphones,
    color: "violet",
    role: "跨 SDK 项目查询已确认记录",
    state: "等待输入",
    work: "等待补充 SDK 版本",
    project: "多 SDK 项目",
  },
];
export interface Task {
  id: string;
  title: string;
  bot: string;
  status: string;
  project: string;
  risk: string;
  goal: string;
  acceptance: string;
  timeline: [string, string][];
}
export const tasks: Task[] = [
  {
    id: "t1",
    title: "核查异常样本的证据链",
    bot: "di",
    status: "执行中",
    project: "Dolphin",
    risk: "R0",
    goal: "检查示例样本是否足以支持异常判断，并列出仍缺的证据。",
    acceptance: "每条判断均可追溯到观察记录，未验证的根因标为假设。",
    timeline: [
      ["09:15", "收到调查请求"],
      ["09:21", "分派给问题排查 Bot"],
      ["10:08", "正在核对两份示例证据"],
    ],
  },
  {
    id: "t2",
    title: "核对组件错误报表口径",
    bot: "dr",
    status: "执行中",
    project: "Dolphin",
    risk: "R0",
    goal: "比对请求、计划、聚合及报告中的过滤条件。",
    acceptance: "项目、平台和时间窗口在各步骤保持一致。",
    timeline: [
      ["09:15", "收到报表请求"],
      ["09:23", "开始比对过滤条件"],
    ],
  },
  {
    id: "t3",
    title: "确认 SDK 版本与项目范围",
    bot: "qa",
    status: "等待输入",
    project: "SDK 沙盒",
    risk: "R0",
    goal: "补齐检索已确认记录所需的版本信息。",
    acceptance: "取得项目和版本后重新检索，未命中时登记知识缺口。",
    timeline: [
      ["09:41", "记录知识缺口"],
      ["09:48", "等待 Owner 提供版本"],
    ],
  },
  {
    id: "t4",
    title: "汇总组件错误分布日报",
    bot: "dr",
    status: "已完成",
    project: "Dolphin",
    risk: "R0",
    goal: "按示例窗口汇总错误类型分布。",
    acceptance: "报告保留窗口与样本量，统计与根因分别陈述。",
    timeline: [
      ["08:40", "开始整理示例数据"],
      ["09:05", "提交日报示例"],
    ],
  },
];
export const events = [
  {
    time: "10:08",
    title: "更新异常样本的观察记录",
    bot: "di",
    type: "观察证据",
    href: "tasks/t1",
  },
  {
    time: "09:48",
    title: "等待补充 SDK 版本",
    bot: "qa",
    type: "等待输入",
    href: "tasks/t3",
  },
  {
    time: "09:32",
    title: "提交报表口径经验候选",
    bot: "dr",
    type: "经验卡片",
    href: "knowledge/k1",
  },
  {
    time: "09:05",
    title: "完成组件错误分布日报",
    bot: "dr",
    type: "交付成果",
    href: "tasks/t4",
  },
];
export const cards = [
  {
    id: "k1",
    title: "核对报表过滤条件",
    summary:
      "将项目、平台和时间窗口从请求逐项对照到最终报告，可定位统计口径的偏差。",
    state: "待验证",
    version: "v0.2",
    bot: "dr",
    scope: "Dolphin · 组件错误报表",
    kind: "报表方法",
    icon: GitBranch,
    color: "jade",
    steps: [
      "记录请求中的项目、平台和时间窗口。",
      "逐项对照执行计划与查询参数，标记差异。",
      "比对聚合结果和报告元数据，附上核对记录。",
    ],
    limit: "需要可追溯的查询元数据。缺少原始过滤参数时只能记录证据缺口。",
    source: "DEMO-EV-02 · 请求与报告过滤摘要",
    changed: "v0.2 增加时间窗口核对；v0.1 仅覆盖项目和平台。",
  },
  {
    id: "k2",
    title: "区分统计异常与根因假设",
    summary:
      "先记录分布和基线变化，再单独标记待调查的假设，避免将相关性当作根因。",
    state: "候选",
    version: "v0.1",
    bot: "di",
    scope: "Dolphin · 只读调查",
    kind: "证据判断",
    icon: Fingerprint,
    color: "blue",
    steps: [
      "记录样本量与对照窗口。",
      "区分观察事实和可证伪假设。",
      "补充证据与验证条件。",
    ],
    limit: "小样本和无对照窗口的判断需要单独标记。",
    source: "DEMO-EV-03 · 样本对照",
    changed: "v0.1 首次提交待验证。",
  },
  {
    id: "k3",
    title: "登记未命中的客服问题",
    summary:
      "没有已确认记录时，保存问题与查询范围，向提问者说明未知并请求必要的上下文。",
    state: "候选",
    version: "v0.1",
    bot: "qa",
    scope: "SDK 沙盒 · 客服知识检索",
    kind: "客服流程",
    icon: Workflow,
    color: "violet",
    steps: [
      "确认项目与版本。",
      "在授权范围检索已确认记录。",
      "未命中时登记缺口并请求上下文。",
    ],
    limit: "项目范围需要先确认。",
    source: "DEMO-EV-04 · QA 检索记录",
    changed: "v0.1 首次提交待验证。",
  },
];
export function href(page: string) {
  return "#/" + page;
}
export function botFor(id: string) {
  return bots.find((b) => b.id === id) ?? bots[0];
}
