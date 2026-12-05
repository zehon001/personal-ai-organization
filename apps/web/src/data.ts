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
  Cable,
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
  { id: "approvals", label: "审批中心", icon: ClipboardCheck, group: "工作台" },
  { id: "projects", label: "项目", icon: FolderOpen, group: "项目与成员" },
  { id: "organization", label: "组织成员", icon: Boxes, group: "项目与成员" },
  { id: "knowledge", label: "知识与 Skills", icon: BookOpen, group: "知识与 Skills" },
  { id: "skills", label: "Skills", icon: Boxes, group: "知识与 Skills" },
  { id: "memory", label: "私有记忆", icon: Database, group: "知识与 Skills" },
  {
    id: "growth",
    label: "成长评估",
    icon: ChartNoAxesColumnIncreasing,
    group: "知识与 Skills",
  },
  { id: "runtime", label: "运行连接", icon: Cable, group: "设置" },
  { id: "capabilities", label: "能力中心", icon: Workflow, group: "设置" },
  { id: "automations", label: "自动化", icon: CalendarClock, group: "设置" },
  { id: "activity", label: "组织动态", icon: Activity, group: "设置" },
  { id: "settings", label: "设置", icon: Settings2, group: "设置" },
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
    work: "跟进项目审批",
    project: "个人组织",
  },
  {
    id: "di",
    slug: "evidence-reviewer",
    name: "证据审核 Bot",
    short: "证据审核",
    icon: Radar,
    color: "blue",
    role: "复核交付物附件和证据",
    state: "执行中",
    work: "复核验收材料",
    project: "文档交接",
  },
  {
    id: "dr",
    slug: "document-editor",
    name: "文档整理 Bot",
    short: "文档整理",
    icon: AudioLines,
    color: "amber",
    role: "整理交接文档和引用来源",
    state: "执行中",
    work: "核对文档范围",
    project: "文档交接",
  },
  {
    id: "qa",
    slug: "knowledge-member",
    name: "项目问答 Bot",
    short: "项目问答",
    icon: Headphones,
    color: "violet",
    role: "在获准项目查询已确认记录",
    state: "等待输入",
    work: "等待补充适用版本",
    project: "示例项目",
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
    title: "复核交付材料的证据",
    bot: "di",
    status: "执行中",
    project: "文档交接",
    risk: "R0",
    goal: "检查示例交付材料是否达到验收条件，并列出仍缺的证据。",
    acceptance: "每条结论均可追溯到验收记录，待复核项单独标记。",
    timeline: [
      ["09:15", "收到复核请求"],
      ["09:21", "分派给证据审核 Bot"],
      ["10:08", "正在核对两份示例证据"],
    ],
  },
  {
    id: "t2",
    title: "核对交接文档范围",
    bot: "dr",
    status: "执行中",
    project: "文档交接",
    risk: "R0",
    goal: "核对交接文档的项目、适用版本和引用。",
    acceptance: "文档范围与交付申请一致。",
    timeline: [
      ["09:15", "收到文档交接请求"],
      ["09:23", "开始核对文档范围"],
    ],
  },
  {
    id: "t3",
    title: "确认适用版本与项目范围",
    bot: "qa",
    status: "等待输入",
    project: "项目手册",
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
    title: "交付项目交接摘要",
    bot: "dr",
    status: "已完成",
    project: "文档交接",
    risk: "R0",
    goal: "从示例文档整理交接摘要。",
    acceptance: "摘要保留原项目和文档版本。",
    timeline: [
      ["08:40", "开始整理示例文档"],
      ["09:05", "提交合成交接摘要"],
    ],
  },
];
export const events = [
  {
    time: "10:08",
    title: "更新验收材料的观察记录",
    bot: "di",
    type: "观察证据",
    href: "tasks/t1",
  },
  {
    time: "09:48",
    title: "等待补充适用版本",
    bot: "qa",
    type: "等待输入",
    href: "tasks/t3",
  },
  {
    time: "09:32",
    title: "提交文档复核经验候选",
    bot: "dr",
    type: "经验卡片",
    href: "knowledge/k1",
  },
  {
    time: "09:05",
    title: "完成项目交接摘要",
    bot: "dr",
    type: "交付成果",
    href: "tasks/t4",
  },
];
export const cards = [
  {
    id: "k1",
    title: "核对交接文档版本",
    summary:
      "对照交付申请和交接文档，核对项目、适用版本与引用。",
    state: "待验证",
    version: "v0.2",
    bot: "dr",
    scope: "文档交接 · 交接文档",
    kind: "文档复核",
    icon: GitBranch,
    color: "jade",
    steps: [
      "记录请求中的项目、适用版本和引用。",
      "对照交付申请和文档清单，标记差异。",
      "比对清单与实际交付，附上核对记录。",
    ],
    limit: "缺少原始文档版本时登记证据缺口。",
    source: "DEMO-EV-02 · 交付申请与版本清单",
    changed: "v0.2 增加引用核对。",
  },
  {
    id: "k2",
    title: "区分验收结论与待验证项",
    summary:
      "引用实际验收记录，为待验证项记录复查条件。",
    state: "候选",
    version: "v0.1",
    bot: "di",
    scope: "文档交接 · 材料验收",
    kind: "证据判断",
    icon: Fingerprint,
    color: "blue",
    steps: [
      "记录验收材料及版本。",
      "标记已通过和待验证项。",
      "补充证据与验证条件。",
    ],
    limit: "缺少复验材料时登记证据缺口。",
    source: "DEMO-EV-03 · 合成验收摘要",
    changed: "v0.1 首次提交待验证。",
  },
  {
    id: "k3",
    title: "登记项目知识缺口",
    summary:
      "没有已确认记录时，保存问题与查询范围，向提问者说明未知并请求必要的上下文。",
    state: "候选",
    version: "v0.1",
    bot: "qa",
    scope: "项目手册 · 已确认问答",
    kind: "问答流程",
    icon: Workflow,
    color: "violet",
    steps: [
      "确认项目与版本。",
      "在授权范围检索已确认记录。",
      "未命中时登记缺口并请求上下文。",
    ],
    limit: "项目范围需要先确认。",
    source: "DEMO-EV-04 · 项目检索记录",
    changed: "v0.1 首次提交待验证。",
  },
];
export function href(page: string) {
  return "#/" + page;
}
export function botFor(id: string) {
  return bots.find((b) => b.id === id) ?? bots[0];
}
