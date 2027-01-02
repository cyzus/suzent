"""Transport-safe parsing and rendering for inline citation markers.

PUA markers are useful between the model and the desktop renderer, but they are
not a durable interchange format.  This module is the backend authority for
normalising every supported marker spelling and rendering citations at
boundaries that cannot consume Suzent's rich citation protocol.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping
from urllib.parse import urlparse


PUA_START = "\ue200"
PUA_END = "\ue201"
PUA_SEPARATOR = "\ue202"
OBJECT_REPLACEMENT = "\ufffc"

_ASCII_MARKER = r"\[\[([a-zA-Z]+):\s*([^\]\n]+?)\s*\]\]"
_PUA_MARKER = r"\ue200([a-zA-Z]+)\ue202([^\ue201]+)\ue201"
_OBJECT_MARKER = (
    r"\ufffc([a-zA-Z]+)\ufffc"
    r"([a-zA-Z0-9_,\s]+(?:\ufffc[a-zA-Z0-9_,\s]+)*)\ufffc"
)
_LOOSE_CITE_MARKER = (
    r"\bcite[-:]((?:[a-zA-Z0-9_]+_src_\d+)"
    r"(?:\s*,\s*[a-zA-Z0-9_]+_src_\d+)*)\b"
)
CITATION_MARKER_RE = re.compile(
    "|".join((_ASCII_MARKER, _PUA_MARKER, _OBJECT_MARKER, _LOOSE_CITE_MARKER))
)
_PREVIEW_EXTRA_MARKER_RE = re.compile(
    r"\bcite(?:[a-zA-Z0-9_]+_src_\d+(?:\s*,\s*[a-zA-Z0-9_]+_src_\d+)*)\b"
    r"|\[(?:[a-zA-Z0-9_]+_src_\d+(?:\s*,\s*[a-zA-Z0-9_]+_src_\d+)*)\]"
)
_SPACE_BEFORE_PUNCT_RE = re.compile(r"[ \t]+([.,;:!?，。；：！？)\]】])")
_MULTI_HSPACE_RE = re.compile(r"[ \t]{2,}")
_PARTIAL_MARKER_RE = re.compile(
    r"(?:\[$|(?:\[\[|\ue200|\ufffc)[a-zA-Z]*"
    r"(?:[:\ue202\ufffc][^\]\ue201\ufffc]*\]?)?$)"
)
_PROTOCOL_PARTIAL_MARKER_RE = re.compile(
    r"(?:(?:\ue200|\ufffc)[a-zA-Z]*(?:[\ue202\ufffc][^\ue201\ufffc]*)?$)"
)
_STREAMING_LOOSE_MARKER_RE = re.compile(
    r"\bc(?:i(?:t(?:e(?:[-:][a-zA-Z0-9_]*(?:\s*,\s*[a-zA-Z0-9_]*)*\s*)?)?)?)?$"
)
_ID_SEPARATOR_RE = re.compile(r"[,\ue202\ufffc]")
_RESERVED_DELIMITER_RE = re.compile(r"[\ue200-\ue202\ufffc]")


@dataclass(frozen=True)
class CitationMarker:
    """One parsed inline rich-content marker."""

    marker_type: str
    source_ids: tuple[str, ...]
    form: str = "protocol"


def _parse_match(match: re.Match[str]) -> CitationMarker:
    if match.group(1):
        form = "ascii"
    elif match.group(7):
        form = "loose"
    else:
        form = "protocol"
    marker_type = (
        match.group(1)
        or match.group(3)
        or match.group(5)
        or ("cite" if match.group(7) else "")
    ).lower()
    payload = match.group(2) or match.group(4) or match.group(6) or match.group(7) or ""
    source_ids = tuple(
        token.strip() for token in _ID_SEPARATOR_RE.split(payload) if token.strip()
    )
    return CitationMarker(marker_type=marker_type, source_ids=source_ids, form=form)


def _markdown_code_spans(
    text: str, *, include_unclosed_inline: bool = False
) -> list[tuple[int, int]]:
    """Return ``(start, end)`` ranges covered by Markdown fenced/inline code."""
    spans: list[tuple[int, int]] = []
    n = len(text)
    i = 0
    while i < n:
        if i == 0 or text[i - 1] == "\n":
            j = i
            while j < n and j - i < 3 and text[j] == " ":
                j += 1
            if j < n and text[j] in ("`", "~"):
                fence_char = text[j]
                k = j
                while k < n and text[k] == fence_char:
                    k += 1
                fence_len = k - j
                if fence_len >= 3:
                    line_end = text.find("\n", k)
                    info = text[k:] if line_end == -1 else text[k:line_end]
                    if fence_char != "`" or "`" not in info:
                        if line_end == -1:
                            spans.append((i, n))
                            break
                        pos = line_end + 1
                        block_end = n
                        while pos < n:
                            next_nl = text.find("\n", pos)
                            line_slice_end = n if next_nl == -1 else next_nl
                            c = pos
                            while c < line_slice_end and c - pos < 3 and text[c] == " ":
                                c += 1
                            c_end = c
                            while c_end < line_slice_end and text[c_end] == fence_char:
                                c_end += 1
                            if (
                                c_end - c >= fence_len
                                and text[c_end:line_slice_end].strip(" \t\r") == ""
                            ):
                                block_end = n if next_nl == -1 else next_nl + 1
                                break
                            if next_nl == -1:
                                break
                            pos = next_nl + 1
                        spans.append((i, block_end))
                        i = block_end
                        continue

        if text[i] == "`":
            tick_end = i
            while tick_end < n and text[tick_end] == "`":
                tick_end += 1
            tick_len = tick_end - i
            search = tick_end
            closed_end: int | None = None
            while search < n:
                nxt = text.find("`", search)
                if nxt == -1:
                    break
                run_end = nxt
                while run_end < n and text[run_end] == "`":
                    run_end += 1
                if run_end - nxt == tick_len:
                    closed_end = run_end
                    break
                search = run_end
            if closed_end is not None:
                spans.append((i, closed_end))
                i = closed_end
                continue
            if include_unclosed_inline and "\n\n" not in text[tick_end:]:
                spans.append((i, n))
                break
            i = tick_end
            continue

        i += 1
    return spans


def _in_spans(pos: int, spans: list[tuple[int, int]]) -> bool:
    for start, end in spans:
        if start <= pos < end:
            return True
        if pos < start:
            return False
    return False


def strip_trailing_partial_marker(text: str) -> str:
    """Hide a marker that was truncated or is incomplete while streaming."""
    return _PARTIAL_MARKER_RE.sub("", text)


def strip_citation_markers(text: str) -> str:
    """Remove inline citation markers for short plain-text surfaces (notifications, previews).

    Unlike :func:`render_citations_plain_text`, this does not emit numbered
    footnotes or a ``Sources:`` footer. ASCII/loose/bracket examples inside
    Markdown code spans or fenced blocks are preserved, while protocol glyphs
    (PUA/OBJ) are always stripped so they never leak to OS banners or list rows.
    """
    if not text:
        return text

    code_spans = _markdown_code_spans(text)
    changed = False

    if _in_spans(len(text) - 1, code_spans):
        cleaned = _PROTOCOL_PARTIAL_MARKER_RE.sub("", text)
    else:
        cleaned = strip_trailing_partial_marker(text)
    if cleaned != text:
        changed = True
        code_spans = _markdown_code_spans(cleaned)

    def _strip_primary(match: re.Match[str]) -> str:
        nonlocal changed
        marker = _parse_match(match)
        if _in_spans(match.start(), code_spans) and marker.form in ("ascii", "loose"):
            return match.group(0)
        changed = True
        return ""

    cleaned = CITATION_MARKER_RE.sub(_strip_primary, cleaned)

    if _PREVIEW_EXTRA_MARKER_RE.search(cleaned):
        code_spans = _markdown_code_spans(cleaned)

        def _strip_extra(match: re.Match[str]) -> str:
            nonlocal changed
            if _in_spans(match.start(), code_spans):
                return match.group(0)
            changed = True
            return ""

        cleaned = _PREVIEW_EXTRA_MARKER_RE.sub(_strip_extra, cleaned)

    stripped_delims = _RESERVED_DELIMITER_RE.sub("", cleaned)
    if stripped_delims != cleaned:
        changed = True
        cleaned = stripped_delims

    if not changed:
        return text

    cleaned = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", cleaned)
    cleaned = _MULTI_HSPACE_RE.sub(" ", cleaned)
    return "\n".join(line.rstrip(" \t") for line in cleaned.splitlines()).strip()


def rewrite_citation_ids(
    text: str,
    id_map: Mapping[str, str],
    *,
    drop_unknown: bool = True,
) -> str:
    """Rewrite citations into debuggable ASCII markers using ``id_map``."""

    def replace(match: re.Match[str]) -> str:
        marker = _parse_match(match)
        if marker.marker_type != "cite":
            return ""
        rewritten = [
            id_map[source_id] for source_id in marker.source_ids if source_id in id_map
        ]
        if not rewritten and not drop_unknown:
            rewritten = list(marker.source_ids)
        return f"[[cite:{','.join(rewritten)}]]" if rewritten else ""

    return strip_trailing_partial_marker(CITATION_MARKER_RE.sub(replace, text))


def namespace_sources(
    sources: Iterable[Mapping[str, object]], namespace: str
) -> tuple[list[dict], dict[str, str]]:
    """Give sources collision-safe IDs for transport into another agent run."""
    safe_namespace = re.sub(r"[^a-zA-Z0-9_]", "_", namespace).strip("_")
    safe_namespace = safe_namespace or "agent"
    namespaced: list[dict] = []
    id_map: dict[str, str] = {}
    for index, source in enumerate(sources, 1):
        old_id = str(source.get("id") or "").strip()
        if not old_id or old_id in id_map:
            continue
        new_id = f"sa_{safe_namespace}_src_{index}"
        copied = dict(source)
        copied["id"] = new_id
        copied.setdefault("type", "subagent")
        namespaced.append(copied)
        id_map[old_id] = new_id
    return namespaced, id_map


def truncate_citation_text(text: str, limit: int) -> str:
    """Truncate without ever cutting through a citation marker."""
    if limit <= 0:
        return ""
    output: list[str] = []
    length = 0
    cursor = 0
    for match in CITATION_MARKER_RE.finditer(text):
        plain = text[cursor : match.start()]
        remaining = limit - length
        if len(plain) >= remaining:
            return "".join(output) + plain[: max(0, remaining - 1)].rstrip() + "…"
        output.append(plain)
        length += len(plain)
        marker = match.group(0)
        if length + len(marker) > limit:
            return "".join(output).rstrip() + "…"
        output.append(marker)
        length += len(marker)
        cursor = match.end()
    tail = strip_trailing_partial_marker(text[cursor:])
    remaining = limit - length
    if len(tail) <= remaining:
        return "".join(output) + tail
    return "".join(output) + tail[: max(0, remaining - 1)].rstrip() + "…"


def _render_citations_plain_text(
    text: str,
    sources_by_id: Mapping[str, Mapping[str, object]],
    *,
    include_sources: bool = True,
    include_unclosed_inline: bool = False,
    skipped_starts: set[int] | None = None,
) -> tuple[str, list[int]]:
    code_spans = _markdown_code_spans(
        text, include_unclosed_inline=include_unclosed_inline
    )
    if text and _in_spans(len(text) - 1, code_spans):
        text = _PROTOCOL_PARTIAL_MARKER_RE.sub("", text)
    else:
        text = strip_trailing_partial_marker(text)
    code_spans = _markdown_code_spans(
        text, include_unclosed_inline=include_unclosed_inline
    )

    ordered_ids: list[str] = []
    numbers: dict[str, int] = {}
    unresolved_passed: list[int] = []
    skip = skipped_starts or ()

    def replace(match: re.Match[str]) -> str:
        marker = _parse_match(match)
        in_code = _in_spans(match.start(), code_spans)
        # Preserve ASCII and loose syntax verbatim inside Markdown code spans
        # and fenced blocks so code/docs discussing citations are not rewritten.
        # Protocol glyphs (PUA/OBJ) are still processed so they never leak.
        if in_code and marker.form in ("ascii", "loose"):
            return match.group(0)
        if marker.marker_type != "cite":
            return ""
        if match.start() in skip:
            return match.group(0) if marker.form == "loose" else ""

        resolved_ids = [
            source_id for source_id in marker.source_ids if source_id in sources_by_id
        ]
        if not resolved_ids:
            if _RESERVED_DELIMITER_RE.sub("", text[match.end() :]).rstrip():
                unresolved_passed.append(match.start())
            # Never emit dangling footnote numbers or "Source unavailable (...)"
            # lines for unknown IDs. Preserve plain-text loose tokens so prose
            # mentioning an id is not silently eaten; strip protocol/ASCII ones.
            return match.group(0) if marker.form == "loose" else ""

        labels: list[str] = []
        for source_id in resolved_ids:
            if source_id not in numbers:
                ordered_ids.append(source_id)
                numbers[source_id] = len(ordered_ids)
            labels.append(str(numbers[source_id]))
        prefix = ""
        if match.start() > 0 and not text[match.start() - 1].isspace():
            prefix = " "
        return f"{prefix}[{', '.join(labels)}]"

    body = CITATION_MARKER_RE.sub(replace, text)
    # A malformed marker must still never leak Suzent's reserved protocol
    # characters to an external text surface.
    body = _RESERVED_DELIMITER_RE.sub("", body).rstrip()
    if not include_sources or not ordered_ids:
        return body, unresolved_passed

    lines: list[str] = []
    for source_id in ordered_ids:
        source = sources_by_id[source_id]
        number = numbers[source_id]
        title = str(source.get("title") or source_id).strip()
        url = str(source.get("url") or "").strip()
        lines.append(f"[{number}] {title} — {url}" if url else f"[{number}] {title}")
    return f"{body}\n\nSources:\n" + "\n".join(lines), unresolved_passed


def render_citations_plain_text(
    text: str,
    sources: Iterable[Mapping[str, object]] = (),
    *,
    include_sources: bool = True,
) -> str:
    """Render rich citations as portable numbered references and URLs."""
    sources_by_id = {
        str(source.get("id")): dict(source) for source in sources if source.get("id")
    }
    rendered, _ = _render_citations_plain_text(
        text,
        sources_by_id,
        include_sources=include_sources,
    )
    return rendered


class CitationStreamRenderer:
    """Incrementally remove rich markers while preserving streamed text."""

    def __init__(self) -> None:
        self._raw = ""
        self._rendered_body = ""
        self._sources: dict[str, dict] = {}
        self._skipped_marker_starts: set[int] = set()

    @property
    def sources(self) -> list[dict]:
        """Return all sources collected so far."""
        return list(self._sources.values())

    def add_sources(self, sources: Iterable[Mapping[str, object]]) -> None:
        for source in sources:
            source_id = str(source.get("id") or "")
            if source_id:
                self._sources[source_id] = dict(source)

    def feed(self, chunk: str) -> str:
        self._raw += chunk
        code_spans = _markdown_code_spans(self._raw, include_unclosed_inline=True)
        # Loose markers have no closing delimiter, so hold a possible opener
        # and its payload until subsequent text establishes the full match
        # (unless it sits inside a Markdown code span/block).
        pending = _STREAMING_LOOSE_MARKER_RE.search(self._raw)
        if pending and not _in_spans(pending.start(), code_spans):
            stable = self._raw[: pending.start()]
        else:
            stable = self._raw
        rendered, unresolved_passed = _render_citations_plain_text(
            stable,
            self._sources,
            include_sources=False,
            include_unclosed_inline=True,
            skipped_starts=self._skipped_marker_starts,
        )
        if not rendered.startswith(self._rendered_body):
            # Defensive fallback: never leak protocol characters if an upstream
            # transport rewrote an already-emitted prefix.
            self._rendered_body = rendered
            return ""
        self._skipped_marker_starts.update(unresolved_passed)
        delta = rendered[len(self._rendered_body) :]
        self._rendered_body = rendered
        return delta

    def finish(self) -> str:
        final, _ = _render_citations_plain_text(
            self._raw,
            self._sources,
            include_sources=True,
            include_unclosed_inline=True,
            skipped_starts=self._skipped_marker_starts,
        )
        if final.startswith(self._rendered_body):
            delta = final[len(self._rendered_body) :]
            self._rendered_body = final
            return delta
        return ""


def collect_citation_sources_by_id(messages: Iterable[object]) -> dict[str, dict]:
    """Collect deduplicated citation sources persisted across display messages."""
    sources_by_id: dict[str, dict] = {}
    for message in messages:
        if not isinstance(message, dict):
            continue
        for part in message.get("parts") or []:
            if not isinstance(part, dict) or part.get("type") != "citation-sources":
                continue
            for source in part.get("citationSources") or []:
                if isinstance(source, dict) and source.get("id"):
                    sources_by_id[str(source["id"])] = dict(source)
        if message.get("role") == "tool":
            sources_by_id.update(_extract_sources_from_tool_content(message))
    return sources_by_id


def collect_citation_sources(messages: Iterable[object]) -> list[dict]:
    """Return deduplicated citation sources persisted across display messages."""
    return list(collect_citation_sources_by_id(messages).values())


_SOURCE_TURN_RE = re.compile(r"^t(\d+)_src_\d+$")


def _source_turn(source_id: str) -> int | None:
    """Turn index encoded in a ``t{turn}_src_{n}`` id, or None if unparseable."""
    match = _SOURCE_TURN_RE.match(str(source_id))
    return int(match.group(1)) if match else None


def preserve_citation_sources(rebuilt: list, existing: list | None) -> list:
    """Carry citation metadata from draft display rows into rebuilt rows.

    A source belongs to the assistant message produced in its turn, whether or
    not the model emitted an inline ``[[cite:...]]`` marker for it — this mirrors
    the streaming path, which persists *every* registered source onto that turn's
    message. Association is by the turn index encoded in the source id
    (``t{turn}_src_n``): the k-th assistant message (0-based) in the rebuilt log
    is turn k, matching how ``CitationManager`` is seeded in streaming.py (turn =
    count of prior responses). Sources whose turn falls outside the rebuilt range
    (or have an unparseable id) are attached to the last assistant message so
    they are never silently dropped.
    """
    sources_by_id = collect_citation_sources_by_id(existing or [])
    sources_by_id.update(collect_citation_sources_by_id(rebuilt))

    if not sources_by_id:
        return rebuilt

    # assistant message index (0-based) -> its position in `rebuilt`.
    assistant_positions = [
        idx
        for idx, message in enumerate(rebuilt)
        if isinstance(message, dict) and message.get("role") == "assistant"
    ]
    if not assistant_positions:
        return rebuilt

    last_turn = len(assistant_positions) - 1
    # Group sources by the assistant-message index they belong to.
    sources_for_message: dict[int, list[dict]] = {}
    for source_id, source in sources_by_id.items():
        turn = _source_turn(source_id)
        if turn is None or turn < 0 or turn > last_turn:
            # Unparseable id or a turn outside the rebuilt range — fall back to
            # the final assistant message rather than dropping the source.
            turn = last_turn
        sources_for_message.setdefault(turn, []).append(source)

    result = list(rebuilt)
    for turn, matched in sources_for_message.items():
        pos = assistant_positions[turn]
        message = result[pos]
        raw_parts = message.get("parts")
        if raw_parts is None:
            parts: list = []
        elif isinstance(raw_parts, list):
            parts = list(raw_parts)
        else:
            continue

        existing_idx = next(
            (
                idx
                for idx, part in enumerate(parts)
                if isinstance(part, dict) and part.get("type") == "citation-sources"
            ),
            None,
        )
        if existing_idx is None:
            parts.append({"type": "citation-sources", "citationSources": matched})
            result[pos] = {**message, "parts": parts}
            continue

        part = parts[existing_idx]
        existing_sources = part.get("citationSources")
        if not isinstance(existing_sources, list):
            existing_sources = []
        merged = {
            str(source.get("id")): dict(source)
            for source in existing_sources
            if isinstance(source, dict) and source.get("id")
        }
        for source in matched:
            merged[str(source["id"])] = dict(source)
        parts[existing_idx] = {**part, "citationSources": list(merged.values())}
        result[pos] = {**message, "parts": parts}

    return result


def _extract_sources_from_tool_content(message: dict) -> dict[str, dict]:
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        return {}
    try:
        envelope = json.loads(content)
    except json.JSONDecodeError:
        return {}
    if not isinstance(envelope, dict):
        return {}

    raw_message = envelope.get("message")
    if not isinstance(raw_message, str):
        return {}

    parsed_message: Any
    try:
        parsed_message = json.loads(raw_message)
    except json.JSONDecodeError:
        parsed_message = raw_message

    if isinstance(parsed_message, dict):
        return _extract_sources_from_search_payload(parsed_message)
    return _extract_sources_from_labeled_webpage(raw_message, envelope)


def _extract_sources_from_search_payload(payload: dict) -> dict[str, dict]:
    sources: dict[str, dict] = {}
    for result in payload.get("results") or []:
        if not isinstance(result, dict):
            continue
        source_id = result.get("source_id")
        if not source_id:
            continue
        url = result.get("url") or result.get("href")
        netloc = urlparse(str(url)).netloc if url else ""
        source: dict[str, Any] = {
            "id": str(source_id),
            "type": "search",
            "title": result.get("title") or url or str(source_id),
            "url": url,
            "snippet": result.get("description") or result.get("body"),
        }
        if netloc:
            source["favicon"] = (
                f"https://www.google.com/s2/favicons?domain={netloc}&sz=32"
            )
        sources[str(source_id)] = {k: v for k, v in source.items() if v is not None}
    return sources


def _extract_sources_from_labeled_webpage(
    raw_message: str, envelope: dict
) -> dict[str, dict]:
    match = re.match(r"^\[(t\d+_src_\d+)\]\s+(.+?)(?:\r?\n|$)", raw_message)
    if not match:
        return {}
    source_id, title = match.groups()
    metadata = envelope.get("metadata")
    url = metadata.get("url") if isinstance(metadata, dict) else None
    snippet = raw_message[:200] if raw_message else None
    return {
        source_id: {
            "id": source_id,
            "type": "webpage",
            "title": title.strip() or url or source_id,
            "url": url,
            "snippet": snippet,
        }
    }
