---
sidebar_position: 10
title: Mobile app
description: Use your agent from your phone with the Suzent app for Android and iOS, what it can do, and how to pair and unpair it.
---

# Mobile app

The Suzent app for Android and iOS is a remote control for the agent on your
computer. Your memory, files, and keys stay on that computer: the phone only
shows your conversations and sends your messages, under permissions you choose
for each phone.

:::note
Some desktop features aren't in the mobile app yet (see [Limits](#limits)).
:::

## Get the app

| | Requirement | Where to get it |
|---|---|---|
| **Android** | Android 8 or later | Install from [Google Play](https://play.google.com/store/apps/details?id=com.suzent.mobile). Where Google Play isn't available, download the [latest APK](https://suzent.com/download/android/) instead; earlier versions are on [GitHub Releases](https://github.com/cyzus/suzent/releases) under `mobile-v...`. |
| **iPhone and iPad** | iOS 17 or later | Install from the [App Store](https://suzent.com/download/ios/). To try upcoming features early, join the [TestFlight beta](https://testflight.apple.com/join/gjcSRyZj). |

The app's [privacy policy](https://suzent.com/mobile-privacy) is also linked
from the connection screen and from **Settings → About**.

## Try it without a computer

Tap **Try offline demo** at the bottom of the app's connection screen to look
around with sample data. On a paired phone it's under **Settings → About**. You
don't need a computer, an API key, or an internet connection: you can send
messages, try a trip-planning example, approve or reject a pretend tool request,
attach files, and organize chats.

Replies are scripted and nothing reaches an AI model; the pinned **Welcome to
Suzent** conversation explains this. Attachments stay on the phone. **Reset demo** in Settings restores the
examples, and **Exit demo** takes you back to the connection screen. An existing
pairing is kept while you're in the demo.

## Talk with Suzent

In a conversation, leave the message box empty and tap the waveform button to
start a voice conversation. Allow microphone access when prompted. The input
area shows the same animated cube as desktop, together with call status and live
captions. The cube responds to your microphone and to Suzent listening, thinking,
and speaking. Tap the hang-up button to end the call.
During a call, the action stays **Hang up** (or **Cancel** while connecting).
Outside a call, typing a message or attaching a file switches the waveform button
to **Send**, and a running agent task shows **Stop**. A progress indicator
replaces the action while a message is being processed. If voice needs setup or
additional permissions, tapping its button explains what to change.

The agent knows when you write from the phone app, so it can send files into the
chat instead of pointing to paths on your computer. If you continue the same
conversation on the computer, it is told that too. This doesn't apply to
conversations run by an external coding agent.

If your phone is in a different time zone from your computer, the agent is told
so, and gives times in the phone's zone.

### Share your location

Ask something that depends on where you are, such as "find a cafe near me", and
the agent can ask your phone for its location. The app shows why. Tap **Share
once** to send it, or **Not now** to carry on without it. Nothing is read before
you tap, and every request asks again. The first time, your phone also asks
whether Suzent may use your location; allow it while using the app.

- **How exact it is.** Usually about 1 km. For something like directions the
  agent can ask for your exact position, and the question says so.
- **Where it goes.** The location becomes part of the conversation, so it is
  kept on your computer and sent to the AI model you use. Memory isn't given the
  shared position, but it can still learn from what is written in the
  conversation, such as a place name in a reply.
- **When it works.** The Suzent app must be open on the phone and connected to
  that computer. You can ask from the computer too, and answer on the phone
  within 90 seconds. Regent can't ask for a location. Depending on your
  [permission mode](./tools/human-in-the-loop.md), you may also approve the
  command the agent uses to reach the phone.

While the app is open, the phone is listed under **Settings → Devices → Screens
and accessories** on the computer.

### Redirect or queue while the agent works

You don't have to wait for a reply to finish. Type while the agent is working and
the **Stop** button gives way to two buttons:

- **Redirect** (yellow arrow) interrupts the agent and continues the same turn
  with your new message, like pressing Enter mid-reply on desktop. What the agent
  had written so far stays in the conversation.
- **Queue** (clock) holds the message until the current reply ends, then sends it
  as the next message, like Cmd/Ctrl+Enter on desktop.

Queued messages appear above the message box. Tap **Redirect now** on one to send
it straight away, or the ✕ to drop it. Queued messages go out in order while the
conversation is open, and they are kept only on the phone until then. If one
can't be sent, it returns to the message box so nothing you typed is lost.
Redirect needs both **Send messages** and **Stop responses**; with only **Send
messages**, or with attachments alone, you can still queue. Redirect sends text
only, so any attachments stay in the message box.

Use a desktop version that supports mobile voice and configure a realtime voice
model in **Settings → Voice & audio** on the desktop first. Your phone needs both **Send
messages** and **Stop responses** permissions, because voice can start and cancel
agent tasks. Starting a call in a new conversation also requires **Create
conversations**. Voice is unavailable in the offline demo.

Calls end when you leave the conversation, switch desktops, or put the app in
the background. Ending a call does not stop an agent task that voice already
started; use **Stop** if you also want to cancel that task.

## Pair your phone

1. **Make your computer reachable.** Open **Settings → Mesh → Network access**,
   turn it on, and restart Suzent. See
   [Make this computer reachable](./nodes.md#step-1-make-this-computer-reachable).
2. **Choose what the phone may do.** Open **Settings → Devices → Mobile access**
   and expand **Phone permissions**. Pick one of these; **Full control** is
   selected for you:

   | Choice | Lets the phone |
   |---|---|
   | **Full control** | Do everything you can do in a chat on the computer: read and organize every conversation, chat with the agent, and answer its approval requests. Best for your own phone. |
   | **Chat only** | Read every conversation and chat with the agent, but not answer approval requests or rename, move, or delete chats. |
   | **Read only** | See every conversation without sending anything. |
   | **Custom** | Choose each permission yourself, and pick which conversations the phone can read. |

   With **Custom**, the permissions are:

   | Permission | Lets the phone |
   |---|---|
   | **Read all conversations, including future ones** | See every chat. Untick it to pick chats one by one under **Conversations this phone can read**. |
   | **Create conversations** | Start new chats, and branch a conversation. |
   | **Manage conversations (pin, rename, move, delete)** | Organize chats, and, together with **Send messages**, edit and resend or retry a reply. |
   | **Send messages** | Write to the agent, which can then use its tools under the chat's usual [permission mode](./tools/human-in-the-loop.md). |
   | **Stop responses** | Stop a reply in progress. |
   | **Approve tool requests** | Answer the agent's approval requests. |

   Whatever you pick, the agent's tools still follow each chat's permission
   mode, and you can change or revoke the phone's access at any time.

3. **Check the address.** Under **Connection settings**, **Backend address
   reachable from your phone** is filled in for your home network. Connections on your home network are
   encrypted automatically; you don't need a certificate.
4. **Click Pair a phone.** In the app, tap **Scan desktop QR code** (or
   **Paste an invitation instead** after **Copy invitation** on the
   computer), then tap **Request pairing**.
5. **Allow it on the computer.** Once the phone scans, the QR code disappears
   and the computer shows which phone scanned it. Click **Allow** if it's
   yours, or **Deny** if it isn't. The phone shows **Waiting for desktop
   approval** until you do. You can still change **Phone permissions**
   before you allow it.

The QR code works once and expires after a few minutes; click **New QR code**
for another. Scanning it alone gives a phone nothing until you allow it on the
computer. If the QR code is already gone when you go to scan it, another device
got there first: click **Deny** and make a new one.

### Pair more than one computer

You can pair the same phone with several computers, for example your laptop
and a home server. Open **Settings**, tap the computer at the top, and tap
**Pair another desktop**, then scan or paste that computer's invitation as
above. Pairing a computer the phone already knows replaces its old entry
instead of adding a second one.

The phone is connected to one computer at a time. Its name appears under the
**SUZENT** title, and **Chats** and **Inbox** (including scheduled tasks in its
**⋯** menu) show that computer's conversations, events, and scheduled
tasks. To switch, tap that name in **Chats** and pick another computer; the same
list also pairs a new one. You can switch from **Me** (or **Settings** on a
tablet) too, by tapping your identity at the top (or the computer under
**Connection** if you haven't set one up). If the other computer can't be
reached, you stay where you are.
Swipe left on a computer in that list to forget it on the phone.

Each computer keeps its own permissions for the phone. Everything on the
**This desktop** page (**Permissions**, **Enable foreground Node**,
**Pair again**, and **Forget this desktop**) applies to the computer you're
connected to.

### Using it away from home

The phone talks to your computer directly; there's no Suzent cloud in between.
On your home Wi-Fi that just works. To use it elsewhere, put both devices on
[Tailscale](https://tailscale.com/), go through a [relay you deploy
yourself](#through-your-own-relay), or give Suzent a public HTTPS address of
your own. Your computer has to be on and running Suzent; the
[background service](./automation.md#keep-suzent-running-in-the-background)
keeps it running after you quit the desktop app.

### Through your own relay

A relay lets the phone reach your computer from any network without a VPN or
port forwarding. Your computer connects out to the relay and keeps that
connection open; the phone sends its requests to the relay, which passes them
down. Suzent has no hosted relay: you run
[suzent-relay](https://github.com/cyzus/suzent-relay) yourself, for free on
Cloudflare Workers or with Docker on any server. Its README walks through each
option, and [Your own relay](./relay.md) covers how it works.

Everything between the phone and your computer is end-to-end encrypted using
post-quantum hybrid encryption (`suzent-e2e/2`, combining elliptic-curve key
exchange with **ML-KEM-768**). The QR code carries your computer's key, and the
phone checks it before sending anything, so the relay only passes on data it
can't read or change.

1. Deploy suzent-relay and note its `https://` address. Setting a
   registration key is recommended, so only your Suzent can use the relay.
2. On your computer, open **Settings → Devices → Relay**, enter the **Relay
   address** and **Registration key**, and save. The status changes to
   **Connected**.
3. Pair the phone by scanning a new QR code. The code now includes the relay.

The phone always tries your computer's direct addresses first and only uses
the relay when none of them answers. A phone paired before you set up the relay
learns about it the next time it connects to your computer directly.

If your computer's address changes, for example on another Wi-Fi, the phone
picks up the new one the next time it connects, even through the relay. When both
are on the same network it then switches to the direct connection by itself.

**Reset relay addresses** issues new relay addresses. Use it if another Suzent
took over the address, or to cut off phones and webhook callers that have the
old one; pair the phone again afterwards. The same relay also gives
[webhook tasks](./automation.md) an address on the internet.

## What you can do on the phone

- **Find a chat.** On a phone, the icons at the bottom open **Chats**,
  **Inbox**, **Files**, and **Me** (where the settings live; scheduled tasks
  are in the Inbox's **⋯** menu). **Chats** opens on your conversations, with
  a search icon at the top, **SUZENT Regent** first in the list, and a round
  **New conversation** button at the bottom right. Switch between **Recent** and **Projects** (tap
  one to open it). **Recent** starts with your pinned chats, marked with a pin,
  then follows Regent's board on the computer: **Waiting on you** lists project
  chats that need an answer, an approval or your next step, with how many of
  their tasks are done. A chat stopped on a question or an approval shows as a
  card with **Answer** or **Review**, which opens it. Then come **Running**, the
  rest of your chats newest first (each chat appears only once, with a line of
  its last message), and **Resolved** folded at the very end. Branches and
  helper chats sit under the chat they came from, as on the computer. Swipe a board chat left to mark it
  resolved, or a resolved one right to reopen it (long-press works too); a chat
  that asked a question or wants approval has to be answered first. **Load
  more** brings in older chats. The app remembers which list you last used. Tap
  the search icon to open a search page that looks through the titles of every
  chat the phone may read, not only the ones already loaded. Going back from a
  chat you opened there returns to the results, and **Cancel** returns to
  **Chats**. On a tablet, the lists sit in a sidebar on the left, with
  **Settings** and the yellow **New conversation** icon in its header and search
  below them. On an iPad, the sidebar button next to **Settings** hides it so a
  chat can use the full width.
- **Check your Inbox.** Open **Inbox** (on iPad, the Inbox button above the
  sidebar; on an Android tablet, switch the sidebar from Chats to Inbox) to read
  webhooks, notifications, and messages from agents and your other devices,
  grouped into threads. See [Mailbox on your phone](./mailbox.md#on-your-phone).
- **Talk to the agent.** Send messages, watch replies stream in with their
  sources and an activity summary you can expand for each tool's details, and
  stop a reply, or redirect or queue a follow-up while it works. Long-press a message to copy or share it, edit and resend your
  last message, retry a reply, or branch a conversation. Edit and retry need
  **Full control** (or the manage permission under **Custom**).
- **Talk to Regent.** If the phone may read all conversations, you can talk to
  [Suzent Regent](../02-using/regent.md) as on the computer, see when it's
  working or needs you, and open the conversations it handed work to. You
  can't attach files, edit, retry, or branch in Regent's chat from the phone.
- **Attach things.** Tap **+** next to the message box and choose **Camera**,
  **Photos and videos**, or **Files**. Up to 10 items go with one message, up
  to 200 MB in all. They're saved in the conversation's workspace on your
  computer, under `uploads/`. If the model reads images, it sees photos
  directly; other files are handed to the agent to open with its tools.
  Attaching needs the **Send messages** permission.
- **See what the agent made.** Images, videos and speech the agent creates,
  videos or pictures it looked at for you, and files it hands you, appear under
  its reply as on the computer. Tap an image to open it full screen, where you
  can pinch or double-tap to zoom, swipe sideways for the next one, drag it up
  or down to put it away, and touch and hold an image to save it to your photos
  or share it. A video shows a frame from it and its length; tap it to play it
  full screen, where you can save, share or drag it away the same way. On
  Android, double-tap the left or right side to skip 10 seconds. A video
  starts while the rest is still loading, and the parts you have watched stay
  on the phone, so playing them again doesn't load them again. Speech generated
  by the agent plays automatically inline in the open conversation when
  **Auto-play speech** is on on both your computer and your phone (found under
  **Settings → Preferences**); tap a clip to stop or replay it, or share it.
  Tap a PDF to read it in the app. For other files, tap the download button,
  then share or open them. Each file is fetched from your computer the first
  time you see it, so it needs the computer to be reachable then, and it works
  through your relay too.
- **Browse every file.** On a phone, open **Files** in the tab bar to see the
  images, documents and other files the agent made, newest first, with the
  chat each came from. Filter by **All**, **Images**, **Video and audio** or **Files**, and pull
  down to refresh. Tap an image or video to view it full screen; tap a document to
  download and preview it. PDFs open in the app, where you can scroll through
  the pages and pinch or double-tap to zoom. Each preview has **Share** and
  **Open conversation**. A phone that may read only some conversations sees only the
  files those conversations made; files in a project's library that no chat
  produced appear only on phones that may read every conversation. The tab
  needs your computer to be on a Suzent version that lists files for phones.
- **Pick the model.** **Desktop model** lists the models you've enabled on
  your computer.
- **Answer approvals.** When the agent needs permission, **Approval required**
  appears above the message box with **Allow once** and **Reject** for each
  request. Answering an approval on your phone immediately resumes the task on
  your computer and clears the approval card on desktop.
- **Organize.** Long-press a chat to pin, rename, move, or delete it, or swipe
  it to pin or delete, if the phone has **Full control** (or may manage
  conversations).
- **Use what the agent shows.** Tables, cards, buttons, forms and the other
  displays the agent builds for you appear right in its reply, as on the
  computer. Tap a button or fill in a form to answer; your choice shows as a
  short line in the chat and the agent carries on from it. When the agent asks
  you a question with options, answer it there and the reply continues. Using
  them needs the **Send messages** permission. Displays the agent pins to the
  computer's side panel still appear in the reply on the phone.
- **See the plan and context.** In a conversation, tap the panel icon next to
  **New conversation** to open **Conversation info**: the goal the agent is
  working toward, its steps with what's done and what's next, and how full the
  context window is, split by what fills it. On a phone it opens as a sheet you
  can drag up for more; on a tablet it sits beside the chat. It's read-only and
  updates while the agent works. Regent's chat doesn't have it; its board stays
  on the computer.
- **Follow background work.** Sub-agent chats fold under the chat that
  started them. To check scheduled tasks on a phone or tablet, open **Inbox**,
  tap **⋯** in the top right and choose **Scheduled tasks**: it shows failed tasks first, then
  active and paused ones, with their status and next run. You can open a task's
  chat but not change the task from the phone.

The app is in English and Simplified Chinese. On a phone, **Me** starts with
your identity; tap it to see your devices and switch computers. Under
**Connection**, the row with your computer's name (and whether it's connected)
opens that computer's settings; under **App** are **Preferences** and
**About**. On a tablet they're under **Settings**. Under **Preferences** you can choose **Appearance** (match the phone, light, or dark), **Text size**,
whether to use **Haptics**, and the **Language** (on iPhone this opens iOS
Settings for Suzent; on Android it needs Android 13 or later). These apply to
the phone only. If the connection drops, it reconnects when you open it again and
picks up a reply where it left off. If it can't, **Connection help** has
**Pair again**, **Forget connection**, and a way to switch to each other
computer you've paired.

## Get alerts on your phone

Your phone can buzz when a chat stops to wait for your approval or your answer,
even when the Suzent app is closed.

1. In the Suzent app, open **Me** (**Settings** on a tablet) and tap your
   computer under **Connection**.
2. Turn on **Alerts** and allow notifications when the
   phone asks.

Under **Alerts** you can also choose what else to hear about from that computer:

- **Replies**: a chat finished its reply while you weren't looking at it on the
  computer. On by default. If several replies finish in the same chat, the
  phone keeps only the latest alert.
- **Inbox**: something new arrived in the inbox, such as a scheduled task's
  result or a Regent report. Off by default. On Android these use their own
  notification category, so you can make them quieter than approvals.

Chats with a chat app such as Telegram don't send reply alerts; the reply
already arrives there.

Alerts are set per computer: if you paired more than one, turn them on for each
one you want to hear from. Tapping an alert opens Suzent on the computer that
sent it.

An alert only says what kind of thing happened; open Suzent to see it. Nothing
from the chat leaves your computer. If you answer on the computer within about
20 seconds, or the chat (or the inbox) is already open there, the phone stays
quiet. A phone that can only see some of your chats is only alerted about
those, and only gets inbox alerts that belong to one of them.

Android alerts use Google's push service. Phones sold in mainland China
(Xiaomi, Huawei and others) may not deliver them once Suzent has been in the
background for a short while.

To check it works, click **Send test to phones** in the computer's
**Settings → Notifications → Phone alerts**. To stop, turn **Alerts** off on the
phone, or revoke the phone on the computer.

## Your phone as one of your devices

If you've set up your [identity](./identity.md) (**Settings → Identity**), a
phone you pair with **Full control**, **Chat only** or **Read only** also
becomes one of your devices. It shows with a phone icon under **Settings →
Devices** on every computer in your identity, and **My device** appears next to
it under **Paired phones**. Nothing changes in how you pair: you still scan the
QR code. This needs the latest version of the app.

- Changing its choice under **Paired phones** or **Settings → Devices** updates
  it everywhere.
- **Revoke access**, or removing it under **Settings → Devices** on any of your
  computers, removes it from your devices and cuts it off.
- A phone that was paired before it could join asks the first time you open
  the updated app. The computer shows **wants to join your identity**; click
  **Add to my devices** and confirm with Touch ID or Windows Hello.
- A phone you've shared only some conversations with (**Custom**) stays a
  separate guest and doesn't join.

Once the phone is one of your devices, the app's **Settings** opens with your
avatar and name, and tapping it takes you to every desktop the phone knows. At
the top is the same living star chart as on your computers. Below it,
**Your computers** lists your own computers; tap one to switch to it. Then come
**Your phones**, and **Other desktops** for computers that only share some
conversations with this phone. **Pair another desktop** is at the bottom.

A computer in your identity that the phone hasn't paired with yet doesn't need
its QR code. Tap it in the star chart or the list and choose **Connect to** on
its card: the computer the phone is using asks it for an invitation, and the
phone then pairs with it directly, over your network or your relay, with the
phone's access level from your device list. From then on it's a desktop like any
other: switch to it, get its alerts and call it, even while the first computer
is off. This needs the computer the phone is using to have **Full control** and
to reach the other one at that moment; a computer it can't reach shows as
offline.

The device list is read only on the phone: change names, permissions and your
recovery phrase on one of your computers. While a computer has yet to add the
phone, Settings says which one to approve it on.

## Change or remove access

On your computer, **Paired phones** under **Mobile access** lists each phone
by name with what it may do. Click **Edit permissions**, pick another choice
(or **Custom**), and **Save**; the phone keeps working with the new permissions straight away.
**Revoke access** cuts the phone off immediately: the next time it connects, it
signs out and asks you to pair again.

Click **Rename** to give a phone a name you'll recognize, then **Save**. This
helps with iPhones, which only tell the computer "iPhone". The name the phone
reported still shows in small text next to the platform, and your name stays
when the phone pairs again. Clear the field and save to go back to the phone's
own name.

### Reinstalling the app or getting a new phone

After you reinstall the app or move to a new phone, pair again. Your phones
don't pile up in the list:

- If the computer can tell it's the same phone (an iPhone that reinstalled the
  app, or a phone that still had its old connection), the new pairing replaces
  the old one, including its place in **Your devices**.
- Otherwise (a reinstalled Android app, or a new phone), the newly paired phone
  asks under **Paired phones** whether it replaces one of your other phones.
  Pick the old phone to remove it, or **No, both stay**. The question shows for
  an hour after pairing.

**Forget this desktop** in the app's **Settings** (or **Forget connection** in
**Connection help**) removes that computer from the phone and also asks the
computer to revoke the phone's access; other paired computers stay. If the
computer can't be reached at that moment, click **Revoke access** there
yourself. Pairing the same phone again replaces its old entry instead of
adding a second one.

## Limits

The mobile app doesn't yet have:

- the computer's side panel for displays the agent keeps updating (they show in the reply instead);
- memory, settings, or tool permissions, which stay on the computer;
- offline access to your conversations.

For the technical design, see the
[mobile architecture](../08-developing/architecture/mobile.md).
