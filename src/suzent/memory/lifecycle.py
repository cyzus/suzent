"""
Memory system lifecycle management.

This module handles the initialization, shutdown, and global state
for the memory system. The actual memory implementation (MemoryManager,
LanceDBMemoryStore, tools, models) lives in the other files in this package.
"""

import asyncio
from typing import Any

from suzent.config import CONFIG
from suzent.logger import get_logger
from suzent.memory.memory_context import (
    RETRIEVED_MEMORIES_TAG,
    format_retrieved_memories_section,
    format_retrieved_memory,
)

logger = get_logger(__name__)


def resolve_notebook_dir() -> str:
    """The vault the app actually uses, which is often not `CONFIG.notebook_dir`.

    A user who mounts their own vault at `/mnt/notebook` (an Obsidian folder, say) is
    mapping the agent's side of the sandbox; `CONFIG.notebook_dir` keeps pointing at
    the default under the data dir, which `_build_volumes` still creates and which then
    sits there empty apart from whatever a first run bootstrapped into it. Anything
    that reads `CONFIG.notebook_dir` directly is therefore liable to read a stale
    skeleton and conclude the vault is nearly empty — so every caller resolves the
    mapped volume first, through here.
    """
    from pathlib import Path

    from suzent.tools.filesystem.path_resolver import PathResolver

    for vol in CONFIG.sandbox_volumes or []:
        parsed = PathResolver.parse_volume_string(vol)
        if parsed and parsed[1] == "/mnt/notebook":
            return str(Path(parsed[0]).resolve())
    return str(Path(CONFIG.notebook_dir).resolve())


# --- Memory System State ---
memory_manager = None
memory_store = None
main_event_loop = None  # Store reference to main event loop for async operations

# Background watcher task reference (kept alive)
_watcher_task = None
_dream_runner = None
_catch_up_task: asyncio.Task | None = None
_reindex_task: asyncio.Task | None = None
_initialization_task: asyncio.Task[bool] | None = None

# Gate that lets the dream runner pause the core-file watcher while it holds the
# consolidation lock (so the watcher can't index half-written pages mid-dream).
# Set = run; cleared = paused.
core_watcher_gate = asyncio.Event()
core_watcher_gate.set()


# Files that moved out of the vault's shared .state: hand-off files and pacing go to
# this computer's own vault folder, diagnostics leave the vault altogether.
_DEVICE_STATE_FILES = ("superseded.txt", "confirmations.jsonl")
# The dream's op log, replaced by its own commits in the vault history.
_RETIRED_OP_LOG = "dream_ops.md"
_LOCAL_STATE_FILES = ("recall_log.jsonl", "capture_dropped.jsonl")


def _append_into(legacy, target) -> bool:
    """Append *legacy* onto *target* and delete it, so nothing queued is lost."""
    with open(legacy, encoding="utf-8", errors="replace") as src:
        text = src.read()
    if text.strip():
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "a", encoding="utf-8") as dst:
            dst.write(text if text.endswith("\n") else text + "\n")
    legacy.unlink()
    return True


def migrate_to_vault_layout(markdown_store) -> list[str]:
    """Move files to where they live since the vault became shareable.

    The core files (MEMORY.md, persona.md, user.md) used to sit next to the daily
    logs in /shared/memory; they are durable knowledge, so they move to the
    vault's sovereign-brain/ folder (called Suzent/ before; renamed on start). The daily logs, hand-off files and consolidation
    progress move to this computer's own vault folder (.state/devices/<name>/),
    along with the watermark, which used to be read from log.md.

    Safe to run on every start: a file is only moved when its destination is
    missing, and an existing destination is never overwritten.
    """
    import shutil

    store = markdown_store
    moved: list[str] = []
    # Core files next to the daily logs mean this computer ran the old layout, in
    # which the vault and its log.md were its own. Only then is the watermark in
    # log.md this computer's progress rather than another computer's.
    had_old_layout = any((store.base_dir / n).is_file() for n in store.CORE_FILES)

    old_core = store.notebook_dir / store.LEGACY_CORE_DIR
    legacy_core = [old_core / n for n in sorted(store.CORE_FILES)]
    legacy_core += [store.base_dir / n for n in sorted(store.CORE_FILES)]
    for legacy in legacy_core:
        name = legacy.name
        if not legacy.is_file():
            continue
        target = store.core_dir / name
        try:
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(legacy), str(target))
                moved.append(f"{name} → vault")
            elif target.read_bytes() == legacy.read_bytes():
                legacy.unlink()
            else:
                aside = legacy.with_name(f"{legacy.stem}.legacy.md")
                legacy.replace(aside)
                logger.warning(
                    f"Memory migration: the vault already has {name}; the old copy "
                    f"was kept as {aside}"
                )
        except OSError as e:
            logger.warning(f"Memory migration: could not move {name}: {e}")
    try:
        old_core.rmdir()
    except OSError:
        pass

    legacy_logs = store.base_dir / "archive"
    if legacy_logs.is_dir():
        count = 0
        for log in sorted(legacy_logs.glob("*.md")):
            try:
                target = store.archive_dir / log.name
                if target.exists():
                    _append_into(log, target)
                else:
                    shutil.move(str(log), str(target))
                count += 1
            except OSError as e:
                logger.warning(f"Memory migration: could not move {log.name}: {e}")
        try:
            legacy_logs.rmdir()
        except OSError:
            pass
        if count:
            moved.append(f"{count} daily logs → device folder")

    old_local_state = store.base_dir / ".state"
    for name in (*_LOCAL_STATE_FILES, ".index_state.json"):
        for legacy in (old_local_state / name, store.base_dir / name):
            if not legacy.is_file() or legacy.parent == store.local_state_dir:
                continue
            try:
                target = store.local_state_dir / name
                if name.endswith(".jsonl"):
                    _append_into(legacy, target)
                elif not target.exists():
                    shutil.move(str(legacy), str(target))
                else:
                    legacy.unlink()
                moved.append(f"{name} → runtime")
            except OSError as e:
                logger.warning(f"Memory migration: could not move {name}: {e}")
    for leftover in (old_local_state, store.base_dir):
        try:
            leftover.rmdir()
        except OSError:
            pass

    for names, folder, label in (
        (_DEVICE_STATE_FILES, store.device_dir, "device folder"),
        (_LOCAL_STATE_FILES, store.local_state_dir, "local"),
    ):
        for name in names:
            legacy = store.notebook_state_dir / name
            if not legacy.is_file():
                continue
            try:
                _append_into(legacy, folder / name)
                moved.append(f".state/{name} → {label}")
            except OSError as e:
                logger.warning(f"Memory migration: could not move .state/{name}: {e}")

    for op_log in (
        store.notebook_state_dir / _RETIRED_OP_LOG,
        store.device_dir / _RETIRED_OP_LOG,
    ):
        try:
            if not op_log.is_file():
                continue
            ops = op_log.read_text(encoding="utf-8").strip()
            if ops:
                with open(store.notebook_log_path, "a", encoding="utf-8") as f:
                    f.write(ops + "\n")
            op_log.unlink()
            moved.append(f"{_RETIRED_OP_LOG} → log.md")
        except OSError as e:
            logger.warning(f"Memory migration: could not retire {op_log}: {e}")

    legacy_state = store.notebook_state_dir / "dream_state.json"
    try:
        if legacy_state.is_file():
            if not store.dream_state_path.exists():
                shutil.move(str(legacy_state), str(store.dream_state_path))
                moved.append(".state/dream_state.json → device folder")
            else:
                legacy_state.unlink()
    except OSError as e:
        logger.warning(f"Memory migration: could not move dream_state.json: {e}")

    if had_old_layout and store.read_watermark() is None:
        watermark = store.read_log_watermark()
        if watermark:
            store._update_dream_state(watermark=watermark)
            moved.append(f"watermark {watermark} → device folder")

    if moved:
        logger.info(f"Memory layout migration: {', '.join(moved)}")
    return moved


async def _migrate_blocks_to_files(memory_store, markdown_store, user_id: str) -> None:
    """One-time migration: export LanceDB memory_blocks to markdown files, and
    move any legacy daily-log files from the memory root into archive/.

    Runs at startup. Only writes/moves if the destination does not already
    exist, so re-running is always safe (no data loss, no overwrites).
    """
    import shutil

    migrated = []

    # ------------------------------------------------------------------
    # 1. LanceDB blocks → markdown files
    # ------------------------------------------------------------------
    labels = {"persona": "persona", "user": "user"}
    try:
        blocks = await memory_store.get_all_memory_blocks(user_id=user_id)

        for block_label, file_label in labels.items():
            path = markdown_store._block_path(file_label)
            if (
                not path.exists()
                and block_label in blocks
                and blocks[block_label].strip()
            ):
                await markdown_store.write_block(file_label, blocks[block_label])
                migrated.append(f"{block_label} → {file_label}.md")

        if (
            not markdown_store.memory_file_path.exists()
            and "facts" in blocks
            and blocks["facts"].strip()
        ):
            await markdown_store.write_block("MEMORY", blocks["facts"])
            migrated.append("facts → MEMORY.md")

    except Exception as e:
        logger.warning(f"Block migration skipped (non-fatal): {e}")

    # ------------------------------------------------------------------
    # 2. Legacy daily logs: move YYYY-MM-DD.md from root → archive/
    # ------------------------------------------------------------------
    import re as _re

    _date_re = _re.compile(r"^\d{4}-\d{2}-\d{2}\.md$")
    old_dir = markdown_store.base_dir
    try:
        for old_path in list(old_dir.iterdir()) if old_dir.is_dir() else []:
            if old_path.is_file() and _date_re.match(old_path.name):
                new_path = markdown_store.archive_dir / old_path.name
                if not new_path.exists():
                    shutil.move(str(old_path), str(new_path))
                    migrated.append(f"{old_path.name} → archive/")
                else:
                    old_path.unlink()  # duplicate — drop it
    except Exception as e:
        logger.warning(f"Daily log migration skipped (non-fatal): {e}")

    if migrated:
        logger.info(f"Memory migration: {', '.join(migrated)}")


async def _memory_rag_hook(chat_id: str, deps: Any, user_message: str) -> str | None:
    """Per-turn system-reminder hook: retrieve archival memories relevant to the
    current user message and return them formatted as a ``<memory>`` block.

    Registered via ``register_per_turn_hook`` after the memory system starts.
    """
    import time

    mm = deps.memory_manager if deps else None
    if not mm:
        return None
    try:
        t0 = time.monotonic()
        memories = await mm.find_relevant_memories(
            query=user_message,
            chat_id=chat_id,
            user_id=getattr(deps, "user_id", None),
            use_embedding=False,
            exclude_core_files=True,
        )
        elapsed = time.monotonic() - t0
        logger.debug(
            f"[memory-rag-hook] chat={chat_id} elapsed={elapsed:.3f}s results={len(memories)}"
        )
        await _remember_recall(chat_id, memories)
        return format_retrieved_memories_section(_unsent(memories, deps)) or None
    except Exception as e:
        logger.debug(f"RAG hook failed: {e}")
        return None


def _unsent(memories: list[dict[str, Any]], deps: Any) -> list[dict[str, Any]]:
    """The memories no earlier reminder still in the chat's history carries."""
    from suzent.core.system_reminder import as_sent, sent_fragments

    # Newline-bounded, so a memory that begins another one is not taken for it.
    sent = "\n".join(
        fragment
        for fragment in sent_fragments(deps)
        if fragment.startswith(RETRIEVED_MEMORIES_TAG)
    )
    return [
        memory
        for memory in memories
        if f"\n{as_sent(format_retrieved_memory(memory))}\n" not in sent
    ]


def recall_items(memories: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The fields of each retrieved memory the sidebar shows."""
    items = []
    for memory in memories:
        meta = memory.get("metadata")
        meta = meta if isinstance(meta, dict) else {}
        items.append(
            {
                "id": str(memory.get("id", "")),
                "content": memory.get("content", ""),
                "category": meta.get("category"),
                "kind": meta.get("kind"),
                "source_type": meta.get("source_type"),
                "source_file": meta.get("source_file"),
            }
        )
    return items


async def _remember_recall(chat_id: str, memories: list[dict[str, Any]]) -> None:
    """Save what this turn retrieved; display only, so a failure is never fatal."""
    from suzent.database import get_database

    try:
        await asyncio.to_thread(
            get_database().set_memory_recall, chat_id, recall_items(memories)
        )
    except Exception as e:
        logger.warning(f"Could not save memory recall for chat {chat_id[:8]}: {e}")


async def _core_file_watch_loop(mgr, user_id: str, interval: int = 300) -> None:
    """Background loop: watch core memory files for changes and update LanceDB index.

    Polls every `interval` seconds. Uses mtime comparison so only changed files
    are re-embedded — unchanged files incur zero cost.
    """
    # Use the manager's shared indexer instance so the per-turn writes, the dream
    # runner, and this watcher all share one lock + mtime state.
    indexer = mgr._core_indexer
    logger.info(f"Core file watcher started (interval={interval}s)")

    # Initial indexing pass (catches files written before the loop starts)
    try:
        await indexer.check_and_update(
            markdown_store=mgr.markdown_store,
            lancedb_store=mgr.store,
            embedding_gen=mgr.embedding_gen,
            user_id=user_id,
        )
    except Exception as e:
        logger.warning(f"Initial core file index pass failed: {e}")

    while True:
        await asyncio.sleep(interval)
        await core_watcher_gate.wait()  # paused while the dream holds the lock
        try:
            if mgr.markdown_store and mgr.store:
                await indexer.check_and_update(
                    markdown_store=mgr.markdown_store,
                    lancedb_store=mgr.store,
                    embedding_gen=mgr.embedding_gen,
                    user_id=user_id,
                )
        except Exception as e:
            logger.error(f"Core file watcher error: {e}")


def resolve_embedding_model() -> str | None:
    """The embedding model memory search uses, or None when vector search is off."""
    if not CONFIG.vector_memory_enabled:
        return None
    try:
        from suzent.core.role_router import get_role_router

        return get_role_router().get_model_id("embedding")
    except Exception:
        return None


def apply_embedding_settings() -> None:
    """Bring a running memory system in line with the vector search setting and role.

    The search index follows at once: a pass is started right away instead of at
    the watcher's next tick, and it rebuilds the index when the model changed.
    """
    global _reindex_task

    if memory_manager is None:
        return
    model = resolve_embedding_model()
    if model == memory_manager.embedding_gen.model:
        return
    memory_manager.set_embedding_model(model)
    logger.info("Vector memory search {}", f"on ({model})" if model else "off")
    if memory_manager.markdown_store is None:
        return
    if _reindex_task is not None and not _reindex_task.done():
        _reindex_task.cancel()
    _reindex_task = asyncio.create_task(
        memory_manager._core_indexer.check_and_update(
            markdown_store=memory_manager.markdown_store,
            lancedb_store=memory_manager.store,
            embedding_gen=memory_manager.embedding_gen,
            user_id=CONFIG.user_id,
        ),
        name="memory_search_reindex",
    )


async def init_memory_system() -> bool:
    """Initialize memory once and let concurrent callers share the same task."""
    global _initialization_task

    if memory_manager is not None:
        return True
    if _initialization_task is None or _initialization_task.done():
        _initialization_task = asyncio.create_task(_initialize_memory_system())
    return await asyncio.shield(_initialization_task)


async def _initialize_memory_system() -> bool:
    """
    Initialize the memory system if enabled in configuration.

    Returns:
        True if memory system initialized successfully, False otherwise.
    """
    global \
        memory_manager, \
        memory_store, \
        main_event_loop, \
        _watcher_task, \
        _dream_runner, \
        _catch_up_task

    # Idempotent: if a previous call already built the manager, don't re-run
    # (which would spawn duplicate watcher/dream tasks). Lets callers — e.g. the
    # search tool — safely lazy-init when they find the manager not yet ready.
    if memory_manager is not None:
        return True

    # Store reference to main event loop
    main_event_loop = asyncio.get_running_loop()

    if not CONFIG.memory_enabled:
        logger.info("Memory system disabled in configuration")
        return False

    try:
        # Import memory modules (local imports to avoid circular deps)
        from suzent.memory.manager import MemoryManager
        from suzent.memory.lancedb_store import LanceDBMemoryStore
        from suzent.memory.markdown_store import MarkdownMemoryStore

        # Initialize LanceDB store (search index)
        memory_store = LanceDBMemoryStore(
            CONFIG.lancedb_uri, embedding_dim=CONFIG.embedding_dimension
        )
        await memory_store.connect()

        # Initialize markdown store (human-readable source of truth)
        # Lives in /shared/memory/ so the agent can directly read/write via file tools
        markdown_store = None
        if getattr(CONFIG, "markdown_memory_enabled", True):
            from pathlib import Path

            from suzent.config import DATA_DIR

            shared_memory_dir = Path(CONFIG.sandbox_data_path) / "shared" / "memory"
            markdown_store = MarkdownMemoryStore(
                str(shared_memory_dir),
                notebook_dir=resolve_notebook_dir(),
                runtime_dir=str(DATA_DIR / "runtime" / "memory"),
            )
            logger.info(f"Markdown memory store initialized at {shared_memory_dir}")

        # Resolve embedding and extraction models from RoleRouter only
        _embedding_model = resolve_embedding_model()
        try:
            from suzent.core.role_router import get_role_router

            _extraction_model = get_role_router().get_model_id("memory_extraction")
        except Exception:
            _extraction_model = None

        # Initialize memory manager
        memory_manager = MemoryManager(
            store=memory_store,
            embedding_model=_embedding_model,
            embedding_dimension=CONFIG.embedding_dimension,
            llm_for_extraction=_extraction_model,
            markdown_store=markdown_store,
        )
        # An unset model makes EmbeddingGenerator fall back to the embedding role,
        # which would turn vectors back on when the setting is off.
        memory_manager.set_embedding_model(_embedding_model)

        # Always-on notebook vault. Use the user's mounted /mnt/notebook host path
        # if they provided one, else the default CONFIG.notebook_dir. The vault is
        # bootstrapped (nav files + zone folders) unconditionally so the dream
        # consolidation can always run.
        from suzent.memory.wiki_manager import WikiManager

        resolved_notebook = resolve_notebook_dir()
        memory_manager.notebook_dir = resolved_notebook
        memory_manager.wiki_manager = WikiManager(notebook_path=resolved_notebook)
        logger.info(f"Notebook vault ready at {resolved_notebook}")

        logger.info(
            f"Memory system initialized successfully "
            f"(extraction: {'LLM' if _extraction_model else 'heuristic'}, "
            f"embedding: {_embedding_model or 'disabled'}, "
            f"markdown: {'enabled' if markdown_store else 'disabled'})"
        )

        # One-time migrations: core files into the vault, then LanceDB blocks to files
        if markdown_store:
            await asyncio.to_thread(migrate_to_vault_layout, markdown_store)
            await _migrate_blocks_to_files(memory_store, markdown_store, CONFIG.user_id)

        from suzent.memory.vault_history import open_history

        history = open_history(resolved_notebook)
        if history:
            await history.start()
            from suzent.memory import vault_remote

            vault_remote.open_remote(history)
            vault_remote.start_loop()

        # Add memory tools to CONFIG.tool_options so they appear in frontend
        # Discovery imports every tool module; on a cold disk under antivirus
        # scanning that takes long enough to stall every request if it ran on
        # the event loop.
        tool_options = await asyncio.to_thread(CONFIG.ensure_tool_options)
        for tool_name in ("MemorySearchTool", "MemoryUpdateTool"):
            if tool_name not in tool_options:
                tool_options.append(tool_name)
                logger.info(f"Added {tool_name} to config")

        # The watcher keeps the LanceDB search index in step with the files. With
        # vector search off it still runs: rows get placeholder vectors so full-text
        # search covers new memories too.
        if markdown_store:
            _watcher_task = asyncio.create_task(
                _core_file_watch_loop(memory_manager, CONFIG.user_id),
                name="core_memory_file_watcher",
            )

        # Start the autonomous dream consolidation runner whenever markdown memory
        # is available. Dream writes the notebook source of truth; vector reindexing
        # is a best-effort follow-up that can be skipped when embeddings are unset.
        if markdown_store:
            if getattr(CONFIG, "memory_consolidation_enabled", True):
                try:
                    from suzent.core.dream_runner import DreamRunner

                    _dream_runner = DreamRunner()
                    await _dream_runner.start()
                except Exception as e:
                    logger.error(f"Failed to start DreamRunner: {e}")

        # Extract turns that were still queued when the app last closed.
        from suzent.memory.extraction_queue import get_extraction_queue

        _catch_up_task = asyncio.create_task(
            get_extraction_queue().catch_up(CONFIG.user_id),
            name="memory_extraction_catch_up",
        )

        return True

    except Exception as e:
        logger.error(f"Failed to initialize memory system: {e}")
        memory_manager = None
        memory_store = None
        return False


async def shutdown_memory_system():
    """Shutdown memory system and close connections."""
    global \
        memory_store, \
        memory_manager, \
        _watcher_task, \
        _dream_runner, \
        _catch_up_task, \
        _reindex_task, \
        _initialization_task

    if _initialization_task is not None and not _initialization_task.done():
        _initialization_task.cancel()
        try:
            await _initialization_task
        except asyncio.CancelledError:
            pass
    _initialization_task = None

    from suzent.memory import vault_remote

    await vault_remote.stop_loop()

    if _dream_runner is not None:
        try:
            await _dream_runner.stop()
        except Exception:
            pass
        _dream_runner = None

    if _catch_up_task and not _catch_up_task.done():
        _catch_up_task.cancel()
    _catch_up_task = None
    from suzent.memory.extraction_queue import get_extraction_queue

    await get_extraction_queue().shutdown()

    if _reindex_task and not _reindex_task.done():
        _reindex_task.cancel()
    _reindex_task = None

    if _watcher_task and not _watcher_task.done():
        _watcher_task.cancel()
        try:
            await _watcher_task
        except asyncio.CancelledError:
            pass

    if memory_store:
        try:
            await memory_store.close()
            logger.info("Memory system shutdown complete")
        except Exception as e:
            logger.error(f"Error shutting down memory system: {e}")
    memory_store = None
    memory_manager = None


def get_memory_manager():
    """
    Get the global memory manager instance.

    Returns:
        MemoryManager instance or None if not initialized.
    """
    return memory_manager


def get_main_event_loop():
    """
    Get the main event loop reference.

    Returns:
        The main event loop or None if not initialized.
    """
    return main_event_loop


def create_memory_tools() -> list:
    """
    Create memory tool instances.

    Returns:
        List of memory tool instances, or empty list if memory not initialized.
    """
    if memory_manager is None:
        logger.warning("Memory system not initialized, skipping memory tools")
        return []

    try:
        from suzent.tools.recall.memory_tools import MemorySearchTool

        search_tool = MemorySearchTool(memory_manager)
        search_tool._main_loop = main_event_loop

        logger.info("MemorySearchTool equipped")
        return [search_tool]

    except Exception as e:
        logger.error(f"Failed to create memory tools: {e}")
        return []
