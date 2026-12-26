---
name: suzent-devices
description: Operate phones, laptops, headless servers, and peer agents connected to Suzent. Use for discovering devices, inspecting capabilities, invoking remote hardware commands, asking the user's phone for its location, transferring returned files, or triggering a linked Suzent agent.
---

# Companion Devices

The product and CLI call connected companion devices **nodes**. Prefer the
`suzent nodes` CLI in host mode. Use the local REST API when running in a sandbox,
writing an integration, or accessing a route the CLI does not expose.

## Workflow

1. List connections and resolve the target by `display_name` or stable ID.
2. Describe the target before invocation when its capabilities are not already known.
3. Choose `invoke` or `trigger` deliberately.
4. Pass explicit JSON-serializable parameters.
5. Inspect the bounded result and handle returned file references correctly.

Never guess that a device supports a capability. Handle no-device, ambiguous-name, offline,
timeout, and rejected-pairing states explicitly.

## Invoke versus trigger

Use **invoke** for a specific advertised device capability:

```text
suzent nodes invoke <node-or-peer> camera.snap format=png
suzent nodes invoke <node-or-peer> speaker.speak text="Hello world"
```

Use **trigger** to ask a linked peer's Suzent agent to reason, use tools, and return a
conversational response:

```text
suzent nodes trigger <peer> "inspect the latest logs and summarize the failure"
```

Do not use `trigger` as an indirect replacement for a known hardware command.

## Quick reference

```text
suzent nodes list
suzent nodes status
suzent nodes describe <node-or-peer>
suzent nodes invoke <node-or-peer> <command> key=value
suzent nodes trigger <peer> <prompt>
```

Read `references/protocol.md` when pairing devices, using REST, downloading peer files,
or troubleshooting discovery and connection state.

## The user's phone

A phone paired with the Suzent app is connected only while the app is open on it, and
advertises what it offers. When an answer depends on where the user is, ask once:

```text
suzent nodes list
suzent nodes invoke "<phone name>" location.get reason="To find cafes near you"
```

- `reason` is required. The user reads it on the phone, so write it in their language.
- The position is accurate to about 1 km. Add `precise=true` only for directions or a
  pickup point.
- The user has 90 seconds to answer. Give the shell command at least 100 seconds.
- If they decline, or no phone offers `location.get`, ask which place they mean. Do not
  ask the phone again.

## File results

Local invokes may return a local path. Peer invokes return a downloadable `file` object
with a local-server URL. Download the URL through the local Suzent server; never expose
or attempt to use a raw path from the remote peer's filesystem.

Invocations and peer prompts remain subject to the normal permission policy. Treat camera,
microphone, clipboard, shell, and file capabilities as sensitive even when a node advertises
them.
