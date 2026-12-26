"""
Memory-related API routes.

This module handles all memory endpoints including:
- Getting and updating core memory blocks
- Searching and managing archival memories
- Memory statistics and analytics
"""

import json
import traceback
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from suzent.logger import get_logger
from suzent.config import CONFIG
from suzent.database import get_database
from suzent.memory import capture, lessons
from suzent.memory.lancedb_store import deduplicate_memory_results, matches_metadata
from suzent.memory.lifecycle import get_memory_manager, init_memory_system
from suzent.memory.sync_conflicts import atomic_write_text
from suzent.memory.vault_history import get_history

logger = get_logger(__name__)

# Columns the archival list may be ordered by, mirroring LanceDBStore.list_memories.
ARCHIVAL_ORDER_COLUMNS = {
    "created_at",
    "updated_at",
    "accessed_at",
    "importance",
    "access_count",
}
# How deep "load more" may page into a relevance-ranked search.
ARCHIVAL_SEARCH_MAX_DEPTH = 500
# Newest log facts scanned for the "recent changes" strip, and items listed per section.
RECENT_CHANGES_MAX_ROWS = 1000
RECENT_CHANGES_LIST = 10


def _optional_float(raw: Optional[str]) -> Optional[float]:
    """Parse an optional float query param; blank and missing both mean None."""
    if raw is None or raw == "":
        return None
    return float(raw)


def _csv_list(raw: Optional[str]) -> Optional[list]:
    """Parse a comma-separated filter param. Blank, missing, and all-blank mean None
    (i.e. no filter) rather than "match nothing"."""
    if not raw:
        return None
    values = [v.strip() for v in raw.split(",") if v.strip()]
    return values or None


async def _get_or_initialize_memory_manager() -> Any:
    manager = get_memory_manager()
    if manager is None:
        await init_memory_system()
        manager = get_memory_manager()
    return manager


async def get_core_memory(request: Request) -> JSONResponse:
    """
    Get all core memory blocks for a user.

    Query params:
        - user_id: User identifier (defaults to CONFIG.user_id)
        - chat_id: Optional chat context

    Returns:
        JSONResponse with core memory blocks
    """
    try:
        user_id = request.query_params.get("user_id", CONFIG.user_id)
        chat_id = request.query_params.get("chat_id")

        manager = await _get_or_initialize_memory_manager()
        if not manager:
            return JSONResponse(
                {"error": "Memory system not initialized"}, status_code=503
            )

        blocks = await manager.get_core_memory(user_id=user_id, chat_id=chat_id)

        return JSONResponse({"blocks": blocks})

    except Exception as e:
        logger.error(f"Error getting core memory: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def update_core_memory_block(request: Request) -> JSONResponse:
    """
    Update a specific core memory block.

    Body:
        - label: Block label (persona, user, facts, context)
        - content: New content for the block
        - user_id: User identifier (defaults to CONFIG.user_id)
        - chat_id: Optional chat context

    Returns:
        JSONResponse with success status
    """
    try:
        data = await request.json()
        label = data.get("label")
        content = data.get("content")
        user_id = data.get("user_id", CONFIG.user_id)
        chat_id = data.get("chat_id")

        if not label:
            return JSONResponse(
                {"error": "Missing required field: label"}, status_code=400
            )

        if content is None:
            return JSONResponse(
                {"error": "Missing required field: content"}, status_code=400
            )

        # Validate label — core blocks only (context is session-scoped; updating
        # it without a chat_id is a no-op handled gracefully by the manager)
        valid_labels = ["persona", "user", "facts", "context"]
        if label not in valid_labels:
            return JSONResponse(
                {"error": f"Invalid label. Must be one of: {', '.join(valid_labels)}"},
                status_code=400,
            )

        manager = await _get_or_initialize_memory_manager()
        if not manager:
            return JSONResponse(
                {"error": "Memory system not initialized"}, status_code=503
            )

        success = await manager.update_memory_block(
            label=label, content=content, user_id=user_id, chat_id=chat_id
        )

        if success:
            return JSONResponse({"success": True})
        else:
            return JSONResponse(
                {"error": "Failed to update memory block"}, status_code=500
            )

    except json.JSONDecodeError:
        return JSONResponse({"error": "Invalid JSON in request body"}, status_code=400)
    except Exception as e:
        logger.error(f"Error updating core memory block: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def list_project_contexts(request: Request) -> JSONResponse:
    """List context.md content for every visible Suzent project."""
    try:
        include_archived = (
            request.query_params.get("include_archived", "").lower() == "true"
        )
        database = get_database()
        projects = database.list_projects(include_archived=include_archived)
        manager = await _get_or_initialize_memory_manager()
        if not manager:
            return JSONResponse(
                {"error": "Memory system not initialized"}, status_code=503
            )

        payload = []
        for project in projects:
            context = await manager.markdown_store.read_project_context(project.id)
            payload.append(
                {
                    "projectId": project.id,
                    "projectName": project.name,
                    "projectSlug": project.slug,
                    "archived": project.archived,
                    "chatCount": database.count_chats_in_project(project.id),
                    "content": context or "",
                    "exists": context is not None,
                }
            )
        return JSONResponse({"projects": payload})
    except Exception as e:
        logger.error(f"Error listing project contexts: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def update_project_context(request: Request) -> JSONResponse:
    """Update one project's context.md without requiring a chat."""
    try:
        project_id = str(request.path_params.get("project_id") or "").strip()
        if not project_id:
            return JSONResponse({"error": "Missing project_id"}, status_code=400)

        database = get_database()
        if database.get_project(project_id) is None:
            return JSONResponse({"error": "Project not found"}, status_code=404)

        data = await request.json()
        content = data.get("content")
        if not isinstance(content, str):
            return JSONResponse(
                {"error": "Missing required field: content"}, status_code=400
            )

        manager = await _get_or_initialize_memory_manager()
        if not manager:
            return JSONResponse(
                {"error": "Memory system not initialized"}, status_code=503
            )
        await manager.markdown_store.write_project_context(project_id, content)
        return JSONResponse({"success": True})
    except json.JSONDecodeError:
        return JSONResponse({"error": "Invalid JSON in request body"}, status_code=400)
    except Exception as e:
        logger.error(f"Error updating project context: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def get_repository_context(request: Request) -> JSONResponse:
    """Return the current chat's project memory and effective repo instructions."""
    try:
        chat_id = str(request.query_params.get("chat_id") or "").strip()
        if not chat_id:
            return JSONResponse({"error": "Missing chat_id"}, status_code=400)

        database = get_database()
        access = await run_in_threadpool(database.get_chat_access_info, chat_id)
        if access is None:
            return JSONResponse({"error": "Chat not found"}, status_code=404)

        chat_config = access.get("config") or {}
        project_id = access.get("project_id")
        project = (
            await run_in_threadpool(database.get_project, project_id)
            if project_id
            else None
        )

        from suzent.config import get_effective_volumes
        from suzent.core.repository_context import (
            discover_instruction_files,
            resolve_repository_context,
        )
        from suzent.tools.filesystem.path_resolver import PathResolver

        volumes = get_effective_volumes(chat_config.get("sandbox_volumes") or [])
        roots = await run_in_threadpool(
            resolve_repository_context,
            chat_id,
            chat_config.get("cwd"),
            custom_volumes=volumes,
        )
        sandbox_enabled = bool(
            chat_config.get("sandbox_enabled", CONFIG.sandbox_enabled)
        )
        resolver = PathResolver(
            chat_id,
            sandbox_enabled,
            sandbox_data_path=CONFIG.sandbox_data_path,
            custom_volumes=volumes,
            workspace_root=CONFIG.workspace_root,
        )

        instructions = []
        for instruction in discover_instruction_files(roots):
            try:
                content = instruction.path.read_text(encoding="utf-8")
            except OSError as exc:
                logger.warning(
                    "Failed to read repository instruction file {}: {}",
                    instruction.path,
                    exc,
                )
                continue
            instructions.append(
                {
                    "name": instruction.path.name,
                    "content": content,
                    "source": instruction.source,
                    "path": str(instruction.path),
                    "virtualPath": resolver.to_virtual_path(instruction.path),
                }
            )

        manager = None
        if CONFIG.memory_enabled:
            try:
                manager = await _get_or_initialize_memory_manager()
            except Exception as exc:
                logger.warning(
                    "Repository context is unavailable from the memory store: {}", exc
                )
        context = (
            await manager.markdown_store.read_project_context(project_id)
            if manager and project_id
            else None
        )
        context_path = roots.project_dir / "context.md"
        return JSONResponse(
            {
                "project": {
                    "projectId": project_id,
                    "projectName": project.name if project else "",
                    "content": context or "",
                    "exists": context is not None,
                    "path": str(context_path.resolve()),
                    "virtualPath": "/workspace/context.md",
                },
                "instructions": instructions,
            }
        )
    except Exception as e:
        logger.error(f"Error getting repository context: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def search_archival_memory(request: Request) -> JSONResponse:
    """
    Search archival memories with semantic search.

    Query params:
        - query: Search query string
        - user_id: User identifier (defaults to CONFIG.user_id)
        - chat_id: Optional chat context
        - limit: Maximum results (default: 20, max: 100)
        - offset: Pagination offset (default: 0)

    Returns:
        JSONResponse with list of matching memories
    """
    try:
        query = request.query_params.get("query", "")
        user_id = request.query_params.get("user_id", CONFIG.user_id)
        # chat_id = request.query_params.get('chat_id')
        limit = min(int(request.query_params.get("limit", "20")), 100)
        offset = int(request.query_params.get("offset", "0"))
        order_by = request.query_params.get("order_by", "created_at")
        order_desc = request.query_params.get("order_desc", "true").lower() != "false"
        min_importance = _optional_float(request.query_params.get("min_importance"))
        max_importance = _optional_float(request.query_params.get("max_importance"))
        source_types = _csv_list(request.query_params.get("source_types"))
        categories = _csv_list(request.query_params.get("categories"))
        tags = _csv_list(request.query_params.get("tags"))
        kinds = _csv_list(request.query_params.get("kinds"))
        topics = _csv_list(request.query_params.get("topics"))
        filters = (source_types, categories, tags, kinds, topics)
        want_facets = request.query_params.get("facets", "").lower() in ("1", "true")

        if order_by not in ARCHIVAL_ORDER_COLUMNS:
            return JSONResponse(
                {"error": f"Invalid order_by: {order_by}"}, status_code=400
            )

        manager = await _get_or_initialize_memory_manager()
        if not manager:
            return JSONResponse(
                {"error": "Memory system not initialized"}, status_code=503
            )

        total: Optional[int] = None

        if query:
            # Semantic search. The search path ranks by relevance and has no
            # native offset, so page by over-fetching and slicing — that keeps
            # "load more" from re-appending the same top hits. Filters and the
            # importance band are applied after ranking, so with any of them set the
            # full depth is ranked first, or a page could come back short or empty.
            narrowed = (
                any(filters) or min_importance is not None or max_importance is not None
            )
            fetch_limit = (
                ARCHIVAL_SEARCH_MAX_DEPTH
                if narrowed
                else min(offset + limit, ARCHIVAL_SEARCH_MAX_DEPTH)
            )
            memories = await manager.search_memories(
                query=query,
                user_id=user_id,
                chat_id=None,  # Always search user-level
                limit=fetch_limit,
                record_access=False,
                deduplicate=not narrowed,
            )
            if min_importance is not None:
                memories = [
                    m
                    for m in memories
                    if float(m.get("importance", 0)) >= min_importance
                ]
            if max_importance is not None:
                memories = [
                    m
                    for m in memories
                    if float(m.get("importance", 0)) < max_importance
                ]
            if any(filters):
                memories = [
                    m
                    for m in memories
                    if matches_metadata(
                        m.get("metadata")
                        if isinstance(m.get("metadata"), dict)
                        else {},
                        *filters,
                    )
                ]
            if narrowed:
                memories = deduplicate_memory_results(memories)
            memories = memories[offset : offset + limit]
            manager.store.record_accesses(memories)
        else:
            # List all memories (no search). Ordering and the importance band are
            # applied across the whole set before pagination, so the first page is
            # the true first page and not just the first page re-sorted.
            memories = await manager.store.list_memories(
                user_id=user_id,
                chat_id=None,
                limit=limit,
                offset=offset,
                order_by=order_by,
                order_desc=order_desc,
                min_importance=min_importance,
                max_importance=max_importance,
                source_types=source_types,
                categories=categories,
                tags=tags,
                kinds=kinds,
                topics=topics,
            )
            total = await manager.store.get_memory_count(
                user_id=user_id,
                chat_id=None,
                min_importance=min_importance,
                max_importance=max_importance,
                source_types=source_types,
                categories=categories,
                tags=tags,
                kinds=kinds,
                topics=topics,
            )

        # Format memories for frontend
        formatted_memories = []
        for mem in memories:
            # Convert UUID to string
            mem_id = mem.get("id")
            if mem_id is not None:
                mem_id = str(mem_id)

            formatted_memories.append(
                {
                    "id": mem_id,
                    "content": mem.get("content"),
                    "created_at": mem.get("created_at").isoformat()
                    if mem.get("created_at")
                    else None,
                    "importance": float(mem.get("importance", 0.5)),
                    "access_count": int(mem.get("access_count", 0)),
                    "metadata": mem.get("metadata", {})
                    if isinstance(mem.get("metadata"), dict)
                    else {},
                    "similarity": float(
                        mem.get("similarity", mem.get("semantic_score", 0))
                    ),
                }
            )

        payload: dict[str, Any] = {
            "memories": formatted_memories,
            "count": len(formatted_memories),
            "offset": offset,
            "limit": limit,
        }
        # Only the list path knows the size of the matching set; a relevance
        # search has no meaningful total.
        if total is not None:
            payload["total"] = total

        # Facets are what the filter UI is drawn from, so they are only worth the
        # extra scan on the first page — later pages reuse what the client already has.
        if want_facets:
            payload["facets"] = await manager.store.get_memory_facets(
                user_id=user_id,
                chat_id=None,
                min_importance=min_importance,
                max_importance=max_importance,
                source_types=source_types,
            )

        return JSONResponse(payload)

    except ValueError as e:
        return JSONResponse({"error": f"Invalid parameter: {e}"}, status_code=400)
    except Exception as e:
        logger.error(f"Error searching archival memory: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def delete_archival_memory(request: Request) -> JSONResponse:
    """
    Delete a specific archival memory by ID.

    Path param:
        - memory_id: Memory identifier

    Returns:
        JSONResponse with success status
    """
    try:
        memory_id = request.path_params.get("memory_id")

        if not memory_id:
            return JSONResponse({"error": "Missing memory_id"}, status_code=400)

        manager = await _get_or_initialize_memory_manager()
        if not manager:
            return JSONResponse(
                {"error": "Memory system not initialized"}, status_code=503
            )

        # Files are the source of truth; LanceDB is derived. Deletion tombstones the
        # fact (so re-indexing can't resurrect it) and reindexes the source file —
        # we don't mutate LanceDB ad hoc (see the mutation invariant in the plan).
        mem = await manager.store.get_memory(memory_id)
        if not mem:
            return JSONResponse({"error": "Memory not found"}, status_code=404)

        md = getattr(manager, "markdown_store", None)
        content = mem.get("content", "")
        user_id = mem.get("user_id") or CONFIG.user_id
        meta = mem.get("metadata", {}) or {}
        source_type = meta.get("source_type")
        source_file = meta.get("source_file")

        if md and content:
            try:
                await md.append_tombstone(content)
            except Exception as e:
                logger.warning(f"Failed to tombstone deleted memory: {e}")

        if md and source_type == "archive_log" and source_file:
            # Diary fact: re-index the day's log; the tombstone makes the indexer skip it.
            await manager._core_indexer.reindex_file_now(
                markdown_store=md,
                lancedb_store=manager.store,
                embedding_gen=manager.embedding_gen,
                user_id=user_id,
                label="archive",
                filename=source_file,
            )
        else:
            # Notebook/core rows: drop the row now; the tombstone appended above makes
            # the indexer skip this chunk on any future rebuild (clear_and_full_reindex
            # included), so {"success": True} is durable — it can't resurrect. (If a later
            # dream *rewords* the fact into a new page paragraph, only the exact prior text
            # is tombstoned; that residue is reconciled by the next dream/lint pass.)
            await manager.store.delete_memory(memory_id)

        return JSONResponse({"success": True})

    except Exception as e:
        logger.error(f"Error deleting archival memory: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def get_archival_memory_origin(request: Request) -> JSONResponse:
    """The conversation a daily-log memory was captured from.

    Returns `{"date", "time", "chat_id", "title"}`; `chat_id` is null when the chat
    is gone or its id prefix is ambiguous. 404 for rows that are not log facts.
    """
    try:
        manager = await _get_or_initialize_memory_manager()
        if not manager:
            return JSONResponse(
                {"error": "Memory system not initialized"}, status_code=503
            )
        mem = await manager.store.get_memory(request.path_params["memory_id"])
        meta = (mem or {}).get("metadata") or {}
        origin = None
        if meta.get("source_type") == "archive_log" and meta.get("source_file"):
            origin = await run_in_threadpool(
                manager.markdown_store.find_fact_origin,
                meta["source_file"],
                mem.get("content", ""),
            )
        if not origin:
            return JSONResponse({"error": "Origin not found"}, status_code=404)

        db = get_database()
        prefix = origin.pop("chat_prefix")
        matches = [
            chat_id
            for chat_id in await run_in_threadpool(db.chat_log.chat_ids)
            if chat_id.startswith(prefix)
        ]
        chat = db.get_chat(matches[0]) if len(matches) == 1 else None
        return JSONResponse(
            origin
            | {
                "chat_id": chat.id if chat else None,
                "title": chat.title if chat else None,
            }
        )
    except Exception:
        logger.error(f"Error finding memory origin: {traceback.format_exc()}")
        return JSONResponse({"error": "Could not find origin"}, status_code=500)


async def _lessons_since(since: datetime) -> list[lessons.Lesson]:
    return [
        lesson
        for lesson in await lessons.tidy_up_lessons()
        if datetime.fromisoformat(lesson.learned) >= since
    ]


def _lessons_json(found: list[lessons.Lesson]) -> list[dict[str, Any]]:
    """Lessons with the conversations they came from, where those still exist."""
    db = get_database()
    chat_ids = db.chat_log.chat_ids() if any(x.sources for x in found) else []
    titles: dict[str, str | None] = {}

    def title(chat_id: str) -> str | None:
        if chat_id not in titles:
            chat = db.get_chat(chat_id)
            titles[chat_id] = chat.title if chat else None
        return titles[chat_id]

    rows = []
    for lesson in found:
        sources = []
        for source in lesson.sources:
            chat_id = lessons.find_chat_id(source.chat, chat_ids)
            if chat_id and title(chat_id) is not None:
                sources.append(
                    {
                        "chat_id": chat_id,
                        "title": title(chat_id),
                        "turn": source.turn,
                        "date": source.date or None,
                        "note": source.note,
                    }
                )
        rows.append(
            {
                "id": lesson.id,
                "content": lesson.text,
                "detail": lesson.detail,
                "page": lesson.page,
                "learned_at": lesson.learned,
                "sources": sources,
            }
        )
    return rows


async def get_learned_lessons(request: Request) -> JSONResponse:
    """The lessons the tidy-up learned in the last `days` (default 7), newest first."""
    try:
        days = max(1, min(int(request.query_params.get("days", "7")), 90))
        since = datetime.now(timezone.utc) - timedelta(days=days)
        found = await _lessons_since(since)
        return JSONResponse({"lessons": await run_in_threadpool(_lessons_json, found)})
    except ValueError as e:
        return JSONResponse({"error": f"Invalid parameter: {e}"}, status_code=400)
    except Exception:
        logger.error(f"Error reading learned lessons: {traceback.format_exc()}")
        return JSONResponse({"error": "Could not read lessons"}, status_code=500)


async def withdraw_lesson(request: Request) -> JSONResponse:
    """Take a wrong lesson off its page, and keep it from being learned again."""
    try:
        wanted = request.path_params["lesson_id"]
        manager = await _get_or_initialize_memory_manager()
        book = lessons.get_lesson_book()
        if not manager or not manager.markdown_store or book is None:
            return JSONResponse(
                {"error": "Memory system not initialized"}, status_code=503
            )
        lesson = next((x for x in await book.current() if x.id == wanted), None)
        if lesson is None:
            return JSONResponse({"error": "Lesson not found"}, status_code=404)
        # What was on disk before is kept as its own commit.
        await book.history.record_outside_changes()
        page = book.history.vault / lesson.page
        text = await run_in_threadpool(page.read_text, "utf-8")
        shorter = lessons.without_lesson(text, wanted)
        if shorter is None:
            return JSONResponse({"error": "Lesson not found"}, status_code=404)
        await run_in_threadpool(atomic_write_text, page, shorter)
        await book.history.commit(
            f"Withdraw a lesson from {page.stem}\n\n{lesson.text}", by_user=True
        )
        await manager.apply_memory_update(
            chat_id="",
            user_id=CONFIG.user_id,
            retract=lesson.text,
            retract_as="wrong",
        )
        await manager._core_indexer.reindex_file_now(
            markdown_store=manager.markdown_store,
            lancedb_store=manager.store,
            embedding_gen=manager.embedding_gen,
            user_id=CONFIG.user_id,
            label="notebook",
            filename=lesson.page,
        )
        return JSONResponse({"success": True})
    except Exception:
        logger.error(f"Error withdrawing a lesson: {traceback.format_exc()}")
        return JSONResponse({"error": "Could not withdraw the lesson"}, status_code=500)


def _still_on_page(content: str, page: str) -> bool:
    """Whether a page excerpt handed to an earlier turn is still what the page says."""
    history = get_history()
    if history is None:
        return True
    try:
        text = (history.vault / page).read_text("utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return all(line.strip() in text for line in content.splitlines())


def _latest_work(messages: list[dict[str, Any]]) -> str:
    """What the agent said and ran in the latest turn."""
    asked = max(
        (i for i, m in enumerate(messages) if m.get("role") == "user"), default=-1
    )
    return json.dumps(messages[asked + 1 :], ensure_ascii=False)


def _recalled_json(
    chat: Any, items: list[dict[str, Any]], known: list[lessons.Lesson]
) -> list[dict[str, Any]]:
    """The memories a turn was handed, as the reply shows them.

    `used` says the turn's work reflects the memory, `page` is set for an excerpt of a
    vault page, and `lesson` when that excerpt is a learned lesson.
    """
    work = _latest_work(chat.messages or [])
    rows = []
    for item in items:
        content = str(item.get("content", ""))
        page = None
        lesson = None
        used = lessons.shows_in(content, work)
        if item.get("source_type") == "notebook" and item.get("source_file"):
            page = str(item["source_file"]).replace("\\", "/")
            if not _still_on_page(content, page):
                continue
            text = capture.normalize(content)
            held = [
                x for x in known if x.page == page and capture.normalize(x.text) in text
            ]
            shown = [x for x in held if lessons.shows_in(x.text, work)]
            used = used or bool(shown)
            # An excerpt with several lessons is named after one only if that one shows.
            lesson = shown[0] if shown else held[0] if len(held) == 1 else None
        rows.append(
            {
                "id": item.get("id"),
                "content": content,
                "category": item.get("category"),
                "kind": item.get("kind"),
                "page": page,
                "editable": item.get("source_type") == "archive_log",
                "used": used,
                "lesson": _lessons_json([lesson])[0] if lesson else None,
            }
        )
    return rows


async def change_recalled_memory(request: Request) -> JSONResponse:
    """Correct (PUT, with `content`) or forget (DELETE) a memory shown under a reply.

    Only a fact from the daily log: a page excerpt is edited on its page.
    """
    try:
        chat_id = request.path_params["chat_id"]
        db = get_database()
        recall = await run_in_threadpool(db.get_memory_recall, chat_id)
        items = list(recall.items) if recall else []
        wanted = request.path_params["memory_id"]
        item = next((x for x in items if x.get("id") == wanted), None)
        if item is None:
            return JSONResponse({"error": "Memory not found"}, status_code=404)
        if item.get("source_type") != "archive_log":
            return JSONResponse(
                {"error": "This memory is part of a page; edit the page"},
                status_code=409,
            )
        replacement = None
        if request.method == "PUT":
            data = await request.json()
            raw = data.get("content") if isinstance(data, dict) else None
            replacement = " ".join(raw.split()) if isinstance(raw, str) else ""
            if not replacement:
                return JSONResponse({"error": "content is required"}, status_code=400)
        manager = await _get_or_initialize_memory_manager()
        if not manager:
            return JSONResponse(
                {"error": "Memory system not initialized"}, status_code=503
            )
        if replacement != item["content"]:
            # A rejected claim also blocks any later one that contains it, which a
            # corrected wording usually does, so only a deleted fact is "wrong".
            await manager.apply_memory_update(
                chat_id=chat_id,
                user_id=CONFIG.user_id,
                retract=item["content"],
                retract_as="outdated" if replacement else "wrong",
                exact=True,
                fact=replacement,
                kind=item.get("kind") or "user",
                category=item.get("category") or "context",
            )
        kept = [
            x | {"content": replacement} if x is item else x
            for x in items
            if x is not item or replacement
        ]
        await run_in_threadpool(db.set_memory_recall, chat_id, kept)
        return JSONResponse({"success": True})
    except Exception:
        logger.error(f"Error changing a recalled memory: {traceback.format_exc()}")
        return JSONResponse({"error": "Could not change the memory"}, status_code=500)


async def get_recent_memory_changes(request: Request) -> JSONResponse:
    """What memory picked up in the last `days` (default 7).

    `added` counts new typed log facts by kind, with the lessons the tidy-up took from
    whole conversations among the experience ones, `revised` lists facts captured as
    corrections of something already known, and `confirmed` lists known memories
    that came up again and are waiting for the next organize run to count them.
    """
    try:
        days = max(1, min(int(request.query_params.get("days", "7")), 90))
        manager = await _get_or_initialize_memory_manager()
        if not manager:
            return JSONResponse(
                {"error": "Memory system not initialized"}, status_code=503
            )
        since = datetime.now(timezone.utc) - timedelta(days=days)
        rows = await manager.store.list_memories(
            user_id=request.query_params.get("user_id", CONFIG.user_id),
            limit=RECENT_CHANGES_MAX_ROWS,
            source_types=["archive_log"],
        )
        learned = [
            capture.normalize(lesson.text) for lesson in await _lessons_since(since)
        ]
        added: dict[str, int] = {"experience": len(learned)} if learned else {}
        revised: list[dict[str, Any]] = []
        for row in rows:
            created = row.get("created_at")
            if not created or _as_utc(created) < since:
                continue
            meta = row.get("metadata") or {}
            kind = meta.get("kind", "untyped")
            # The tidy-up files a logged lesson on a page; it is one lesson, not two.
            if kind == "experience" and any(
                capture.similarity(capture.normalize(row["content"]), text)
                >= lessons.SAME_LESSON
                for text in learned
            ):
                continue
            if kind != "untyped":
                added[meta["kind"]] = added.get(meta["kind"], 0) + 1
            if "revision" in (meta.get("tags") or []):
                revised.append({"id": str(row["id"]), "content": row["content"]})

        since_day = since.strftime("%Y-%m-%d")
        confirmed = [
            row
            for row in manager.markdown_store.summarize_confirmations()
            if row["last"] >= since_day
        ]
        return JSONResponse(
            {
                "since": since_day,
                "added": added,
                "revised": revised[:RECENT_CHANGES_LIST],
                "confirmed": confirmed[:RECENT_CHANGES_LIST],
            }
        )
    except ValueError as e:
        return JSONResponse({"error": f"Invalid parameter: {e}"}, status_code=400)
    except Exception:
        logger.error(f"Error reading recent memory changes: {traceback.format_exc()}")
        return JSONResponse({"error": "Could not read recent changes"}, status_code=500)


async def get_chat_memory_activity(request: Request) -> JSONResponse:
    """What memory did in one chat.

    `recalled` holds the memories retrieved for its latest turn (null before any
    turn was recorded; see `_recalled_json`); `saved` lists facts captured from it, newest first.
    """
    try:
        chat_id = request.path_params["chat_id"]
        db = get_database()
        chat = await run_in_threadpool(db.get_chat, chat_id)
        if chat is None:
            return JSONResponse({"error": "Chat not found"}, status_code=404)

        recall = await run_in_threadpool(db.get_memory_recall, chat_id)
        recalled = await run_in_threadpool(
            _recalled_json,
            chat,
            recall.items if recall else [],
            await lessons.tidy_up_lessons(),
        )
        saved: list[dict[str, Any]] = []
        manager = get_memory_manager()
        if manager and manager.markdown_store:
            since = _as_utc(chat.created_at).strftime("%Y-%m-%d")
            sharing_prefix = [
                other
                for other in await run_in_threadpool(db.chat_log.chat_ids)
                if other != chat_id and other.startswith(chat_id[:8])
            ]
            saved = await run_in_threadpool(
                manager.markdown_store.find_chat_facts,
                chat_id,
                since,
                include_legacy=not sharing_prefix,
            )
        return JSONResponse(
            {
                "recalled": (
                    {
                        "items": recalled,
                        "updated_at": _as_utc(recall.updated_at).isoformat(),
                    }
                    if recall
                    else None
                ),
                "saved": saved,
            }
        )
    except Exception:
        logger.error(f"Error reading chat memory activity: {traceback.format_exc()}")
        return JSONResponse(
            {"error": "Could not read chat memory activity"}, status_code=500
        )


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


async def get_memory_stats(request: Request) -> JSONResponse:
    """
    Get memory statistics for a user.

    Query params:
        - user_id: User identifier (defaults to CONFIG.user_id)

    Returns:
        JSONResponse with statistics
    """
    try:
        user_id = request.query_params.get("user_id", CONFIG.user_id)

        manager = await _get_or_initialize_memory_manager()
        if not manager:
            return JSONResponse(
                {"error": "Memory system not initialized"}, status_code=503
            )

        # Get stats from store
        stats = await manager.store.get_memory_stats(user_id=user_id)

        return JSONResponse(stats)

    except Exception as e:
        logger.error(f"Error getting memory stats: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def consolidate_memory(request: Request) -> JSONResponse:
    """Trigger an on-demand memory ingest consolidation run."""
    try:
        from suzent.core.dream_runner import get_active_dream_runner

        runner = get_active_dream_runner()
        if runner is None:
            return JSONResponse({"error": "Dream runner not active"}, status_code=503)

        result = runner.start_force_run()
        return JSONResponse({"success": True, "result": result})

    except Exception as e:
        logger.error(f"Error during memory consolidation: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def lint_memory(request: Request) -> JSONResponse:
    """Trigger an on-demand memory lint pass."""
    try:
        from suzent.core.dream_runner import get_active_dream_runner

        runner = get_active_dream_runner()
        if runner is None:
            return JSONResponse({"error": "Dream runner not active"}, status_code=503)

        result = runner.start_lint_run()
        return JSONResponse({"success": True, "result": result})

    except Exception as e:
        logger.error(f"Error during memory lint: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def get_dream_status(request: Request) -> JSONResponse:
    """Return the background memory consolidation status."""
    try:
        from suzent.core.dream_runner import get_active_dream_runner

        runner = get_active_dream_runner()
        if runner is None:
            return JSONResponse(
                {
                    "active": False,
                    "available": False,
                    "enabled": CONFIG.memory_consolidation_enabled,
                    "running": False,
                    "reason": "Dream runner not active",
                }
            )

        # Status scans the archive and reads notebook files, which can block on
        # slow or unavailable storage independently of the server event loop.
        return JSONResponse(await run_in_threadpool(runner.status))

    except OSError as e:
        logger.warning(f"Dream status storage unavailable (errno={e.errno})")
        return JSONResponse(
            {"error": "Memory storage temporarily unavailable. Please retry."},
            status_code=503,
            headers={"Retry-After": "5"},
        )

    except Exception as e:
        logger.error(f"Error getting dream status: {traceback.format_exc()}")
        return JSONResponse({"error": str(e)}, status_code=500)
