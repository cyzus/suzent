---
sidebar_position: 2
title: 快速开始
description: 安装 Suzent、连接模型，几分钟内发出第一条消息。
---

import Tabs from '@theme/Tabs';
import TabItem from '@theme/TabItem';

# 快速开始

几分钟内启动 Suzent。

---

## 1. 安装

### 从 Microsoft Store 安装（Windows，推荐）

<a href="https://apps.microsoft.com/detail/9MZQ1HHXHVZT?mode=full"><img src="https://get.microsoft.com/images/zh-cn%20dark.svg" alt="从 Microsoft 获取" width="200" /></a>

在 Store 中点击 **获取**，然后从开始菜单打开 Suzent。Python、Git 等依赖都已内置，无需另外安装。接着直接进行[第 3 步](#3-添加模型提供商)。

Store 版与安装程序版的区别：

- **通过 Microsoft Store 更新。** Store 版中 `suzent update`、`suzent upgrade` 和 `suzent repair` 已停用。
- **数据仍保存在 `~/.suzent`**（对话、记忆、设置、API 密钥），与安装程序版相同；卸载应用不会删除这些数据。
- **开机启动**（设置 → 后台服务）使用 Windows 的启动应用设置，也可以在 Windows 设置 → 应用 → 启动 中关闭。
- **可以与安装程序版同时安装。** Microsoft Store 版和独立桌面安装程序都是同一个内置运行环境的 Electron 应用，共用 `~/.suzent` 和 `25314` 端口。同时运行不同版本会导致版本或端口冲突（而源码目录会启动独立的后端）。打开其中一个之前，请先退出另一个（包括它的后台服务），并且只在其中一个里开启开机启动。

### 使用桌面安装包

从[下载页](/downloads)或[首页](/#download)下载适合你电脑的桌面安装包。Python 及运行环境都已打包在应用内，无需额外安装 Git、Python 或其他依赖。

- **Windows（x64）：** 运行下载的 `Suzent-Setup-*.exe`。它以当前用户身份安装，无需管理员权限（默认路径为 `%LOCALAPPDATA%\Programs\Suzent`），会自动创建开始菜单和桌面快捷方式，并将 `suzent` 命令加入 `PATH`。
- **macOS（Apple Silicon，M1+）：** 打开下载的 `.dmg`，将 **SUZENT** 拖入“应用程序”文件夹，再从“应用程序”中打开。首次启动时，应用还会把 `suzent` 命令安装到 `~/.local/bin`。（Intel Mac 暂不提供桌面安装包，请使用下方[终端命令](#使用终端)从源码安装。）
- **Linux（x86_64）：** 提供便携版 `.AppImage` 与 Debian/Ubuntu 的 `.deb` 安装包（`.deb` 安装包和 `setup.sh` 会安装 `suzent` 命令行工具，而单独的 `.AppImage` 不会）：
  - **AppImage：** 赋予可执行权限后直接运行：

    ```bash
    chmod +x ./Suzent-*.AppImage
    ./Suzent-*.AppImage
    ```

  - **Debian / Ubuntu（`.deb`）：** 使用 `apt` 安装：

    ```bash
    sudo apt install ./Suzent-*.deb
    ```

安装完成后，从应用菜单打开 **Suzent**（或直接运行 AppImage），然后继续[第 3 步](#3-添加模型提供商)。桌面应用会自动保持更新，数据保存在 `~/.suzent`。

### 使用终端

<Tabs groupId="os">
<TabItem value="windows" label="Windows" default>

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/cyzus/suzent/main/scripts/setup.ps1 | iex"
```

</TabItem>
<TabItem value="mac-linux" label="Mac / Linux">

```bash
curl -fsSL https://raw.githubusercontent.com/cyzus/suzent/main/scripts/setup.sh | bash
```

</TabItem>
</Tabs>

这条命令会下载和桌面安装程序相同的应用，全程无需操作：

- **Windows：** 装到 `%LOCALAPPDATA%\Programs\Suzent`，并创建开始菜单和桌面快捷方式。想换目录，先设置 `$env:SUZENT_APP_DIR`。
- **Mac：** 装到“应用程序”（主“应用程序”文件夹不可写时，装到个人目录下的“应用程序”）。
- **有桌面的 Linux：** Debian 和 Ubuntu 上安装 `.deb` 包（会要求输入密码），其他发行版在 `~/.local/share/suzent/app` 放一份便携版，并加入应用菜单。
- **没有显示器的 Linux 服务器：** 同样是便携版。运行 `suzent serve` 启动后端，或运行 `suzent web` 在浏览器里使用。

便携版和 app 一样会自动更新：在后台下载，没人使用 Suzent 时安装。想马上更新，运行 `suzent update`。

之后应用会自己保持更新。无论用哪种方式安装，数据都在 `~/.suzent`。

应用暂不支持的电脑（Intel Mac、ARM Linux），或发行版里没有安装包时，命令会改为从源码安装。这需要 [Git](https://git-scm.com/downloads)，Python、uv 等依赖会自动安装。

**开发者：** 加上 `--source` 可以得到能直接开发的 git 源码目录（`curl … | bash -s -- --source`，PowerShell 则先设置 `$env:SUZENT_INSTALL="source"`）。已有的源码安装会继续按源码方式更新。

### 在中国大陆安装

安装脚本会根据当前网络自动选择下载源：连不上 Google、但能连上国内镜像时，`setup.sh` 和 `setup.ps1` 会直接从 Cloudflare R2 镜像（`https://dl.suzent.com/desktop`）下载桌面安装包，不需要手动开启。如果镜像上暂时没有对应平台的桌面安装包，会自动回退到通过国内镜像从源码安装（Suzent 代码从 Gitee 镜像获取，以及 Python、依赖包、Playwright 浏览器和 uv）。加上 `--package`（或设置 `SUZENT_INSTALL=package`）可改为直接从 GitHub 下载桌面应用而不回退到源码；加上 `--source`（或设置 `SUZENT_INSTALL=source`）可直接从源码安装。

如果 `raw.githubusercontent.com` 打不开，可以从 jsDelivr 获取同一个脚本：

<Tabs groupId="os">
<TabItem value="windows" label="Windows" default>

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://cdn.jsdelivr.net/gh/cyzus/suzent@main/scripts/setup.ps1 | iex"
```

</TabItem>
<TabItem value="mac-linux" label="Mac / Linux">

```bash
curl -fsSL https://cdn.jsdelivr.net/gh/cyzus/suzent@main/scripts/setup.sh | bash
```

</TabItem>
</Tabs>

想强制开启或关闭镜像，在运行前设置 `SUZENT_CHINA_MIRROR=1` 或 `SUZENT_CHINA_MIRROR=0`。如果访问 GitHub 本身也很慢，可把 `SUZENT_REPO_URL` 或 `SUZENT_RELEASE_BASE_URL` 设为你信任的镜像地址。

---

## 2. 启动

从开始菜单、“应用程序”文件夹或应用启动器打开 **Suzent**，或在终端运行：

```bash
suzent start
```

此命令会启动后端并打开桌面界面。（如果使用 Linux AppImage，直接运行 `.AppImage` 文件即可。）

---

## 3. 添加模型提供商

新安装、还没有配置任何模型提供商时，聊天界面会打开设置向导。之后也可以在 **设置 → 关于** 里打开 **设置向导**。独立的 `/setup` 页面会在你配置智能体时隐藏应用侧边栏：

1. **连接 AI 服务。** Suzent 会按你所在的地方推荐四个服务（在中国大陆网络下，国内服务排在前面）。**更多服务** 列出其余服务；**手动配置** 打开完整的提供商列表，适合自定义地址或一次设置多个服务。选一个服务，按链接去创建 API 密钥，粘贴后点 **连接**。Suzent 会保存密钥、列出这个服务的模型，并发一条很短的测试消息，所以密钥不对、余额不足或网络不通都会在这里用大白话说明，而不是等到第一次对话才出错。ChatGPT 用你的订阅登录，不需要密钥；Ollama 这类在本机运行的服务会要你填地址。这个服务推荐的模型会成为默认模型，起标题、整理记忆这类后台小事也会交给合适的模型，已有的分配不会被改动。之后可以在 **设置 → 模型角色** 里调整。
2. **创建身份**（仅桌面应用）。输入你的名字，然后抄下只显示一次的 24 个恢复词。[身份](../03-features/identity.md)不需要云端账号就能把你的电脑和手机连在一起。点 **以后再说** 可以跳过，之后随时在 **设置 → 身份** 里创建。

**已经有 Suzent 身份？** 连接服务之前，在第一步顶部点 **使用已有身份**，从另一台电脑加入，或者用恢复词、安全密钥恢复。如果两台电脑都有完全控制权限并且能互相访问，API 密钥会自动传过来，Suzent 直接用它们连接。你也可以选择放在同步文件夹里的记忆库。

想自己添加提供商，或之后再加一个，进入 **设置 → 提供商**。以下是最常用的三个提供商：

<Tabs groupId="provider">
<TabItem value="openai" label="OpenAI" default>

**获取密钥：** [platform.openai.com/api-keys](https://platform.openai.com/api-keys) → 创建新密钥（以 `sk-...` 开头）

在设置的 **添加提供商** 里找到 **OpenAI** 并打开它的卡片。在 **API 密钥** 标签页粘贴密钥，点击 **保存**。然后点击 **测试连接**，它的模型就会出现在聊天的模型选择器里。改动会自动保存。

</TabItem>
<TabItem value="anthropic" label="Anthropic">

**获取密钥：** [console.anthropic.com/settings/keys](https://console.anthropic.com/settings/keys) → 创建密钥（以 `sk-ant-...` 开头）

在设置的 **添加提供商** 里找到 **Anthropic** 并打开它的卡片。在 **API 密钥** 标签页粘贴密钥，点击 **保存**。然后点击 **测试连接**，它的模型就会出现在聊天的模型选择器里。改动会自动保存。

</TabItem>
<TabItem value="gemini" label="Google Gemini">

**获取密钥（有免费额度）：** [aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey) → 创建 API 密钥（以 `AIza...` 开头）

在设置的 **添加提供商** 里找到 **Google Gemini** 并打开它的卡片。在 **API 密钥** 标签页粘贴密钥，点击 **保存**。然后点击 **测试连接**，它的模型就会出现在聊天的模型选择器里。改动会自动保存。

</TabItem>
</Tabs>

使用 DeepSeek、通义千问、Kimi、GLM、各家编程套餐、OpenRouter、Ollama、ChatGPT 订阅或其他提供商？请查看[模型与提供商](../04-models/README.md)。

---

## 4. 开始对话

在聊天窗口的模型选择器中选择一个模型，发送第一条消息即可。

**就这样。** 记忆系统、工具和自动化功能开箱即用。可以试着让它记住一件关于你的事，或者让它调研一个话题并把摘要写进文件。

---

<a id="troubleshooting"></a>

## 故障排查

**"找不到命令：suzent"** ——安装后重启终端以刷新 `PATH`。若仍无效，查看安装脚本输出，按提示手动添加脚本目录到 PATH。

**"系统健康检查失败"**

```bash
suzent doctor
```

**启动时端口冲突** —— 如果端口已被占用，`suzent start` 会停止并告诉你是哪个进程占用了它。通常是另一个正在运行的 Suzent：运行 `suzent stop`，或用 `suzent start --port <端口>` 换一个端口启动。

**更新** —— 桌面安装包会自动更新（也可以在 **设置 → 关于** 手动检查）；源码安装使用 `suzent update`。详见[更新 Suzent](./updating.md)。

更多问题见[常见问题与故障排查](../07-reference/faq.md)。

---

## 后续步骤

- [和智能体一起工作](../02-using/conversations.md)：交代任务、中途纠正、某一轮出错时怎么办
- [按你的需要设置](../02-using/make-it-yours.md)：接下来值得设置的东西
- [桌面、手机和浏览器](./platforms.md)：从手机或另一台电脑使用你的智能体
- [模型与提供商](../04-models/README.md)：添加更多模型，并决定每项工作用哪个模型
- [记忆](../03-features/memory/README.md)：智能体记住了什么，以及如何修改
- [工具](../03-features/tools/README.md)：智能体能做的所有事
- [聊天应用](../05-chat-apps/README.md)：通过 Telegram、Slack 等与它对话
- [自动化](../03-features/automation.md)：安排定时任务和定期检查
