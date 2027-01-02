"""
Starlette-based web server for the Suzent AI agent application.

This server provides a REST API with the following endpoints:
- /chat: Stream agent responses via SSE
- /chat/stop: Stop active streaming sessions
- /config: Get application configuration
- /plans: List plan versions for a chat
- /plan: Get current plan and history
- /chats: List, create, update, and delete chats

The application uses modular routing with separated concerns for maintainability.
"""

import asyncio
import os
import sys
from contextlib import asynccontextmanager

# Run as `python -m suzent.server` (or by the service via runpy), this file is
# `__main__`. Routes that import `suzent.server` must get this module, not a
# fresh copy whose social stack is empty: reloading through a copy never
# stopped the running chat apps. Only alias the module that is actually
# executing, so a runner that leaves another `__main__` in place is not aliased.
if __name__ == "__main__" and sys.modules[__name__].__dict__ is globals():
    sys.modules.setdefault("suzent.server", sys.modules[__name__])
if __name__ == "__main__":
    # Before the imports below and setup_logging: the log file sink and the
    # startup work would otherwise write to, and rotate, the logs of the
    # backend that already owns this data dir.
    from suzent.core import data_dir_lock

    try:
        data_dir_lock.acquire_for_process()
    except data_dir_lock.DataDirInUse as refusal:
        sys.stderr.write(f"{refusal}\n")
        sys.stderr.flush()
        os._exit(data_dir_lock.DATA_DIR_IN_USE_EXIT_CODE)
from dotenv import load_dotenv
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route, WebSocketRoute

from suzent.auth_boundary import AuthBoundaryMiddleware
from suzent.api.compression import SelectiveGZipMiddleware
from suzent.webui import webui_routes
from suzent.tools.browser.extension.routes import (
    extension_settings,
    extension_connect_page,
    extension_download,
    extension_websocket,
)
from suzent.logger import get_logger, setup_logging
from suzent.mobile.client_api import client_routes
from suzent.api.router import resource_routes
from suzent.routes.mobile_routes import mobile_routes
from suzent.routes.acp_pairing_routes import acp_pairing_routes
from suzent.routes.chat_routes import (
    chat,
    chat_send,
    create_chat,
    deactivate_tool,
    delete_chat,
    get_chat,
    get_chat_git_status_route,
    get_pull_request_statuses_route,
    get_chats,
    answer_todo,
    delete_focal_wakeup,
    dismiss_next_step,
    dismiss_todo,
    start_next_step,
    get_chat_states,
    get_focal_agent,
    post_presence,
    get_focal_panel,
    get_permission_mode,
    live_stream,
    get_chat_trace,
    mark_chat_read,
    start_chat_trace,
    set_chat_resolved,
    retry_chat,
    fork_chat_route,
    steer_chat,
    steer_chat_send,
    set_permission_mode,
    stop_chat,
    extend_model_wait,
    update_chat,
)
from suzent.routes.compact_routes import compact_chat
from suzent.routes.suggestion_routes import (
    get_input_suggestion,
    get_saved_input_suggestion,
)
from suzent.routes.chatgpt_routes import (
    get_chatgpt_status,
    logout_chatgpt,
    start_chatgpt_login,
)
from suzent.routes.bot_setup_routes import get_claim, set_up_bot
from suzent.routes.feishu_routes import poll_feishu_login, start_feishu_login
from suzent.routes.wechat_routes import poll_wechat_login, start_wechat_login
from suzent.routes.commands_routes import get_commands
from suzent.routes.project_routes import (
    create_project,
    delete_project,
    list_artifacts,
    list_projects,
    list_project_folders,
    move_all_chats,
    move_chat_to_project,
    update_project,
)
from suzent.routes.permission_routes import (
    create_permission_rule,
    delete_permission_rule,
    get_chat_permission_explanations,
    get_chat_permission_state,
    get_permissions,
    resolve_chat_approvals,
)
from suzent.routes.onboarding_routes import (
    role_recommendations,
    verify_onboarding_model,
    check_onboarding_connection,
)
from suzent.routes.config_routes import (
    get_api_keys_status,
    get_config,
    get_embedding_models,
    save_api_keys,
    save_default_permission_mode,
    save_preferences,
    save_global_sandbox_config,
    save_resume_after_restart,
    save_vector_memory,
    verify_provider,
    refresh_all_provider_models,
    toggle_starred_model,
    get_social_config,
    save_social_config,
    get_global_cost,
    get_chat_cost,
    get_daily_cost,
    get_hourly_cost,
    get_activity_grid,
    get_models_cost,
    get_cost_breakdowns,
    get_activity_cost,
    get_role_models,
    save_role_models,
    get_role_suggestions,
    voice_settings,
    voice_preview,
    phone_alert_settings,
    send_test_phone_alert,
    save_custom_provider,
    delete_custom_provider,
    sync_capabilities,
)
from suzent.routes.github_auth_routes import (
    get_github_auth_status,
    logout_github_auth,
    poll_github_auth,
    start_github_auth,
)
from suzent.routes.goal_task_routes import (
    get_project_goal,
    update_project_goal,
    get_project_tasks,
    get_project_kanban,
    create_project_task,
    update_project_task,
    delete_project_task,
)
from suzent.routes.mcp_routes import (
    list_mcp_servers,
    add_mcp_server,
    update_mcp_server,
    remove_mcp_server,
    set_mcp_server_enabled,
    test_mcp_server,
)
from suzent.routes.external_agent_routes import external_agent_routes
from suzent.routes.memory_routes import (
    get_core_memory,
    update_core_memory_block,
    list_project_contexts,
    get_repository_context,
    update_project_context,
    search_archival_memory,
    delete_archival_memory,
    get_archival_memory_origin,
    change_recalled_memory,
    get_learned_lessons,
    get_recent_memory_changes,
    withdraw_lesson,
    get_chat_memory_activity,
    get_memory_stats,
    consolidate_memory,
    lint_memory,
    get_dream_status,
)
from suzent.routes.sandbox_routes import (
    list_sandbox_files,
    search_file_mentions,
    read_sandbox_file,
    write_sandbox_file,
    delete_sandbox_file,
    serve_sandbox_file,
    serve_sandbox_file_wildcard,
    get_sandbox_volumes,
    upload_files,
)
from suzent.routes.ops_routes import (
    get_ops_logs,
    get_ops_status,
    restart_ops_service,
    set_ops_service_enabled,
)
from suzent.routes.plugin_routes import (
    connect_integration,
    disconnect_integration,
    install_binary,
    install_plugin,
    list_plugins,
    set_integration_enabled,
    plugin_api,
    plugin_websocket,
    remove_plugin,
)
from suzent.routes.skill_routes import (
    delete_skill_draft,
    get_skills,
    reload_skills,
    toggle_skill,
)
from suzent.routes.registry_routes import (
    install_mcp_registry_server,
    search_mcp_registry,
)
from suzent.routes.mailbox_routes import (
    delete_mailbox_item_route,
    get_mailbox_item_route,
    delete_mailbox_rule_route,
    get_mailbox_endpoint_route,
    list_mailbox_items_route,
    list_mailbox_rules_route,
    mailbox_unread_route,
    mark_mailbox_read_route,
    mark_mailbox_unread_route,
    rotate_mailbox_endpoint_route,
    route_mailbox_item_route,
    update_mailbox_rule_route,
)
from suzent.routes.system_routes import (
    get_system_idle,
    get_system_version,
    list_host_files,
    open_in_explorer,
    host_path,
)
from suzent.identity.mailbox import pair_slot
from suzent.routes.identity_routes import (
    identity_add_device,
    identity_add_device_decide,
    identity_add_device_state,
    identity_create,
    identity_upgrade,
    identity_rejoin_answer,
    identity_rejoin_decide,
    identity_rejoin_offer,
    identity_rejoin_request,
    identity_rejoin_requests,
    identity_enoxian,
    identity_enoxian_join,
    identity_local_attest,
    identity_local_attest_decide,
    identity_local_attest_requests,
    identity_security_key_restore,
    identity_security_key_write,
    identity_security_keys,
    identity_device,
    identity_join,
    identity_join_cancel,
    identity_join_confirm,
    identity_join_state,
    identity_keys_local,
    identity_keys_status,
    identity_leave,
    identity_nearby,
    identity_removed_dismiss,
    identity_rename,
    identity_revoke_device,
    identity_roster_swap,
    identity_roster_swap_v2,
    identity_peer_access,
    identity_share_keys,
    identity_set_preset,
    identity_state,
)
from suzent.routes.notebook_routes import (
    get_notebook_status,
    get_vault_page,
    save_vault_page,
    get_vault_page_change,
    get_vault_page_history,
    inspect_notebook_folder,
    list_vault_files,
    open_notebook_folder,
    restore_vault_page,
    get_vault_remote,
    connect_vault_remote,
    connect_vault_github,
    disconnect_vault_remote,
    sync_vault_remote,
    search_vault,
    set_notebook_location,
)
from suzent.routes.session_routes import (
    get_session_state,
    get_memory_daily_log,
    list_memory_daily_logs,
    get_memory_file,
    reindex_memories,
)
from suzent.tools.browser.desktop import desktop_browser_websocket
from suzent.routes.browser_routes import (
    browser_settings_endpoint,
    browser_status_endpoint,
    browser_preview_tab_endpoint,
    browser_websocket_endpoint,
)
from suzent.routes.voice_routes import (
    dictation_endpoint,
    live_dictation_websocket,
    voice_websocket_endpoint,
)
from suzent.routes.node_routes import (
    browser_node_page,
    node_websocket_endpoint,
    list_nodes,
    describe_node,
    invoke_node_command,
    list_pending_nodes,
    approve_pending_node,
    deny_pending_node,
    list_approved_devices,
    list_unauthorized_triggers,
    revoke_device,
    set_device_status,
    create_host_token,
    get_node_config,
    save_node_config,
    discover_nodes,
    connect_node,
    list_connections,
    disconnect_node,
    list_peers,
    set_peer_mode,
    remove_peer,
    trigger_peer,
    peer_invoke,
    serve_peer_file,
    invoke_peer,
    proxy_own_computer,
    proxy_peer_file,
    peer_capabilities,
)
from suzent.routes.cron_routes import (
    list_cron_jobs,
    create_cron_job,
    update_cron_job,
    delete_cron_job,
    trigger_cron_job,
    get_cron_status,
    get_cron_notifications,
    get_cron_job_runs,
    install_cron_presets,
    regenerate_webhook,
)
from suzent.routes.webhook_routes import receive_webhook
from suzent.routes.heartbeat_routes import (
    get_heartbeat_status,
    enable_heartbeat,
    disable_heartbeat,
    trigger_heartbeat,
    get_heartbeat_md,
    save_heartbeat_md,
    set_heartbeat_interval,
    get_heartbeat_global_config,
    save_heartbeat_global_config,
)
from suzent.routes.a2ui_routes import a2ui_action, a2ui_answer, a2ui_save
from suzent.routes.acp_routes import (
    adopt_acp_session,
    create_acp_session,
    discover_acp_sessions,
    install_acp_agent_adapter,
    list_acp_agents,
    list_acp_permissions,
    list_acp_sessions,
    resolve_acp_permission,
    resume_acp_session,
    set_acp_session_config_option,
    probe_acp_agent,
    authenticate_acp_agent,
)
from suzent.routes.acp_auth_routes import acp_auth_routes
from suzent.routes.background_task_routes import (
    list_background_tasks,
    get_background_task,
    stop_background_task,
    stream_background_tasks,
)
from suzent.routes.subagent_routes import (
    list_active_subagents,
    list_subagents,
    get_subagent,
    stop_subagent_route,
    steer_subagent_route,
    clear_stuck_subagents_route,
    stream_subagents,
)
from suzent.routes.event_bus_routes import event_bus_stream
from suzent.routes.suzent_channel_routes import (
    suzent_channel_inbox,
    suzent_channel_inbound,
    suzent_channel_session,
    suzent_channel_stop,
    suzent_channel_whoami,
    suzent_channel_grant_changed,
)
from suzent.routes.a2a_routes import (
    a2a_add_agent,
    a2a_agent_card,
    a2a_cancel_outbound_task,
    a2a_list_agents,
    a2a_list_tasks,
    a2a_outbound_tasks,
    a2a_refresh_agent,
    a2a_refresh_outbound_task,
    a2a_remove_agent,
    a2a_rpc,
    a2a_save_status,
    a2a_send_to_agent,
    a2a_status,
    a2a_update_agent,
)
from suzent.channels.manager import ChannelManager
from suzent.nodes.manager import NodeManager

from suzent.core.social_brain import SocialBrain
from suzent.core.scheduler import SchedulerBrain
from suzent.core.heartbeat import HeartbeatRunner
from suzent.config import PROJECT_DIR as _project_dir

load_dotenv(_project_dir / ".env")

# Ensure stdout/stderr use UTF-8 on Windows
try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# Setup logging
if "--debug" in sys.argv:
    os.environ["LOG_LEVEL"] = "DEBUG"

log_level = os.getenv("LOG_LEVEL", "INFO")
log_file = os.getenv("LOG_FILE")
setup_logging(level=log_level, log_file=log_file)

logger = get_logger(__name__)

social_brain: SocialBrain = None
channel_manager: ChannelManager = None
node_manager: NodeManager = None
node_advertiser = None
outbound_manager = None
scheduler_brain: SchedulerBrain = None
heartbeat_runner: HeartbeatRunner = None
agent_inbox_dispatcher = None


_social_reload_lock = asyncio.Lock()


def _warm_heavy_imports() -> None:
    import importlib

    for module in ("litellm", "litellm.llms.chatgpt.authenticator", "pydantic_ai"):
        try:
            importlib.import_module(module)
        except Exception as e:
            logger.debug(f"Warm import of {module} failed: {e}")
    try:
        from suzent.config import CONFIG

        CONFIG.ensure_tool_options()
    except Exception as e:
        logger.debug(f"Warm tool discovery failed: {e}")


async def health(_request: Request) -> JSONResponse:
    """Lightweight liveness probe used for process identity and supervision."""
    from suzent.routes.system_routes import get_backend_version
    from suzent.version import get_backend_source_root

    source_root = get_backend_source_root()

    return JSONResponse(
        {
            "app": "suzent",
            "status": "ok",
            "version": get_backend_version(),
            "source_root": str(source_root) if source_root else None,
            "run_mode": os.getenv("SUZENT_RUN_MODE", "standalone"),
            "pid": os.getpid(),
        }
    )


async def readiness(request: Request) -> JSONResponse:
    """Report whether background subsystems finished their startup sequence."""
    ready = bool(getattr(request.app.state, "background_services_ready", False))
    return JSONResponse(
        {"app": "suzent", "status": "ready" if ready else "starting"},
        status_code=200 if ready else 503,
    )


async def service_runtime_status(request: Request) -> JSONResponse:
    """Expose privacy-safe process health for the local desktop UI and CLI."""
    import time

    import psutil

    process = psutil.Process(os.getpid())
    return JSONResponse(
        {
            "app": "suzent",
            "run_mode": os.getenv("SUZENT_RUN_MODE", "standalone"),
            "pid": process.pid,
            "uptime_seconds": max(0.0, time.time() - process.create_time()),
            "rss_bytes": process.memory_info().rss,
            "threads": process.num_threads(),
            "ready": bool(
                getattr(request.app.state, "background_services_ready", False)
            ),
            "scheduler_running": bool(
                scheduler_brain and getattr(scheduler_brain, "_running", False)
            ),
            "heartbeat_running": bool(
                heartbeat_runner and getattr(heartbeat_runner, "_running", False)
            ),
            "channels_configured": len(channel_manager.channels)
            if channel_manager
            else 0,
        }
    )


async def stop_service(request: Request) -> JSONResponse:
    """Request graceful shutdown using the running backend's private token."""
    import hmac

    expected = os.getenv("SUZENT_SERVICE_CONTROL_TOKEN", "")
    provided = request.headers.get("X-Suzent-Service-Token", "")
    if not expected:
        return JSONResponse({"error": "shutdown_not_enabled"}, status_code=409)
    if not hmac.compare_digest(provided, expected):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    server = getattr(request.app.state, "uvicorn_server", None)
    if server is None:
        return JSONResponse({"error": "server_not_ready"}, status_code=503)
    server.should_exit = True
    return JSONResponse({"status": "stopping"}, status_code=202)


def _build_social_from_config(
    social_config: dict,
) -> tuple["ChannelManager", "SocialBrain"]:
    cm = ChannelManager()
    cm.load_drivers_from_config(social_config)

    platform_allowlists = {}
    for platform, settings in social_config.items():
        if isinstance(settings, dict) and "allowed_users" in settings:
            platform_allowlists[platform] = set(settings.get("allowed_users") or [])

    # Migration: the top-level `allowed_users` key and ALLOWED_SOCIAL_USERS predate
    # per-platform allowlists and carry no platform of their own. Fan them out to
    # every configured platform — sender ids are namespaced, so an id only ever
    # matched its own platform anyway, and this drops the old display-name match
    # that let a sender on one platform inherit an approval from another.
    legacy_allowed = set(social_config.get("allowed_users") or [])
    env_allowed = os.environ.get("ALLOWED_SOCIAL_USERS", "")
    legacy_allowed.update(u.strip() for u in env_allowed.split(",") if u.strip())
    if legacy_allowed and platform_allowlists:
        logger.warning(
            "social: %d global allowed_users entr%s applied to every platform "
            "(%s). Global allowlists are deprecated — move each entry to the "
            "platform it belongs to and remove the top-level key.",
            len(legacy_allowed),
            "y" if len(legacy_allowed) == 1 else "ies",
            ", ".join(sorted(platform_allowlists)),
        )
        for entries in platform_allowlists.values():
            entries.update(legacy_allowed)

    handshake_cfg = social_config.get("handshake", {})
    sb = SocialBrain(
        cm,
        platform_allowlists={k: list(v) for k, v in platform_allowlists.items()},
        model=social_config.get("model"),
        memory_enabled=social_config.get("memory_enabled", True),
        tools=social_config.get("tools"),
        mcp_enabled=social_config.get("mcp_enabled"),
        handshake_enabled=handshake_cfg.get("enabled", False),
        handshake_greeting=handshake_cfg.get("greeting"),
        regent_direct_messages=bool(social_config.get("regent_direct_messages")),
    )
    return cm, sb


async def reload_social(starlette_app, social_config: dict) -> None:
    """Stop the current social stack and restart it from the given config."""
    global social_brain, channel_manager

    async with _social_reload_lock:
        if social_brain is not None:
            await _stop(social_brain.stop(), "SocialBrain")
        if channel_manager is not None:
            await _stop(channel_manager.stop_all(), "ChannelManager")

        new_cm, new_sb = _build_social_from_config(social_config)
        social_brain = new_sb
        channel_manager = new_cm
        starlette_app.state.social_brain = new_sb

    try:
        await new_cm.start_all()
        await new_sb.start()
        logger.info("Social stack reloaded successfully.")
    except Exception as e:
        logger.error(f"Error starting reloaded social stack: {e}")


# ---------------------------------------------------------------------------
# Pairing / handshake REST handlers
# ---------------------------------------------------------------------------


async def list_pairings(request: Request) -> JSONResponse:
    """GET /social/pairing — list pending pairing requests."""
    brain: SocialBrain = getattr(request.app.state, "social_brain", None)
    if brain is None:
        return JSONResponse({"pairings": []})
    return JSONResponse({"pairings": brain.list_pairings()})


async def _parse_pairing_request(request: Request):
    """Return (brain, token, None) on success, or (None, None, error_response) on failure."""
    brain: SocialBrain = getattr(request.app.state, "social_brain", None)
    if brain is None:
        return (
            None,
            None,
            JSONResponse({"error": "Social brain not running"}, status_code=503),
        )
    try:
        data = await request.json()
        token = str(data.get("token", "")).strip()
    except Exception:
        return None, None, JSONResponse({"error": "Invalid payload"}, status_code=400)
    if not token:
        return None, None, JSONResponse({"error": "token is required"}, status_code=400)
    return brain, token, None


async def approve_pairing(request: Request) -> JSONResponse:
    """POST /social/pairing/approve  body: {"token": "..."}"""
    brain, token, err = await _parse_pairing_request(request)
    if err is not None:
        return err
    ok = await brain.approve_by_token(token)
    if not ok:
        return JSONResponse({"error": "Invalid or expired token"}, status_code=404)
    return JSONResponse({"success": True})


async def deny_pairing(request: Request) -> JSONResponse:
    """POST /social/pairing/deny  body: {"token": "..."}"""
    brain, token, err = await _parse_pairing_request(request)
    if err is not None:
        return err
    ok = await brain.deny_by_token(token)
    if not ok:
        return JSONResponse({"error": "Invalid or expired token"}, status_code=404)
    return JSONResponse({"success": True})


async def _refresh_provider_models(import_warmer: asyncio.Task | None = None) -> None:
    """Background task: discover available models for all configured providers."""
    await asyncio.sleep(3)  # let server finish starting up
    if import_warmer is not None:
        # Providers import litellm on the loop; while the warmer thread holds the
        # import lock that would stall every request.
        await asyncio.wait({import_warmer})

    try:
        from suzent.core.providers import ProviderFactory, PROVIDER_REGISTRY
        from suzent.core.providers.helpers import resolve_api_key
        from suzent.core.model_registry import (
            save_discovered_models,
            prune_stale_models,
            get_model_registry,
        )

        refreshed = 0
        for spec in PROVIDER_REGISTRY:
            if not spec.api_key_optional:
                if not spec.env_keys or not resolve_api_key(spec.id):
                    continue
            try:
                provider = ProviderFactory.get_provider(spec.id, {})
                models = await provider.list_models()
                if models:
                    model_ids = [m.id for m in models]
                    save_discovered_models(spec.id, model_ids)
                    prune_stale_models(spec.id, model_ids)
                    refreshed += 1
            except Exception:
                pass  # credentials invalid or network unreachable — skip silently

        if refreshed:
            get_model_registry().reload()
            logger.info(
                "Background model refresh completed for {} provider(s)", refreshed
            )

        # Pull capability metadata from LiteLLM after model discovery
        try:
            from suzent.core.model_registry import sync_from_litellm

            await sync_from_litellm()
            get_model_registry().reload()
        except Exception as exc:
            logger.debug("LiteLLM capability sync skipped: {}", exc)
    except Exception as exc:
        logger.debug("Background model refresh failed: {}", exc)


async def _monitor_service_resources() -> None:
    """Gracefully recycle an unattended service after sustained memory growth."""
    import psutil

    from suzent.core.stream_registry import running_chat_ids
    from suzent.service.resource_guard import MIB, ResourceGuard

    try:
        configured = os.getenv("SUZENT_SERVICE_MAX_RSS_MB")
        max_rss_bytes = max(256, int(configured)) * MIB if configured else None
        interval = max(5, int(os.getenv("SUZENT_SERVICE_RSS_INTERVAL", "60")))
    except ValueError:
        max_rss_bytes = None
        interval = 60
    guard = ResourceGuard(max_rss_bytes=max_rss_bytes)
    process = psutil.Process(os.getpid())
    while True:
        await asyncio.sleep(interval)
        rss_bytes = process.memory_info().rss
        if not guard.observe(rss_bytes, busy=bool(running_chat_ids())):
            continue
        logger.error(
            "Service memory stayed above {} MiB for {} samples; restarting",
            (guard.max_rss_bytes or 0) // MIB,
            guard.consecutive_limit,
        )
        server = getattr(app.state, "uvicorn_server", None)
        if server is not None:
            os.environ["SUZENT_SERVICE_RECYCLE"] = "1"
            server.should_exit = True
        return


def _rebuild_webui_if_stale() -> None:
    """Catch a stale web UI bundle at startup, in a source checkout.

    The bundle is a build artifact nothing regenerates on its own, so without
    this a developer serves last week's frontend and has no way to tell. The
    rebuild runs on a worker thread; an install with no frontend source finds
    nothing to do.
    """
    from suzent.webui import webui_available
    from suzent.webui_build import auto_build_enabled, rebuild_if_stale

    if rebuild_if_stale() and not webui_available():
        # Routes are registered at import, so the bundle this build produces is
        # served from the next start rather than this one.
        logger.info("Web UI is being built for the first time; restart to serve it")
    elif not webui_available() and not auto_build_enabled():
        logger.debug("No web UI bundle; run scripts/build_webui.py to serve one")


async def startup():
    """Initialize services on application startup."""
    from suzent.core.focal_agent import focal_board_reminder_hook
    from suzent.core.message_origin import message_origin_reminder_hook
    from suzent.memory.core_memory_pin import core_memory_reminder_hook
    from suzent.memory.lifecycle import init_memory_system, _memory_rag_hook
    from suzent.core.system_reminder import register_global_hook, register_per_turn_hook
    from suzent.skills.hooks import skills_reminder_hook
    from suzent.core.repository_context import repository_agents_reminder_hook
    from suzent.tools.overflow import (
        sweep_overflow_in_background,
        sweep_overflow_periodically,
    )
    from suzent.tools.plan_hooks import plan_reminder_hook
    from suzent.database import get_database

    logger.info("Application startup - initializing services")
    app.state.background_services_ready = False
    # A cold litellm import takes seconds (minutes under antivirus scanning);
    # paying it here in a thread keeps the first request that needs it from
    # holding the event loop.
    app.state.import_warmer = asyncio.create_task(
        asyncio.to_thread(_warm_heavy_imports), name="import_warmer"
    )
    _rebuild_webui_if_stale()
    if os.getenv("SUZENT_RUN_MODE") == "service":
        app.state.service_resource_guard = asyncio.create_task(
            _monitor_service_resources(), name="service_resource_guard"
        )

    from suzent.config.paths import PROJECT_DIR
    from suzent.service.auto_update import run_auto_update

    app.state.auto_updater = asyncio.create_task(
        run_auto_update(PROJECT_DIR, service=os.getenv("SUZENT_RUN_MODE") == "service"),
        name="auto_updater",
    )

    try:
        from genai_prices import UpdatePrices

        UpdatePrices().start()
        logger.info("genai-prices background updater started")
    except Exception as e:
        logger.warning(f"Failed to start genai-prices updater: {e}")

    # Registration order is priority order under the reminder budget, so the
    # goal objective goes first: a large skill catalog crowding it out leaves
    # the agent working on a goal it can no longer see. A core-memory update is
    # delivered once, so it goes before anything that will be offered again.
    register_global_hook(plan_reminder_hook)
    register_global_hook(core_memory_reminder_hook)
    register_global_hook(message_origin_reminder_hook)
    register_global_hook(focal_board_reminder_hook)
    register_global_hook(skills_reminder_hook)
    register_global_hook(repository_agents_reminder_hook)
    register_per_turn_hook(_memory_rag_hook)

    from suzent.tools.browser.tool import BrowserSessionManager
    from suzent.config import CONFIG

    try:
        CONFIG.reload()
    except Exception as e:
        logger.error(f"Failed to reload config: {e}")

    try:
        BrowserSessionManager.get_instance().set_main_loop(asyncio.get_running_loop())
    except Exception as e:
        logger.error(f"Failed to set browser session loop: {e}")

    try:
        from suzent.core.mcp_store import migrate_from_db

        migrated = migrate_from_db()
        if migrated:
            logger.info(
                f"Migrated {migrated} MCP servers from database to mcp_servers.json"
            )
    except Exception as e:
        logger.warning(f"MCP store migration failed: {e}")

    db = get_database()
    try:
        # Load all stored secrets into os.environ via SecretManager
        from suzent.core.secrets import get_secret_manager

        sm = get_secret_manager()
        loaded_count = sm.inject_all_to_env()

        # Also load non-secret config blobs (e.g. _PROVIDER_CONFIG_)
        api_keys = db.get_api_keys() or {}
        for key, value in api_keys.items():
            if key.startswith("_") and value and key not in os.environ:
                os.environ[key] = value

        if loaded_count > 0:
            logger.info(f"Loaded {loaded_count} secrets via {sm.backend_name}")
    except Exception as e:
        logger.error(f"Failed to load secrets on startup: {e}")
        # Fallback: load non-secret config blobs only.
        try:
            api_keys = db.get_api_keys() or {}
            for key, value in api_keys.items():
                if key.startswith("_") and value:
                    os.environ[key] = value
        except Exception:
            pass

    async def init_background_services(cm, sb):
        """Run heavy initialization tasks (memory, channels, social, scheduler) in background.

        Each subsystem is isolated: memory init must not be skipped or blocked by a
        social-messaging failure (and vice versa). cm/sb may be None when social
        config failed to build — that's fine, memory and the rest still start.
        """
        if os.getenv("SUZENT_RUN_MODE") == "service":
            logger.info("Service memory initialization deferred until first use")
        else:
            try:
                await init_memory_system()
            except Exception as e:
                logger.error(f"Failed to initialize memory system: {e}")
        try:
            if cm is not None:
                await cm.start_all()
            if sb is not None:
                await sb.start()
            logger.info("Background services started successfully")
        except Exception as e:
            logger.error(f"Failed to start background services: {e}")

        global agent_inbox_dispatcher
        try:
            from suzent.core.agent_inbox import get_agent_inbox_dispatcher

            agent_inbox_dispatcher = get_agent_inbox_dispatcher()
            app.state.agent_inbox_dispatcher = agent_inbox_dispatcher
            await agent_inbox_dispatcher.start()
        except Exception as e:
            logger.error(f"Failed to start AgentInboxDispatcher: {e}")

        try:
            from suzent.core.mailbox import MailboxDigestRunner

            app.state.mailbox_digests = MailboxDigestRunner()
            await app.state.mailbox_digests.start()
        except Exception as e:
            logger.error(f"Failed to start Mailbox digest runner: {e}")

        try:
            from suzent.plugins.watchers import PluginWatcherRunner

            app.state.plugin_watchers = PluginWatcherRunner()
            await app.state.plugin_watchers.start()
        except Exception as e:
            logger.error(f"Failed to start plugin watchers: {e}")

        from suzent.core.background_commands import get_background_commands

        await get_background_commands().start()

        # Start scheduler
        global scheduler_brain
        try:
            scheduler_brain = SchedulerBrain(tick_interval=30.0)
            app.state.scheduler_brain = scheduler_brain
            await scheduler_brain.start()
            logger.info("SchedulerBrain started successfully")
        except Exception as e:
            logger.error(f"Failed to start SchedulerBrain: {e}")

        # Start heartbeat
        global heartbeat_runner
        try:
            heartbeat_runner = HeartbeatRunner(interval_minutes=1)
            app.state.heartbeat_runner = heartbeat_runner
            await heartbeat_runner.start()
        except Exception as e:
            logger.error(f"Failed to start HeartbeatRunner: {e}")

        app.state.background_services_ready = True
        logger.info("Application background services are ready")

    global node_manager
    node_manager = NodeManager()
    app.state.node_manager = node_manager

    try:
        from suzent.nodes.local_node import LocalNode

        local_node = LocalNode(display_name="Local PC")
        node_manager.register_node(local_node)
        cap_names = ", ".join(c.name for c in local_node.capabilities)
        logger.info(f"Local node registered: {cap_names}")
    except Exception as e:
        logger.warning(f"Failed to register local node: {e}")

    # Manager for outbound (click-to-pair) connections this device initiates.
    global outbound_manager, node_advertiser
    try:
        from suzent.nodes.outbound import OutboundConnectionManager

        outbound_manager = OutboundConnectionManager()
        app.state.outbound_manager = outbound_manager
    except Exception as e:
        logger.warning(f"Failed to init outbound manager: {e}")

    # Controller-side store of peers this device may drive (control-grant).
    try:
        from suzent.nodes.peer_store import get_peer_grant_store

        app.state.peer_store = get_peer_grant_store()
    except Exception as e:
        logger.warning(f"Failed to init peer store: {e}")

    # Advertise this server over mDNS so LAN peers can discover it.
    if getattr(CONFIG, "node_discovery_enabled", True):
        try:
            import socket as _socket

            from suzent.config import DEFAULT_PORT
            from suzent.nodes.discovery import SuzentAdvertiser

            node_advertiser = SuzentAdvertiser(
                port=int(getattr(app.state, "server_port", DEFAULT_PORT)),
                display_name=_socket.gethostname(),
            )
            app.state.node_advertiser = node_advertiser

            def _start_node_advertiser() -> None:
                try:
                    node_advertiser.start()
                except Exception as e:
                    logger.warning(f"Failed to start mDNS advertiser: {e}")

            asyncio.create_task(asyncio.to_thread(_start_node_advertiser))
        except Exception as e:
            logger.warning(f"Failed to start mDNS advertiser: {e}")

    logger.info("Node system initialized")

    # Before the duplicate-social guard below, which returns early. shutdown()
    # cancels the sweeper but leaves social_brain set, so on an in-process
    # restart that return would skip both the startup sweep and the periodic
    # one — leaving retention and the root quota unenforced until the process
    # itself restarts.
    #
    # Spilled output is otherwise pruned only when the next spill is written,
    # which is to say not at all once output stops overflowing.
    sweep_overflow_in_background()
    existing_sweeper = getattr(app.state, "overflow_sweeper", None)
    if existing_sweeper is None or existing_sweeper.done():
        app.state.overflow_sweeper = asyncio.create_task(
            sweep_overflow_periodically(), name="overflow_sweeper"
        )

    from suzent.core.worktree_manager import sweep_worktrees_periodically

    existing_wt_sweeper = getattr(app.state, "worktree_sweeper", None)
    if existing_wt_sweeper is None or existing_wt_sweeper.done():
        app.state.worktree_sweeper = asyncio.create_task(
            sweep_worktrees_periodically(), name="worktree_sweeper"
        )

    # Chats from before the JSONL logs get one; until then their first write
    # starts it.
    app.state.chat_log_import = asyncio.create_task(
        asyncio.to_thread(get_database().import_unlogged_chats),
        name="chat_log_import",
    )
    app.state.artifact_index_warmup = asyncio.create_task(
        _warm_artifact_index(app.state.chat_log_import), name="artifact_index_warmup"
    )

    # A stdio server's first launch can spend minutes installing its package;
    # do that now so chats skip it until it is ready rather than failing.
    try:
        from suzent.core import mcp_health, mcp_store

        mcp_health.warm_up(mcp_store.get_all())
    except Exception as e:
        logger.warning(f"MCP server warm-up failed to start: {e}")

    global social_brain, channel_manager
    if social_brain is not None:
        logger.warning("Social brain already initialized, skipping duplicate startup.")
        return

    # Build social objects best-effort. A failure here must NOT prevent the
    # background services (memory, scheduler, heartbeat, sync) from starting —
    # so the launch below is unconditional and outside this try.
    try:
        import json
        from suzent.config.paths import user_config_file

        config_path = user_config_file("social.json")
        social_config = {}

        if config_path.exists():
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    social_config = json.load(f)
                logger.info(f"Loaded social config from {config_path}")
            except Exception as e:
                logger.error(f"Failed to load social config: {e}")

        channel_manager, social_brain = _build_social_from_config(social_config)
        app.state.social_brain = social_brain

    except Exception as e:
        logger.error(f"Failed to initialize Social Messaging: {e}")

    # Launch heavy background init regardless of social outcome. cm/sb may be
    # None — init_background_services tolerates that.
    asyncio.create_task(init_background_services(channel_manager, social_brain))

    # Silently refresh model lists for all configured providers in the background.
    asyncio.create_task(
        _refresh_provider_models(getattr(app.state, "import_warmer", None))
    )


def ensure_app_data():
    """Ensure required user data directories exist."""
    from suzent.config import (
        CACHE_DIR,
        DATA_DIR,
        RUNTIME_DIR,
        SKILLS_ROOT_DIR,
        USER_CONFIG_DIR,
    )

    # Redirect LiteLLM's ChatGPT token storage into Suzent's own config dir.
    chatgpt_token_dir = USER_CONFIG_DIR / "chatgpt"
    os.environ.setdefault("CHATGPT_TOKEN_DIR", str(chatgpt_token_dir))

    logger.info("Starting app data verification")

    for target in [
        DATA_DIR,
        RUNTIME_DIR,
        CACHE_DIR,
        USER_CONFIG_DIR,
        SKILLS_ROOT_DIR,
    ]:
        if target.exists():
            logger.debug(f"Directory exists: {target}")
        else:
            logger.warning(f"Expected directory missing: {target}")
            # Attempt to create it so the app doesn't crash
            try:
                target.mkdir(parents=True, exist_ok=True)
                logger.info(f"Created empty directory: {target}")
            except Exception as e:
                logger.error(f"Failed to create directory {target}: {e}")

    logger.info("App data verification complete")


async def _stop(coro, name: str, timeout: float = 5.0):
    try:
        await asyncio.wait_for(coro, timeout=timeout)
    except asyncio.TimeoutError:
        logger.warning(f"{name} did not stop within {timeout}s, continuing shutdown")
    except Exception as e:
        logger.error(f"Error stopping {name}: {e}")


async def shutdown():
    """Cleanup services on application shutdown."""
    from suzent.memory.lifecycle import shutdown_memory_system
    from suzent.a2ui import pending as pending_questions

    logger.info("Application shutdown - cleaning up services")

    from suzent.core import run_resume

    # Before anything cancels a run: a run stopped from here on is continued
    # on the next start rather than forgotten.
    run_resume.mark_exiting()

    global \
        social_brain, \
        channel_manager, \
        node_manager, \
        node_advertiser, \
        outbound_manager, \
        scheduler_brain, \
        heartbeat_runner, \
        agent_inbox_dispatcher

    # Cancel any pending ask_question futures so their tasks can exit cleanly
    pending_questions.cancel_all()

    for task_name in (
        "service_resource_guard",
        "overflow_sweeper",
        "worktree_sweeper",
        "auto_updater",
        "run_resume",
    ):
        task = getattr(app.state, task_name, None)
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    from suzent.core.background_commands import get_background_commands

    await _stop(get_background_commands().stop(), "BackgroundCommands")
    if agent_inbox_dispatcher:
        await _stop(agent_inbox_dispatcher.stop(), "AgentInboxDispatcher")
    mailbox_digests = getattr(app.state, "mailbox_digests", None)
    if mailbox_digests is not None:
        await _stop(mailbox_digests.stop(), "MailboxDigestRunner")
    plugin_watchers = getattr(app.state, "plugin_watchers", None)
    if plugin_watchers is not None:
        await _stop(plugin_watchers.stop(), "PluginWatcherRunner")

    if node_advertiser:
        try:
            node_advertiser.stop()
        except Exception:
            pass

    if outbound_manager:
        await _stop(outbound_manager.stop_all(), "OutboundConnectionManager")

    if heartbeat_runner:
        await _stop(heartbeat_runner.stop(), "HeartbeatRunner")

    if scheduler_brain:
        await _stop(scheduler_brain.stop(), "SchedulerBrain")

    if social_brain:
        await _stop(social_brain.stop(), "SocialBrain")

    if channel_manager:
        await _stop(channel_manager.stop_all(), "ChannelManager")

    if node_manager:
        for node in list(node_manager.nodes.values()):
            if hasattr(node, "close"):
                try:
                    await node.close()
                except Exception:
                    pass
            node_manager.unregister_node(node.node_id)
        logger.info("Node system shut down")

    try:
        from suzent.core.task_registry import get_task_registry

        await get_task_registry().shutdown(timeout=3.0)
    except Exception as e:
        logger.error(f"Error shutting down task registry: {e}")

    try:
        from suzent.acp import get_acp_manager

        await _stop(get_acp_manager().shutdown(), "ACPManager")
    except Exception as e:
        logger.error(f"Error shutting down ACP manager: {e}")

    try:
        from suzent.tools.shell.host_process_registry import HostProcessRegistry

        HostProcessRegistry().shutdown()
    except Exception as e:
        logger.error(f"Error shutting down host background processes: {e}")

    await shutdown_memory_system()

    try:
        from suzent.tools.browser.tool import BrowserSessionManager

        from suzent.tools.browser.extension.session import session as extension_session
        from suzent.tools.browser.desktop import desktop_session

        await _stop(extension_session.close(), "BrowserExtension")
        await _stop(desktop_session.close(), "DesktopBrowser")
        await _stop(
            BrowserSessionManager.get_instance().close_session(), "BrowserSession"
        )
    except Exception as e:
        logger.error(f"Error shutting down browser session: {e}")

    # Gracefully shut down litellm's logging worker to avoid "Event loop is closed" noise
    try:
        from litellm.litellm_core_utils.logging_worker import GLOBAL_LOGGING_WORKER

        task = GLOBAL_LOGGING_WORKER._worker_task
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass
    except Exception:
        pass


# Loopback origins, at any port: the Vite dev server (127.0.0.1:18080) and a
# browser opened against the backend directly.
_LOOPBACK_ORIGIN_REGEX = r"https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?"

# The packaged desktop app does not serve its page from loopback. Electron
# serves it from the custom "suzent://app" scheme; Tauri v2 used
# "tauri://localhost" on macOS/Linux and "http://tauri.localhost" on Windows.
# None is a loopback origin, so leaving them out here would let development
# pass while the released app loses CORS access to its own backend. These are
# the same origins ``local_setup_request`` trusts for browser-extension setup.
_DESKTOP_ORIGIN_REGEX = r"suzent://app|tauri://localhost|https?://tauri\.localhost"


def _allowed_origin_regex() -> str:
    """Origins allowed to make cross-origin calls to this backend.

    ``SUZENT_ALLOWED_ORIGINS`` adds explicit origins, comma-separated, for
    anyone fronting the UI with their own static host or domain.
    """
    import re as _re

    extra = [
        o.strip().rstrip("/")
        for o in os.getenv("SUZENT_ALLOWED_ORIGINS", "").split(",")
        if o.strip()
    ]
    patterns = [_LOOPBACK_ORIGIN_REGEX, _DESKTOP_ORIGIN_REGEX] + [
        _re.escape(o) for o in extra
    ]
    return "|".join(patterns)


async def _warm_artifact_index(chat_log_import: asyncio.Task) -> None:
    """Read every transcript once at start, so the first Artifacts visit is quick."""
    from suzent.core.artifact_index import load_artifact_index

    try:
        # Chats get their log index here, and only indexed chats are cached.
        await chat_log_import
        await load_artifact_index()
    except Exception as exc:
        logger.warning("Artifact index warm-up failed: {}", exc)


async def _run_roster_sync(app) -> None:
    from suzent.config import DEFAULT_PORT
    from suzent.identity.store import get_identity_store
    from suzent.identity.sync import RosterSync
    from suzent.mobile.identity import follow_roster
    from suzent.nodes.discovery import discover_all
    from suzent.routes.mobile_routes import mobile_store_for

    async def peers() -> list[str]:
        port = int(getattr(app.state, "server_port", DEFAULT_PORT))
        found = await discover_all(port, probe=False)
        return [
            f"http://{peer['host']}:{peer['port']}"
            for peer in [*found["lan"], *found["tailscale"]]
            if peer.get("host") and peer.get("port")
        ]

    try:
        store = get_identity_store()
    except Exception as exc:
        logger.warning("Roster sync is off: {}", exc)
        return
    import httpx

    from suzent.core.secrets import get_secret_manager
    from suzent.identity.key_ledger import get_key_ledger
    from suzent.identity.key_share import exchange_keys, exchange_through_relay

    def relay() -> tuple[str, str | None] | None:
        service = getattr(app.state, "relay", None)
        return service.roster_endpoint() if service is not None else None

    from suzent.identity import peer_access
    from suzent.nodes.peer_store import get_peer_grant_store

    key_client = httpx.AsyncClient(timeout=5, trust_env=False)
    peer_store = getattr(app.state, "peer_store", None) or get_peer_grant_store()
    app.state.peer_store = peer_store

    async def share_keys(base: str, peer: str) -> None:
        await exchange_keys(
            key_client, store, get_key_ledger(), get_secret_manager(), base, peer
        )

    def device_tokens():
        node_manager = getattr(app.state, "node_manager", None)
        return node_manager.device_store if node_manager is not None else None

    async def after_swap(base: str, peer: str) -> None:
        await share_keys(base, peer)
        if (tokens := device_tokens()) is not None:
            await peer_access.fetch_access(
                key_client, store, peer_store, tokens, base, peer
            )

    async def through_relay() -> None:
        service = getattr(app.state, "relay", None)
        contact = service.peer_contact() if service is not None else None
        await peer_access.sync_contacts(key_client, store, peer_store, relay(), contact)
        if (endpoint := relay()) is not None:
            await exchange_through_relay(
                key_client, store, get_key_ledger(), get_secret_manager(), endpoint
            )

    from suzent.identity.rejoin import get_rejoin

    sync = RosterSync(
        store,
        peers,
        relay=relay,
        after_swap=after_swap,
        after_sync=through_relay,
        rejoin=get_rejoin(),
    )
    store.on_change(sync.poke)

    def follow() -> None:
        follow_roster(store, mobile_store_for(app))
        if (tokens := device_tokens()) is not None:
            peer_access.follow_roster(store, tokens, peer_store)

    store.on_change(follow)
    try:
        await asyncio.to_thread(follow)
    except Exception as exc:
        logger.warning("Could not apply the roster to paired phones: {}", exc)
    await sync.run()


@asynccontextmanager
async def lifespan(app):
    await startup()
    from suzent.core import phone_devices
    from suzent.routes.mobile_routes import mobile_store_for

    phone_devices.bind(lambda: mobile_store_for(app), asyncio.get_running_loop())
    from suzent.core.run_resume import resume_interrupted_runs

    app.state.run_resume = asyncio.create_task(resume_interrupted_runs())
    from suzent.config import USER_CONFIG_DIR
    from suzent.mobile.tls import MobileTLS
    from suzent.relay.service import RelayService

    app.state.roster_sync = asyncio.create_task(_run_roster_sync(app))
    app.state.mobile_tls = MobileTLS(app, USER_CONFIG_DIR / "mobile_tls")
    app.state.relay = RelayService(app, USER_CONFIG_DIR / "relay.json")
    try:
        await app.state.relay.start()
        if (USER_CONFIG_DIR / "mobile_tls/identity.pem").exists():
            try:
                await app.state.mobile_tls.start()
            except (OSError, ValueError):
                logger.warning(
                    "Mobile TLS unavailable; check saved identity and listener port"
                )
        yield
    finally:
        app.state.roster_sync.cancel()
        await app.state.relay.stop()
        await app.state.mobile_tls.stop()
        await shutdown()


app = Starlette(
    debug=True,
    lifespan=lifespan,
    routes=[
        *mobile_routes,
        *acp_pairing_routes,
        *acp_auth_routes,
        *client_routes,
        *resource_routes,
        Route("/health", health, methods=["GET"]),
        Route("/ready", readiness, methods=["GET"]),
        Route("/service/status", service_runtime_status, methods=["GET"]),
        Route("/service/stop", stop_service, methods=["POST"]),
        Route("/acp/agents", list_acp_agents, methods=["GET"]),
        Route(
            "/acp/agents/{agent_id}/install",
            install_acp_agent_adapter,
            methods=["POST"],
        ),
        Route("/acp/agents/{agent_id}/probe", probe_acp_agent, methods=["POST"]),
        Route(
            "/acp/agents/{agent_id}/authenticate",
            authenticate_acp_agent,
            methods=["POST"],
        ),
        Route("/acp/sessions", list_acp_sessions, methods=["GET"]),
        Route("/acp/sessions", create_acp_session, methods=["POST"]),
        Route("/acp/sessions/discover", discover_acp_sessions, methods=["GET"]),
        Route("/acp/sessions/adopt", adopt_acp_session, methods=["POST"]),
        Route("/acp/sessions/resume", resume_acp_session, methods=["POST"]),
        Route(
            "/acp/sessions/config",
            set_acp_session_config_option,
            methods=["POST"],
        ),
        Route("/acp/permissions", list_acp_permissions, methods=["GET"]),
        Route(
            "/acp/permissions/{request_id}",
            resolve_acp_permission,
            methods=["POST"],
        ),
        Route("/chat", chat, methods=["POST"]),
        Route("/chat/send", chat_send, methods=["POST"]),
        Route("/chat/live", live_stream, methods=["POST"]),
        Route("/chat/stop", stop_chat, methods=["POST"]),
        Route("/chat/extend-wait", extend_model_wait, methods=["POST"]),
        Route("/chat/steer", steer_chat, methods=["POST"]),
        Route("/chat/steer-send", steer_chat_send, methods=["POST"]),
        Route("/chat/deactivate-tool", deactivate_tool, methods=["POST"]),
        Route("/chat/compact", compact_chat, methods=["POST"]),
        Route("/chat/input-suggestion", get_input_suggestion, methods=["POST"]),
        Route("/chat/input-suggestion", get_saved_input_suggestion, methods=["GET"]),
        Route("/chat/retry", retry_chat, methods=["POST"]),
        Route(
            "/api/chats/{chat_id}/git-status",
            get_chat_git_status_route,
            methods=["GET"],
        ),
        Route(
            "/api/git/pull-requests/status",
            get_pull_request_statuses_route,
            methods=["POST"],
        ),
        Route("/api/chats/{chat_id}/fork", fork_chat_route, methods=["POST"]),
        Route("/commands", get_commands, methods=["GET"]),
        Route("/chats", get_chats, methods=["GET"]),
        Route("/chats", create_chat, methods=["POST"]),
        Route("/focal", get_focal_agent, methods=["GET"]),
        Route("/presence", post_presence, methods=["POST"]),
        Route("/focal/panel", get_focal_panel, methods=["GET"]),
        Route("/focal/chats", get_chat_states, methods=["GET"]),
        Route("/focal/todos/{todo_id:int}/answer", answer_todo, methods=["POST"]),
        Route("/focal/todos/{todo_id:int}/dismiss", dismiss_todo, methods=["POST"]),
        Route(
            "/focal/next-steps/{step_id:int}/start", start_next_step, methods=["POST"]
        ),
        Route(
            "/focal/next-steps/{step_id:int}/dismiss",
            dismiss_next_step,
            methods=["POST"],
        ),
        Route("/focal/wakeups/{job_id:int}", delete_focal_wakeup, methods=["DELETE"]),
        Route("/chats/{chat_id}/mark-read", mark_chat_read, methods=["POST"]),
        Route("/chats/{chat_id}/trace", start_chat_trace, methods=["POST"]),
        Route("/chats/{chat_id}/trace", get_chat_trace, methods=["GET"]),
        Route("/chats/{chat_id}/resolved", set_chat_resolved, methods=["POST"]),
        Route(
            "/chats/{chat_id}/permission-mode",
            get_permission_mode,
            methods=["GET"],
        ),
        Route(
            "/chats/{chat_id}/permission-mode",
            set_permission_mode,
            methods=["PUT"],
        ),
        Route(
            "/chats/{chat_id}/permission-state",
            get_chat_permission_state,
            methods=["GET"],
        ),
        Route(
            "/chats/{chat_id}/permission-explanations",
            get_chat_permission_explanations,
            methods=["GET"],
        ),
        Route(
            "/chats/{chat_id}/approvals/resolve",
            resolve_chat_approvals,
            methods=["POST"],
        ),
        Route("/chats/{chat_id}/project", move_chat_to_project, methods=["POST"]),
        Route("/chats/{chat_id}", get_chat, methods=["GET"]),
        Route("/chats/{chat_id}", update_chat, methods=["PUT"]),
        Route("/chats/{chat_id}", delete_chat, methods=["DELETE"]),
        Route("/permissions", get_permissions, methods=["GET"]),
        Route("/permissions/rules", create_permission_rule, methods=["POST"]),
        Route(
            "/permissions/rules/{rule_id}",
            delete_permission_rule,
            methods=["DELETE"],
        ),
        Route("/artifacts", list_artifacts, methods=["GET"]),
        Route("/projects", list_projects, methods=["GET"]),
        Route("/projects", create_project, methods=["POST"]),
        Route("/projects/{project_id}", update_project, methods=["PATCH"]),
        Route("/projects/{project_id}", delete_project, methods=["DELETE"]),
        Route("/projects/{project_id}/move-chats", move_all_chats, methods=["POST"]),
        Route("/projects/{project_id}/folders", list_project_folders, methods=["GET"]),
        Route("/project/goal", get_project_goal, methods=["GET"]),
        Route("/project/goal/action", update_project_goal, methods=["POST"]),
        Route("/project/tasks", get_project_tasks, methods=["GET"]),
        Route("/project/kanban", get_project_kanban, methods=["GET"]),
        Route("/project/tasks", create_project_task, methods=["POST"]),
        Route("/project/tasks/{task_id:int}", update_project_task, methods=["PATCH"]),
        Route("/project/tasks/{task_id:int}", delete_project_task, methods=["DELETE"]),
        Route("/config", get_config, methods=["GET"]),
        Route("/chatgpt/status", get_chatgpt_status, methods=["GET"]),
        Route("/chatgpt/login", start_chatgpt_login, methods=["POST"]),
        Route("/chatgpt/logout", logout_chatgpt, methods=["POST"]),
        Route("/preferences", save_preferences, methods=["POST"]),
        Route(
            "/config/default-permission-mode",
            save_default_permission_mode,
            methods=["PUT"],
        ),
        Route("/config/sandbox-global", save_global_sandbox_config, methods=["POST"]),
        Route(
            "/config/resume-after-restart",
            save_resume_after_restart,
            methods=["POST"],
        ),
        Route("/config/vector-memory", save_vector_memory, methods=["POST"]),
        Route("/config/api-keys", get_api_keys_status, methods=["GET"]),
        Route("/config/api-keys", save_api_keys, methods=["POST"]),
        Route(
            "/config/providers/{provider_id}/verify", verify_provider, methods=["POST"]
        ),
        Route(
            "/config/providers/refresh-models",
            refresh_all_provider_models,
            methods=["POST"],
        ),
        Route("/config/models/star", toggle_starred_model, methods=["POST"]),
        Route("/config/embedding-models", get_embedding_models, methods=["GET"]),
        Route("/config/cost/global", get_global_cost, methods=["GET"]),
        Route("/config/cost/daily", get_daily_cost, methods=["GET"]),
        Route("/config/cost/hourly", get_hourly_cost, methods=["GET"]),
        Route("/config/cost/activity-grid", get_activity_grid, methods=["GET"]),
        Route("/config/cost/models", get_models_cost, methods=["GET"]),
        Route("/config/cost/breakdowns", get_cost_breakdowns, methods=["GET"]),
        Route("/config/cost/activity", get_activity_cost, methods=["GET"]),
        Route("/config/cost/chat/{chat_id}", get_chat_cost, methods=["GET"]),
        Route("/config/role-models", get_role_models, methods=["GET"]),
        Route("/config/role-models", save_role_models, methods=["POST"]),
        Route("/config/voice", voice_settings, methods=["GET", "POST"]),
        Route("/voice/transcribe", dictation_endpoint, methods=["POST"]),
        Route("/config/voice/preview", voice_preview, methods=["POST"]),
        Route("/config/phone-alerts", phone_alert_settings, methods=["GET"]),
        Route("/config/phone-alerts/test", send_test_phone_alert, methods=["POST"]),
        Route("/config/role-suggestions", get_role_suggestions, methods=["GET"]),
        Route("/config/role-recommendations", role_recommendations, methods=["POST"]),
        Route(
            "/config/onboarding/check-connection",
            check_onboarding_connection,
            methods=["POST"],
        ),
        Route(
            "/config/onboarding/verify-model", verify_onboarding_model, methods=["POST"]
        ),
        Route("/config/providers/custom", save_custom_provider, methods=["POST"]),
        Route(
            "/config/providers/custom/{provider_id}",
            delete_custom_provider,
            methods=["DELETE"],
        ),
        Route("/config/capabilities/sync", sync_capabilities, methods=["POST"]),
        Route("/config/social", get_social_config, methods=["GET"]),
        Route("/config/social", save_social_config, methods=["POST"]),
        Route("/sync/auth/start", start_github_auth, methods=["POST"]),
        Route("/sync/auth/poll", poll_github_auth, methods=["POST"]),
        Route("/sync/auth/status", get_github_auth_status, methods=["GET"]),
        Route("/sync/auth/logout", logout_github_auth, methods=["POST"]),
        Route("/social/pairing", list_pairings, methods=["GET"]),
        Route("/social/pairing/approve", approve_pairing, methods=["POST"]),
        Route("/social/pairing/deny", deny_pairing, methods=["POST"]),
        Route("/social/setup/claims/{claim_id}", get_claim, methods=["GET"]),
        Route("/social/setup/{platform}", set_up_bot, methods=["POST"]),
        Route("/social/feishu/login", start_feishu_login, methods=["POST"]),
        Route("/social/feishu/login/{session_id}", poll_feishu_login, methods=["GET"]),
        Route("/social/wechat/login", start_wechat_login, methods=["POST"]),
        Route("/social/wechat/login/{session_id}", poll_wechat_login, methods=["GET"]),
        Route("/mcp_servers", list_mcp_servers, methods=["GET"]),
        Route("/mcp_servers", add_mcp_server, methods=["POST"]),
        Route("/mcp_servers/update", update_mcp_server, methods=["POST"]),
        Route("/mcp_servers/remove", remove_mcp_server, methods=["POST"]),
        Route("/mcp_servers/enabled", set_mcp_server_enabled, methods=["POST"]),
        Route("/mcp_servers/test", test_mcp_server, methods=["POST"]),
        Route("/sandbox/files", list_sandbox_files, methods=["GET"]),
        Route("/sandbox/mentions", search_file_mentions, methods=["GET"]),
        Route("/sandbox/read_file", read_sandbox_file, methods=["GET"]),
        Route("/sandbox/file", write_sandbox_file, methods=["POST", "PUT"]),
        Route("/sandbox/file", delete_sandbox_file, methods=["DELETE"]),
        Route("/sandbox/volumes", get_sandbox_volumes, methods=["GET"]),
        Route("/sandbox/serve", serve_sandbox_file, methods=["GET"]),
        Route(
            "/sandbox/serve/{chat_id}/{file_path:path}",
            serve_sandbox_file_wildcard,
            methods=["GET"],
        ),
        Route("/sandbox/upload", upload_files, methods=["POST"]),
        # Service control for clients that have no Tauri bridge -- the web
        # console. Not in AGENT_ALLOWED_PATHS, so a remote agent-scope token
        # cannot reach them; they need loopback or a full-scope token.
        Route("/ops/service/status", get_ops_status, methods=["GET"]),
        Route("/ops/service/restart", restart_ops_service, methods=["POST"]),
        Route("/ops/service/enabled", set_ops_service_enabled, methods=["POST"]),
        Route("/ops/logs", get_ops_logs, methods=["GET"]),
        Route("/system/version", get_system_version, methods=["GET"]),
        Route("/identity", identity_state, methods=["GET"]),
        Route("/identity", identity_create, methods=["POST"]),
        Route("/identity/profile", identity_rename, methods=["POST"]),
        Route("/identity/upgrade", identity_upgrade, methods=["POST"]),
        Route("/identity/rejoin", identity_rejoin_request, methods=["GET"]),
        Route("/identity/rejoin/answer", identity_rejoin_answer, methods=["POST"]),
        Route("/identity/rejoin/requests", identity_rejoin_requests, methods=["GET"]),
        Route("/identity/rejoin/requests", identity_rejoin_decide, methods=["POST"]),
        Route("/identity/rejoin/offer", identity_rejoin_offer, methods=["POST"]),
        Route("/identity/local-attest", identity_local_attest, methods=["POST"]),
        Route("/identity/enoxian", identity_enoxian, methods=["GET"]),
        Route("/identity/enoxian/join", identity_enoxian_join, methods=["POST"]),
        Route(
            "/identity/local-attest/requests",
            identity_local_attest_requests,
            methods=["GET"],
        ),
        Route(
            "/identity/local-attest/decide",
            identity_local_attest_decide,
            methods=["POST"],
        ),
        Route(
            "/identity/devices/{device_key}/preset",
            identity_set_preset,
            methods=["POST"],
        ),
        Route(
            "/identity/devices/{device_key}", identity_revoke_device, methods=["DELETE"]
        ),
        Route("/identity/link/add", identity_add_device, methods=["POST"]),
        Route("/identity/link/add", identity_add_device_state, methods=["GET"]),
        Route("/identity/link/nearby", identity_nearby, methods=["GET"]),
        Route(
            "/identity/link/add/decide", identity_add_device_decide, methods=["POST"]
        ),
        Route("/identity/link/join", identity_join, methods=["POST"]),
        Route("/identity/link/join", identity_join_state, methods=["GET"]),
        Route("/identity/link/join/confirm", identity_join_confirm, methods=["POST"]),
        Route("/identity/link/join/cancel", identity_join_cancel, methods=["POST"]),
        Route("/pair/{mailbox_id}/{slot}", pair_slot, methods=["GET", "POST"]),
        Route("/identity/device", identity_device, methods=["GET"]),
        Route("/identity/roster", identity_roster_swap, methods=["POST"]),
        Route("/identity/roster/v2", identity_roster_swap_v2, methods=["POST"]),
        Route("/identity/keys", identity_share_keys, methods=["POST"]),
        Route("/identity/keys/status", identity_keys_status, methods=["GET"]),
        Route("/identity/keys/local", identity_keys_local, methods=["POST"]),
        Route("/identity/access", identity_peer_access, methods=["POST"]),
        Route("/identity/removed/dismiss", identity_removed_dismiss, methods=["POST"]),
        Route("/identity/leave", identity_leave, methods=["POST"]),
        Route("/identity/security-key", identity_security_keys, methods=["GET"]),
        Route(
            "/identity/security-key/write",
            identity_security_key_write,
            methods=["POST"],
        ),
        Route(
            "/identity/security-key/restore",
            identity_security_key_restore,
            methods=["POST"],
        ),
        Route("/system/idle", get_system_idle, methods=["GET"]),
        Route("/system/files", list_host_files, methods=["GET"]),
        Route("/system/open_explorer", open_in_explorer, methods=["POST"]),
        Route("/system/host_path", host_path, methods=["POST"]),
        Route("/memory/core", get_core_memory, methods=["GET"]),
        Route("/memory/core", update_core_memory_block, methods=["PUT"]),
        Route("/memory/project-contexts", list_project_contexts, methods=["GET"]),
        Route("/memory/repository-context", get_repository_context, methods=["GET"]),
        Route(
            "/memory/project-contexts/{project_id}",
            update_project_context,
            methods=["PUT"],
        ),
        Route("/memory/archival", search_archival_memory, methods=["GET"]),
        Route(
            "/memory/archival/{memory_id}", delete_archival_memory, methods=["DELETE"]
        ),
        Route(
            "/memory/archival/{memory_id}/origin",
            get_archival_memory_origin,
            methods=["GET"],
        ),
        Route("/memory/recent", get_recent_memory_changes, methods=["GET"]),
        Route("/memory/lessons", get_learned_lessons, methods=["GET"]),
        Route("/memory/lessons/{lesson_id}", withdraw_lesson, methods=["DELETE"]),
        Route("/memory/chat/{chat_id}", get_chat_memory_activity, methods=["GET"]),
        Route(
            "/memory/chat/{chat_id}/recalled/{memory_id}",
            change_recalled_memory,
            methods=["PUT", "DELETE"],
        ),
        Route("/memory/stats", get_memory_stats, methods=["GET"]),
        Route("/memory/notebook", get_notebook_status, methods=["GET"]),
        Route("/memory/notebook/inspect", inspect_notebook_folder, methods=["POST"]),
        Route("/memory/notebook/location", set_notebook_location, methods=["POST"]),
        Route("/memory/notebook/open", open_notebook_folder, methods=["POST"]),
        Route("/memory/notebook/page", save_vault_page, methods=["PUT"]),
        Route("/memory/notebook/files", list_vault_files, methods=["GET"]),
        Route("/memory/notebook/page", get_vault_page, methods=["GET"]),
        Route("/memory/notebook/search", search_vault, methods=["GET"]),
        Route("/memory/notebook/history", get_vault_page_history, methods=["GET"]),
        Route("/memory/notebook/change", get_vault_page_change, methods=["GET"]),
        Route("/memory/notebook/restore", restore_vault_page, methods=["POST"]),
        Route("/memory/notebook/remote", get_vault_remote, methods=["GET"]),
        Route("/memory/notebook/remote", connect_vault_remote, methods=["POST"]),
        Route("/memory/notebook/remote/github", connect_vault_github, methods=["POST"]),
        Route(
            "/memory/notebook/remote/disconnect",
            disconnect_vault_remote,
            methods=["POST"],
        ),
        Route("/memory/notebook/remote/sync", sync_vault_remote, methods=["POST"]),
        Route("/memory/daily", list_memory_daily_logs, methods=["GET"]),
        Route("/memory/daily/{date}", get_memory_daily_log, methods=["GET"]),
        Route("/memory/file", get_memory_file, methods=["GET"]),
        Route("/memory/reindex", reindex_memories, methods=["POST"]),
        Route("/memory/dream/status", get_dream_status, methods=["GET"]),
        Route("/memory/consolidate", consolidate_memory, methods=["POST"]),
        Route("/memory/lint", lint_memory, methods=["POST"]),
        *external_agent_routes(),
        Route(
            "/session/{session_id}/state",
            get_session_state,
            methods=["GET"],
        ),
        Route("/plugins", list_plugins, methods=["GET"]),
        Route("/plugins/{name}/install", install_plugin, methods=["POST"]),
        Route("/plugins/{name}/remove", remove_plugin, methods=["POST"]),
        Route(
            "/plugins/{name}/binaries/{binary}/install",
            install_binary,
            methods=["POST"],
        ),
        Route(
            "/plugins/{name}/api/{path:path}",
            plugin_api,
            methods=["GET", "POST", "PUT", "DELETE"],
        ),
        WebSocketRoute("/plugins/{name}/ws/{path:path}", plugin_websocket),
        Route(
            "/plugins/{name}/integrations/{integration}/connect",
            connect_integration,
            methods=["POST"],
        ),
        Route(
            "/plugins/{name}/integrations/{integration}/disconnect",
            disconnect_integration,
            methods=["POST"],
        ),
        Route(
            "/plugins/{name}/integrations/{integration}/enabled",
            set_integration_enabled,
            methods=["POST"],
        ),
        Route("/skills", get_skills, methods=["GET"]),
        Route("/skills/reload", reload_skills, methods=["POST"]),
        Route("/skills/toggle", toggle_skill, methods=["POST"]),
        Route("/skills/draft", delete_skill_draft, methods=["DELETE"]),
        Route("/skills/{skill_name}/toggle", toggle_skill, methods=["POST"]),
        Route("/registry/mcp", search_mcp_registry, methods=["GET"]),
        Route("/registry/mcp/install", install_mcp_registry_server, methods=["POST"]),
        Route(
            "/browser/extension", extension_settings, methods=["GET", "POST", "DELETE"]
        ),
        Route("/browser/extension/connect", extension_connect_page),
        Route("/browser/extension/download", extension_download),
        WebSocketRoute("/ws/browser-extension", extension_websocket),
        WebSocketRoute("/ws/browser-desktop", desktop_browser_websocket),
        Route("/browser/settings", browser_settings_endpoint, methods=["GET", "POST"]),
        Route("/browser/status", browser_status_endpoint, methods=["GET", "POST"]),
        Route("/browser/preview-tab", browser_preview_tab_endpoint, methods=["POST"]),
        WebSocketRoute("/ws/browser", browser_websocket_endpoint),
        WebSocketRoute("/ws/voice", voice_websocket_endpoint),
        WebSocketRoute("/ws/dictate", live_dictation_websocket),
        WebSocketRoute("/ws/node", node_websocket_endpoint),
        Route("/nodes", list_nodes, methods=["GET"]),
        # Specific paths must precede /nodes/{node_id} so they aren't captured
        # as a node_id by the parametrized describe route.
        Route("/nodes/config", get_node_config, methods=["GET"]),
        Route("/nodes/config", save_node_config, methods=["POST"]),
        Route("/nodes/discover", discover_nodes, methods=["GET"]),
        Route("/nodes/connect", connect_node, methods=["POST"]),
        Route("/nodes/connect/stop", disconnect_node, methods=["POST"]),
        Route("/nodes/connections", list_connections, methods=["GET"]),
        # Control-grant: target-side bootstrap (auth-exempt) + operator approval
        # Control-grant: controller side
        Route("/nodes/peer-invoke", peer_invoke, methods=["POST"]),
        Route("/nodes/peer-files/{file_id}", serve_peer_file, methods=["GET"]),
        Route("/channels/suzent/inbound", suzent_channel_inbound, methods=["POST"]),
        Route("/channels/suzent/inbox", suzent_channel_inbox, methods=["POST"]),
        Route("/channels/suzent/session", suzent_channel_session, methods=["GET"]),
        Route("/channels/suzent/stop", suzent_channel_stop, methods=["POST"]),
        Route("/channels/suzent/whoami", suzent_channel_whoami, methods=["GET"]),
        # A2A (Agent2Agent) — open federation alongside the Suzent-native mesh.
        Route("/.well-known/agent-card.json", a2a_agent_card, methods=["GET"]),
        Route("/a2a/v1", a2a_rpc, methods=["POST"]),
        Route("/a2a/status", a2a_status, methods=["GET"]),
        Route("/a2a/status", a2a_save_status, methods=["POST"]),
        Route("/a2a/tasks", a2a_list_tasks, methods=["GET"]),
        Route("/a2a/agents", a2a_list_agents, methods=["GET"]),
        Route("/a2a/agents", a2a_add_agent, methods=["POST"]),
        Route("/a2a/agents/{agent_id}", a2a_update_agent, methods=["PATCH"]),
        Route("/a2a/agents/{agent_id}", a2a_remove_agent, methods=["DELETE"]),
        Route("/a2a/agents/{agent_id}/refresh", a2a_refresh_agent, methods=["POST"]),
        Route("/a2a/agents/{agent_id}/send", a2a_send_to_agent, methods=["POST"]),
        Route("/a2a/outbound", a2a_outbound_tasks, methods=["GET"]),
        Route(
            "/a2a/outbound/{agent_id}/{task_id}/refresh",
            a2a_refresh_outbound_task,
            methods=["POST"],
        ),
        Route(
            "/a2a/outbound/{agent_id}/{task_id}/cancel",
            a2a_cancel_outbound_task,
            methods=["POST"],
        ),
        Route(
            "/channels/suzent/grant-changed",
            suzent_channel_grant_changed,
            methods=["POST"],
        ),
        Route("/nodes/peers", list_peers, methods=["GET"]),
        Route("/nodes/peers/{peer_id}/invoke", invoke_peer, methods=["POST"]),
        Route(
            "/nodes/peers/{peer_id}/files/{file_id}",
            proxy_peer_file,
            methods=["GET"],
        ),
        Route(
            "/computers/{peer_id}/{path:path}",
            proxy_own_computer,
            methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        ),
        Route(
            "/nodes/peers/{peer_id}/capabilities",
            peer_capabilities,
            methods=["GET"],
        ),
        Route("/nodes/peers/{peer_id}/mode", set_peer_mode, methods=["POST"]),
        Route("/nodes/peers/{peer_id}/remove", remove_peer, methods=["POST"]),
        Route("/nodes/peers/{peer_id}/trigger", trigger_peer, methods=["POST"]),
        # Zero-install browser node: open this URL on a phone or TV.
        Route("/node", browser_node_page, methods=["GET"]),
        Route("/nodes/pending", list_pending_nodes, methods=["GET"]),
        Route(
            "/nodes/pending/{pairing_code}/approve",
            approve_pending_node,
            methods=["POST"],
        ),
        Route(
            "/nodes/pending/{pairing_code}/deny", deny_pending_node, methods=["POST"]
        ),
        Route("/nodes/devices", list_approved_devices, methods=["GET"]),
        Route("/nodes/unauthorized", list_unauthorized_triggers, methods=["GET"]),
        Route("/nodes/host-token", create_host_token, methods=["POST"]),
        Route("/nodes/devices/{device_id}/revoke", revoke_device, methods=["POST"]),
        Route("/nodes/devices/{device_id}/status", set_device_status, methods=["POST"]),
        Route("/nodes/{node_id}", describe_node, methods=["GET"]),
        Route("/nodes/{node_id}/invoke", invoke_node_command, methods=["POST"]),
        Route("/cron/jobs", list_cron_jobs, methods=["GET"]),
        Route("/cron/jobs", create_cron_job, methods=["POST"]),
        Route("/cron/jobs/{job_id:int}", update_cron_job, methods=["PUT"]),
        Route("/cron/jobs/{job_id:int}", delete_cron_job, methods=["DELETE"]),
        Route("/cron/jobs/{job_id:int}/trigger", trigger_cron_job, methods=["POST"]),
        Route("/cron/presets/install", install_cron_presets, methods=["POST"]),
        Route("/cron/status", get_cron_status, methods=["GET"]),
        Route("/cron/notifications", get_cron_notifications, methods=["GET"]),
        Route("/cron/jobs/{job_id:int}/runs", get_cron_job_runs, methods=["GET"]),
        Route(
            "/cron/jobs/{job_id:int}/webhook/regenerate",
            regenerate_webhook,
            methods=["POST"],
        ),
        Route("/hooks/{token}", receive_webhook, methods=["POST"]),
        Route("/mailbox/items", list_mailbox_items_route, methods=["GET"]),
        Route("/mailbox/unread", mailbox_unread_route, methods=["GET"]),
        Route("/mailbox/unread", mark_mailbox_unread_route, methods=["POST"]),
        Route("/mailbox/read", mark_mailbox_read_route, methods=["POST"]),
        Route(
            "/mailbox/items/{item_id:int}/route",
            route_mailbox_item_route,
            methods=["POST"],
        ),
        Route(
            "/mailbox/items/{item_id:int}",
            get_mailbox_item_route,
            methods=["GET"],
        ),
        Route(
            "/mailbox/items/{item_id:int}",
            delete_mailbox_item_route,
            methods=["DELETE"],
        ),
        Route("/mailbox/rules", list_mailbox_rules_route, methods=["GET"]),
        Route(
            "/mailbox/rules/{rule_id:int}",
            update_mailbox_rule_route,
            methods=["PUT"],
        ),
        Route(
            "/mailbox/rules/{rule_id:int}",
            delete_mailbox_rule_route,
            methods=["DELETE"],
        ),
        Route("/mailbox/endpoint", get_mailbox_endpoint_route, methods=["GET"]),
        Route(
            "/mailbox/endpoint/rotate",
            rotate_mailbox_endpoint_route,
            methods=["POST"],
        ),
        Route("/heartbeat/status", get_heartbeat_status, methods=["GET"]),
        Route("/heartbeat/enable", enable_heartbeat, methods=["POST"]),
        Route("/heartbeat/disable", disable_heartbeat, methods=["POST"]),
        Route("/heartbeat/trigger", trigger_heartbeat, methods=["POST"]),
        Route("/heartbeat/md", get_heartbeat_md, methods=["GET"]),
        Route("/heartbeat/md", save_heartbeat_md, methods=["PUT"]),
        Route("/heartbeat/interval", set_heartbeat_interval, methods=["PUT", "POST"]),
        Route("/heartbeat/config", get_heartbeat_global_config, methods=["GET"]),
        Route("/heartbeat/config", save_heartbeat_global_config, methods=["POST"]),
        Route("/canvas/{chat_id}/action", a2ui_action, methods=["POST"]),
        Route("/canvas/{chat_id}/answer", a2ui_answer, methods=["POST"]),
        Route("/canvas/{chat_id}/save", a2ui_save, methods=["POST"]),
        Route("/events/stream", event_bus_stream, methods=["GET"]),
        Route("/subagents/active", list_active_subagents, methods=["GET"]),
        Route("/background-tasks/stream", stream_background_tasks, methods=["GET"]),
        Route("/background-tasks", list_background_tasks, methods=["GET"]),
        Route("/background-tasks/{task_id}", get_background_task, methods=["GET"]),
        Route(
            "/background-tasks/{task_id}/stop", stop_background_task, methods=["POST"]
        ),
        Route("/subagents/stream", stream_subagents, methods=["GET"]),
        Route("/subagents/clear-stuck", clear_stuck_subagents_route, methods=["POST"]),
        Route("/subagents/{task_id}/steer", steer_subagent_route, methods=["POST"]),
        Route("/subagents", list_subagents, methods=["GET"]),
        Route("/subagents/{task_id}", get_subagent, methods=["GET"]),
        Route("/subagents/{task_id}/stop", stop_subagent_route, methods=["POST"]),
        # Last: the SPA catch-all must not shadow an API route. Empty when the
        # bundle is not built in or SUZENT_SERVE_HEADLESS is set.
        *webui_routes(),
    ],
    middleware=[
        Middleware(
            CORSMiddleware,
            # Not "*": loopback is a trusted caller here, so a wildcard lets any
            # web page in the user's browser drive this API and read the replies.
            # The web UI is served from this same origin and needs no CORS at
            # all; the allowance exists for the Vite dev server and for an
            # origin the operator names explicitly.
            allow_origin_regex=_allowed_origin_regex(),
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["ETag"],
        ),
        # Loopback is trusted (local app); remote callers need a valid node
        # token. Keeps the API safe when node_lan_bind exposes it on the network.
        Middleware(AuthBoundaryMiddleware),
        Middleware(SelectiveGZipMiddleware),
    ],
)


def _bind_ipv6_loopback(bind_port: int):
    """Best-effort companion IPv6 loopback socket for `http://localhost:<port>`.

    The frontend routes long-lived streams through `localhost` to keep their
    connection pool separate from `127.0.0.1`. On Windows `localhost` resolves
    to `::1` first; without an IPv6 listener every new stream connection stalls
    waiting for the `::1` SYN to fail before falling back to IPv4.
    """
    import socket as _socket

    if not getattr(_socket, "has_ipv6", False):
        return None
    sock = None
    try:
        sock = _socket.socket(_socket.AF_INET6, _socket.SOCK_STREAM)
        if hasattr(_socket, "IPV6_V6ONLY"):
            sock.setsockopt(_socket.IPPROTO_IPV6, _socket.IPV6_V6ONLY, 1)
        if sys.platform == "win32":
            sock.setsockopt(_socket.SOL_SOCKET, _socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(_socket.SOL_SOCKET, _socket.SO_REUSEADDR, 1)
        sock.bind(("::1", bind_port))
        sock.listen()
        sock.set_inheritable(True)
        return sock
    except OSError as exc:
        if sock is not None:
            sock.close()
        logger.debug(
            f"IPv6 loopback companion bind on [::1]:{bind_port} skipped: {exc}"
        )
        return None


if __name__ == "__main__":
    import datetime

    import uvicorn

    # File logging in runtime dir (stdout must stay clean for Tauri port detection)
    try:
        from suzent.config import RUNTIME_DIR

        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        debug_log = RUNTIME_DIR / "suzent_startup.log"
        from loguru import logger as _debug_logger

        _debug_logger.add(
            str(debug_log), rotation="10 MB", retention=2, level="DEBUG", diagnose=False
        )
        _debug_logger.info(
            f"--- SERVER PROCESS STARTING AT {datetime.datetime.now()} ---"
        )
    except Exception:
        pass

    ensure_app_data()

    from suzent.config import DEFAULT_PORT, MESH_PORT

    _port_str = os.getenv("SUZENT_PORT", "").strip()
    port = int(_port_str) if _port_str else DEFAULT_PORT
    host = os.getenv("SUZENT_HOST", "0.0.0.0")
    # The desktop app pins SUZENT_HOST=127.0.0.1 (loopback only). When the user
    # opts into the node mesh, bind all interfaces so peer devices can reach the
    # node WebSocket (still reachable on loopback for the local app).
    from suzent.config import CONFIG as _CFG
    from suzent.nodes.discovery import resolve_mesh_bind

    mesh_enabled = bool(getattr(_CFG, "node_lan_bind", False))
    original_host, original_port = host, port
    # The desktop app always sets SUZENT_PORT, but only as a hint for its child
    # backend; any other SUZENT_PORT is the user's choice and must be honoured.
    desktop_child = os.getenv("SUZENT_RUN_MODE") == "desktop-child"
    port_is_explicit = bool(_port_str) and not desktop_child
    host, port = resolve_mesh_bind(
        host,
        port,
        enabled=mesh_enabled,
        default_port=MESH_PORT,
        port_is_explicit=port_is_explicit,
    )
    if mesh_enabled:
        if host != original_host:
            logger.info(
                f"node_lan_bind enabled: binding {host} instead of {original_host} "
                f"so peer devices can reach this server"
            )
        if port != original_port:
            logger.info(f"node_lan_bind enabled: using stable mesh port {MESH_PORT}")

    def write_port_file(effective_port: int) -> None:
        """Write the effective port to a file for CLI discovery."""
        from suzent.config import RUNTIME_DIR

        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        port_file = RUNTIME_DIR / "server.port"
        try:
            port_file.write_text(str(effective_port), encoding="utf-8")
        except Exception:
            pass

    def remove_port_file() -> None:
        """Remove the port file on shutdown."""
        from suzent.config import RUNTIME_DIR

        port_file = RUNTIME_DIR / "server.port"
        try:
            if port_file.exists():
                port_file.unlink()
        except Exception:
            pass
        try:
            from suzent.tools.browser.desktop import desktop_bridge

            desktop_bridge.unpublish()
        except OSError:
            pass

    def report_port(effective_port: int) -> None:
        """Report the server port via multiple channels for reliability."""
        port_msg = f"SERVER_PORT:{effective_port}"
        logger.critical(port_msg)
        print(port_msg, flush=True)
        try:
            sys.stdout.buffer.write(f"{port_msg}\n".encode("utf-8"))
            sys.stdout.buffer.flush()
        except Exception:
            pass

        # Write to file for CLI discovery
        write_port_file(effective_port)
        try:
            from suzent.tools.browser.desktop import desktop_bridge

            desktop_bridge.publish(effective_port)
        except OSError as error:
            logger.warning(f"The desktop app's browser cannot connect: {error}")

    import socket as _socket
    import threading

    # Pre-bind a socket before entering the asyncio event loop.
    # For port=0, this lets the OS choose a port dynamically so we can report it early.
    # For explicit ports (e.g., 8000), this verifies the port is available immediately,
    # and if it fails (e.g., Windows Hyper-V reserved ports), we can forceful exit
    # before uvicorn/tokio start up, avoiding PyO3 panics during graceful shutdown.
    def _bind(bind_host: str, bind_port: int) -> _socket.socket:
        sock = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        try:
            # On Windows SO_REUSEADDR lets a second server bind a port that is
            # already listening, so two backends silently split the requests.
            if sys.platform == "win32":
                sock.setsockopt(_socket.SOL_SOCKET, _socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(_socket.SOL_SOCKET, _socket.SO_REUSEADDR, 1)
            sock.bind((bind_host, bind_port))
            sock.listen()
        except OSError:
            sock.close()
            raise
        return sock

    def _loopback_answers(probe_port: int) -> bool:
        try:
            with _socket.create_connection(("127.0.0.1", probe_port), timeout=0.5):
                return True
        except OSError:
            return False

    _sock = None
    _sock6 = None
    try:
        try:
            # On Windows a server listening on 127.0.0.1 alone does not stop a
            # 0.0.0.0 bind, yet it still takes every loopback connection, so
            # the window would talk to it instead of us.
            if desktop_child and port != original_port and _loopback_answers(port):
                raise OSError(f"another server answers on 127.0.0.1:{port}")
            _sock = _bind(host, port)
        except OSError as e:
            # Another Suzent (an older install, or a service from a checkout)
            # holding the mesh port must not stop the desktop app opening.
            if not (desktop_child and port != original_port):
                raise
            logger.warning(
                f"Mesh port {port} is in use ({e}); this window runs on "
                f"{original_host} without the device mesh until that port is free"
            )
            host, port = original_host, original_port
            _sock = _bind(host, port)
        _sock.set_inheritable(True)
        effective_port = _sock.getsockname()[1]
        if host in ("127.0.0.1", "0.0.0.0"):
            _sock6 = _bind_ipv6_loopback(effective_port)
        report_port(effective_port)
        app.state.server_host = host
        app.state.server_port = effective_port
        if port == 0:
            logger.info(f"Dynamic port assigned: {effective_port}")
    except OSError as e:
        logger.critical(f"Failed to bind to {host}:{port}: {e}")
        logger.critical(
            "Please set the SUZENT_PORT environment variable to a different port (e.g. set SUZENT_PORT=8001)"
        )
        for s in (_sock6, _sock):
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass
        # Exit forcefully to prevent PyO3 panics during graceful shutdown if we haven't fully initialized
        os._exit(1)
    except Exception:
        for s in (_sock6, _sock):
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass
        raise

    def watch_event_loop(
        loop: asyncio.AbstractEventLoop, stall_s: float = 10.0
    ) -> None:
        """Log the loop thread's stack when the event loop stops turning.

        A blocking call on the loop leaves the port open but answers nothing,
        which from outside looks like a backend that never started.
        """
        import time
        import traceback

        loop_thread = threading.get_ident()
        last_beat = [time.monotonic()]

        def beat() -> None:
            last_beat[0] = time.monotonic()
            loop.call_later(1.0, beat)

        loop.call_soon_threadsafe(beat)

        def watch() -> None:
            reported = 0.0
            while True:
                time.sleep(1.0)
                stalled = time.monotonic() - last_beat[0]
                if stalled < stall_s:
                    reported = 0.0
                    continue
                if stalled - reported < 30.0 and reported:
                    continue
                reported = stalled
                frame = sys._current_frames().get(loop_thread)
                stack = "".join(traceback.format_stack(frame)) if frame else "?"
                logger.warning(
                    f"Event loop blocked for {stalled:.0f}s; it is at:\n{stack}"
                )

        threading.Thread(target=watch, name="loop-watchdog", daemon=True).start()

    async def main():
        from suzent.core.default_executor import install_non_joining_default_executor

        install_non_joining_default_executor(asyncio.get_running_loop())
        watch_event_loop(asyncio.get_running_loop())
        from suzent.core.executor_watchdog import watch_default_executor

        watch_default_executor(asyncio.get_running_loop())
        if port == 0 or desktop_child:
            # Start process-lifetime monitors only when launched by Tauri (port=0 mode).
            # These threads must be started inside the async loop so os._exit() doesn't
            # fire before the event loop is running.
            def monitor_stdin():
                try:
                    if not sys.stdin.read(1):
                        if sys.platform == "win32":
                            logger.info(
                                "Backend stdin closed on Windows; keeping server alive."
                            )
                            return
                        os._exit(0)
                except Exception:
                    if sys.platform == "win32":
                        logger.info(
                            "Backend stdin monitor failed on Windows; keeping server alive."
                        )
                        return
                    os._exit(0)

            def monitor_parent(pid):
                import subprocess
                import time

                logger.info(f"Starting parent monitor for PID {pid}")

                while True:
                    try:
                        if sys.platform == "win32":
                            result = subprocess.run(
                                [
                                    "tasklist",
                                    "/FI",
                                    f"PID eq {pid}",
                                    "/FO",
                                    "CSV",
                                    "/NH",
                                ],
                                stdin=subprocess.DEVNULL,
                                capture_output=True,
                                text=True,
                                timeout=5,
                                check=False,
                                creationflags=getattr(
                                    subprocess, "CREATE_NO_WINDOW", 0
                                ),
                            )
                            exists = str(pid) in result.stdout
                        else:
                            os.kill(pid, 0)
                            exists = True
                    except OSError:
                        exists = False
                    except Exception as e:
                        logger.error(f"Parent monitor failed: {e}")
                        return

                    if not exists:
                        logger.critical(f"Parent process {pid} died. Shutting down.")
                        os._exit(0)
                    time.sleep(1)

            # On Windows, monitor_stdin already ignores EOF (relying on
            # SUZENT_PARENT_PID instead). Leaving a thread blocked in
            # sys.stdin.read(1) holds the kernel pipe lock in npfs.sys and
            # deadlocks child processes (such as Git for Windows) that inherit
            # stdin.
            if sys.platform != "win32":
                threading.Thread(target=monitor_stdin, daemon=True).start()

            parent_pid_raw = os.getenv("SUZENT_PARENT_PID", "").strip()
            parent_pid = int(parent_pid_raw) if parent_pid_raw.isdigit() else None
            if parent_pid is None and sys.platform != "win32":
                parent_pid = os.getppid()

            if parent_pid is not None:
                threading.Thread(
                    target=monitor_parent, args=(parent_pid,), daemon=True
                ).start()
            else:
                logger.info(
                    "Parent PID monitor disabled on Windows (SUZENT_PARENT_PID not set)."
                )

        # Use port=0 in config so uvicorn doesn't try to bind (we pass the socket).
        # _sock is closed in the finally block if uvicorn never takes ownership.
        bind_port = 0 if _sock else effective_port
        config = uvicorn.Config(
            app,
            host=host,
            port=bind_port,
            log_level=log_level.lower(),
            # Leave logging alone: setup_logging has already pointed the root
            # logger at loguru, and uvicorn's own config would install
            # handlers that write its lines in a second shape.
            log_config=None,
            ws="wsproto",
            timeout_graceful_shutdown=5,  # force-close lingering SSE connections after 5s
        )
        server = uvicorn.Server(config)
        app.state.uvicorn_server = server
        sockets = [s for s in (_sock, _sock6) if s is not None] or None
        try:
            await server.serve(sockets=sockets)
        finally:
            for s in (_sock6, _sock):
                if s is not None:
                    try:
                        s.close()
                    except OSError:
                        # Expected: uvicorn already closed the socket on normal shutdown
                        pass
                    except Exception as e:
                        logger.debug(f"Error closing pre-bound socket: {e}")

            # Clean up port file
            remove_port_file()

    if port == 0:
        logger.info(
            f"Starting Suzent server with dynamic port assignment (port={effective_port})..."
        )
    else:
        logger.info(f"Starting Suzent server on http://{host}:{effective_port}")

    from suzent.core import run_resume

    run_resume.enable_relaunch()
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        # Graceful shutdown timed out or was interrupted a second time — force exit.
        os._exit(0)
    if (
        run_resume.restart_requested()
        or os.environ.get("SUZENT_SERVICE_RECYCLE") == "1"
    ):
        run_resume.relaunch_backend(effective_port)
    # Interpreter exit joins worker threads and runs every job still queued on
    # them (git status probes, tool calls), which can keep a stopped server
    # alive until the desktop app kills it and its subprocesses are orphaned.
    logger.info("Server stopped; exiting")
    logger.complete()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)
