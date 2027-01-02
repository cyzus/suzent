---
sidebar_position: 10
title: Images, video & speech
description: Generate and edit images, read pictures, make videos, and have the agent speak, plus the models each one needs.
---

# Images, video & speech

These tools sit in the **Creative** group of the tool picker. Each one runs on
its own specialist model, so assign that model first in
**Settings → Model Roles** (see [Model roles](../../04-models/model-roles.md)).

| You want to | Model role it uses | Asks for approval | Saved to |
|---|---|---|---|
| Generate an image | **Image Generation** | Yes | `artifacts/images` folder |
| Edit an image | **Image Editing** | Yes | `artifacts/images` folder |
| Read an image or summarize a video | Active chat model (if supported), or **Vision** | No | Nothing saved |
| Create a video | **Video generation** | Yes, when it is submitted | `artifacts/videos` folder |
| Speak text aloud | None (**Device voices**) or **TTS** (**AI speech**) | No | `artifacts/audio` folder (**AI speech** only) |

Folders are inside the conversation's
[project library](../filesystem.md#where-files-go), so every conversation in
the project can reuse the files. Each saved file is also listed in the
project's `context.md`. Files saved before this change stay in the old
`images`, `videos` and `audio` folders. Image generation and editing are on by default;
the agent can switch on the others when a task needs them. Approvals follow your
[permission mode](./human-in-the-loop.md).

## Images

Ask for a picture and the agent generates it, up to four at a time. To change an
existing image, attach it and describe the edit. The agent can combine up to 16
reference images and use a PNG mask to limit the edit to one area, if your model
supports it. Each input image can be up to 20 MB. Results appear in the chat and
can be edited again.

## Reading images

If your chat model can see images, pictures you attach go straight to it. If it
can't, the chat shows a note that the images were not sent, and the agent looks
at them with its visual analysis tool instead. That tool uses the active chat
model first if it supports images or native video, and otherwise falls back to
the **Vision** role (which itself inherits **Primary** when Primary is
vision-capable). With no compatible model available, the tool reports that no
Vision model is set.

Input images and videos can be up to 20 MB (7 MB on DashScope). The same tool
can analyze video files (`.mp4`, `.mov`, `.webm`, `.avi`, `.mkv`) when the
selected model supports native video input — available on Gemini, DashScope,
and OpenRouter models that accept video. Suzent sends the complete video
without extracting frames. If the model cannot accept video, choose a
compatible **Vision** model in **Settings → Model Roles**.

## Video

Assign a **Video generation** model, then ask, for example, "Generate an
8-second landscape video of mist moving through a forest." Video is a paid, slow
job: the agent submits it, checks back on its progress, and shows the finished
video in the chat. To animate a picture, attach it and ask to use it as the
reference image; your video model must support this.

## Speech

Choose how the agent speaks in **Settings → Voice & audio**, under
**Speech engine**:

- **Device voices** uses the voices installed on the device playing the
  message. No model or API key is needed, but the audio can't be saved, and it
  only plays in the Suzent chat window — not in headless runs or
  [chat apps](../../05-chat-apps/README.md).
- **AI speech** uses your **TTS** model and saves audio you can replay. Pick the
  model under **Speech model** on the same page. Voices, formats, speed, and
  style instructions depend on the provider (for example, Gemini TTS outputs
  WAV only and does not support a numeric speed setting).

Click **Preview** to hear the voice you picked before you save.

Speech requests are limited to 20,000 characters. New speech plays
automatically on desktop and in the phone app (for **AI speech**); turn off
**Auto-play speech** on your computer — or under **Settings → Preferences** on
your phone — if you prefer to press **Play** yourself.

The **Creative** group also holds the tool for sending messages through your
[chat apps](../../05-chat-apps/README.md), which also needs approval.
