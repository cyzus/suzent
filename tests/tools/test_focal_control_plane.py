import asyncio
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from pydantic_ai.messages import ModelRequest, UserPromptPart

from suzent.core import agent_inbox, chat_processor, chat_status, focal_agent
from suzent.core.background_commands import BackgroundCommands
from suzent.core.focal_agent import FOCAL_CHAT_ID, get_or_create_focal_chat
from suzent.core.stream_registry import StreamControl, stream_controls
from suzent.core.system_reminder import wrap_in_system_reminder
from suzent.database import ChatDatabase
from suzent.tools.agents import agent_lifecycle_tools
from suzent.tools.agents.agent_lifecycle_tools import AgentListTool, AgentReadTool
from suzent.tools.base import ToolErrorCode
from suzent.tools.focal import dispatch
from suzent.tools.focal.dispatch import FocalDispatchTool


@pytest.fixture
def db(temp_db: ChatDatabase, monkeypatch: pytest.MonkeyPatch) -> ChatDatabase:
    for module in (
        chat_status,
        focal_agent,
        agent_lifecycle_tools,
        dispatch,
        agent_inbox,
    ):
        monkeypatch.setattr(module, "get_database", lambda: temp_db)
    monkeypatch.setattr(focal_agent, "running_chat_ids", lambda: set())
    monkeypatch.setattr(
        agent_lifecycle_tools,
        "get_peer_agent_transport",
        lambda: SimpleNamespace(list_agents=lambda: [], peer_id=lambda _id: None),
    )
    monkeypatch.setattr(agent_lifecycle_tools.agent_bridge, "list_agents", lambda: [])
    monkeypatch.setattr(
        "suzent.core.chat_status._pending_question_chats", lambda: set()
    )
    monkeypatch.setattr(
        "suzent.core.background_commands.get_background_commands",
        lambda: BackgroundCommands(),
    )
    monkeypatch.setattr("suzent.core.subagent_runner.list_active_tasks", lambda: [])
    return temp_db


def _ctx(
    chat_id: str,
    *,
    messages: list | None = None,
    turn_start_index: int | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        deps=SimpleNamespace(chat_id=chat_id, turn_start_index=turn_start_index),
        messages=messages or [],
    )


# ─── P2: agent_list filters & runtime status visibility ──────────────────────


def test_agent_list_filters_by_project_waiting_and_open_tasks(db, monkeypatch) -> None:
    monkeypatch.setattr(agent_lifecycle_tools, "_agent_is_active", lambda _cid: False)
    get_or_create_focal_chat()
    p_docs = db.create_project("Docs", "docs")
    p_ops = db.create_project("Ops", "ops")

    c_waiting = db.create_chat("Waiting reply", {}, project_id=p_docs)
    db.update_chat_status(c_waiting, waiting_on_user=True, waiting_reason="Pick option")

    c_open_task = db.create_chat("Open task", {}, project_id=p_docs)
    db.create_task(p_docs, "Draft", "", chat_id=c_open_task, status="in_progress")

    c_done_task = db.create_chat("Done task", {}, project_id=p_docs)
    done = db.create_task(p_docs, "Old", "", chat_id=c_done_task, status="in_progress")
    db.update_task(done.id, status="completed")

    c_ops_blocked = db.create_chat("Ops blocked", {}, project_id=p_ops)
    t_blocked = db.create_task(p_ops, "Deploy", "", chat_id=c_ops_blocked)
    db.update_task(
        t_blocked.id,
        status="blocked",
        waiting_kind="user",
        waiting_reason="Approve prod",
    )

    # Filter by project slug
    by_slug = AgentListTool().forward(
        _ctx(FOCAL_CHAT_ID), status="recent", project_id="docs"
    )
    assert by_slug.success
    assert {r["agent_id"] for r in by_slug.metadata["agents"]} == {
        c_waiting,
        c_open_task,
        c_done_task,
    }

    # Filter by waiting_only across all projects
    waiting = AgentListTool().forward(
        _ctx(FOCAL_CHAT_ID), status="recent", waiting_only=True
    )
    assert waiting.success
    assert {r["agent_id"] for r in waiting.metadata["agents"]} == {
        c_waiting,
        c_ops_blocked,
    }
    assert "WAITING ON USER (reply: Pick option)" in waiting.message
    assert "WAITING ON USER (task: Approve prod)" in waiting.message

    # Filter by has_open_tasks
    open_tasks = AgentListTool().forward(
        _ctx(FOCAL_CHAT_ID), status="recent", has_open_tasks=True
    )
    assert open_tasks.success
    assert {r["agent_id"] for r in open_tasks.metadata["agents"]} == {
        c_open_task,
        c_ops_blocked,
    }

    # Combined filters: project + waiting_only + has_open_tasks
    combined = AgentListTool().forward(
        _ctx(FOCAL_CHAT_ID),
        status="recent",
        project_id=p_ops,
        waiting_only=True,
        has_open_tasks=True,
    )
    assert combined.success
    assert [r["agent_id"] for r in combined.metadata["agents"]] == [c_ops_blocked]

    # Non-focal chat cannot query another project
    denied = AgentListTool().forward(_ctx(c_waiting), status="recent", project_id="ops")
    assert not denied.success
    assert denied.error_code == ToolErrorCode.PERMISSION_DENIED

    # status='acp' rejects session filters
    bad_acp = AgentListTool().forward(
        _ctx(FOCAL_CHAT_ID), status="acp", waiting_only=True
    )
    assert not bad_acp.success
    assert bad_acp.error_code == ToolErrorCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_agent_list_and_read_surface_background_commands_subagents_and_turn_elapsed(
    db, monkeypatch
) -> None:
    get_or_create_focal_chat()
    p_id = db.create_project("Lab", "lab")
    chat_id = db.create_chat("Batch job", {}, project_id=p_id)

    # Running background shell command (started 125s ago)
    bg = BackgroundCommands()
    bg.register(chat_id, "cmd_42", "Run pytest integration suite", "host")
    bg._commands["shell_cmd_42"].started_at = (
        datetime.now(timezone.utc) - timedelta(seconds=125)
    ).isoformat()
    monkeypatch.setattr(
        "suzent.core.background_commands.get_background_commands", lambda: bg
    )

    # Running child sub-agent (started 65s ago)
    fake_sub = SimpleNamespace(
        task_id="sub_9",
        parent_chat_id=chat_id,
        chat_id="subagent-sub_9",
        description="Analyze failure logs",
        status="running",
        started_at=datetime.now() - timedelta(seconds=65),
    )
    monkeypatch.setattr(
        "suzent.core.subagent_runner.list_active_tasks", lambda: [fake_sub]
    )

    # Active stream control (started 45s ago)
    control = StreamControl()
    control.started_at = time.monotonic() - 45
    monkeypatch.setitem(stream_controls, chat_id, control)

    listed = AgentListTool().forward(
        _ctx(FOCAL_CHAT_ID), status="recent", project_id="lab"
    )
    assert listed.success
    rec = listed.metadata["agents"][0]
    assert rec["status"] == "active"
    assert rec["turn_elapsed_seconds"] >= 44
    assert len(rec["running_commands"]) == 1
    assert rec["running_commands"][0]["command_id"] == "cmd_42"
    assert rec["running_commands"][0]["elapsed_seconds"] >= 120
    assert len(rec["running_subagents"]) == 1
    assert rec["running_subagents"][0]["task_id"] == "sub_9"
    assert rec["running_subagents"][0]["elapsed_seconds"] >= 60
    assert "cmd_42" in listed.message
    assert "Analyze failure logs" in listed.message

    read = await AgentReadTool().forward(_ctx(FOCAL_CHAT_ID), agent_id=chat_id)
    assert read.success
    assert read.metadata["turn_elapsed_seconds"] >= 44
    assert len(read.metadata["running_commands"]) == 1
    assert len(read.metadata["running_subagents"]) == 1
    assert "Running in background:" in read.message
    assert "Run pytest integration suite" in read.message


# ─── P3: agent_dispatch attachments & model_override ─────────────────────────


@pytest.mark.asyncio
async def test_dispatch_passes_explicit_and_auto_turn_attachments(
    db, monkeypatch, tmp_path
) -> None:
    enqueued: list[dict] = []

    def fake_enqueue(**kwargs):
        enqueued.append(kwargs)
        return {"message_id": f"msg-{len(enqueued)}", "status": "pending"}, True

    monkeypatch.setattr("suzent.core.agent_inbox.enqueue_agent_message", fake_enqueue)
    get_or_create_focal_chat()
    p_id = db.create_project("Design", "design")
    existing_chat = db.create_chat("UI polish", {}, project_id=p_id)

    img = tmp_path / "shot.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    doc = tmp_path / "spec.md"
    doc.write_text("# Spec\n", encoding="utf-8")

    # 1) Explicit attachments to a new session
    res_new = await FocalDispatchTool().forward(
        _ctx(FOCAL_CHAT_ID),
        agent_id="new",
        project_id="design",
        message="Check these files",
        attachments=[str(img), str(doc)],
    )
    assert res_new.success, res_new.message
    assert res_new.metadata["attachments"] == ["shot.png", "spec.md"]
    payload = enqueued[-1]["payload"]
    assert [a["filename"] for a in payload["attachments"]] == ["shot.png", "spec.md"]
    assert payload["attachments"][0]["mime_type"] == "image/png"

    # 2) Auto-forward user attachments from current turn & strip annotation from quoted words
    turn_msg = ModelRequest(
        parts=[
            UserPromptPart(
                content=f"Fix this spacing bug\n[User attached an image: {img}]"
            )
        ]
    )
    res_auto = await FocalDispatchTool().forward(
        _ctx(FOCAL_CHAT_ID, messages=[turn_msg], turn_start_index=0),
        agent_id=existing_chat,
        message="Look at the top bar.",
    )
    assert res_auto.success, res_auto.message
    assert res_auto.metadata["attachments"] == ["shot.png"]
    assert "[User attached an image:" not in enqueued[-1]["content"]
    assert "Fix this spacing bug" in enqueued[-1]["content"]
    assert enqueued[-1]["payload"]["attachments"][0]["source_path"] == str(
        img.resolve()
    )

    # 3) Explicit attachments=[] opts out of auto-forwarding
    res_opt_out = await FocalDispatchTool().forward(
        _ctx(FOCAL_CHAT_ID, messages=[turn_msg], turn_start_index=0),
        agent_id=existing_chat,
        message="Text only.",
        attachments=[],
    )
    assert res_opt_out.success
    assert "payload" not in enqueued[-1]

    # 4) Missing file rejected cleanly
    res_missing = await FocalDispatchTool().forward(
        _ctx(FOCAL_CHAT_ID),
        agent_id=existing_chat,
        message="Bad file",
        attachments=[str(tmp_path / "missing.png")],
    )
    assert not res_missing.success
    assert res_missing.error_code == ToolErrorCode.FILE_NOT_FOUND


@pytest.mark.asyncio
async def test_dispatch_model_override_validation_and_persistence(
    db, monkeypatch
) -> None:
    enqueued: list[dict] = []
    monkeypatch.setattr(
        "suzent.core.agent_inbox.enqueue_agent_message",
        lambda **kw: (
            enqueued.append(kw) or {"message_id": "m1", "status": "pending"},
            True,
        ),
    )
    monkeypatch.setattr(
        dispatch,
        "get_enabled_models_from_db",
        lambda: ["openai/gpt-4.1", "anthropic/claude-sonnet-4-5"],
    )
    get_or_create_focal_chat()
    p_id = db.create_project("Core", "core")
    existing_chat = db.create_chat("Existing", {}, project_id=p_id)

    # Valid enabled model stored on new session config
    ok = await FocalDispatchTool().forward(
        _ctx(FOCAL_CHAT_ID),
        agent_id="new",
        project_id="core",
        message="Quick check",
        model_override="openai/gpt-4.1",
    )
    assert ok.success, ok.message
    assert ok.metadata["model_override"] == "openai/gpt-4.1"
    created = db.get_chat(ok.metadata["agent_id"])
    assert created.config["model"] == "openai/gpt-4.1"

    # Disabled/unknown model rejected
    bad = await FocalDispatchTool().forward(
        _ctx(FOCAL_CHAT_ID),
        agent_id="new",
        project_id="core",
        message="Nope",
        model_override="openai/disabled-model",
    )
    assert not bad.success
    assert bad.error_code == ToolErrorCode.INVALID_ARGUMENT
    assert "enabled_models" in bad.metadata

    # Rejected on existing session
    existing_err = await FocalDispatchTool().forward(
        _ctx(FOCAL_CHAT_ID),
        agent_id=existing_chat,
        message="Follow up",
        model_override="openai/gpt-4.1",
    )
    assert not existing_err.success
    assert existing_err.error_code == ToolErrorCode.INVALID_ARGUMENT

    # Rejected with acp_agent_id
    acp_err = await FocalDispatchTool().forward(
        _ctx(FOCAL_CHAT_ID),
        agent_id="new",
        project_id="core",
        acp_agent_id="codex",
        message="Run",
        model_override="openai/gpt-4.1",
    )
    assert not acp_err.success
    assert acp_err.error_code == ToolErrorCode.INVALID_ARGUMENT


def test_forwarded_attachment_copies_file_and_display_preserves_trigger_with_files(
    tmp_path,
) -> None:
    src = tmp_path / "source.png"
    src.write_bytes(b"png-bytes")
    uploads = tmp_path / "uploads"
    uploads.mkdir()

    proc = chat_processor.ChatProcessor()
    result = proc._process_forwarded_attachment(
        {"source_path": str(src), "filename": "source.png", "mime_type": "image/png"},
        uploads,
        "/workspace/uploads",
    )
    assert result["is_image"] is True
    assert result["agent_path"] == "/workspace/uploads/source.png"
    assert src.exists()  # Original file is preserved (copied, not moved)
    assert (uploads / "source.png").read_bytes() == b"png-bytes"

    # Display rebuild keeps system_triggered content AND files together
    trigger = "[Agent message from Regent (focal-suzent)]\n<!-- suzent-agent-inbox:m1 -->\nPlease review"
    rendered = (
        wrap_in_system_reminder(trigger, display_trigger=trigger)
        + "\n[User attached an image: /workspace/uploads/source.png]"
    )
    part = UserPromptPart(content=rendered)
    rebuilt = chat_processor._rebuild_display_messages([ModelRequest(parts=[part])])
    assert len(rebuilt) == 1
    assert rebuilt[0]["role"] == "system_triggered"
    assert "Please review" in rebuilt[0]["content"]
    assert rebuilt[0]["files"][0]["filename"] == "source.png"

    snap_rows = chat_processor.trigger_rows_for_snapshot(rendered, False, part)
    assert len(snap_rows) == 1
    assert snap_rows[0]["files"][0]["filename"] == "source.png"


@pytest.mark.asyncio
async def test_inbox_forwards_attachments_to_background_turn_and_skips_text_injection(
    db, monkeypatch
) -> None:
    get_or_create_focal_chat()
    p_id = db.create_project("Media", "media")
    target_id = db.create_chat("Target", {}, project_id=p_id)

    captured: dict = {}

    async def fake_bg_turn(self, **kwargs):
        captured.update(kwargs)
        return "Done"

    monkeypatch.setattr(
        chat_processor.ChatProcessor, "process_background_turn", fake_bg_turn
    )
    monkeypatch.setattr(
        "suzent.agent_manager.build_agent_config",
        lambda cfg, **_kw: cfg,
    )

    # Simulate an active control that finishes immediately; verify inject is NOT called
    # when attachments are present.
    injected = False
    control = StreamControl()

    def fake_inject(_payload):
        nonlocal injected
        injected = True
        return "inj-1"

    control.inject = fake_inject
    monkeypatch.setitem(stream_controls, target_id, control)

    async def finish_soon():
        await asyncio.sleep(0.01)
        control.completed_event.set()

    finisher = asyncio.create_task(finish_soon())
    attachments = [
        {"source_path": "/tmp/a.png", "filename": "a.png", "mime_type": "image/png"}
    ]
    dispatcher = agent_inbox.AgentInboxDispatcher()
    reply = await dispatcher._run_target_turn(
        {
            "message_id": "m-att-1",
            "sender_chat_id": FOCAL_CHAT_ID,
            "target_chat_id": target_id,
            "content": "Inspect image",
            "kind": "agent_message",
            "payload": {"attachments": attachments},
        }
    )
    await finisher

    assert injected is False
    assert reply is not None and reply.text == "Done"
    assert captured["files"] == attachments


# ─── Regent tool slimming & session_search consolidation ─────────────────────


def test_regent_toolset_excludes_redundant_and_skill_tools_and_omits_skill_manager(
    db, monkeypatch
) -> None:
    from suzent.core.context_injection import build_agent_deps
    from suzent.core.focal_agent import FOCAL_TOOL_NAMES, apply_focal_tool_policy

    for removed in ("GlobTool", "GrepTool", "SessionSearchTool", "SkillTool"):
        assert removed not in FOCAL_TOOL_NAMES
    assert "ReadFileTool" in FOCAL_TOOL_NAMES
    assert "FocalBoardTool" in FOCAL_TOOL_NAMES

    get_or_create_focal_chat()
    config: dict = {"tools": ["ReadFileTool", "SkillTool", "GlobTool", "GrepTool"]}
    apply_focal_tool_policy(config, FOCAL_CHAT_ID)
    assert "SkillTool" in config["denied_tools"]
    assert "SessionSearchTool" in config["denied_tools"]
    assert "GlobTool" in config["denied_tools"]
    assert "GrepTool" in config["denied_tools"]

    called = False

    def fail_if_called(*_args, **_kwargs):
        nonlocal called
        called = True
        raise AssertionError("skill manager should not be instantiated for Regent")

    monkeypatch.setattr(
        "suzent.skills.manager.get_skill_manager_for_chat", fail_if_called
    )
    deps = build_agent_deps(
        chat_id=FOCAL_CHAT_ID,
        user_id="test",
        config=config,
    )
    assert called is False
    assert deps.skill_manager is None


@pytest.mark.asyncio
async def test_agent_list_fulltext_search_and_agent_read_paging_and_role_filter(
    db, monkeypatch
) -> None:
    monkeypatch.setattr(agent_lifecycle_tools, "_agent_is_active", lambda _cid: False)
    get_or_create_focal_chat()
    p_alpha = db.create_project("Alpha", "alpha")
    p_beta = db.create_project("Beta", "beta")

    c_alpha = db.create_chat(
        "Deploy pipeline",
        {},
        messages=[
            {"role": "user", "content": "Check Kubernetes rollout status"},
            {
                "role": "tool",
                "name": "run_command",
                "content": "pod/api-7f9 ready 3/3",
            },
            {
                "role": "assistant",
                "content": "Rollout is healthy",
                "parts": [
                    {"type": "text", "text": "Rollout is healthy"},
                    {
                        "type": "tool",
                        "toolName": "run_command",
                        "output": "pod/api-7f9 ready 3/3",
                    },
                ],
            },
            {"role": "user", "content": "Great, tag v2.4.0"},
            {
                "role": "assistant",
                "content": "Tagged v2.4.0 cleanly",
                "parts": [{"type": "text", "text": "Tagged v2.4.0 cleanly"}],
            },
        ],
        project_id=p_alpha,
    )
    c_beta = db.create_chat(
        "Beta rollout",
        {},
        messages=[
            {"role": "user", "content": "Kubernetes cluster upgrade notes"},
            {
                "role": "assistant",
                "content": "Cluster upgraded",
                "parts": [{"type": "text", "text": "Cluster upgraded"}],
            },
        ],
        project_id=p_beta,
    )
    db.update_chat_status(
        c_beta, waiting_on_user=True, waiting_reason="Confirm cutover"
    )

    # 1) Full-text query searches past sessions even under default status='active'
    found_all = AgentListTool().forward(_ctx(FOCAL_CHAT_ID), query="Kubernetes")
    assert found_all.success, found_all.message
    assert found_all.metadata["query"] == "Kubernetes"
    assert found_all.metadata["match_count"] == 2
    assert {r["agent_id"] for r in found_all.metadata["agents"]} == {c_alpha, c_beta}
    assert "match:" in found_all.message

    # 2) Query combined with project_id and waiting_only
    found_waiting = AgentListTool().forward(
        _ctx(FOCAL_CHAT_ID), query="Kubernetes", project_id="beta", waiting_only=True
    )
    assert found_waiting.success
    assert [r["agent_id"] for r in found_waiting.metadata["agents"]] == [c_beta]

    # 3) Query scoped to current project for non-focal chat
    c_other_alpha = db.create_chat("Alpha sibling", {}, project_id=p_alpha)
    scoped = AgentListTool().forward(_ctx(c_other_alpha), query="Kubernetes")
    assert scoped.success
    assert [r["agent_id"] for r in scoped.metadata["agents"]] == [c_alpha]

    # 4) Query with role_filter including 'tool' surfaces tool output in match context
    tool_ctx_hit = AgentListTool().forward(
        _ctx(FOCAL_CHAT_ID),
        query="Kubernetes",
        project_id="alpha",
        role_filter=["user", "assistant", "tool"],
    )
    assert tool_ctx_hit.success
    assert [r["agent_id"] for r in tool_ctx_hit.metadata["agents"]] == [c_alpha]
    assert "pod/api-7f9 ready 3/3" in tool_ctx_hit.message

    # 5) Query rejected with status='acp'
    bad_acp = AgentListTool().forward(
        _ctx(FOCAL_CHAT_ID), status="acp", query="Kubernetes"
    )
    assert not bad_acp.success
    assert bad_acp.error_code == ToolErrorCode.INVALID_ARGUMENT

    # 6) agent_read paging with offset & page_size
    page1 = await AgentReadTool().forward(
        _ctx(FOCAL_CHAT_ID), agent_id=c_alpha, offset=0, page_size=2
    )
    assert page1.success, page1.message
    assert page1.metadata["total_messages"] == 4
    assert page1.metadata["message_count"] == 2
    assert page1.metadata["offset"] == 0
    assert page1.metadata["next_offset"] == 2
    assert "Check Kubernetes rollout status" in page1.message
    assert "Tagged v2.4.0 cleanly" not in page1.message

    page2 = await AgentReadTool().forward(
        _ctx(FOCAL_CHAT_ID), agent_id=c_alpha, offset=2, page_size=2
    )
    assert page2.success, page2.message
    assert page2.metadata["next_offset"] is None
    assert "Tagged v2.4.0 cleanly" in page2.message

    # 7) agent_read role_filter=['tool'] surfaces tool output only
    tool_read = await AgentReadTool().forward(
        _ctx(FOCAL_CHAT_ID), agent_id=c_alpha, role_filter=["tool"]
    )
    assert tool_read.success, tool_read.message
    assert "pod/api-7f9 ready 3/3" in tool_read.message
    assert "Check Kubernetes rollout status" not in tool_read.message


# ─── Regent L1/L2 notes layering & upload-index bloat protection ─────────────


@pytest.mark.asyncio
async def test_update_notes_supports_l2_playbooks_and_rejects_traversal(
    db, monkeypatch, tmp_path
) -> None:
    from suzent.config import CONFIG
    from suzent.tools.focal.notes import FocalNotesTool
    from suzent.tools.focal.schedule import FocalScheduleTool

    monkeypatch.setattr(CONFIG, "sandbox_data_path", str(tmp_path))
    monkeypatch.setattr("suzent.database.get_database", lambda: db)
    get_or_create_focal_chat()

    # Untouched v1 notes upgrade to include ## Playbooks
    l1_path = db.get_project_dir(FOCAL_CHAT_ID) / "context.md"
    assert "## Playbooks" in l1_path.read_text(encoding="utf-8")
    assert "reminder" in (FocalScheduleTool.session_guidance or "")

    tool = FocalNotesTool()
    # Create and edit L2 playbook under Regent's notes/
    created = await tool.forward(
        _ctx(FOCAL_CHAT_ID),
        "- Lead with blockers",
        section="Format",
        note="morning-brief",
    )
    assert created.success, created.message
    assert created.metadata["layer"] == "L2"
    assert created.metadata["note"] == "morning-brief.md"
    l2_path = db.get_project_dir(FOCAL_CHAT_ID) / "notes" / "morning-brief.md"
    assert l2_path.exists()
    assert "## Format\n- Lead with blockers\n" == l2_path.read_text(encoding="utf-8")

    edited = await tool.forward(
        _ctx(FOCAL_CHAT_ID),
        "- Lead with urgent blockers",
        old_text="- Lead with blockers",
        note="morning-brief.md",
    )
    assert edited.success
    assert "Lead with urgent blockers" in l2_path.read_text(encoding="utf-8")

    # Project-scoped L2 note
    db.create_project("Website", "website")
    proj_l2 = await tool.forward(
        _ctx(FOCAL_CHAT_ID),
        "- Deploy only on Tue/Thu",
        project="website",
        note="release-playbook",
    )
    assert proj_l2.success
    assert (
        tmp_path / "projects" / "website" / "notes" / "release-playbook.md"
    ).read_text(encoding="utf-8") == "- Deploy only on Tue/Thu\n"

    # Path traversal and nested paths rejected
    for bad in ("../escape", "sub/dir", "..", ".hidden", "bad\\name"):
        res = await tool.forward(_ctx(FOCAL_CHAT_ID), "- x", note=bad)
        assert not res.success
        assert res.error_code == ToolErrorCode.INVALID_ARGUMENT


def test_focal_upload_reminder_prevents_l1_context_bloat() -> None:
    regular = chat_processor._upload_index_reminder(
        ["/workspace/uploads/sales.csv"], is_focal=False
    )
    assert regular is not None
    assert "file index in context.md" in regular

    focal = chat_processor._upload_index_reminder(
        ["C:/uploads/screenshot.png"], is_focal=True
    )
    assert focal is not None
    assert "Do not log uploads in your L1 context.md" in focal
    assert "uploads-index" in focal
