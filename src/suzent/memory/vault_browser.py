"""Read-only views of the memory vault for the Memory page's vault browser.

The browser lists the vault's files, shows one page with its links resolved the
way Obsidian resolves them, finds the pages that link to it, and searches. It
never edits a page: people edit in Obsidian or any editor, and the vault
history records it. The one write, restoring an earlier version, lives in the
route so it can go through the history.

Hidden folders (``.state``, ``.obsidian``, ``.trash``) are not knowledge and
are never listed or served.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from suzent.memory.sync_conflicts import find_conflict_copies, is_cloud_placeholder

MAX_FILES = 5000
MAX_PAGE_BYTES = 2_000_000
_ICLOUD = re.compile(r"^\.(?P<name>.+)\.icloud$")
_WIKI_LINK = re.compile(r"!?\[\[([^\]\n]+?)\]\]")
_MD_LINK = re.compile(r"\]\(\s*<?([^)>\s]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


class BrowserError(ValueError):
    """A path the browser will not open."""


@dataclass(frozen=True)
class VaultFile:
    path: str
    size: int
    modified: float
    conflict: bool = False
    online_only: bool = False


def _inside(vault: Path, full: Path) -> bool:
    """Whether *full*, links followed, is a visible file of the vault."""
    try:
        rel = full.resolve().relative_to(vault.resolve())
    except (OSError, ValueError):
        return False
    return not any(part.startswith(".") for part in rel.parts)


def _walk(vault: Path):
    """Visible files, as (vault-relative path, real path, online-only).

    A link that leads outside the vault or into a hidden folder is left out, so
    search and backlinks never read what the page route refuses to serve.
    """
    for root, dirs, files in os.walk(vault):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        base = Path(root)
        for name in sorted(files):
            full = base / name
            placeholder = _ICLOUD.match(name)
            if placeholder:
                rel = (base / placeholder.group("name")).relative_to(vault)
                yield rel.as_posix(), full, True
            elif not name.startswith("."):
                if full.is_symlink() and not _inside(vault, full):
                    continue
                rel = full.relative_to(vault).as_posix()
                yield rel, full, is_cloud_placeholder(full)


def list_files(vault: Path) -> tuple[list[VaultFile], bool]:
    """The vault's visible files, and whether the list was cut at MAX_FILES."""
    copies = {c.copy.relative_to(vault).as_posix() for c in find_conflict_copies(vault)}
    found: list[VaultFile] = []
    for rel, full, online_only in _walk(vault):
        if len(found) >= MAX_FILES:
            return found, True
        try:
            st = full.stat()
        except OSError:
            continue
        found.append(
            VaultFile(
                path=rel,
                size=0 if online_only else st.st_size,
                modified=st.st_mtime,
                conflict=rel in copies,
                online_only=online_only,
            )
        )
    return found, False


def page_path(vault: Path, rel: str) -> Path:
    """The file for a vault-relative path, refusing hidden and outside paths."""
    clean = PurePosixPath(rel.replace("\\", "/").strip().lstrip("/"))
    if not clean.parts or any(
        p in ("..", ".") or p.startswith(".") for p in clean.parts
    ):
        raise BrowserError(f"{rel} is not a page in the vault")
    full = vault / clean
    if not _inside(vault, full):
        raise BrowserError(f"{rel} is not a page in the vault")
    return full.resolve()


def _link_target(raw: str) -> str:
    """`Page#Heading|label` -> `Page`."""
    return raw.split("|", 1)[0].split("#", 1)[0].strip()


class LinkIndex:
    """Resolves links the way Obsidian does: a path if it names one, else by file name."""

    def __init__(self, paths: list[str]) -> None:
        self.paths = set(paths)
        self.folded = {p.casefold(): p for p in sorted(paths, reverse=True)}
        self.by_name: dict[str, list[str]] = {}
        for path in sorted(paths, key=lambda p: (p.count("/"), p)):
            name = PurePosixPath(path).name.casefold()
            self.by_name.setdefault(name, []).append(path)
            if name.endswith(".md"):
                self.by_name.setdefault(name[:-3], []).append(path)

    def wiki(self, target: str) -> str | None:
        target = _link_target(target).replace("\\", "/").strip("/")
        if not target:
            return None
        for candidate in (target, f"{target}.md"):
            if candidate in self.paths:
                return candidate
        lowered = target.casefold()
        for candidate in (lowered, f"{lowered}.md"):
            if candidate in self.folded:
                return self.folded[candidate]
        if "/" in target:
            tail = f"/{lowered}"
            matches = sorted(
                p
                for p in self.paths
                if p.casefold().endswith(tail) or p.casefold().endswith(f"{tail}.md")
            )
            return matches[0] if matches else None
        found = self.by_name.get(lowered)
        return found[0] if found else None

    def markdown(self, href: str, source: str) -> str | None:
        if _SCHEME.match(href) or href.startswith("#"):
            return None
        href = unquote(href.split("#", 1)[0])
        if not href:
            return None
        folder = PurePosixPath(source).parent
        joined = os.path.normpath(str(folder / href)).replace("\\", "/")
        if joined in self.paths:
            return joined
        return self.wiki(href)


def page_links(text: str, source: str, index: LinkIndex) -> dict[str, str | None]:
    """Every link target written in a page, mapped to the vault file it opens."""
    links: dict[str, str | None] = {}
    for match in _WIKI_LINK.finditer(text):
        raw = _link_target(match.group(1))
        if raw and raw not in links:
            links[raw] = index.wiki(raw)
    for match in _MD_LINK.finditer(text):
        href = match.group(1)
        if href not in links:
            resolved = index.markdown(href, source)
            if resolved is not None:
                links[href] = resolved
    return links


def read_text(full: Path) -> str | None:
    """A file's text, or None when it is binary or too large to show."""
    try:
        if full.stat().st_size > MAX_PAGE_BYTES:
            return None
        data = full.read_bytes()
    except OSError as e:
        raise BrowserError(str(e)) from e
    if b"\x00" in data[:8000]:
        return None
    return data.decode("utf-8", errors="replace")


def backlinks(vault: Path, target: str, index: LinkIndex) -> list[str]:
    """Markdown pages that link to *target*, by wiki link or markdown link."""
    found = []
    for path in sorted(index.paths):
        if path == target or not path.endswith(".md"):
            continue
        try:
            text = read_text(vault / path)
        except BrowserError:
            continue
        if text and target in page_links(text, path, index).values():
            found.append(path)
    return found


def search(vault: Path, query: str, limit: int = 50) -> list[dict]:
    """Pages whose name, then whose text, holds *query* (any case)."""
    needle = query.strip().casefold()
    if not needle:
        return []
    by_name: list[dict] = []
    by_text: list[dict] = []
    for rel, full, online_only in _walk(vault):
        if len(by_name) >= limit:
            break
        if needle in rel.casefold():
            by_name.append({"path": rel, "snippet": ""})
            continue
        if online_only or not rel.endswith(".md") or len(by_text) >= limit:
            continue
        try:
            text = read_text(full)
        except BrowserError:
            continue
        if not text:
            continue
        at = text.casefold().find(needle)
        if at >= 0:
            start = max(0, at - 60)
            snippet = " ".join(text[start : at + len(needle) + 80].split())
            by_text.append({"path": rel, "snippet": snippet})
    return (by_name + by_text)[:limit]
