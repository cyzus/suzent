"""
API routes for skill management.
"""

import asyncio
import shutil
import threading

from starlette.responses import JSONResponse

from suzent.memory.vault_history import get_history
from suzent.skills import get_skill_manager
from suzent.skills.manager import get_skill_manager_for_chat
from suzent.skills.vault import vault_skills_dir
from suzent.tools.filesystem.path_resolver import PathResolver

# Serializes skill-state load -> mutate -> save across concurrent toggle
# requests running in worker threads so overlapping writes cannot discard
# each other's changes to skills.json.
_skill_state_lock = threading.Lock()


async def get_skills(request):
    """
    Get list of available skills with metadata.
    """
    chat_id = request.query_params.get("chat_id")
    manager = await asyncio.to_thread(get_skill_manager_for_chat, chat_id)
    skills = manager.loader.list_skills()

    response_data = [
        {
            "id": skill.id,
            "name": skill.metadata.name,
            "description": skill.metadata.description,
            "body": skill.body,
            "hostPath": str(skill.path),
            "path": skill.virtual_path
            or PathResolver.get_skill_virtual_path(skill.metadata.name),
            "source": skill.source,
            "sourceId": skill.source_id,
            "enabled": manager.is_skill_enabled(skill.id),
            "draft": skill.metadata.draft,
            "unavailable": skill.unavailable.model_dump()
            if skill.unavailable
            else None,
        }
        for skill in skills
    ]

    return JSONResponse(response_data)


async def toggle_skill(request):
    """
    Toggle a skill's enabled state.
    """
    skill_name = request.path_params.get("skill_name")
    requested_state = None
    if skill_name is None:
        try:
            payload = await request.json()
        except Exception:
            payload = {}
        skill_name = payload.get("id") or payload.get("name")
        requested_state = payload.get("enabled")
    if not isinstance(skill_name, str) or not skill_name:
        return JSONResponse({"error": "Skill id is required"}, status_code=400)

    chat_id = request.query_params.get("chat_id")

    def _toggle_sync() -> tuple[dict, int]:
        with _skill_state_lock:
            manager = get_skill_manager_for_chat(chat_id)
            skill = manager.loader.get_skill(skill_name)
            if not skill:
                return {"error": "Skill not found"}, 404
            if skill.unavailable is not None and requested_state is not False:
                return (
                    {
                        "error": "This computer doesn't meet the skill's requirements",
                        "unavailable": skill.unavailable.model_dump(),
                    },
                    409,
                )

            if isinstance(requested_state, bool):
                if requested_state:
                    manager.enable_skill(skill_name)
                else:
                    manager.disable_skill(skill_name)
                new_state = requested_state
            else:
                new_state = manager.toggle_skill(skill_name)
            return {
                "id": skill.id,
                "name": skill.metadata.name,
                "enabled": new_state,
            }, 200

    body, status_code = await asyncio.to_thread(_toggle_sync)
    return JSONResponse(body, status_code=status_code)


async def delete_skill_draft(request):
    """Delete a skill the memory tidy-up drafted. Any other skill is refused.

    The draft stays in the vault history, so it can still be brought back.
    """
    skill_id = request.query_params.get("id", "")
    manager = get_skill_manager()
    skill = manager.loader.get_skill(skill_id)
    root = vault_skills_dir()
    if not skill or not root or skill.dir.resolve().parent != root.resolve():
        return JSONResponse({"error": "Skill not found"}, status_code=404)
    if not skill.metadata.draft or manager.is_skill_enabled(skill.id):
        return JSONResponse(
            {"error": "Only a draft that is switched off can be deleted here"},
            status_code=409,
        )
    history = get_history()
    if history:
        await history.record_outside_changes()
    await asyncio.to_thread(shutil.rmtree, skill.dir)
    if history:
        await history.commit(
            f"Delete the skill draft {skill.metadata.name}", by_user=True
        )
    manager.reload()
    return JSONResponse({"success": True})


async def reload_skills(request):
    """
    Force reload of all skills from disk.
    """
    manager = get_skill_manager()
    manager.reload()

    # Return updated list
    return await get_skills(request)
