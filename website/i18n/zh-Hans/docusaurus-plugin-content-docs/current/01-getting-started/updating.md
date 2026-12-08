---
sidebar_position: 4
title: 更新
description: 如何更新 Suzent、修复快捷方式，以及跨版本升级已有安装时需要注意什么。
---

# 更新 Suzent

:::note 从 Microsoft Store 安装？
Store 版和其他 Store 应用一样，由 Microsoft Store 自动负责更新。Store 版中应用内更新以及 `suzent update`、`suzent upgrade`、`suzent repair` 均已停用。更新不会影响 `~/.suzent` 中的数据。
:::

Suzent 的更新方式取决于你的安装方式：

- **桌面安装包（桌面安装包或默认终端安装）：** 通过应用内置更新器自动更新，不使用 `suzent update`。
- **源码安装或旧版安装程序：** 通过终端运行 `suzent update` 更新。

无论使用哪种安装与更新方式，数据都会保留在 `~/.suzent`。

## 桌面应用（内置自动更新）

独立桌面安装包——Windows（`Suzent-Setup-*.exe`）、macOS Apple Silicon（`.dmg`）以及 Linux（`.AppImage` / `.deb`）——把桌面外壳与运行环境打包在一起，通过应用内置的更新器整体更新：

1. 应用启动后不久以及每隔 6 小时，会自动检查 GitHub Releases 是否有新版本；连不上 GitHub Releases 时，会自动回退到 `https://dl.suzent.com/desktop` 镜像。
2. 发现新版本后，会在你正常使用时于后台静默下载。
3. 下次退出应用时会自动安装更新；你也可以点击标题栏的更新图标，或在 **设置 → 关于** 中立即重启更新。

要关闭自动更新，可以在 **设置 → 关于** 中取消勾选 **自动更新**，或在环境变量中设置 `SUZENT_AUTO_UPDATE=0`。如需自定义回退更新镜像地址（或设为 `off` 完全禁用镜像回退），可设置 `SUZENT_UPDATE_MIRROR` 或将值写入 `~/.suzent/desktop/update-mirror`。

- **为什么不能用 `suzent update`：** 桌面安装包内置完整运行环境、按整体升级，因此 `suzent update`、`suzent upgrade` 和 `suzent repair` 会拒绝运行，并提示你使用 **设置 → 关于** 或前往[下载页](/downloads)获取最新安装包。
- **便携版或无桌面 Linux 服务器：** 如果是通过 `setup.sh` 安装在无界面服务器上的便携版，重新运行一次终端安装命令即可更新。

## 源码安装与旧版安装程序（`suzent update`）

如果你是**从源码安装**（`setup.sh --source`、`SUZENT_INSTALL=source`，或在 Intel Mac、ARM Linux 等暂无桌面包的平台上安装），或仍在使用旧版 Suzent 安装程序（现在的桌面应用之前的那一个），请在终端运行：

```bash
suzent update
```

- **源码仓库安装：** `suzent update` 会更新代码与依赖环境（运行 `suzent update --dev` 可跟随 `origin/main` 开发分支）。
- **旧版安装程序：** `suzent update` 会把 Suzent 和它的桌面应用一起更新，失败时自动回滚；如果更新途中断电或被强制中断，运行 `suzent repair`。它的后台自动更新可通过 `suzent auto-update off`（或 `on`、`status`）以及 `SUZENT_AUTO_UPDATE=0` 控制。
- **迁移到新版桌面应用：** 如果你当前在受支持平台上使用源码安装或旧版安装程序，可以运行 `suzent migrate-to-desktop`。它会自动停止正在运行的 Suzent 进程，安装 Electron 桌面应用，并迁移你的后台服务和快捷方式，同时保留 `~/.suzent` 中的所有对话、记忆和设置。（你也可以直接从[下载页](/downloads)下载安装包。）

每个版本的具体改动见[更新日志](https://github.com/cyzus/suzent/blob/main/CHANGELOG.md)。

## 修复应用快捷方式（源码 / 旧版安装）

对于源码安装和旧版安装程序，可以使用 `suzent shortcuts` 创建或修复应用菜单和桌面快捷方式：

```bash
suzent shortcuts                    # 修复
suzent shortcuts --desktop          # 同时添加桌面快捷方式
suzent shortcuts --no-menu          # 移除菜单入口
suzent shortcuts --remove           # 移除 Suzent 创建的所有快捷方式
```

你的选择会在之后的更新中被记住。新版桌面安装包会直接管理开始菜单、“应用程序”或 `.deb` 菜单入口。

## 从旧版本升级

全新安装无需关注这一部分。如果你在升级已有的安装，请找到你当前的版本，阅读之后每个版本的说明。

### v0.10.0 之前：记忆升级

0.10.0 版本改变了记忆的存储和整理方式。大部分工作会自动完成，但有几点值得了解。

**第一次运行会更慢，并消耗更多向量嵌入调用。** Suzent 会重建一次记忆搜索索引，重新读取所有每日日志和笔记本页面。如果你的向量嵌入按次计费，预计会有一笔与记忆总量成正比的一次性开销。

**删除旧的笔记本文件夹前先检查。** 如果你把笔记本移到了自己的文件夹（例如一个 Obsidian 知识库），`~/.suzent/notebook` 下的默认笔记本文件夹里可能仍有真实页面，它们是在某次找不到你的知识库时写入的。这个文件夹看起来像是空的残留物，删除前请先和你真正的知识库对比。

**很早的记忆可能只存在于搜索索引中。** 如果你在记忆改为 Markdown 存储之前就在用 Suzent，有些记忆在别处没有副本，请不要删除它们。在关闭 Suzent 的情况下，从 Suzent 文件夹运行下面的命令，查看有多少条，并把它们复制到每日日志中：

```bash
python scripts/retire_legacy_rows.py            # 只报告
python scripts/retire_legacy_rows.py --export   # 保存到每日日志
```

**已有的 `MEMORY.md` 不会被覆盖。** `MEMORY.md` 现在是一份指向笔记本页面的简短链接地图（见 [MEMORY.md 是一张地图](../03-features/memory/README.md#memorymd-is-a-map)），Suzent 不再重写它。要转换旧文件，运行 `suzent memory cleanup`：它会把建议的地图和其他修改写在记忆旁边供你查看，在你应用之前不会改动任何内容。

**前几次记忆整理之后笔记本会出现大量改动。** Suzent 会为已有页面添加复查日期和确认计数。如果你的笔记本在 Git 或同步文件夹中，这些改动是正常的。本地记忆库的版本历史保存在记忆库外的 `~/.suzent/notebook.git` 中，因此云同步文件夹（如 OneDrive、iCloud 或 Dropbox）不会被 Git 元数据损坏。

**搜索结果的排序可能会变化。** 经常被确认的事实和你亲手写下的内容排名更高，过时的内容排名更低。没有任何内容会被删除。

**重复的事实不再写入每日日志。** 只是重复已有记录的事实会被计数，而不是再写一遍。计数保存在笔记本的 `.state/devices/<这台电脑>/confirmations.jsonl` 中。
