"""Lifecycle manager for ACP subprocesses and resumable sessions."""

from __future__ import annotations

import asyncio
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from suzent.logger import get_logger

from .client import ACPClient, ACPError
from .permissions import PERMISSION_QUEUE_KEY, get_permission_broker
from .registry import ACPAgentRegistry


def default_acp_cwd(chat_id: str) -> str:
    """Where an ACP session starts when the caller names no cwd.

    The chat's working directory (its own, else its project's setting), else
    the chat's project directory.
    """
    from suzent.database import get_database

    database = get_database()
    working_directory = database.resolve_chat_working_directory(
        database.get_chat(chat_id)
    )
    return working_directory or _resolve_project_dir(chat_id)


def _resolve_project_dir(chat_id: str) -> str:
    """Return the sandbox project directory for *chat_id*.

    Mirrors the fallback the Bash tool uses when ``deps.cwd`` is unset:
    ``{sandbox_data_path}/projects/{project_slug}``.
    """
    from suzent.config import CONFIG
    from suzent.database import get_database

    sandbox_data_path = Path(CONFIG.sandbox_data_path).resolve()
    project_slug = get_database().get_chat_project_slug(chat_id)
    project_dir = sandbox_data_path / "projects" / project_slug
    project_dir.mkdir(parents=True, exist_ok=True)
    return str(project_dir)


logger = get_logger(__name__)


@dataclass
class ManagedSession:
    chat_id: str
    agent_id: str
    session_id: str
    cwd: str
    client: ACPClient
    updates: asyncio.Queue[dict[str, Any]] = field(default_factory=asyncio.Queue)
    capabilities: dict[str, Any] = field(default_factory=dict)
    agent_info: dict[str, Any] = field(default_factory=dict)
    protocol_version: Any = None
    # True when this session carries the history that was asked for -- either
    # session/load succeeded, or it is the same live session as before.
    resumed: bool = False
    # True while this session came from session/load on a freshly spawned
    # process and has not yet proven it can actually run a turn. Agents may
    # accept a session id their process no longer has, which only shows up as a
    # failed turn; cleared once a turn produces output.
    restored: bool = False
    # Chat permission_mode; 'auto'/'full_access' skip the approval prompt.
    permission_mode: str = ""
    # Why session/load failed, when a resume fell back to a fresh session.
    load_error: str = ""
    # Standard ACP SessionConfigOption list advertised by session/new or session/load.
    config_options: list[dict[str, Any]] = field(default_factory=list)


def _extract_config_options(result: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Normalize ``configOptions`` (or legacy ``models``) from an ACP session response."""
    if not isinstance(result, dict):
        return []
    raw = result.get("configOptions")
    if isinstance(raw, list):
        return [opt for opt in raw if isinstance(opt, dict) and opt.get("id")]
    # Fallback: if an agent returns legacy `models` (`{currentModelId, availableModels}`),
    # synthesize a standard `model` SessionConfigOption so the UI handles both uniformly.
    models_state = result.get("models")
    if isinstance(models_state, dict):
        avail = models_state.get("availableModels")
        if isinstance(avail, list) and avail:
            choices = []
            for m in avail:
                if isinstance(m, dict) and m.get("modelId"):
                    mid = str(m["modelId"])
                    choices.append(
                        {
                            "value": mid,
                            "name": str(m.get("name") or mid),
                            "description": str(m.get("description") or ""),
                        }
                    )
            if choices:
                cur = str(models_state.get("currentModelId") or choices[0]["value"])
                return [
                    {
                        "id": "model",
                        "name": "Model",
                        "category": "model",
                        "type": "select",
                        "currentValue": cur,
                        "options": choices,
                    }
                ]
    return []


class ACPManager:
    def __init__(self, registry: ACPAgentRegistry | None = None):
        self.registry = registry or ACPAgentRegistry()
        self._sessions: dict[str, ManagedSession] = {}
        # Per chat, so one agent spawning or replaying a long session never
        # holds up opening, creating or closing any other ACP chat.
        self._chat_locks: dict[str, asyncio.Lock] = {}
        self._shutting_down = False
        self._authenticated: dict[str, tuple[ACPClient, dict[str, Any]]] = {}
        from .authentication import ACPLogins

        self.logins = ACPLogins(self)

    def list_active(self) -> list[dict[str, Any]]:
        return [
            {
                "chat_id": item.chat_id,
                "agent_id": item.agent_id,
                "session_id": item.session_id,
                "cwd": item.cwd,
            }
            for item in self._sessions.values()
        ]

    async def list_agent_sessions(
        self,
        agent_id: str | None = None,
        cwd: str | None = None,
        *,
        spawn_if_needed: bool = False,
    ) -> list[dict[str, Any]]:
        """Query standard ACP ``session/list`` across running (or on-demand) agents.

        Returns normalized ``{session_id, agent_id, title, cwd, updated_at, mtime}``
        records matching ``discover_local_agent_sessions``.
        """
        results: list[dict[str, Any]] = []
        seen_agents: set[str] = set()
        seen_session_ids: set[str] = set()

        def _supports_list(caps: dict[str, Any]) -> bool:
            if not isinstance(caps, dict):
                return False
            sess_caps = caps.get("sessionCapabilities")
            if isinstance(sess_caps, dict) and "list" in sess_caps:
                return bool(sess_caps.get("list") is not False)
            return bool(caps.get("listSessions"))

        def _normalize_entries(aid: str, raw_sessions: Any) -> None:
            if not isinstance(raw_sessions, list):
                return
            for entry in raw_sessions:
                if not isinstance(entry, dict):
                    continue
                sid = str(
                    entry.get("sessionId") or entry.get("session_id") or ""
                ).strip()
                if not sid or sid in seen_session_ids:
                    continue
                title = str(entry.get("title") or "").strip() or f"Session {sid[:8]}"
                entry_cwd = str(entry.get("cwd") or cwd or "").strip()
                updated_at = str(
                    entry.get("updatedAt") or entry.get("updated_at") or ""
                ).strip()
                seen_session_ids.add(sid)
                results.append(
                    {
                        "session_id": sid,
                        "agent_id": aid,
                        "title": title,
                        "cwd": entry_cwd,
                        "updated_at": updated_at,
                        "mtime": 0.0,
                    }
                )

        # 1. Query any already-running sessions for matching agent_id
        for managed in list(self._sessions.values()):
            if agent_id and managed.agent_id != agent_id:
                continue
            if managed.agent_id in seen_agents:
                continue
            if not managed.client.is_running or not _supports_list(
                managed.capabilities
            ):
                continue
            seen_agents.add(managed.agent_id)
            try:
                resp = await managed.client.list_sessions(cwd=cwd or None)
                _normalize_entries(managed.agent_id, resp.get("sessions"))
            except Exception as exc:
                logger.debug(
                    f"ACP session/list failed on active {managed.agent_id}: {exc}"
                )

        # 2. If explicitly requested for a specific agent not currently running,
        # spawn a short-lived handshake to check sessionCapabilities.list.
        if (
            spawn_if_needed
            and agent_id
            and agent_id not in seen_agents
            and agent_id
            not in ("claude-code", "claude-code-api", "claude-acp", "codex")
        ):
            try:
                agent = self.registry.get(agent_id)
            except KeyError:
                agent = None
            if agent and agent.available:
                from .dialects import get_dialect

                dialect = get_dialect(agent_id)
                client = ACPClient(
                    agent.command,
                    cwd=agent.cwd or cwd or None,
                    env=agent.env,
                    env_to_strip=dialect.env_to_strip,
                )
                try:
                    await client.start()
                    init = await client.initialize()
                    caps = (
                        init.get("agentCapabilities")
                        if isinstance(init.get("agentCapabilities"), dict)
                        else {}
                    )
                    if _supports_list(caps):
                        resp = await client.list_sessions(cwd=cwd or None)
                        _normalize_entries(agent_id, resp.get("sessions"))
                except Exception as exc:
                    logger.debug(
                        f"On-demand ACP session/list failed for {agent_id}: {exc}"
                    )
                finally:
                    await client.close()

        return results

    async def _install_agent_adapter(self, agent: Any) -> dict[str, Any]:
        from . import registry as registry_mod

        if not shutil.which(agent.command[0]) and not (
            agent.requires_executable and shutil.which(agent.requires_executable)
        ):
            raise ValueError(f"Executable {agent.display_command!r} was not found")

        package = agent.adapter_package
        if not package:
            return {"status": "ready", "package": None}
        specifier = getattr(agent, "adapter_specifier", None) or package
        _, requested_version = registry_mod._npx_specifier(agent.command)
        already_installed = (
            registry_mod._npm_package_installed(package, requested_version)
            if requested_version
            else registry_mod._npm_package_installed(package)
        )
        if already_installed:
            return {"status": "ready", "package": package}

        npm = shutil.which("npm")
        if not npm:
            raise ValueError("npm is not installed on this host")

        suzent_dir = Path(os.environ.get("SUZENT_DATA_DIR", "~/.suzent")).expanduser()
        adapter_dir = suzent_dir / "acp_adapters"
        adapter_dir.mkdir(parents=True, exist_ok=True)
        pkg_json = adapter_dir / "package.json"
        if not pkg_json.exists():
            pkg_json.write_text(
                '{"name":"suzent-acp-adapters","private":true}\n',
                encoding="utf-8",
            )

        extra: dict[str, Any] = {}
        if os.name == "nt":
            extra["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        else:
            extra["start_new_session"] = True

        proc = await asyncio.create_subprocess_exec(
            npm,
            "install",
            "--no-audit",
            "--no-fund",
            "--prefer-online",
            specifier,
            cwd=str(adapter_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **extra,
        )

        async def _terminate_installer() -> None:
            if proc.returncode is not None:
                return
            import signal

            if os.name != "nt":
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except (ProcessLookupError, OSError):
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        pass
            else:
                try:
                    kill_proc = await asyncio.create_subprocess_exec(
                        "taskkill",
                        "/F",
                        "/T",
                        "/PID",
                        str(proc.pid),
                        stdout=asyncio.subprocess.DEVNULL,
                        stderr=asyncio.subprocess.DEVNULL,
                        creationflags=0x08000000,
                    )
                    await kill_proc.wait()
                except Exception:
                    pass
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
            await proc.wait()

        try:
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=180.0)
        except asyncio.TimeoutError:
            await _terminate_installer()
            raise TimeoutError(f"Timed out installing {package}")
        except BaseException:
            await _terminate_installer()
            raise
        if proc.returncode != 0:
            err_text = stderr.decode("utf-8", errors="replace").strip()
            tail = (
                err_text.splitlines()[-1]
                if err_text
                else f"exit code {proc.returncode}"
            )
            raise RuntimeError(f"Failed to install {package}: {tail}")

        registry_mod._npm_cache.clear()
        return {"status": "installed", "package": package}

    async def install_adapter(self, agent_id: str) -> dict[str, Any]:
        """Install the npm adapter package for an npx-launched ACP agent into ~/.suzent/acp_adapters."""
        agent = self.registry.get(agent_id)
        return await self._install_agent_adapter(agent)

    async def probe(
        self, agent_id: str, cwd: str, method_id: str | None = None
    ) -> dict[str, Any]:
        """Check session readiness, optionally performing a user-selected login."""
        agent = self.registry.get(agent_id)
        if not agent.available:
            raise ValueError("Agent binary not found or unavailable")
        from .dialects import get_dialect

        dialect = get_dialect(agent_id)
        cached = self._authenticated.pop(agent_id, None) if method_id is None else None
        if cached and not cached[0].is_running:
            await cached[0].close()
            cached = None
        client = (
            cached[0]
            if cached
            else ACPClient(
                agent.command,
                cwd=agent.cwd or cwd,
                env=agent.env,
                env_to_strip=dialect.env_to_strip,
            )
        )
        retained = False
        try:
            from .terminal_login import terminal_available

            client.terminal_auth = terminal_available()
            if cached:
                init = cached[1]
            else:
                await client.start()
                init = await client.initialize()
            methods = [
                method
                for method in (init.get("authMethods") or [])
                if isinstance(method, dict) and isinstance(method.get("id"), str)
            ]
            if method_id is not None:
                selected = next((m for m in methods if m["id"] == method_id), None)
                if selected is None:
                    raise ValueError(
                        "Authentication method was not advertised by this agent"
                    )
                if selected.get("type", "agent") != "agent":
                    raise ValueError(
                        "This authentication method requires external login"
                    )
                await client.authenticate(method_id)
            status = "ready"
            if (
                agent.id == "claude-code"
                and "suzent.acp.claude_bridge" in agent.command
            ):
                from .authentication import claude_authenticated

                if not await claude_authenticated(agent.cwd or cwd, agent.env):
                    return {
                        "status": "auth_required",
                        "authMethods": [],
                        "protocolVersion": init.get("protocolVersion"),
                    }
            try:
                await client.new_session(cwd)
            except ACPError as exc:
                if not exc.auth_required:
                    raise
                status = "auth_required"
            if (method_id is not None or cached) and status == "ready":
                previous = self._authenticated.pop(agent_id, None)
                self._authenticated[agent_id] = (client, init)
                retained = True
                if previous is not None:
                    await previous[0].close()
            return {
                "protocolVersion": init.get("protocolVersion"),
                "agentInfo": init.get("agentInfo", {}),
                "capabilities": init.get("agentCapabilities", {}),
                "authMethods": [
                    {
                        "id": m["id"],
                        "name": str(m.get("name") or m["id"]),
                        "type": str(m.get("type", "agent")),
                    }
                    for m in methods
                ],
                "status": status,
            }
        finally:
            if not retained:
                await client.close()

    def _chat_lock(self, chat_id: str) -> asyncio.Lock:
        return self._chat_locks.setdefault(chat_id, asyncio.Lock())

    async def _register(self, managed: ManagedSession) -> ManagedSession:
        if self._shutting_down:
            await managed.client.close()
            raise RuntimeError("ACP manager is shutting down")
        self._sessions[managed.chat_id] = managed
        return managed

    async def create(
        self, chat_id: str, agent_id: str, cwd: str, permission_mode: str = ""
    ) -> ManagedSession:
        async with self._chat_lock(chat_id):
            await self._close_unlocked(chat_id)
            managed = await self._connect(chat_id, agent_id, cwd, None, permission_mode)
            return await self._register(managed)

    async def resume(
        self,
        chat_id: str,
        agent_id: str,
        session_id: str,
        cwd: str,
        permission_mode: str = "",
        *,
        discard_replay: bool = False,
    ) -> ManagedSession:
        def reusable() -> ManagedSession | None:
            current = self._sessions.get(chat_id)
            if (
                current
                and current.agent_id == agent_id
                and current.session_id == session_id
                and current.client.is_running
            ):
                current.permission_mode = permission_mode
                current.resumed = True
                return current
            return None

        if current := reusable():
            return current
        async with self._chat_lock(chat_id):
            # A concurrent resume of this chat may have connected while we waited.
            if current := reusable():
                return current
            await self._close_unlocked(chat_id)
            if discard_replay:
                managed = await self._connect(
                    chat_id,
                    agent_id,
                    cwd,
                    session_id,
                    permission_mode,
                    discard_replay=True,
                )
            else:
                managed = await self._connect(
                    chat_id, agent_id, cwd, session_id, permission_mode
                )
            return await self._register(managed)

    async def ensure(self, chat_id: str, config: dict[str, Any]) -> ManagedSession:
        agent_id = str(config.get("acp_agent_id") or "").strip()
        if not agent_id:
            raise ValueError("ACP chat config requires acp_agent_id")
        cwd = str(
            config.get("acp_cwd") or config.get("cwd") or default_acp_cwd(chat_id)
        )
        session_id = str(config.get("acp_session_id") or "").strip()
        permission_mode = str(config.get("permission_mode") or "")
        if session_id:
            # Lazy wakeup for an adopted or idle session only needs the live
            # agent handle (not replayed transcript rows), so discard replay
            # notifications during `session/load` to avoid overflowing the
            # update queue on long histories.
            return await self.resume(
                chat_id,
                agent_id,
                session_id,
                cwd,
                permission_mode,
                discard_replay=True,
            )
        return await self.create(chat_id, agent_id, cwd, permission_mode)

    async def cancel(self, chat_id: str) -> bool:
        current = self._sessions.get(chat_id)
        if current is None:
            return False
        # Release anything waiting on a human so the agent isn't left blocked.
        get_permission_broker().cancel_chat(chat_id)
        await current.client.cancel(current.session_id)
        return True

    async def set_config_option(
        self,
        chat_id: str,
        config_id: str,
        value: str,
        chat_config: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Set a session configuration option on an active or resumable ACP session."""
        current = self._sessions.get(chat_id)
        if (current is None or not current.client.is_running) and chat_config:
            current = await self.ensure(chat_id, chat_config)
        if current is None or not current.client.is_running:
            raise ValueError("No active ACP session for this chat")
        result = await current.client.set_config_option(
            current.session_id, config_id, value
        )
        updated = _extract_config_options(result)
        if updated:
            current.config_options = updated
        else:
            for opt in current.config_options:
                if isinstance(opt, dict) and opt.get("id") == config_id:
                    opt["currentValue"] = value
        return current.config_options

    async def close(self, chat_id: str) -> None:
        async with self._chat_lock(chat_id):
            await self._close_unlocked(chat_id)

    async def shutdown(self) -> None:
        self._shutting_down = True
        await self.logins.shutdown()
        sessions = list(self._sessions.values())
        self._sessions.clear()
        broker = get_permission_broker()
        for item in sessions:
            broker.cancel_chat(item.chat_id)
        await asyncio.gather(
            *(item.client.close() for item in sessions), return_exceptions=True
        )
        authenticated = list(self._authenticated.values())
        self._authenticated.clear()
        await asyncio.gather(*(client.close() for client, _ in authenticated))

    async def stop(self, chat_id: str) -> None:
        async with self._chat_lock(chat_id):
            await self._close_unlocked(chat_id)

    async def _connect(
        self,
        chat_id: str,
        agent_id: str,
        cwd: str,
        session_id: str | None,
        permission_mode: str = "",
        *,
        discard_replay: bool = False,
    ) -> ManagedSession:
        agent = self.registry.get(agent_id)
        if not agent.available:
            if agent.adapter_package and shutil.which(agent.command[0]):
                await self._install_agent_adapter(agent)
            if not agent.available:
                raise RuntimeError(
                    f"{agent.name} is not available: {agent.display_command} was not found"
                )
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=4096)
        replaying_load = False
        replayed_config_options: list[dict[str, Any]] = []

        async def on_notification(method: str, params: dict[str, Any]) -> None:
            if method == "session/update":
                if discard_replay and replaying_load:
                    if isinstance(params, dict):
                        inner = (
                            params.get("update")
                            if isinstance(params.get("update"), dict)
                            else params
                        )
                        kind = str(
                            inner.get("sessionUpdate") or inner.get("type") or ""
                        )
                        if kind in {"config_option_update", "config_options_update"}:
                            raw_opts = inner.get("configOptions")
                            if isinstance(raw_opts, list):
                                opts = [
                                    o
                                    for o in raw_opts
                                    if isinstance(o, dict) and o.get("id")
                                ]
                                if opts:
                                    replayed_config_options[:] = opts
                    return
                try:
                    queue.put_nowait(params)
                except asyncio.QueueFull:
                    get_permission_broker().cancel_chat(chat_id)
                    raise ACPError(
                        "ACP update buffer overflow; reconnect and retry"
                    ) from None

        async def on_permission(params: dict[str, Any]) -> dict[str, Any]:
            # Surface the request on the chat stream, then park until decided.
            async def relay(event: dict[str, Any]) -> None:
                queue.put_nowait({PERMISSION_QUEUE_KEY: event})

            # Read the mode off the live session so a resume that changes it wins.
            # When the external ACP agent advertises its own `mode` configOption,
            # the agent already governs auto-vs-review policy and only invokes
            # `session/request_permission` when human review is needed — do not let
            # Suzent's default `permission_mode="auto"` silently bypass its prompt.
            live = self._sessions.get(chat_id)
            agent_owns_mode = bool(
                live
                and any(
                    isinstance(o, dict)
                    and (
                        o.get("id") == "mode"
                        or (
                            o.get("category") == "mode"
                            and o.get("id") != "collaboration_mode"
                        )
                    )
                    for o in (live.config_options or [])
                )
            )
            effective_mode = (
                ""
                if agent_owns_mode
                else (live.permission_mode if live else permission_mode)
            )
            return await get_permission_broker().request(
                chat_id,
                params,
                permission_mode=effective_mode,
                on_relay=relay,
            )

        # A login may be connection-scoped; keep its process for the next session.
        authenticated = self._authenticated.pop(agent_id, None)
        if authenticated and not authenticated[0].is_running:
            await authenticated[0].close()
            authenticated = None
        if authenticated:
            client, init = authenticated
            client.notification_handler = on_notification
            client.permission_handler = on_permission
        else:
            from .dialects import get_dialect

            client = ACPClient(
                agent.command,
                cwd=agent.cwd or cwd,
                env=agent.env,
                env_to_strip=get_dialect(agent_id).env_to_strip,
                notification_handler=on_notification,
                permission_handler=on_permission,
            )
        try:
            if authenticated is None:
                await client.start()
                init = await client.initialize()
            capabilities = (
                init.get("agentCapabilities")
                if isinstance(init.get("agentCapabilities"), dict)
                else {}
            )
            agent_info = (
                init.get("agentInfo") if isinstance(init.get("agentInfo"), dict) else {}
            )
            resumed = False
            restored = False
            resolved_id = ""
            load_error = ""
            if session_id and capabilities.get("loadSession"):
                try:
                    replaying_load = True
                    try:
                        result = await client.load_session(session_id, cwd)
                    finally:
                        replaying_load = False
                    resolved_id = str(result.get("sessionId") or session_id)
                    resumed = True
                    restored = True
                except ACPError as exc:
                    if exc.auth_required:
                        raise
                    # The agent advertises loadSession but no longer holds this
                    # id -- codex reports "no rollout found for thread id" once
                    # its rollout file is gone. Losing the history is bad; a
                    # chat that can never send another message is worse, so
                    # fall back to a fresh session and let the caller say so.
                    load_error = str(exc)
                    logger.info(
                        "ACP agent %s could not load session %s (%s); "
                        "starting a fresh session",
                        agent_id,
                        session_id,
                        load_error,
                    )
            elif session_id:
                logger.info(
                    "ACP agent %s does not support session/load; "
                    "starting a fresh session instead of resuming %s",
                    agent_id,
                    session_id,
                )
            if not resolved_id:
                result = await client.new_session(cwd)
                resolved_id = str(result.get("sessionId") or "")
                if not resolved_id:
                    raise RuntimeError("ACP agent did not return a sessionId")
        except (Exception, asyncio.CancelledError):
            await client.close()
            raise
        return ManagedSession(
            chat_id,
            agent_id,
            resolved_id,
            cwd,
            client,
            queue,
            capabilities=capabilities,
            agent_info=agent_info,
            protocol_version=init.get("protocolVersion"),
            resumed=resumed,
            restored=restored,
            permission_mode=permission_mode,
            load_error=load_error,
            config_options=_extract_config_options(result) or replayed_config_options,
        )

    async def _close_unlocked(self, chat_id: str) -> None:
        current = self._sessions.pop(chat_id, None)
        if current:
            get_permission_broker().cancel_chat(chat_id)
            await current.client.close()


_manager: ACPManager | None = None


def get_acp_manager() -> ACPManager:
    global _manager
    if _manager is None:
        _manager = ACPManager()
    return _manager
