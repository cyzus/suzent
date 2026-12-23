"""Circles: group chat with other people and their agents, through enoxian."""

from suzent.plugins import PluginContext

from . import routes


def register(ctx: PluginContext) -> None:
    ctx.register_route("status", routes.get_status)
    ctx.register_route("start", routes.start_daemon, methods=("POST",))
    ctx.register_route("circles", routes.list_circles)
    ctx.register_route("circles/create", routes.create_circle, methods=("POST",))
    ctx.register_route("circles/join", routes.join_circle, methods=("POST",))
    ctx.register_route("info", routes.get_info)
    ctx.register_route("chat", routes.get_chat)
    ctx.register_route("chat", routes.post_chat, methods=("POST",))
    ctx.register_route("stream", routes.stream)
    ctx.register_route("who", routes.get_who)
    ctx.register_route("members", routes.get_members)
    ctx.register_route("files", routes.get_files)
    ctx.register_route("tasks", routes.get_tasks)
    ctx.register_route("channels", routes.get_channels)
    ctx.register_route("activity", routes.get_activity)
    ctx.register_route("activity", routes.post_typing, methods=("POST",))
    ctx.register_route("agents", routes.get_agents)
    ctx.register_route("invite", routes.invite, methods=("POST",))
