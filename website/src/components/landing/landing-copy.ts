import type { Locale } from "@/lib/locales";
import type { PlateName } from "./plate-scenes";

export interface WorkspaceScreen {
  id: string;
  index: string;
  title: string;
  description: string;
  href: string;
  linkLabel: string;
  kind: "recording" | "mobile-bridge";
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
  plate: PlateName;
  plateAlt: string;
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
  meta: "THE REAL APP · DESKTOP & MOBILE",
  mobileBridge: {
    desktopLabel: "SUZENT DESKTOP",
    protocolLabel: "E2EE · QR PAIRED",
    protocolSub: "Your devices only",
    phoneTabs: [
      {
        id: "home",
        label: "Home",
        srcLight: "/img/landing/preview-mobile-home-light.webp",
        srcDark: "/img/landing/preview-mobile-home-dark.webp",
        alt: "The Suzent phone app's chat list, with Regent on top and the chats waiting for an answer first",
      },
      {
        id: "chat",
        label: "Approve",
        srcLight: "/img/landing/preview-mobile-chat-light.webp",
        srcDark: "/img/landing/preview-mobile-chat-dark.webp",
        alt: "The Suzent phone app asking before it moves 14 receipts on the computer, with Reject and Allow once buttons",
      },
      {
        id: "regent",
        label: "Regent",
        srcLight: "/img/landing/preview-mobile-regent-light.webp",
        srcDark: "/img/landing/preview-mobile-regent-dark.webp",
        alt: "Regent on the phone, listing a pull request to review and a flight check-in",
      },
    ],
  },
  screens: [
    {
      id: "session",
      index: "01",
      title: "Session",
      description:
        "Watch the work, not a spinner. Every tool call opens up, and the task list stays pinned above the composer until the last step is done.",
      href: "/docs/features/tools",
      linkLabel: "Tools docs",
      kind: "recording",
      imageAlt:
        "A Suzent session fixing a time zone bug, with a live four-step task list pinned above the message box",
    },
    {
      id: "canvas",
      index: "02",
      title: "Canvas",
      description:
        "Some answers are better as a page. Suzent puts pictures, charts, and forms right in its reply, and you answer by clicking.",
      href: "/docs/features/tools/interaction",
      linkLabel: "Canvas docs",
      kind: "recording",
      imageAlt:
        "Three travel plans in the chat as picture cards, each with a price and a button to choose it",
    },
    {
      id: "regent",
      index: "03",
      title: "Regent",
      description:
        "One calm thread watches every project and brings back only the decisions waiting on you. Answer once, and it carries your word to each session.",
      href: "/docs/using/regent",
      linkLabel: "Regent docs",
      kind: "recording",
      imageAlt:
        "Regent sending one reply on to three sessions, with running work listed on the left",
    },
    {
      id: "inbox",
      index: "04",
      title: "Inbox",
      description:
        "Webhooks, new mail, and scheduled runs land in one place. Rules send each to the right project, where the work starts by itself.",
      href: "/docs/features/mailbox",
      linkLabel: "Mailbox docs",
      kind: "recording",
      imageAlt:
        "The Mailbox with a failed test run routed straight to the Weather app project",
    },
    {
      id: "memory",
      index: "05",
      title: "Memory",
      description:
        "What Suzent learns becomes linked notes in a folder you choose. Read them, edit them, or open them in Obsidian.",
      href: "/docs/features/memory",
      linkLabel: "Memory docs",
      kind: "recording",
      imageAlt:
        "A memory note about a trip to Kyoto, opened from the notes folder in Suzent",
    },
    {
      id: "identity",
      index: "06",
      title: "Identity",
      description:
        "No account to sign up for. Your identity is a key you hold, and each of your devices orbits it with the control you grant.",
      href: "/docs/features/identity",
      linkLabel: "Identity docs",
      kind: "recording",
      imageAlt:
        "The Identity page, a star chart with four devices in orbit around one key",
    },
    {
      id: "mobile",
      index: "07",
      title: "Mobile",
      description:
        "Scan a code to pair the iOS or Android app. Work started at your desk goes with you, and so do the questions that need an answer.",
      href: "/docs/features/mobile",
      linkLabel: "Mobile docs",
      kind: "mobile-bridge",
      imageAlt:
        "Suzent on a computer and a phone, with a hand passing the cube from one to the other",
    },
  ],
};

const PREVIEW_ZH: ProductPreviewCopy = {
  eyebrow: "产品实景",
  heading: "运行在本机的完整工作台",
  meta: "真实界面 · 桌面端与移动端",
  mobileBridge: {
    desktopLabel: "SUZENT 桌面端",
    protocolLabel: "端到端加密 · 扫码配对",
    protocolSub: "只在你的设备之间",
    phoneTabs: [
      {
        id: "home",
        label: "会话主页",
        srcLight: "/img/landing/preview-mobile-home-light.webp",
        srcDark: "/img/landing/preview-mobile-home-dark.webp",
        alt: "Suzent 手机端的会话列表，顶部是 Regent，等你回复的会话排在最前",
      },
      {
        id: "chat",
        label: "批准",
        srcLight: "/img/landing/preview-mobile-chat-light.webp",
        srcDark: "/img/landing/preview-mobile-chat-dark.webp",
        alt: "Suzent 手机端在移动电脑上的 14 张收据前征求同意，下方是拒绝和允许一次两个按钮",
      },
      {
        id: "regent",
        label: "Regent",
        srcLight: "/img/landing/preview-mobile-regent-light.webp",
        srcDark: "/img/landing/preview-mobile-regent-dark.webp",
        alt: "手机上的 Regent，列出待评审的 PR 和航班值机提醒",
      },
    ],
  },
  screens: [
    {
      id: "session",
      index: "01",
      title: "会话",
      description:
        "过程全程可见。每次工具调用都能展开，任务清单一直停在输入框上方，直到最后一步做完。",
      href: "/docs/features/tools",
      linkLabel: "查看工具文档",
      kind: "recording",
      imageAlt: "Suzent 会话正在修复一个时区问题，输入框上方有四步任务清单",
    },
    {
      id: "canvas",
      index: "02",
      title: "画布",
      description:
        "有些回答更适合做成页面。Suzent 把图片、图表和表单直接放进回复里，你点一下就能作答。",
      href: "/docs/features/tools/interaction",
      linkLabel: "查看画布文档",
      kind: "recording",
      imageAlt: "对话里用三张配图卡片对比旅行方案，每张都有价格和选择按钮",
    },
    {
      id: "regent",
      index: "03",
      title: "Regent",
      description:
        "一条安静的主对话看着所有项目，只把等你决定的事带回来。你答一次，它替你转达到每个会话。",
      href: "/docs/using/regent",
      linkLabel: "了解 Regent",
      kind: "recording",
      imageAlt: "Regent 把一句回复分别转给三个会话，左侧列出正在进行的工作",
    },
    {
      id: "inbox",
      index: "04",
      title: "收件箱",
      description:
        "Webhook、新邮件和定时任务都送到同一处，按规则分给对应的项目，工作随即自动开始。",
      href: "/docs/features/mailbox",
      linkLabel: "查看收件箱文档",
      kind: "recording",
      imageAlt: "收件箱把一次失败的测试直接分给了 Weather app 项目",
    },
    {
      id: "memory",
      index: "05",
      title: "记忆",
      description:
        "Suzent 学到的东西会写成互相链接的笔记，存在你选的文件夹里。可以直接读、直接改，也能用 Obsidian 打开。",
      href: "/docs/features/memory",
      linkLabel: "了解记忆",
      kind: "recording",
      imageAlt: "在 Suzent 里打开的一篇京都旅行笔记，左侧是笔记文件夹",
    },
    {
      id: "identity",
      index: "06",
      title: "身份",
      description:
        "不用注册账号。身份是你自己持有的一把密钥，每台设备围着它运行，权限由你决定。",
      href: "/docs/features/identity",
      linkLabel: "了解身份",
      kind: "recording",
      imageAlt: "身份页的星图，四台设备围绕同一把密钥运行",
    },
    {
      id: "mobile",
      index: "07",
      title: "移动端",
      description:
        "扫码就能配对 iOS 或 Android 应用。在电脑上开始的工作随身带着走，需要你回答的问题也会跟过来。",
      href: "/docs/features/mobile",
      linkLabel: "查看移动端文档",
      kind: "mobile-bridge",
      imageAlt: "电脑和手机上的 Suzent，一只手把方块从一边递到另一边",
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
      plate: "regent",
      plateAlt:
        "Engraved open palm holding the Suzent cube while project blocks orbit it and drop in one at a time",
    },
    {
      id: "memory",
      eyebrow: "#2 MEMORY",
      title: "Memory You Own",
      description:
        "Daily archives, failure lessons, and an Obsidian-ready notebook stay as plain Markdown on disk—indexed locally for recall across sessions.",
      href: "/docs/features/memory",
      plate: "memory",
      plateAlt:
        "Engraved hand drawing one page out of a stack while the Suzent cube looks on from the top",
    },
    {
      id: "workbench",
      eyebrow: "#3 WORKBENCH",
      title: "Browser, Canvas & Code",
      description:
        "Act inside your signed-in Chrome tabs, render interactive forms and charts inline, or isolate runs in Docker sandboxes and git worktrees.",
      href: "/docs/features/tools",
      plate: "workbench",
      plateAlt:
        "Engraved finger tapping a floating app window beside the Suzent cube",
    },
    {
      id: "governance",
      eyebrow: "#4 GOVERNANCE",
      title: "Under Your Law",
      description:
        "Approve actions manually, let a second reviewer model vet risky calls, lock sensitive tools off completely, and roll back any turn.",
      href: "/docs/features/tools/human-in-the-loop",
      plate: "governance",
      plateAlt:
        "Engraved raised hand stopping the Suzent cube, then letting it pass",
    },
    {
      id: "models",
      eyebrow: "#5 MODELS",
      title: "Any Engine, Any Role",
      description:
        "Connect 26+ cloud providers or local runtimes and assign separate models to chat, memory, vision, and review—extendable via Skills and MCP.",
      href: "/docs/models",
      plate: "models",
      plateAlt:
        "Engraved finger turning a carousel of shapes around the Suzent cube, which stays put",
    },
    {
      id: "surfaces",
      eyebrow: "#6 EVERYWHERE",
      title: "Lives Everywhere",
      description:
        "Desktop, web, iOS, Android, paired machines, and Telegram, Slack, Discord, Feishu, or WeChat—one memory, allowlisted access, local keys.",
      href: "/docs/features/mobile",
      plate: "everywhere",
      plateAlt:
        "Engraved globe spinning on a fingertip with the Suzent cube riding on top",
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
      plate: "regent",
      plateAlt:
        "版画风格：张开的手掌托着 Suzent 方块，环绕的项目小方块逐个落入",
    },
    {
      id: "memory",
      eyebrow: "#2 记忆",
      title: "留在文件里的记忆",
      description:
        "每日归档、经验教训与 Obsidian 笔记本全存为本机 Markdown，经本地混合索引跨会话持续成长。",
      href: "/docs/features/memory",
      plate: "memory",
      plateAlt: "版画风格：一只手从纸页堆中抽出一页，Suzent 方块在顶上看着",
    },
    {
      id: "workbench",
      eyebrow: "#3 工作台",
      title: "浏览器、画布与代码",
      description:
        "直接操作已登录 Chrome，在对话内渲染表单与图表，或用沙盒与 worktree 独立运行代码。",
      href: "/docs/features/tools",
      plate: "workbench",
      plateAlt: "版画风格：手指轻点悬浮的应用窗口，Suzent 方块在一旁抬头看",
    },
    {
      id: "governance",
      eyebrow: "#4 边界",
      title: "克制而严密的授权",
      description:
        "支持逐次确认、独立安全模型审查高风险调用、彻底封禁敏感工具，并在任意回合一键回滚文件。",
      href: "/docs/features/tools/human-in-the-loop",
      plate: "governance",
      plateAlt: "版画风格：竖起的手掌拦下 Suzent 方块，随后放行",
    },
    {
      id: "models",
      eyebrow: "#5 模型",
      title: "任意模型，各司其职",
      description:
        "接入 26+ 云端或本地算力，为对话、记忆、视觉与审查各配模型，并按需扩展技能与 MCP。",
      href: "/docs/models",
      plate: "models",
      plateAlt:
        "版画风格：手指拨动一圈不同形状的引擎，中间的 Suzent 方块始终不动",
    },
    {
      id: "surfaces",
      eyebrow: "#6 全端",
      title: "全端同源，随处触达",
      description:
        "桌面、网页、手机、多机节点与 Telegram、Slack、飞书、微信共用同一记忆，密钥留本地。",
      href: "/docs/features/mobile",
      plate: "everywhere",
      plateAlt: "版画风格：地球在指尖上旋转，Suzent 方块站在顶端",
    },
  ],
};

export function getProductPreviewCopy(locale: Locale): ProductPreviewCopy {
  return locale === "zh-Hans" ? PREVIEW_ZH : PREVIEW_EN;
}

export function getLandingShowcaseCopy(locale: Locale): LandingShowcaseCopy {
  return locale === "zh-Hans" ? ZH : EN;
}
