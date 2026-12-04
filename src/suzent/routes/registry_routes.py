"""API routes for discovering and installing online MCP servers and AgentSkills."""

from __future__ import annotations

import traceback

from starlette.requests import Request
from starlette.responses import JSONResponse

from suzent.logger import get_logger
from suzent.registry import get_registry_service
from suzent.registry.installer import (
    install_mcp_from_registry,
    install_skill_from_registry,
    preview_skill_from_registry,
    uninstall_registry_skill,
)

logger = get_logger(__name__)


def _parse_int(raw: str | None, default: int, *, low: int = 1, high: int = 50) -> int:
    if not raw:
        return default
    try:
        return max(low, min(int(raw), high))
    except ValueError:
        return default


def _parse_bool(raw: str | None) -> bool:
    return (raw or "").strip().lower() in ("1", "true", "yes")


async def search_mcp_registry(request: Request) -> JSONResponse:
    """GET /registry/mcp?q=&source=all|github|official&cursor=&limit=24&refresh=0"""
    qp = request.query_params
    service = get_registry_service()
    result = await service.search_mcp(
        query=qp.get("q", ""),
        source=qp.get("source", "all"),
        cursor=qp.get("cursor") or None,
        limit=_parse_int(qp.get("limit"), 24),
        force_refresh=_parse_bool(qp.get("refresh")),
    )
    return JSONResponse(result.model_dump())


async def install_mcp_registry_server(request: Request) -> JSONResponse:
    """POST /registry/mcp/install"""
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON body"}, status_code=400)

    server = data.get("server")
    if not isinstance(server, dict):
        return JSONResponse({"error": "Missing 'server' object"}, status_code=400)

    kind = str(data.get("kind") or "")
    provider = str(data.get("provider") or "official")
    try:
        index = int(data.get("index", 0))
    except (TypeError, ValueError):
        return JSONResponse({"error": "'index' must be an integer"}, status_code=400)
    local_name = data.get("local_name")
    env = data.get("env") if isinstance(data.get("env"), dict) else None
    headers = data.get("headers") if isinstance(data.get("headers"), dict) else None
    args = data.get("args") if isinstance(data.get("args"), dict) else None
    variables = (
        data.get("variables") if isinstance(data.get("variables"), dict) else None
    )
    enable = bool(data.get("enable", False))

    try:
        result = await install_mcp_from_registry(
            server=server,
            provider=provider,
            kind=kind,
            index=index,
            local_name=local_name,
            env=env,
            headers=headers,
            args=args,
            variables=variables,
            enable=enable,
        )
        return JSONResponse(result)
    except FileExistsError as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        logger.error(
            "Failed to install MCP server from registry: {}\n{}",
            exc,
            traceback.format_exc(),
        )
        return JSONResponse({"error": str(exc)}, status_code=500)


async def search_skills_registry(request: Request) -> JSONResponse:
    """GET /registry/skills?q=&source=all|curated|skills_sh&limit=30&refresh=0"""
    qp = request.query_params
    service = get_registry_service()
    result = await service.search_skills(
        query=qp.get("q", ""),
        source=qp.get("source", "all"),
        limit=_parse_int(qp.get("limit"), 30, high=100),
        force_refresh=_parse_bool(qp.get("refresh")),
    )
    return JSONResponse(result.model_dump())


async def preview_registry_skill(request: Request) -> JSONResponse:
    """GET /registry/skills/detail?source=&skill_id=&provider=&source_type=&subpath="""
    qp = request.query_params
    source = qp.get("source", "").strip()
    skill_name = qp.get("skill_id", "").strip() or qp.get("name", "").strip()
    if not source or not skill_name:
        return JSONResponse(
            {"error": "Missing 'source' and 'skill_id' query parameters"},
            status_code=400,
        )
    source_type = qp.get("source_type") or None
    provider = qp.get("provider", "skills_sh")
    subpath = qp.get("subpath", "")

    try:
        detail = await preview_skill_from_registry(
            source=source,
            skill_name=skill_name,
            provider=provider,
            source_type=source_type,  # type: ignore[arg-type]
            subpath=subpath,
        )
        return JSONResponse(detail.model_dump())
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        logger.warning("Failed to preview skill {}/{}: {}", source, skill_name, exc)
        return JSONResponse({"error": str(exc)}, status_code=502)


async def install_registry_skill(request: Request) -> JSONResponse:
    """POST /registry/skills/install"""
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON body"}, status_code=400)

    source = str(data.get("source") or "").strip()
    skill_name = str(data.get("skill_id") or data.get("name") or "").strip()
    if not source or not skill_name:
        return JSONResponse(
            {"error": "Missing 'source' and 'name' fields"}, status_code=400
        )

    try:
        result = await install_skill_from_registry(
            source=source,
            skill_name=skill_name,
            provider=str(data.get("provider") or "skills_sh"),
            source_type=data.get("source_type") or None,
            subpath=str(data.get("subpath") or ""),
            activate=bool(data.get("activate", False)),
            overwrite=bool(data.get("overwrite", False)),
        )
        return JSONResponse({"success": True, **result})
    except FileExistsError as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        logger.error(
            "Failed to install skill {}/{}: {}\n{}",
            source,
            skill_name,
            exc,
            traceback.format_exc(),
        )
        return JSONResponse({"error": str(exc)}, status_code=502)


async def uninstall_registry_skill_route(request: Request) -> JSONResponse:
    """POST /registry/skills/uninstall"""
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON body"}, status_code=400)
    name = str(data.get("name") or "").strip()
    if not name:
        return JSONResponse({"error": "Missing 'name' field"}, status_code=400)
    try:
        removed = uninstall_registry_skill(name)
        if not removed:
            return JSONResponse(
                {"error": "Installed user skill not found"}, status_code=404
            )
        return JSONResponse({"success": True, "name": name})
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
