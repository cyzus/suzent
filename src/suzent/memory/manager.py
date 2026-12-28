"""
Memory Manager - orchestrates core and archival memory operations.
"""

from collections import OrderedDict
import inspect
from pathlib import Path
from typing import Dict, List, Any, Optional, TYPE_CHECKING
from datetime import datetime, timedelta, timezone

from suzent.logger import get_logger
from suzent.llm import EmbeddingGenerator, LLMClient
from .lancedb_store import (
    LanceDBMemoryStore,
    deduplicate_memory_results,
    matches_metadata,
)
from .markdown_store import MarkdownMemoryStore
from .indexer import CoreMemoryFileIndexer
from .classifier import classify_fact
from . import capture, experience, memory_context, memory_map
from .models import (
    ExtractedFact,
    MemoryExtractionResult,
)

logger = get_logger(__name__)

if TYPE_CHECKING:
    from .wiki_manager import WikiManager

# Memory system constants
DEFAULT_MEMORY_RETRIEVAL_LIMIT = 5
DEFAULT_MEMORY_SEARCH_LIMIT = 10
# Kind lives in a JSON metadata column, so a kind-filtered search ranks this many
# rows first and filters them in Python; a plain top-N would leave few or none.
FILTERED_SEARCH_DEPTH = 200
# Extra hits read when core files are left out, so their chunks do not use up the
# limit. Small because this search runs on every turn and each row has its vector.
CORE_FILE_HEADROOM = 20

# Already-known facts shown to the extractor so a re-mention is not stored again.
# Ten is enough to cover the stable identity/preference facts that dominate the
# duplicate clusters without crowding out the turn itself.
KNOWN_FACTS_LIMIT = 10
KNOWN_FACTS_MAX_CHARS = 240
KNOWN_FACTS_QUERY_CHARS = 2000

# Sources where a matched claim is already written down for good. A transcript row is
# the user saying something, and MEMORY.md is generated from other rows -- neither is a
# record the write path can defer to.
DURABLE_SOURCE_TYPES = frozenset({"notebook", "archive_log"})
PAGE_SOURCE_TYPES = frozenset({"notebook", "core_file"})

# How close a stored row must be to a retraction to be hidden with it. Looser than
# capture's restatement check: the user describes the claim, rarely quotes it.
RETRACT_MATCH = 0.6

# Rendered core-memory prompts retained at once. Comfortably above the number of
# chats one service handles concurrently, while keeping the ceiling explicit.
CORE_MEMORY_CACHE_MAXSIZE = 256


class MemoryManager:
    """Central memory management service.

    Manages both core memory blocks (always-visible working memory) and
    archival memory (unlimited searchable storage with vector embeddings).

    Key principle: Agents recall memories via search, but don't manage them explicitly.
    Memory operations happen automatically or via dedicated update tools.
    """

    def __init__(
        self,
        store: LanceDBMemoryStore,
        embedding_model: str = None,
        embedding_dimension: int = 0,
        llm_for_extraction: Optional[str] = None,
        markdown_store: Optional[MarkdownMemoryStore] = None,
    ):
        """Initialize memory manager.

        Args:
            store: LanceDB store instance
            embedding_model: LiteLLM model identifier for embeddings
            embedding_dimension: Expected embedding dimension (0 = auto-detect)
            llm_for_extraction: LLM model for fact extraction (uses LLM if provided)
            markdown_store: Optional markdown-based memory store for human-readable persistence
        """
        self.store = store
        self.markdown_store = markdown_store
        # (chat_id, user_id, sandbox_enabled, *resolver paths) -> (revision, text).
        # An LRU, not a plain dict: keys outlive the thing they describe. Deleted
        # chats leave entries behind, and a chat that changes its cwd or notebook
        # mount strands its previous key forever, so in a long-running service the
        # footprint would track historical chat/path combinations rather than live
        # ones. Each entry holds a full rendered prompt, so that adds up.
        self._core_memory_cache: "OrderedDict[tuple, tuple]" = OrderedDict()
        self.embedding_gen = EmbeddingGenerator(
            model=embedding_model, dimension=embedding_dimension
        )
        self.llm_extraction_model = llm_for_extraction
        self.llm_client = (
            LLMClient(model=llm_for_extraction) if llm_for_extraction else None
        )
        if self.llm_client is not None:
            try:
                setattr(self.llm_client, "role", "memory")
            except Exception:
                pass
        self.wiki_manager: Optional["WikiManager"] = None
        # Shared indexer instance (also used by the lifecycle background watcher and
        # the dream runner) — the SOLE writer to the LanceDB search index.
        self._core_indexer = CoreMemoryFileIndexer()
        logger.info(
            f"MemoryManager initialized with embedding model: {embedding_model}, "
            f"extraction model: {llm_for_extraction}, "
            f"markdown: {'enabled' if markdown_store else 'disabled'}"
        )

    def set_embedding_model(self, model: str | None) -> None:
        """Switch vector search to *model*, or off with None, without a restart."""
        self.embedding_gen.model = model

    def set_extraction_model(self, model: str | None) -> None:
        """Apply role changes without rebuilding stores or background workers."""
        if model == self.llm_extraction_model:
            return
        client = LLMClient(model=model) if model else None
        if client is not None:
            try:
                setattr(client, "role", "memory")
            except Exception:
                pass
        self.llm_extraction_model = model
        self.llm_client = client

    # ===== Core Memory Blocks (File-based SSoT) =====

    # Default content when a block file does not yet exist
    _BLOCK_DEFAULTS: Dict[str, str] = {
        "persona": "You are Suzent, a helpful AI assistant with long-term memory.",
        "user": "No user information yet.",
        "facts": "No facts stored yet.",
        "context": "No current context.",
    }

    async def get_core_memory(
        self, chat_id: Optional[str] = None, user_id: Optional[str] = None
    ) -> Dict[str, str]:
        """Get core memory blocks from markdown files (file-based SSoT).

        Reads:
          - persona.md  → 'persona' block
          - user.md     → 'user' block
          - MEMORY.md   → 'facts' block
          - projects/{slug}/context.md → 'context' block (only when chat_id given)
        """
        blocks: Dict[str, str] = {}

        if self.markdown_store:
            # Global blocks — files in shared memory directory
            for label in ("persona", "user"):
                content = await self.markdown_store.read_block(label)
                if content is not None:
                    blocks[label] = content

            # Facts ← MEMORY.md
            memory_file = await self.markdown_store.read_memory_file()
            if memory_file is not None:
                blocks["facts"] = memory_file

            # Context ← project-scoped (only when chat_id available)
            if chat_id:
                ctx = await self.markdown_store.read_session_context(chat_id)
                if ctx is not None:
                    blocks["context"] = ctx
        else:
            # Fallback: read from LanceDB memory_blocks table (legacy path)
            blocks = await self.store.get_all_memory_blocks(
                chat_id=chat_id, user_id=user_id
            )

        # Apply defaults for any missing blocks
        for label, default_content in self._BLOCK_DEFAULTS.items():
            if label not in blocks:
                blocks[label] = default_content

        return blocks

    async def update_memory_block(
        self,
        label: str,
        content: str,
        chat_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> bool:
        """Update a core memory block by writing its corresponding markdown file."""
        try:
            if self.markdown_store:
                if label == "context":
                    if chat_id:
                        await self.markdown_store.write_session_context(
                            chat_id, content
                        )
                    else:
                        # No chat_id — skip silently (context is always session-scoped)
                        logger.debug("Skipping context write: no chat_id provided")
                elif label == "facts":
                    await self.markdown_store.write_memory_map(content)
                else:
                    await self.markdown_store.write_block(label, content)
            else:
                # Fallback: persist to LanceDB memory_blocks table
                await self.store.set_memory_block(
                    label=label, content=content, chat_id=chat_id, user_id=user_id
                )

            logger.info(
                f"Updated core memory block '{label}' for user={user_id}, chat={chat_id}"
            )
            return True
        except Exception as e:
            logger.error(f"Failed to update memory block '{label}': {e}")
            return False

    async def ensure_memory_map(self) -> bool:
        """Draft MEMORY.md from page titles when it is missing or empty.

        Returns whether a draft was written. An existing file is left alone even when
        it is not a map yet; lint reports it and the cleanup drafts convert it.
        """
        store = self.markdown_store
        if not store:
            return False
        draft = memory_map.draft_map(store.notebook_dir, store.list_notebook_pages())
        return await store.write_memory_map_if_missing(draft)

    async def lint_memory_files(self) -> List[memory_map.Finding]:
        """Contract findings for MEMORY.md, the always-injected files and page sizes."""
        store = self.markdown_store
        if not store:
            return []
        from suzent.config import CONFIG

        return await memory_map.lint_store(store, max_lines=CONFIG.memory_map_max_lines)

    @staticmethod
    def _resolver_paths(sandbox_enabled: bool, path_resolver) -> tuple:
        """Paths the core-memory section renders, as the resolver sees them now.

        Host mode bakes the working directory and notebook mount into the prompt,
        so these are part of the section's identity, not incidental formatting: a
        chat that changes its authorized cwd renders different text from the very
        same memory files.
        """
        if sandbox_enabled or path_resolver is None:
            return (None, None, "/workspace/context.md" if sandbox_enabled else None)

        shared_path = str(path_resolver.sandbox_data_path / "shared").replace("\\", "/")
        mount_notebook = (
            str(path_resolver.custom_mounts.get("/mnt/notebook", "")).replace("\\", "/")
            or None
        )
        # project_dir, not get_working_dir(): context.md is read back through
        # MarkdownMemoryStore.read_session_context(), which always resolves to the
        # chat's project directory. A chat pointed at an authorized cwd has a
        # different get_working_dir(), so rendering that would tell the agent to
        # write somewhere nothing ever reads.
        project_context_path = str(path_resolver.project_dir / "context.md").replace(
            "\\", "/"
        )
        return (shared_path, mount_notebook, project_context_path)

    async def format_core_memory_for_context(
        self,
        chat_id: Optional[str] = None,
        user_id: Optional[str] = None,
        sandbox_enabled: bool = True,
        path_resolver=None,
        notebook_skill_available: bool = False,
    ) -> str:
        """Format core memory as text for prompt injection."""
        try:
            blocks = await self.get_core_memory(chat_id=chat_id, user_id=user_id)
        except Exception as e:
            logger.error(f"Error getting core memory blocks: {e}")
            return ""

        shared_path, mount_notebook, project_context_path = self._resolver_paths(
            sandbox_enabled, path_resolver
        )

        return memory_context.format_core_memory_section(
            blocks,
            sandbox_enabled=sandbox_enabled,
            chat_id=chat_id,
            shared_path=shared_path,
            mount_notebook=mount_notebook,
            project_context_path=project_context_path,
            notebook_skill_available=notebook_skill_available,
            open_questions=(
                self.markdown_store.read_review_queue() if self.markdown_store else None
            ),
        )

    async def get_core_memory_context(
        self,
        chat_id: Optional[str] = None,
        user_id: Optional[str] = None,
        sandbox_enabled: bool = True,
        path_resolver=None,
        notebook_skill_available: bool = False,
    ) -> str:
        """Core-memory prompt section for a chat, rebuilt when its files change.

        ``format_core_memory_for_context`` reads four files and re-renders the
        whole section, which is too much to repeat on every model request. This
        wraps it in a cache keyed by the scope that actually varies, invalidated
        by ``core_memory_revision()`` so an edit to persona.md or MEMORY.md shows
        up on the very next turn.

        Falls through to an uncached render whenever there is no markdown store
        (the legacy LanceDB path), where no cheap revision exists.
        """
        store = self.markdown_store
        if store is None:
            return await self.format_core_memory_for_context(
                chat_id=chat_id,
                user_id=user_id,
                sandbox_enabled=sandbox_enabled,
                path_resolver=path_resolver,
                notebook_skill_available=notebook_skill_available,
            )

        # Host mode renders the working directory and notebook mount into the
        # section, so a chat that changes its authorized cwd must not be served
        # the previous paths just because the memory files are untouched.
        # notebook_skill_available changes the rendered text, so it is part of
        # the identity. Keying only on memory-file revisions meant toggling the
        # skill left every existing chat on the previous wording indefinitely.
        key = (
            chat_id,
            user_id,
            sandbox_enabled,
            notebook_skill_available,
        ) + self._resolver_paths(sandbox_enabled, path_resolver)
        try:
            revision = store.core_memory_revision(chat_id)
        except Exception as e:
            logger.debug(f"Core memory revision unavailable, rebuilding: {e}")
            revision = None

        if revision is not None:
            cached = self._core_memory_cache.get(key)
            if cached is not None and cached[0] == revision:
                self._core_memory_cache.move_to_end(key)
                return cached[1]

        rendered = await self.format_core_memory_for_context(
            chat_id=chat_id,
            user_id=user_id,
            sandbox_enabled=sandbox_enabled,
            path_resolver=path_resolver,
            notebook_skill_available=notebook_skill_available,
        )
        # format_core_memory_for_context() swallows read errors and returns "".
        # Caching that under an unchanged revision would turn one bad request into
        # a chat with no core memory until some unrelated file happens to change.
        if revision is not None and rendered:
            self._core_memory_cache[key] = (revision, rendered)
            self._core_memory_cache.move_to_end(key)
            while len(self._core_memory_cache) > CORE_MEMORY_CACHE_MAXSIZE:
                self._core_memory_cache.popitem(last=False)
        return rendered

    def _log_recalls(self, memories: List[Dict[str, Any]]) -> None:
        """Record retrieved memories to the recall log (usage signal for the map
        lint). Best-effort — never raises."""
        if not self.markdown_store or not memories:
            return
        try:
            for m in memories:
                if not isinstance(m, dict):
                    continue
                meta = m.get("metadata") if isinstance(m.get("metadata"), dict) else {}
                self.markdown_store.append_recall(
                    m.get("content", ""),
                    meta.get("source_type", ""),
                    meta.get("source_file", ""),
                )
        except Exception:
            pass

    async def retrieve_relevant_memories(
        self,
        query: str,
        chat_id: Optional[str] = None,
        user_id: Optional[str] = None,
        limit: int = DEFAULT_MEMORY_RETRIEVAL_LIMIT,
        use_embedding: bool = True,
    ) -> str:
        """
        Automatically retrieve and format relevant memories for a query.
        This is called before the agent processes the message to inject context.

        Args:
            query: User's input query
            chat_id: Optional chat context
            user_id: User identifier
            limit: Maximum number of memories to retrieve
            use_embedding: When True (default), use hybrid embedding+FTS search.
                When False, use FTS-only (local, no API call) — suitable for
                per-turn auto-injection where latency matters most.

        Returns:
            Formatted string with relevant memories, or empty string if none found
        """
        memories = await self.find_relevant_memories(
            query=query,
            chat_id=chat_id,
            user_id=user_id,
            limit=limit,
            use_embedding=use_embedding,
        )
        if not memories:
            return ""
        return memory_context.format_retrieved_memories_section(
            memories, tag_important=True
        )

    async def find_relevant_memories(
        self,
        query: str,
        chat_id: Optional[str] = None,
        user_id: Optional[str] = None,
        limit: int = DEFAULT_MEMORY_RETRIEVAL_LIMIT,
        use_embedding: bool = True,
        exclude_core_files: bool = False,
    ) -> List[Dict[str, Any]]:
        """The memories :meth:`retrieve_relevant_memories` would inject, unformatted.

        *exclude_core_files* leaves out persona.md, user.md and MEMORY.md, for a
        caller whose system prompt already carries them whole.
        """
        try:
            import time

            # Fast exit: if the archival store has no memories at all, skip
            # entirely — no point searching with nothing in the index.
            t0 = time.monotonic()
            count = await self.store.get_memory_count(user_id=user_id)
            logger.debug(
                f"[retrieve_relevant_memories] get_memory_count={count} elapsed={time.monotonic() - t0:.3f}s"
            )
            if count == 0:
                return []

            depth = limit + CORE_FILE_HEADROOM if exclude_core_files else limit
            if use_embedding:
                memories = await self.search_memories(
                    query=query,
                    limit=depth,
                    chat_id=chat_id,
                    user_id=user_id,
                    record_access=not exclude_core_files,
                )
            else:
                t1 = time.monotonic()
                memories = await self.store.fts_search(
                    query_text=query,
                    user_id=user_id or "",
                    chat_id=None,
                    limit=depth,
                    record_access=not exclude_core_files,
                )
                logger.debug(
                    f"[retrieve_relevant_memories] fts_search elapsed={time.monotonic() - t1:.3f}s results={len(memories)}"
                )

            if exclude_core_files:
                memories = [
                    m
                    for m in memories
                    if (m.get("metadata") or {}).get("source_type") != "core_file"
                ][:limit]
                self.store.record_accesses(memories)

            if not memories:
                return []

            self._log_recalls(memories)
            logger.info(f"Retrieved {len(memories)} relevant memories for query")
            return memories

        except Exception as e:
            logger.error(f"Failed to retrieve relevant memories: {e}")
            return []

    # ===== Archival Memory Search (Agent-facing) =====

    async def search_memories(
        self,
        query: str,
        limit: int = DEFAULT_MEMORY_SEARCH_LIMIT,
        chat_id: Optional[str] = None,
        user_id: Optional[str] = None,
        kinds: Optional[List[str]] = None,
        use_hybrid: bool = True,
        record_access: bool = True,
        deduplicate: bool = True,
    ) -> List[Dict[str, Any]]:
        """
        Semantic search for memories (agent-facing tool).
        Uses hybrid search when embeddings are configured; otherwise falls back
        to local full-text search so memory remains useful without an embedding
        provider. With *kinds*, only memories of those kinds are returned.

        Only the returned memories are counted as accessed, never the deeper set
        ranked for a kind filter. A caller that trims the results further passes
        ``record_access=False`` and records what it keeps. Callers that apply
        additional metadata/importance post-filters pass ``deduplicate=False``
        and deduplicate after filtering so distinct metadata rows are preserved.
        """
        depth = max(limit, FILTERED_SEARCH_DEPTH) if kinds else limit
        store_dedup = deduplicate and not kinds

        def _dedup_kwargs(fn: Any) -> Dict[str, Any]:
            if store_dedup:
                return {}
            try:
                params = inspect.signature(fn).parameters
            except (TypeError, ValueError):
                return {}
            if "deduplicate" in params or any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
            ):
                return {"deduplicate": False}
            return {}

        try:
            if not self.embedding_gen.model:
                results = await self.store.fts_search(
                    query_text=query,
                    user_id=user_id or "",
                    chat_id=chat_id,
                    limit=depth,
                    record_access=False,
                    **_dedup_kwargs(self.store.fts_search),
                )
            elif use_hybrid:
                results = await self.store.hybrid_search(
                    query_embedding=await self.embedding_gen.generate(query),
                    query_text=query,
                    user_id=user_id,
                    chat_id=chat_id,
                    limit=depth,
                    record_access=False,
                    **_dedup_kwargs(self.store.hybrid_search),
                )
            else:
                results = await self.store.semantic_search(
                    query_embedding=await self.embedding_gen.generate(query),
                    user_id=user_id,
                    chat_id=chat_id,
                    limit=depth,
                    record_access=False,
                    **_dedup_kwargs(self.store.semantic_search),
                )

            if kinds:
                filtered = [
                    r
                    for r in results
                    if matches_metadata(r.get("metadata") or {}, kinds=kinds)
                ]
                results = (
                    deduplicate_memory_results(filtered, limit)
                    if deduplicate
                    else filtered[:limit]
                )

            if record_access:
                self.store.record_accesses(results)
            self._log_recalls(results)
            logger.info(f"Memory search for '{query}': found {len(results)} results")
            return results

        except Exception as e:
            import traceback

            logger.error(f"Memory search failed: {e}")
            logger.error(f"Full traceback:\n{traceback.format_exc()}")
            return []

    # ===== Automatic Memory Management (Internal) =====

    async def process_conversation_for_memories(
        self,
        conversation_text: str,
        chat_id: str,
        user_id: str,
        recall_query: Optional[str] = None,
    ) -> MemoryExtractionResult:
        """
        Extract and store the important facts from a stretch of conversation.

        Args:
            conversation_text: The turns to analyze, formatted for the extractor
            chat_id: Chat identifier
            user_id: User identifier
            recall_query: Text to find already-known facts with; defaults to
                *conversation_text*

        Returns:
            MemoryExtractionResult with the list of extracted fact contents.

        Raises when the extraction model fails, so the caller can keep the turns
        and retry them.

        Append-only write path (fixes #34): facts are written to the markdown daily
        log (the source of truth) and indexed into LanceDB. There is still NO
        write-time deduplication — an update to a fact must never be silently
        dropped, which is what #34 was. Repetition is suppressed one step earlier
        instead, by showing the extractor what memory already holds so a re-mention
        is not extracted at all. What survives that is resolved by the dream
        consolidation pass. See docs/03-features/memory/README.md and
        docs/08-developing/architecture/memory-architecture.md.
        """
        result = MemoryExtractionResult.empty()

        try:
            # Show the model what memory already holds so a re-mention is not
            # stored as a new fact.
            known = await self._recall_known_facts(
                recall_query or conversation_text, user_id, chat_id
            )
            # Only the durable ones. The prompt tells the model not to re-extract what
            # it is shown, and a fact that exists solely in a transcript or in the
            # generated MEMORY.md is not recorded anywhere the write path is about to
            # record it -- suppressing it there means it never reaches the append-only
            # log at all, and `_split_confirmations` cannot recover a fact the model
            # already declined to emit.
            durable_known = [k["content"] for k in known if k.get("durable")]
            extracted_facts = await self._capture_facts(
                conversation_text, durable_known, chat_id
            )

            if not extracted_facts:
                logger.debug("No facts extracted from conversation")
                return result

            # Separate out the re-statements. What is left keeps the append-only path.
            extracted_facts, confirmations = await self._split_confirmations(
                extracted_facts, known, chat_id
            )
            result.confirmed_facts = [c[0] for c in confirmations]

            if not extracted_facts:
                logger.debug(
                    f"Conversation held only re-statements: {len(confirmations)} confirmed"
                )
                return result

            result.extracted_facts = [f.content for f in extracted_facts]
            logger.debug(
                f"Extracted {len(extracted_facts)} facts: {result.extracted_facts}"
            )

            # 1. Append to the markdown daily log (append-only source of truth).
            date = await self._write_facts_to_markdown(extracted_facts, chat_id)

            # 2. Index the day's log into LanceDB (the derived search index).
            if date:
                await self._index_daily_log(date, user_id)

            logger.info(
                f"Processed conversation: extracted {len(result.extracted_facts)} facts"
            )

        except Exception as e:
            logger.error(f"Failed to process conversation for memories: {e}")
            import traceback

            logger.error(traceback.format_exc())
            raise

        return result

    async def process_experience(
        self, batch: str, chat_id: str, user_id: str
    ) -> List[str]:
        """Capture lessons from a batch that shows a failure and its fix.

        Runs on every batch, scheduled turns included; one with no failure or
        correction in it costs no model call. A lesson memory already holds is recorded as a confirmation, so the dream
        raises its count instead of filing it twice. Never raises: the user-fact pass
        for the same batch has already been written, and a retry would repeat it.

        Returns the contents of the lessons written to the daily log.
        """
        if self.llm_client is None:
            return []
        if not experience.has_signal(batch):
            return []
        try:
            known = [
                k["content"]
                for k in await self._recall_known_facts(batch, user_id, chat_id)
                if k.get("durable")
            ]
            response = await self.llm_client.extract_with_schema(
                prompt=experience.format_experience_prompt(batch, known),
                response_model=experience.LessonResponse,
                system=experience.EXPERIENCE_SYSTEM_PROMPT,
            )
            rejected = (
                self.markdown_store.read_rejected() if self.markdown_store else []
            )
            result = experience.gate(
                response.lessons, batch, rejected=rejected, known=known
            )
            if not self.markdown_store:
                return []
            self._log_dropped(
                "experience",
                chat_id,
                [
                    {"code": code, **lesson.model_dump()}
                    for code, lesson in result.dropped
                ],
            )
            date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            for lesson, matched in result.repeated:
                await self.markdown_store.append_confirmation(
                    content=lesson.content, matched=matched, date=date, chat_id=chat_id
                )
            if not result.kept:
                return []
            await self._write_facts_to_markdown(
                [
                    ExtractedFact(
                        content=lesson.content,
                        category="technical",
                        importance=lesson.importance,
                        tags=["kind:experience", "source:outcome", lesson.scope_tag],
                        evidence=lesson.evidence,
                    )
                    for lesson in result.kept
                ],
                chat_id,
            )
            await self._index_daily_log(date, user_id)
            logger.info(f"Captured {len(result.kept)} lesson(s) from chat {chat_id}")
            return [lesson.content for lesson in result.kept]
        except Exception as e:
            logger.warning(f"Experience capture for {chat_id} failed: {e}")
            return []

    async def _index_daily_log(self, date: str, user_id: str) -> None:
        """Reindex one day's log. The indexer is the only writer to LanceDB."""
        if not self.markdown_store:
            return
        try:
            await self._core_indexer.reindex_file_now(
                markdown_store=self.markdown_store,
                lancedb_store=self.store,
                embedding_gen=self.embedding_gen,
                user_id=user_id,
                label="archive",
                filename=f"{date}.md",
            )
        except Exception as e:
            logger.warning(f"Failed to index daily log {date}: {e}")

    async def apply_memory_update(
        self,
        *,
        user_id: str,
        chat_id: str,
        fact: Optional[str] = None,
        retract: Optional[str] = None,
        retract_as: str = "wrong",
        exact: bool = False,
        kind: str = "user",
        category: str = "context",
        horizon: str = "durable",
        evidence: str = "",
        via: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Record what the user asked to remember, retract or correct, or what the
        agent learned from an outcome or a source it read.

        One entry point for all of them: a correction is a retraction plus the fact that
        replaces it. *kind* sets the provenance tags the dream routes by; only a User
        fact is marked `explicit`, since only the user can vouch for one. A retraction
        tombstones the matching log rows so search stops returning them; a claim on a
        notebook page is left for the dream to remove, since its chunk holds other
        claims too. One marked *wrong* also goes on the rejected list, so capture,
        the dream and lint keep it from coming back. *outdated* only hides it: the claim
        was true once and the dream may still keep it as history. *exact* spares facts
        that are merely worded alike, for a claim the user picked rather than described.

        *via* names another agent (Claude Code, Codex, ...) writing through the memory
        MCP server. Its word is relayed, so a User fact from it is tagged
        `source:external_agent` and never `explicit`.

        Returns `{"retracted": [...], "written": str | None}`.
        """
        if not self.markdown_store:
            raise RuntimeError("Memory files are not available")
        store = self.markdown_store
        now = datetime.now(timezone.utc)
        date = now.strftime("%Y-%m-%d")
        retracted: List[str] = []

        if retract and retract.strip():
            retract = " ".join(retract.split())
            if retract_as == "wrong":
                await store.append_rejected(retract, date)
            key = capture.normalize(retract)
            matches = await self.search_memories(
                query=retract,
                limit=KNOWN_FACTS_LIMIT,
                user_id=user_id,
                deduplicate=False,
            )
            archive_days: set = set()
            for row in matches:
                content = str(row.get("content", ""))
                body = capture.normalize(content)
                meta = row.get("metadata") or {}
                # A page chunk coalesces many claims; tombstoning it would hide them
                # all. The dream removes the claim from the page instead.
                if meta.get("source_type") in PAGE_SOURCE_TYPES:
                    continue
                alike = body == key or (
                    not exact
                    and (key in body or capture.similarity(key, body) >= RETRACT_MATCH)
                )
                if not body or not alike:
                    continue
                await store.append_tombstone(content)
                retracted.append(content)
                source_file = meta.get("source_file")
                if meta.get("source_type") == "archive_log" and source_file:
                    archive_days.add(Path(source_file).stem)
                elif row.get("id"):
                    await self.store.delete_memory(row["id"])
            await store.append_tombstone(retract)
            for day in archive_days:
                await self._index_daily_log(day, user_id)

        written: Optional[str] = None
        if fact and fact.strip():
            written = " ".join(fact.split())
            match kind:
                case "experience":
                    tags = ["kind:experience", "source:outcome"]
                case "world":
                    tags = ["kind:world", "source:tool_output"]
                case _ if via:
                    tags = ["kind:user", "source:external_agent"]
                case _:
                    tags = ["kind:user", "source:user_said", "explicit"]
            if via:
                tags.append(f"via:{via}")
            if horizon == "dated":
                stale = now + timedelta(days=capture.DATED_STALE_DAYS)
                tags += ["dated", f"stale_after:{stale.strftime('%Y-%m-%d')}"]
            if retract:
                tags.append("revision")
            await store.append_daily_log(
                chat_id=chat_id or ("external_agent" if via else "memory_update"),
                facts=[
                    {
                        "content": written,
                        "category": category,
                        "tags": tags,
                        "evidence": evidence,
                    }
                ],
                date=date,
            )
            await self._index_daily_log(date, user_id)

        logger.info(
            f"memory_update: retracted {len(retracted)} row(s)"
            + (", wrote one fact" if written else "")
        )
        return {"retracted": retracted, "written": written}

    async def _split_confirmations(
        self,
        facts: List[ExtractedFact],
        known: List[Dict[str, Any]],
        chat_id: str,
    ) -> tuple:
        """Divide extracted facts into ones to write and ones already on record.

        Returns `(to_write, confirmations)`. A fact is a confirmation only when it
        matches a *durably recorded* claim in the same words with no new specifics
        (see `classifier.classify_fact`); it then becomes a line in the confirmations
        sidecar instead of a redundant row in the daily log. Nothing is lost by that:
        the identical text is already in a vault page or an earlier log, and the fact
        that it recurred is what the sidecar records.

        A revision is written exactly as before — issue #34 was a write-time dedup that
        swallowed an update, and nothing here is allowed to do that again. It is only
        tagged, so the dream knows to treat it as an update to a claim it already holds.

        Best-effort: if the sidecar write fails, the fact falls back to the normal
        append-only path.
        """
        if not self.markdown_store or not known:
            return facts, []

        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        durable = [k["content"] for k in known if k.get("durable")]
        to_write: List[ExtractedFact] = []
        confirmations: List[tuple] = []

        for fact in facts:
            verdict = classify_fact(fact.content, durable)
            if verdict.is_confirmation:
                try:
                    await self.markdown_store.append_confirmation(
                        content=fact.content,
                        matched=verdict.matched,
                        date=date,
                        chat_id=chat_id,
                    )
                    confirmations.append((fact.content, verdict.matched))
                    continue
                except Exception as e:
                    logger.warning(
                        f"Confirmation sidecar write failed; logging the fact: {e}"
                    )
            elif verdict.is_revision and "revision" not in (fact.tags or []):
                fact.tags = list(fact.tags or []) + ["revision"]
            to_write.append(fact)

        if confirmations:
            logger.info(
                f"{len(confirmations)} fact(s) already on record; "
                f"recorded as confirmations rather than new rows"
            )
        return to_write, confirmations

    async def _recall_known_facts(
        self, turn_text: str, user_id: str, chat_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Facts already in memory that are close to this turn, nearest-first.

        Returns `[{"content", "durable"}]`. *durable* marks the rows that come from an
        append-only store — a vault page or a daily log — as opposed to a chat
        transcript or the generated `MEMORY.md`. Only a durable match can justify not
        writing a repeat to the log, because only there is the claim already recorded
        somewhere the write path is not about to record it.

        Best-effort: any failure returns [] and extraction runs exactly as it did
        before. Enriching the prompt must never be able to block a memory write.
        """
        query = turn_text[:KNOWN_FACTS_QUERY_CHARS]
        if not query.strip():
            return []
        try:
            results = await self.search_memories(
                query=query,
                limit=KNOWN_FACTS_LIMIT,
                user_id=user_id,
                chat_id=chat_id,
            )
        except Exception as e:
            logger.warning(f"Known-fact recall failed; extracting without it: {e}")
            return []

        facts: List[Dict[str, Any]] = []
        seen: set = set()
        for r in results:
            content = " ".join(str(r.get("content", "")).split())
            if not content:
                continue
            key = content.lower()
            if key in seen:
                continue
            seen.add(key)
            metadata = r.get("metadata") or {}
            facts.append(
                {
                    "content": content[:KNOWN_FACTS_MAX_CHARS],
                    "durable": metadata.get("source_type") in DURABLE_SOURCE_TYPES,
                }
            )
        return facts

    async def _write_facts_to_markdown(
        self, facts: List[ExtractedFact], chat_id: str
    ) -> Optional[str]:
        """Append extracted facts to the daily markdown log (append-only).

        Returns the date string (YYYY-MM-DD, UTC) the facts were written to, or
        None if the markdown store is unavailable. A failed write raises, so the
        extraction queue keeps the turns instead of skipping facts it never stored.
        """
        if not self.markdown_store:
            return None

        fact_dicts = [
            {
                "content": f.content,
                "category": f.category or "general",
                "importance": f.importance,
                "tags": f.tags,
                "evidence": f.evidence,
            }
            for f in facts
        ]
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        await self.markdown_store.append_daily_log(
            chat_id=chat_id, facts=fact_dicts, date=date
        )
        return date

    def _log_dropped(self, channel: str, chat_id: str, dropped: List[dict]) -> None:
        """Keep what a gate turned away, so a wrong drop can be found later."""
        if not dropped:
            return
        logger.info(
            f"{channel} gate dropped {len(dropped)}: "
            + ", ".join(d["code"] for d in dropped)
        )
        if self.markdown_store:
            self.markdown_store.append_capture_dropped(
                {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "chat_id": chat_id,
                    "channel": channel,
                    "dropped": dropped,
                }
            )

    async def _run_capture(
        self, content: str, known_facts: List[str]
    ) -> Optional[capture.GateResult]:
        """Typed capture and its gate. None when no extraction model is set."""
        client = self.llm_client
        if client is None:
            return None
        response = await client.extract_with_schema(
            prompt=capture.format_capture_prompt(content, known_facts),
            response_model=capture.CaptureResponse,
            system=capture.CAPTURE_SYSTEM_PROMPT,
        )
        rejected = self.markdown_store.read_rejected() if self.markdown_store else []
        return capture.gate(
            response.facts, content, rejected=rejected, known=known_facts
        )

    async def _capture_facts(
        self, content: str, known_facts: List[str], chat_id: str
    ) -> List[ExtractedFact]:
        """Typed capture: what the gate keeps, as facts for the daily log.

        Raises when the model fails, so the extraction queue keeps the turns and
        retries them.
        """
        result = await self._run_capture(content, known_facts)
        if result is None:
            return []
        self._log_dropped(
            "facts",
            chat_id,
            [{"code": code, **f.model_dump()} for code, f in result.dropped],
        )
        stale_after = (
            datetime.now(timezone.utc) + timedelta(days=capture.DATED_STALE_DAYS)
        ).strftime("%Y-%m-%d")
        facts: List[ExtractedFact] = []
        for fact in result.kept:
            tags = capture.fact_tags(fact, stale_after)
            if fact.content in result.ungrounded:
                tags.append("ungrounded")
            facts.append(
                ExtractedFact(
                    content=fact.content,
                    category=fact.category,
                    importance=fact.importance,
                    tags=tags,
                    evidence=fact.evidence,
                )
            )
        return facts

    # ===== Utility Methods =====

    async def get_memory_stats(self, user_id: str) -> Dict[str, Any]:
        """Get statistics about user's memories."""
        try:
            total_count = await self.store.get_memory_count(user_id=user_id)

            return {"total_memories": total_count, "user_id": user_id}
        except Exception as e:
            logger.error(f"Failed to get memory stats: {e}")
            return {"total_memories": 0, "user_id": user_id}
