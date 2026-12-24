---
sidebar_position: 2
title: Quickstart
description: Install Suzent, connect a model, and send your first message in a few minutes.
---

import Tabs from '@theme/Tabs';
import TabItem from '@theme/TabItem';

# Quickstart

Get Suzent running in a few minutes.

---

## 1. Install

### From the Microsoft Store (Windows, recommended)

<a href="https://apps.microsoft.com/detail/9MZQ1HHXHVZT?mode=full"><img src="https://get.microsoft.com/images/en-us%20dark.svg" alt="Get it from Microsoft" width="200" /></a>

Click **Get** in the Store, then open Suzent from the Start menu. Python, Git and everything else are bundled, so there is nothing else to install. Then continue with [step 3](#3-add-your-model-provider).

How the Store build differs from the installer:

- **Updates come from the Microsoft Store.** `suzent update`, `suzent upgrade` and `suzent repair` are turned off in the Store build.
- **Your data stays in `~/.suzent`** (chats, memory, settings, API keys), the same folder the installer uses, so uninstalling the app does not delete it.
- **Start at login** (**Settings → Background Service**) uses Windows' startup-app setting. You can also switch it off in Windows **Settings → Apps → Startup**.
- **Side by side with the installer version.** Both the Microsoft Store build and the standalone desktop installer are the same bundled Electron app sharing `~/.suzent` and port `25314`. Running different versions side by side causes a version or port conflict (whereas a source checkout starts a separate backend). Quit one, including its background service, before opening the other, and turn on start at login in only one of them.

### Use the desktop installer

Download the desktop package for your platform from the [downloads page](/downloads) or the [landing page](/#download). Python and the rest of the runtime are bundled inside the app—no Git, Python, or separate dependency setup is required.

- **Windows (x64):** run the downloaded `Suzent-Setup-*.exe`. It installs per-user without an administrator prompt (default `%LOCALAPPDATA%\Programs\Suzent`), creates Start menu and desktop shortcuts, and adds the `suzent` command to your `PATH`.
- **macOS (Apple Silicon, M1+):** open the downloaded `.dmg`, drag **SUZENT** to **Applications**, and open it from Applications. On first launch the app also installs the `suzent` command into `~/.local/bin`. (Intel Macs are not covered by the desktop package—use the [terminal command](#use-the-terminal) below to install from source.)
- **Linux (x86_64):** choose either the portable `.AppImage` or the Debian/Ubuntu `.deb` package (the `.deb` package and `setup.sh` install the `suzent` CLI command, while a standalone `.AppImage` does not):
  - **AppImage:** make the file executable and launch it:

    ```bash
    chmod +x ./Suzent-*.AppImage
    ./Suzent-*.AppImage
    ```

  - **Debian / Ubuntu (`.deb`):** install it with `apt`:

    ```bash
    sudo apt install ./Suzent-*.deb
    ```

Once installed, open **Suzent** from your applications menu (or launch the AppImage directly) and continue with [step 3](#3-add-your-model-provider). The desktop app updates itself automatically; your data stays in `~/.suzent`.

### Use the terminal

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

The command downloads the same app as the desktop installer and installs it without asking anything:

- **Windows:** into `%LOCALAPPDATA%\Programs\Suzent`, with Start menu and desktop shortcuts. Set `$env:SUZENT_APP_DIR` first to pick another folder.
- **Mac:** into Applications (or the Applications folder in your home folder when the main one is not writable).
- **Linux with a desktop:** the `.deb` package on Debian and Ubuntu (it asks for your password), otherwise a portable copy in `~/.local/share/suzent/app` with an app menu entry.
- **Linux server with no display:** the same portable copy. Run `suzent serve` for the backend, or `suzent web` to use Suzent from a browser.

The portable copy updates itself like the app: in the background, installing while nobody is using Suzent. Run `suzent update` to update right away.

After that the app keeps itself up to date. Your data stays in `~/.suzent`, whichever way you installed.

On a computer the app does not cover yet (an Intel Mac, ARM Linux), or when a release has no installer, the command installs from source instead. That needs [Git](https://git-scm.com/downloads), and installs Python, uv and the other dependencies for you.

**Developers:** add `--source` to get a git checkout you can work on (`curl … | bash -s -- --source`, or `$env:SUZENT_INSTALL="source"` before the PowerShell command). An existing source install keeps updating as one.

### Installing from mainland China

Setup picks mirrors from the network it runs on: when Google is unreachable but mainland mirrors answer, `setup.sh` and `setup.ps1` download the desktop installer directly from the Cloudflare R2 mirror (`https://dl.suzent.com/desktop`). There is nothing to turn on. If a desktop package is unavailable there, setup falls back to installing from source via mainland mirrors (Suzent from its Gitee mirror, plus Python, Python packages, the Playwright browser, and uv). Add `--package` (or set `SUZENT_INSTALL=package`) to download the desktop app from GitHub instead of falling back to source, or `--source` (`SUZENT_INSTALL=source`) to install from source directly.

If `raw.githubusercontent.com` does not load, fetch the same script from jsDelivr:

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

Set `SUZENT_CHINA_MIRROR=1` or `SUZENT_CHINA_MIRROR=0` before running setup to force mirror mode on or off. If GitHub itself is slow, set `SUZENT_REPO_URL` or `SUZENT_RELEASE_BASE_URL` to a mirror you trust.

---

## 2. Launch

Open **Suzent** from your Start menu, Applications folder, or app launcher—or start it from a terminal:

```bash
suzent start
```

This starts the backend and opens the desktop interface. (If you use the Linux AppImage, run the `.AppImage` file directly.)

---

## 3. Add Your Model Provider

On a new installation with no configured model provider, the chat screen opens a setup
flow. You can also open **Setup guide** from **Settings → About**. The standalone
`/setup` page hides the application sidebars while you configure your agent:

1. **Connect an AI service.** Suzent recommends four services for where you are (China
   services first on a mainland China network). **More services** lists the rest, and
   **Set up manually** opens the full provider list for custom addresses or several
   services at once. Pick one, follow the link to create an API key, paste it, and
   select **Connect**. Suzent saves the key, lists the service's models and sends one
   very short test message, so a wrong key, an empty balance or a blocked network shows
   up here with a plain explanation instead of in your first chat. ChatGPT signs in with
   your subscription instead of a key; services that run on your computer, such as
   Ollama, ask for an address. The service's recommended model becomes your default, and
   background jobs such as chat titles and memory get suitable models; existing
   assignments are kept. Change them later in **Settings → Model Roles**.
2. **Create your identity** (desktop app only). Enter your name, then write down the
   24-word recovery phrase, which
   is shown only once. Your [identity](../03-features/identity.md) links your computers
   and phones without a cloud account. Select **Later** to skip this and create it any
   time in **Settings → Identity**.

**Already have a Suzent identity?** Before connecting a service, select **Use my identity**
at the top of the first step to join from another computer, or restore with your recovery phrase or a
security key. If both computers have full control and can reach each other, your API keys
arrive on their own and Suzent connects with them. You can also choose a memory vault
kept in a synced folder there.

To add a provider yourself, or another one later, open **Settings → Providers**. The most common starting points:

<Tabs groupId="provider">
<TabItem value="openai" label="OpenAI" default>

**Get your key:** [platform.openai.com/api-keys](https://platform.openai.com/api-keys) → Create new secret key (starts with `sk-...`)

In Settings, find **OpenAI** under **Add a provider** and open its card. On the **API keys** tab, paste your key and click **Save**. Then click **Test connection**; its models show up in the chat's model selector. Changes save on their own.

</TabItem>
<TabItem value="anthropic" label="Anthropic">

**Get your key:** [console.anthropic.com/settings/keys](https://console.anthropic.com/settings/keys) → Create Key (starts with `sk-ant-...`)

In Settings, find **Anthropic** under **Add a provider** and open its card. On the **API keys** tab, paste your key and click **Save**. Then click **Test connection**; its models show up in the chat's model selector. Changes save on their own.

</TabItem>
<TabItem value="gemini" label="Google Gemini">

**Get your key (free tier available):** [aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey) → Create API Key (starts with `AIza...`)

In Settings, find **Google Gemini** under **Add a provider** and open its card. On the **API keys** tab, paste your key and click **Save**. Then click **Test connection**; its models show up in the chat's model selector. Changes save on their own.

</TabItem>
</Tabs>

Using DeepSeek, Qwen, Kimi, GLM, a coding plan, OpenRouter, Ollama, your ChatGPT subscription, or another provider? See [Models & Providers](../04-models/README.md).

---

## 4. Start Chatting

Pick a model from the model selector in the chat window and send your first message.

**That's it.** Your agent has memory, tools, and automation ready out of the box.
Try asking it to remember something about you, or to research a topic and
write a short summary to a file.

---

## Troubleshooting

**"Command not found: suzent"** — Restart your terminal after installation. If it still fails, check the setup script output for how to manually add the scripts folder to your PATH.

**"System Health Check Failed"**

```bash
suzent doctor
```

**Port conflict on startup** — `suzent start` stops if the port is already in use and tells you which process holds it. Usually that's another copy of Suzent: run `suzent stop`, or start on another port with `suzent start --port <port>`.

**Updating** — Desktop app installs update themselves automatically (or from **Settings → About**); source installs use `suzent update`. See [Updating Suzent](./updating.md).

More answers are in [FAQ & troubleshooting](../07-reference/faq.md).

---

## Next Steps

- [Working with your agent](../02-using/conversations.md): hand it tasks, steer it, and retry what went wrong
- [Making it yours](../02-using/make-it-yours.md): what to set up next
- [Desktop, phone, and browser](./platforms.md): reach your agent from your phone or another computer
- [Models & Providers](../04-models/README.md): add more models and choose which one does what
- [Memory](../03-features/memory/README.md): what your agent remembers and how to edit it
- [Tools](../03-features/tools/README.md): everything your agent can do
- [Chat apps](../05-chat-apps/README.md): talk to it from Telegram, Slack, and more
- [Automation](../03-features/automation.md): schedule tasks and check-ins
