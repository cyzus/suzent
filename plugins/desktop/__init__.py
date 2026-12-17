"""Opt-in desktop computer use powered by in-process cua-driver and Freefall 3-tier grounding."""

from suzent.plugins import PluginContext

from .tool import DesktopTool


def register(ctx: PluginContext) -> None:
    ctx.register_tool(DesktopTool)
    ctx.register_skills("skills")
