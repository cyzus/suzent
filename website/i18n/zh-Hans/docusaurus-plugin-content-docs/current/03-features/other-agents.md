---
sidebar_position: 7.6
title: 在其他 agent 中使用 Suzent
description: 让电脑上的 Claude Code、Codex、Cursor 等 AI 应用使用你的 Suzent 记忆和过去的对话，并通过 Suzent 通知你，权限由你决定。
---

# 在其他 agent 中使用 Suzent

Suzent 知道你是谁、你喜欢什么、上次什么办法管用，也记得你们聊过什么。你用的其他 AI 应用
也可以用上这些，这样在 Claude Code、Codex 或 Cursor 里就不用再把自己重新介绍一遍。长任务
跑完时，它们还可以通过 Suzent 通知你。

你的数据始终由你掌控。其他应用只和同一台电脑上运行的 Suzent 通信，文件仍然只由 Suzent
保管，每个应用能做什么也由你决定。需要注意：应用读到的内容会发给它自己使用的 AI 模型。

## 连接应用

先确保 Suzent 正在运行，然后把它作为 MCP 服务器加到应用里。

**Claude Code**

```bash
claude mcp add suzent -- suzent mcp serve
```

**Codex**

```bash
codex mcp add suzent -- suzent mcp serve
```

**Gemini CLI**

```bash
gemini mcp add suzent suzent mcp serve
```

**Cursor、Claude Desktop、Windsurf 等** 把 MCP 服务器写在 JSON 配置文件里：Cursor 是
`~/.cursor/mcp.json`，Claude Desktop 是 **设置 → 开发者 → 编辑配置** 打开的那个文件。加上这段：

```json
{
  "mcpServers": {
    "suzent": { "command": "suzent", "args": ["mcp", "serve"] }
  }
}
```

**其他支持 MCP 的应用**：添加一个本地（stdio）服务器，命令填 `suzent`，参数填 `mcp serve`。

这些示例在 **设置 → 外部智能体 → 其他 agent（MCP）** 里也有，每条都可以一键复制。

## 决定应用能做什么

在 **设置 → 外部智能体 → 其他 agent（MCP）** 里逐项打开或关闭。这些开关对所有连接的应用都生效。

| 开关 | 应用能用的工具 | 默认 |
|---|---|---|
| 搜索你的记忆 | `memory_search` 按意思搜索记忆；`memory_profile` 读取你是谁、你的偏好和关键事实。 | 开 |
| 保存记忆 | `memory_remember` 新增一条记忆。 | 关 |
| 搜索过去的对话 | `chat_search` 查找你和 Suzent 之前的对话；`chat_read` 读取其中一段。 | 关 |
| 给你发通知 | `notify_user` 发一条 Suzent 通知，比如"测试通过了"。 | 关 |

关闭的功能，应用会收到"不允许"的提示，然后继续做别的。

**保存的记忆** 会标明是哪个应用写的，比如 `claude-code`，你随时能把它和你亲口告诉 Suzent
的内容区分开。Suzent 会像其他记忆一样把它整理进你的笔记，两者冲突时以你直接告诉 Suzent 的为准。
应用只能新增，不能修改或删除已有的记忆。要更正记忆，请直接告诉 Suzent。

**通知** 和 Suzent 自己的通知一样显示，带着应用的名字，并保存在收件箱里。它不会让 Suzent
开始做任何事。

## 教应用什么时候用 Suzent

这些工具装好就能用，但装一个 skill 可以告诉应用什么时候该查、什么时候该存、什么时候该通知你。
给 Claude Code 安装：

```bash
suzent mcp skill --dir ~/.claude/skills
```

Codex 用 `--dir ~/.codex/skills`。不带 `--dir` 运行 `suzent mcp skill` 会直接打印 skill 内容，
你可以把它粘贴到应用存放说明的地方。

## 其他连接方式

- 想在 Zed 这类编辑器里直接把 Suzent 当作 agent 用，见同一设置页里的 **编辑器连接**（`suzent acp`）。
- 想让 Suzent 替你驱动 Claude Code 或 Codex，在 **设置 → 外部智能体** 里添加它们。

## 常见问题

**提示 "Cannot connect to Suzent server"**：先启动 Suzent，打开应用或运行 `suzent start`。

**提示 "Suzent has not allowed this for other agents"**：在 **设置 → 外部智能体 → 其他 agent（MCP）**
里打开对应的开关。

**应用提示找不到 `suzent`**：应用看不到 `suzent` 命令，请改用完整路径。在终端里运行
`which suzent`（macOS 和 Linux）或 `where suzent`（Windows）可以查到。

其他电脑上的应用暂时还不能连接，这个服务器只和同一台电脑上的 Suzent 通信。
