"""Safe installers and local lockfile management for online Skills & MCP entries.

Skills strictly follow the zero-install-time-execution invariant:
fetch -> validate archive/paths/size -> validate SKILL.md frontmatter -> atomic copy.
"""

from __future__ import annotations

import io
import json
import re
import shutil
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from suzent.config.paths import USER_CONFIG_DIR, USER_SKILLS_DIR
from suzent.logger import get_logger
from suzent.registry.cache import (
    DOWNLOAD_READ_TIMEOUT,
    fetch_capped,
    make_http_client,
)
from suzent.registry.mcp_providers import (
    resolve_mcp_install_spec,
    suggest_local_mcp_name,
)
from suzent.registry.models import (
    InstalledMcpRecord,
    InstalledSkillRecord,
    RegistryLockfile,
    RegistrySkillDetail,
    RegistrySkillItem,
    SkillSourceType,
)
from suzent.registry.skill_providers import (
    MAX_TARBALL_BYTES,
    WellKnownSkillClient,
    classify_skill_source,
    github_owner_icon,
    parse_frontmatter,
    split_skill_md,
)

logger = get_logger(__name__)

MAX_EXTRACTED_SKILL_BYTES = 50 * 1024 * 1024
_SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


def _lockfile_path(config_dir: Path | None = None) -> Path:
    return (config_dir or USER_CONFIG_DIR) / "registry_lock.json"


def load_lockfile(config_dir: Path | None = None) -> RegistryLockfile:
    path = _lockfile_path(config_dir)
    if not path.is_file():
        return RegistryLockfile()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return RegistryLockfile.model_validate(raw)
    except Exception as exc:
        logger.warning("Failed to load registry lockfile {}: {}", path, exc)
        return RegistryLockfile()


def save_lockfile(lockfile: RegistryLockfile, config_dir: Path | None = None) -> None:
    path = _lockfile_path(config_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, delete=False, suffix=".tmp", encoding="utf-8"
    ) as tmp:
        tmp.write(lockfile.model_dump_json(indent=2))
        tmp_path = Path(tmp.name)
    tmp_path.replace(path)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sanitize_skill_dir_name(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", name.strip().lower()).strip("-")
    if not cleaned or not _SKILL_NAME_RE.match(cleaned):
        raise ValueError(f"Invalid skill name: {name!r}")
    return cleaned


def _user_skill_roots() -> list[Path]:
    """Where user skills live, the place new ones go first.

    With a memory vault, skills belong in its skills folder so every computer
    sharing the vault gets them; ``~/.suzent/skills/`` is only an inbox that
    the skill manager empties into the vault.
    """
    from suzent.skills.vault import vault_skills_dir

    vault_dir = vault_skills_dir()
    return [vault_dir, USER_SKILLS_DIR] if vault_dir else [USER_SKILLS_DIR]


def _safe_skill_rel_path(rel: str) -> PurePosixPath:
    """Return a skill file path that stays inside its folder on every OS.

    Archive names use ``/``, but Windows also treats ``\\`` and ``C:`` as path
    syntax, so a name POSIX sees as harmless could still escape there.
    """
    if "\\" in rel or ":" in rel:
        raise ValueError(f"Unsafe path in skill archive: {rel}")
    path = PurePosixPath(rel)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"Unsafe path in skill archive: {rel}")
    return path


def _extract_skill_files_from_github_tarball(
    tarball_bytes: bytes, *, skill_name: str, subpath: str = ""
) -> dict[str, bytes]:
    """Locate one skill folder inside a GitHub repo tarball and return ``{rel_path: bytes}``."""
    target_prefix = subpath.strip("/")
    files_by_rel: dict[str, bytes] = {}
    skill_md_candidates: list[tuple[str, dict[str, str]]] = []

    with tarfile.open(fileobj=io.BytesIO(tarball_bytes), mode="r:gz") as tf:
        members = tf.getmembers()
        # First pass: locate skill directory if subpath was not given.
        if not target_prefix:
            for member in members:
                if not member.isfile():
                    continue
                parts = PurePosixPath(member.name).parts
                if len(parts) < 2:
                    continue
                rel = "/".join(parts[1:])
                if rel == "SKILL.md" or rel.endswith("/SKILL.md"):
                    skill_dir = rel.rsplit("/", 1)[0] if "/" in rel else ""
                    if member.size > 512 * 1024:
                        continue
                    fh = tf.extractfile(member)
                    if fh is None:
                        continue
                    meta = parse_frontmatter(
                        fh.read().decode("utf-8", errors="replace")
                    )
                    skill_md_candidates.append((skill_dir, meta))

            wanted = skill_name.strip().lower()
            matched_dir: str | None = None
            for skill_dir, meta in skill_md_candidates:
                if (meta.get("name") or "").strip().lower() == wanted:
                    matched_dir = skill_dir
                    break
            if matched_dir is None:
                for skill_dir, _ in skill_md_candidates:
                    tail = skill_dir.rsplit("/", 1)[-1].lower() if skill_dir else ""
                    if tail == wanted:
                        matched_dir = skill_dir
                        break
            if matched_dir is None and len(skill_md_candidates) == 1:
                matched_dir = skill_md_candidates[0][0]
            if matched_dir is None:
                raise ValueError(
                    f"Skill '{skill_name}' not found inside repository archive"
                )
            target_prefix = matched_dir

        total_bytes = 0
        for member in members:
            parts = PurePosixPath(member.name).parts
            if len(parts) < 2:
                continue
            rel = "/".join(parts[1:])
            if target_prefix:
                if not (rel == target_prefix or rel.startswith(f"{target_prefix}/")):
                    continue
                inner = rel[len(target_prefix) :].lstrip("/")
            else:
                inner = rel
            if not inner:
                continue

            if member.issym() or member.islnk():
                raise ValueError(f"Refusing symlink/hardlink in skill archive: {inner}")
            if not member.isfile():
                continue

            inner_path = _safe_skill_rel_path(inner)

            total_bytes += member.size
            if total_bytes > MAX_EXTRACTED_SKILL_BYTES:
                raise ValueError("Skill archive exceeds 50 MB size cap")

            fh = tf.extractfile(member)
            if fh is None:
                continue
            files_by_rel[inner_path.as_posix()] = fh.read()

    if "SKILL.md" not in files_by_rel:
        raise ValueError("Resolved skill directory does not contain SKILL.md")
    return files_by_rel


async def fetch_skill_files(
    *,
    source: str,
    skill_name: str,
    source_type: SkillSourceType | None = None,
    subpath: str = "",
    client_factory: Any = None,
) -> dict[str, bytes]:
    """Download skill files from either a GitHub repo or a /.well-known/skills/ host."""
    resolved_type = source_type or classify_skill_source(source)  # type: ignore[assignment]
    factory = client_factory or (
        lambda: make_http_client(read_timeout=DOWNLOAD_READ_TIMEOUT)
    )

    if resolved_type == "well_known":
        wk = WellKnownSkillClient(client_factory=factory)
        files, _ = await wk.fetch_skill_files(source, skill_name)
        return files

    if resolved_type == "github":
        clean_repo = (
            source.strip()
            .removeprefix("https://github.com/")
            .removeprefix("http://github.com/")
            .removesuffix(".git")
            .strip("/")
        )
        url = f"https://codeload.github.com/{clean_repo}/tar.gz/HEAD"
        async with factory() as client:
            data = await fetch_capped(client, url, MAX_TARBALL_BYTES)
        return _extract_skill_files_from_github_tarball(
            data, skill_name=skill_name, subpath=subpath
        )

    raise ValueError(f"Unsupported skill source type: {resolved_type!r}")


async def preview_skill_from_registry(
    *,
    source: str,
    skill_name: str,
    provider: str = "skills_sh",
    source_type: SkillSourceType | None = None,
    subpath: str = "",
    client_factory: Any = None,
) -> RegistrySkillDetail:
    """Fetch SKILL.md and file listing so users can inspect a skill before installing."""
    resolved_type: SkillSourceType = source_type or classify_skill_source(source)  # type: ignore[assignment]
    files = await fetch_skill_files(
        source=source,
        skill_name=skill_name,
        source_type=resolved_type,
        subpath=subpath,
        client_factory=client_factory,
    )
    skill_md = files["SKILL.md"].decode("utf-8", errors="replace")
    meta, body = split_skill_md(skill_md)
    file_names = sorted(files.keys())
    has_scripts = any(f.startswith("scripts/") or "/scripts/" in f for f in file_names)
    author = source.split("/", 1)[0] if resolved_type == "github" else source
    description = meta.get("description") or ""
    item = RegistrySkillItem(
        provider=provider,
        uid=f"{provider}:{source}/{skill_name}",
        name=meta.get("name") or skill_name,
        title=meta.get("name") or skill_name,
        description=description,
        source=source,
        source_type=resolved_type,
        author=author,
        trust_badge="official" if provider == "curated" else "community",
        icon_url=github_owner_icon(source) if resolved_type == "github" else None,
        subpath=subpath,
        has_scripts=has_scripts,
    )
    return RegistrySkillDetail(
        item=item,
        description=description,
        body=body,
        skill_md=skill_md,
        files=file_names,
        has_scripts=has_scripts,
    )


async def install_skill_from_registry(
    *,
    source: str,
    skill_name: str,
    provider: str = "skills_sh",
    source_type: SkillSourceType | None = None,
    subpath: str = "",
    activate: bool = False,
    overwrite: bool = False,
    skills_dir: Path | None = None,
    config_dir: Path | None = None,
    client_factory: Any = None,
) -> dict[str, Any]:
    """Safely download, validate, and install a skill as a user skill.

    It goes into the memory vault's skills folder when there is a vault, and
    into ``~/.suzent/skills/<name>/`` otherwise.
    """
    resolved_type: SkillSourceType = source_type or classify_skill_source(source)  # type: ignore[assignment]
    files = await fetch_skill_files(
        source=source,
        skill_name=skill_name,
        source_type=resolved_type,
        subpath=subpath,
        client_factory=client_factory,
    )

    skill_md_text = files["SKILL.md"].decode("utf-8", errors="replace")
    meta = parse_frontmatter(skill_md_text)
    if not meta.get("name") or not meta.get("description"):
        raise ValueError(
            "SKILL.md frontmatter must declare both 'name' and 'description'"
        )

    dir_name = _sanitize_skill_dir_name(meta["name"])
    roots = [skills_dir] if skills_dir else _user_skill_roots()
    target_root = roots[0].resolve()
    target_root.mkdir(parents=True, exist_ok=True)
    target_dir = target_root / dir_name

    if target_dir.exists() and not overwrite:
        # Reinstalling from the same source is an update; any other folder with
        # this name may be the user's own skill and must not be replaced silently.
        record = load_lockfile(config_dir).skills.get(dir_name)
        if record is None or record.source.lower() != source.strip().lower():
            raise FileExistsError(
                f"A skill named '{dir_name}' already exists and was not installed "
                "from this source"
            )

    staging = Path(tempfile.mkdtemp(prefix=f".install-{dir_name}-", dir=target_root))
    try:
        staging_root = staging.resolve()
        for rel, content in files.items():
            rel_path = _safe_skill_rel_path(rel)
            dest = staging / Path(*rel_path.parts)
            if not dest.resolve().is_relative_to(staging_root):
                raise ValueError(f"Unsafe relative file path: {rel}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)

        # Validate with Suzent's own SkillLoader parser before committing.
        from suzent.skills.loader import SkillLoader

        probe_loader = SkillLoader(staging.parent)
        parsed = probe_loader.parse_skill_md(staging / "SKILL.md")
        if parsed is None:
            raise ValueError("SKILL.md failed Suzent SkillLoader validation")

        backup: Path | None = None
        if target_dir.exists():
            backup = target_root / f".backup-{dir_name}-{staging.name}"
            target_dir.replace(backup)
        try:
            staging.replace(target_dir)
        except Exception:
            if backup and backup.exists() and not target_dir.exists():
                backup.replace(target_dir)
            raise
        finally:
            if backup and backup.exists():
                shutil.rmtree(backup, ignore_errors=True)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    # Persist lockfile metadata
    lock = load_lockfile(config_dir)
    lock.skills[dir_name] = InstalledSkillRecord(
        name=dir_name,
        provider=provider,
        source=source,
        source_type=resolved_type,
        subpath=subpath,
        installed_at=_now_iso(),
    )
    save_lockfile(lock, config_dir)

    # Reload live SkillManager when installing into the real user skills directory.
    if skills_dir is None:
        from suzent.skills import get_skill_manager

        manager = get_skill_manager()
        manager.reload()
        if activate:
            manager.enable_skill(f"user:{meta['name']}")

    has_scripts = any(f.startswith("scripts/") or "/scripts/" in f for f in files)
    logger.info(
        "Installed skill '{}' from {}:{} ({} files)",
        dir_name,
        provider,
        source,
        len(files),
    )
    return {
        "name": meta["name"],
        "dir_name": dir_name,
        "path": str(target_dir),
        "file_count": len(files),
        "has_scripts": has_scripts,
        "enabled": activate,
    }


def uninstall_registry_skill(
    name: str,
    *,
    skills_dir: Path | None = None,
    config_dir: Path | None = None,
) -> bool:
    """Uninstall a registry-installed skill.

    Only folders recorded in the registry lockfile are removed, so skills the
    user wrote by hand are never deleted through this path. The vault copy is
    removed when there is one, otherwise the copy on this computer, never both:
    a same-named skill in ``~/.suzent/skills/`` may be the user's own.
    """
    lock = load_lockfile(config_dir)
    dir_name = name.strip()
    if dir_name not in lock.skills:
        return False
    for root in [skills_dir] if skills_dir else _user_skill_roots():
        target_root = root.resolve()
        target_dir = (target_root / dir_name).resolve()
        if target_dir.parent == target_root and target_dir.is_dir():
            shutil.rmtree(target_dir)
            break
    del lock.skills[dir_name]
    save_lockfile(lock, config_dir)

    if skills_dir is None:
        from suzent.skills import get_skill_manager

        get_skill_manager().reload()
    return True


async def install_mcp_from_registry(
    *,
    server: dict[str, Any],
    provider: str,
    kind: str,
    index: int = 0,
    local_name: str | None = None,
    env: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    args: dict[str, Any] | None = None,
    variables: dict[str, str] | None = None,
    enable: bool = False,
    config_dir: Path | None = None,
    probe: bool = True,
) -> dict[str, Any]:
    """Resolve an upstream MCP server entry, save to mcp_store, probe, and record lockfile."""
    from suzent.core import mcp_health, mcp_store

    registry_name = str(server.get("name") or "").strip()
    if not registry_name:
        raise ValueError("Server payload is missing 'name'")

    chosen_name = (local_name or "").strip() or suggest_local_mcp_name(registry_name)
    config = resolve_mcp_install_spec(
        server,
        kind=kind,
        index=index,
        env=env,
        headers=headers,
        args=args,
        variables=variables,
    )

    if not mcp_store.add(chosen_name, config, enabled=enable):
        raise FileExistsError(f"MCP server '{chosen_name}' already exists")

    lock = load_lockfile(config_dir)
    lock.mcp[chosen_name] = InstalledMcpRecord(
        local_name=chosen_name,
        registry_name=registry_name,
        provider=provider,
        version=str(server.get("version") or ""),
        installed_at=_now_iso(),
    )
    save_lockfile(lock, config_dir)

    # Probing launches the third-party package, so only do it once the user
    # has chosen to enable the server.
    probe_result: dict[str, Any] | None = None
    stored = mcp_store.get(chosen_name) or config
    if probe and enable:
        from suzent.agent_manager import probe_mcp_server

        try:
            probe_result = await probe_mcp_server(stored, timeout=15.0)
        except Exception as exc:
            logger.warning("Probe of MCP server '{}' failed: {}", chosen_name, exc)
            probe_result = {"ok": False, "error": str(exc)}
        if probe_result.get("ok"):
            mcp_health.forget(chosen_name)
        else:
            mcp_health.warm_up([stored])
    elif enable:
        mcp_health.warm_up([stored])

    logger.info(
        "Installed MCP server '{}' from {}:{}", chosen_name, provider, registry_name
    )
    return {
        "success": True,
        "name": chosen_name,
        "config": config,
        "probe": probe_result,
    }
