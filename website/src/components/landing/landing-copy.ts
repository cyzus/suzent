import type { Locale } from "@/lib/locales";

export interface WorkspaceScreen {
  id: string;
  index: string;
  title: string;
  description: string;
  href: string;
  linkLabel: string;
  kind: "video" | "mobile-bridge";
  imageLight: string;
  imageDark: string;
  videoLight?: string;
  videoDark?: string;
  imageAlt: string;
}

export interface MobileBridgeCopy {
  desktopLabel: string;
  protocolLabel: string;
  protocolSub: string;
  phoneTabs: {
    id: "home" | "chat" | "regent";
    label: string;
    srcLight: string;
    srcDark: string;
    alt: string;
  }[];
}

export interface ProductPreviewCopy {
  eyebrow: string;
  heading: string;
  meta: string;
  mobileBridge: MobileBridgeCopy;
  screens: WorkspaceScreen[];
}

export interface EditorialFeature {
  id: string;
  eyebrow: string;
  title: string;
  description: string;
  href: string;
  imageLight: string;
  imageDark: string;
  imageAlt: string;
}

export interface LandingShowcaseCopy {
  eyebrow: string;
  heading: string;
  docsLabel: string;
  docsHref: string;
  features: EditorialFeature[];
}

const PREVIEW_EN: ProductPreviewCopy = {
  eyebrow: "INSIDE SUZENT",
  heading: "Built for real work on your machine.",
  meta: "DESKTOP & MOBILE · LIVE WORKSPACE",
  mobileBridge: {
    desktopLabel: "SUZENT DESKTOP",
    protocolLabel: "E2EE · QR PAIRED",
    protocolSub: "Direct relay · Zero cloud DB",
    phoneTabs: [
      {
        id: "home",
        label: "Home",
        srcLight: "/img/landing/preview-mobile-home-light.webp",
        srcDark: "/img/landing/preview-mobile-home-dark.webp",
        alt: "Suzent native mobile app home screen with Regent alerts and recent conversations",
      },
      {
        id: "chat",
        label: "Catch-up",
        srcLight: "/img/landing/preview-mobile-chat-light.webp",
        srcDark: "/img/landing/preview-mobile-chat-dark.webp",
        alt: "Suzent native mobile app project catch-up with collapsible tool steps and summary table",
      },
      {
        id: "regent",
        label: "Regent",
        srcLight: "/img/landing/preview-mobile-regent-light.webp",
        srcDark: "/img/landing/preview-mobile-regent-dark.webp",
        alt: "Suzent native mobile app Regent attention alerts",
      },
    ],
  },
  screens: [
    {
      id: "session",
      index: "01",
      title: "Session",
      description:
        "Inspectable tool calls, live diffs, task boards, and workspace files side by side inside every project chat.",
      href: "/docs/features/tools",
      linkLabel: "Tools docs",
      kind: "video",
      imageLight: "/img/landing/preview-session-light.webp",
      imageDark: "/img/landing/preview-session-dark.webp",
      videoLight: "/img/landing/preview-session-light.mp4",
      videoDark: "/img/landing/preview-session-dark.mp4",
      imageAlt:
        "Suzent project conversation showing collapsible tool calls, verified test output, and live right-hand tasks and files panels",
    },
    {
      id: "regent",
      index: "02",
      title: "Regent",
      description:
        "One calm thread watches every project and brings back only the decisions and blockers waiting on you.",
      href: "/docs/using/regent",
      linkLabel: "Regent docs",
      kind: "video",
      imageLight: "/img/landing/preview-regent-light.webp",
      imageDark: "/img/landing/preview-regent-dark.webp",
      videoLight: "/img/landing/preview-regent-light.mp4",
      videoDark: "/img/landing/preview-regent-dark.mp4",
      imageAlt:
        "Suzent Regent workspace showing the waiting-on-you sidebar and morning briefing conversation",
    },
    {
      id: "inbox",
      index: "03",
      title: "Inbox",
      description:
        "Email, webhooks, and scheduled triggers arrive in one triage inbox and auto-route to the right project.",
      href: "/docs/features/automation",
      linkLabel: "Automation docs",
      kind: "video",
      imageLight: "/img/landing/preview-inbox-light.webp",
      imageDark: "/img/landing/preview-inbox-dark.webp",
      videoLight: "/img/landing/preview-inbox-light.mp4",
      videoDark: "/img/landing/preview-inbox-dark.mp4",
      imageAlt:
        "Suzent Mailbox view displaying incoming GitHub, Sentry, Stripe, and flight alerts routed to projects",
    },
    {
      id: "memory",
      index: "04",
      title: "Memory",
      description:
        "Core blocks, daily logs, and archival facts stay inspectable as plain Markdown files on your disk.",
      href: "/docs/features/memory",
      linkLabel: "Memory docs",
      kind: "video",
      imageLight: "/img/landing/preview-memory-light.webp",
      imageDark: "/img/landing/preview-memory-dark.webp",
      videoLight: "/img/landing/preview-memory-light.mp4",
      videoDark: "/img/landing/preview-memory-dark.mp4",
      imageAlt:
        "Suzent Memory dashboard showing recall statistics, core Markdown blocks, weekly diff, and daily logs",
    },
    {
      id: "mobile",
      index: "05",
      title: "Mobile",
      description:
        "Native iOS and Android apps pair with your desktop via QR code for live catch-ups, Regent alerts, and remote approvals.",
      href: "/docs/features/mobile",
      linkLabel: "Mobile docs",
      kind: "mobile-bridge",
      imageLight: "/img/landing/preview-regent-light.webp",
      imageDark: "/img/landing/preview-regent-dark.webp",
      imageAlt:
        "Suzent desktop paired with the native iOS app over an encrypted bridge",
    },
  ],
};

const PREVIEW_ZH: ProductPreviewCopy = {
  eyebrow: "产品实景",
  heading: "运行在本机的完整工作台",
  meta: "桌面端与移动端 · 实时工作台",
  mobileBridge: {
    desktopLabel: "SUZENT 桌面端",
    protocolLabel: "端到端加密 · 扫码直连",
    protocolSub: "本地常驻 · 零云端存储",
    phoneTabs: [
      {
        id: "home",
        label: "会话主页",
        srcLight: "/img/landing/preview-mobile-home-light.webp",
        srcDark: "/img/landing/preview-mobile-home-dark.webp",
        alt: "Suzent 原生移动端会话主页与 Regent 守望入口",
      },
      {
        id: "chat",
        label: "进展汇总",
        srcLight: "/img/landing/preview-mobile-chat-light.webp",
        srcDark: "/img/landing/preview-mobile-chat-dark.webp",
        alt: "Suzent 原生移动端项目进展汇总表与工具步骤",
      },
      {
        id: "regent",
        label: "Regent",
        srcLight: "/img/landing/preview-mobile-regent-light.webp",
        srcDark: "/img/landing/preview-mobile-regent-dark.webp",
        alt: "Suzent 原生移动端 Regent 提醒视图",
      },
    ],
  },
  screens: [
    {
      id: "session",
      index: "01",
      title: "Session 会话",
      description:
        "每个项目会话内实时展开工具调用、测试输出、右侧任务看板与本机文件树，每一步清晰可查。",
      href: "/docs/features/tools",
      linkLabel: "查看工具文档",
      kind: "video",
      imageLight: "/img/landing/preview-session-light.webp",
      imageDark: "/img/landing/preview-session-dark.webp",
      videoLight: "/img/landing/preview-session-light.mp4",
      videoDark: "/img/landing/preview-session-dark.mp4",
      imageAlt: "Suzent 普通项目会话界面：可展开工具调用、测试输出与右侧任务/文件工作台",
    },
    {
      id: "regent",
      index: "02",
      title: "Regent 统筹",
      description:
        "一条安静的主对话看护全部项目，过滤过程噪音，只把需要你拍板的决策与阻塞项带回。",
      href: "/docs/using/regent",
      linkLabel: "了解 Regent",
      kind: "video",
      imageLight: "/img/landing/preview-regent-light.webp",
      imageDark: "/img/landing/preview-regent-dark.webp",
      videoLight: "/img/landing/preview-regent-light.mp4",
      videoDark: "/img/landing/preview-regent-dark.mp4",
      imageAlt: "Suzent Regent 桌面界面：左侧待办守望栏与中间晨间决策汇总对话",
    },
    {
      id: "inbox",
      index: "03",
      title: "Inbox 收件箱",
      description:
        "邮件、Webhook 与定时触发汇聚在同一收件箱，按规则自动分流到对应项目会话。",
      href: "/docs/features/automation",
      linkLabel: "查看自动化文档",
      kind: "video",
      imageLight: "/img/landing/preview-inbox-light.webp",
      imageDark: "/img/landing/preview-inbox-dark.webp",
      videoLight: "/img/landing/preview-inbox-light.mp4",
      videoDark: "/img/landing/preview-inbox-dark.mp4",
      imageAlt: "Suzent Mailbox 收件箱界面：GitHub、Sentry、账单邮件与定时摘要自动分流到项目",
    },
    {
      id: "memory",
      index: "04",
      title: "Memory 记忆",
      description:
        "核心记忆块、每日日志与归档事实全部留存在本机 Markdown 文件中，可视化检索与编辑。",
      href: "/docs/features/memory",
      linkLabel: "了解记忆架构",
      kind: "video",
      imageLight: "/img/landing/preview-memory-light.webp",
      imageDark: "/img/landing/preview-memory-dark.webp",
      videoLight: "/img/landing/preview-memory-light.mp4",
      videoDark: "/img/landing/preview-memory-dark.mp4",
      imageAlt: "Suzent Memory 视图：记忆统计分布、本周变更展开与本机每日 Markdown 日志",
    },
    {
      id: "mobile",
      index: "05",
      title: "Mobile 移动端",
      description:
        "原生 iOS 与 Android 客户端扫码直连桌面端，随时同步项目进展、接收提醒并远程审批。",
      href: "/docs/features/mobile",
      linkLabel: "查看移动端文档",
      kind: "mobile-bridge",
      imageLight: "/img/landing/preview-regent-light.webp",
      imageDark: "/img/landing/preview-regent-dark.webp",
      imageAlt: "Suzent 桌面端与原生 iOS 客户端通过加密通道实时同步",
    },
  ],
};

const EN: LandingShowcaseCopy = {
  eyebrow: "CAPABILITIES",
  heading: "Six pillars, one local agent.",
  docsLabel: "Read documentation",
  docsHref: "/docs/getting-started/intro",
  features: [
    {
      id: "regent",
      eyebrow: "#1 REGENT",
      title: "One Front Door",
      description:
        "One calm thread orchestrates isolated project sessions, recurring schedules, and ACP coding agents—bringing back only what needs your call.",
      href: "/docs/using/regent",
      imageLight: "/img/landing/feature-regent-light.webp",
      imageDark: "/img/landing/feature-regent-dark.webp",
      imageAlt:
        "Monochrome stipple architectural monolith gathering orbital filaments into a single vertical beam",
    },
    {
      id: "memory",
      eyebrow: "#2 MEMORY",
      title: "Memory You Own",
      description:
        "Daily archives, failure lessons, and an Obsidian-ready notebook stay as plain Markdown on disk—indexed locally for recall across sessions.",
      href: "/docs/features/memory",
      imageLight: "/img/landing/feature-memory-light.webp",
      imageDark: "/img/landing/feature-memory-dark.webp",
      imageAlt:
        "Monochrome stipple stack of translucent stone folios crystallizing from fine particles into orderly layers",
    },
    {
      id: "workbench",
      eyebrow: "#3 WORKBENCH",
      title: "Browser, Canvas & Code",
      description:
        "Act inside your signed-in Chrome tabs, render interactive forms and charts inline, or isolate runs in Docker sandboxes and git worktrees.",
      href: "/docs/features/tools",
      imageLight: "/img/landing/feature-workbench-light.webp",
      imageDark: "/img/landing/feature-workbench-dark.webp",
      imageAlt:
        "Monochrome stipple precision aperture lens and drafting geometry branching cleanly into parallel paths",
    },
    {
      id: "governance",
      eyebrow: "#4 GOVERNANCE",
      title: "Under Your Law",
      description:
        "Approve actions manually, let a second reviewer model vet risky calls, lock sensitive tools off completely, and roll back any turn.",
      href: "/docs/features/tools/human-in-the-loop",
      imageLight: "/img/landing/feature-governance-light.webp",
      imageDark: "/img/landing/feature-governance-dark.webp",
      imageAlt:
        "Monochrome stipple sculptural balance beam resting in quiet equilibrium atop a geometric fulcrum",
    },
    {
      id: "models",
      eyebrow: "#5 MODELS",
      title: "Any Engine, Any Role",
      description:
        "Connect 26+ cloud providers or local runtimes and assign separate models to chat, memory, vision, and review—extendable via Skills and MCP.",
      href: "/docs/models",
      imageLight: "/img/landing/feature-models-light.webp",
      imageDark: "/img/landing/feature-models-dark.webp",
      imageAlt:
        "Monochrome stipple faceted prism refracting one beam into three serene parallel rays",
    },
    {
      id: "surfaces",
      eyebrow: "#6 EVERYWHERE",
      title: "Lives Everywhere",
      description:
        "Desktop, web, iOS, Android, paired machines, and Telegram, Slack, Discord, Feishu, or WeChat—one memory, allowlisted access, local keys.",
      href: "/docs/features/mobile",
      imageLight: "/img/landing/feature-everywhere-light.webp",
      imageDark: "/img/landing/feature-everywhere-dark.webp",
      imageAlt:
        "Monochrome stipple sphere rising above concentric halftone ripples and orbiting satellites",
    },
  ],
};

const ZH: LandingShowcaseCopy = {
  eyebrow: "核心能力",
  heading: "六大能力，归于一体",
  docsLabel: "浏览完整文档",
  docsHref: "/docs/getting-started/intro",
  features: [
    {
      id: "regent",
      eyebrow: "#1 统筹",
      title: "一个入口，看护全局",
      description:
        "一条安静的主对话统筹各项目会话、定时巡检与 ACP 编程代理，只把需要你拍板的决策带回。",
      href: "/docs/using/regent",
      imageLight: "/img/landing/feature-regent-light.webp",
      imageDark: "/img/landing/feature-regent-dark.webp",
      imageAlt: "黑白点刻几何立方体将多条轨道信号汇聚为一道向上的光束",
    },
    {
      id: "memory",
      eyebrow: "#2 记忆",
      title: "留在文件里的记忆",
      description:
        "每日归档、经验教训与 Obsidian 笔记本全存为本机 Markdown，经本地混合索引跨会话持续成长。",
      href: "/docs/features/memory",
      imageLight: "/img/landing/feature-memory-light.webp",
      imageDark: "/img/landing/feature-memory-dark.webp",
      imageAlt: "黑白点刻层叠石板与书页从细密粒子沉淀为有序地层",
    },
    {
      id: "workbench",
      eyebrow: "#3 工作台",
      title: "浏览器、画布与代码",
      description:
        "直接操作已登录 Chrome，在对话内渲染表单与图表，或用沙盒与 worktree 独立运行代码。",
      href: "/docs/features/tools",
      imageLight: "/img/landing/feature-workbench-light.webp",
      imageDark: "/img/landing/feature-workbench-dark.webp",
      imageAlt: "黑白点刻精密光圈透镜与建筑制图网格延伸出两条平行光路",
    },
    {
      id: "governance",
      eyebrow: "#4 边界",
      title: "克制而严密的授权",
      description:
        "支持逐次确认、独立安全模型审查高风险调用、彻底封禁敏感工具，并在任意回合一键回滚文件。",
      href: "/docs/features/tools/human-in-the-loop",
      imageLight: "/img/landing/feature-governance-light.webp",
      imageDark: "/img/landing/feature-governance-dark.webp",
      imageAlt: "黑白点刻极简雕塑天平在几何支点上保持沉静平衡",
    },
    {
      id: "models",
      eyebrow: "#5 模型",
      title: "任意模型，各司其职",
      description:
        "接入 26+ 云端或本地算力，为对话、记忆、视觉与审查各配模型，并按需扩展技能与 MCP。",
      href: "/docs/models",
      imageLight: "/img/landing/feature-models-light.webp",
      imageDark: "/img/landing/feature-models-dark.webp",
      imageAlt: "黑白点刻几何棱镜将一道光线平静折射为三束平行光柱",
    },
    {
      id: "surfaces",
      eyebrow: "#6 全端",
      title: "全端同源，随处触达",
      description:
        "桌面、网页、手机、多机节点与 Telegram、Slack、飞书、微信共用同一记忆，密钥留本地。",
      href: "/docs/features/mobile",
      imageLight: "/img/landing/feature-everywhere-light.webp",
      imageDark: "/img/landing/feature-everywhere-dark.webp",
      imageAlt: "黑白点刻球体升起于同心半调波纹与环绕卫星之上",
    },
  ],
};

export function getProductPreviewCopy(locale: Locale): ProductPreviewCopy {
  return locale === "zh-Hans" ? PREVIEW_ZH : PREVIEW_EN;
}

export function getLandingShowcaseCopy(locale: Locale): LandingShowcaseCopy {
  return locale === "zh-Hans" ? ZH : EN;
}
