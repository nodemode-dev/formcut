"""The JSON-RPC methods that change nothing: served at POST /api/rpc/read without the window key, and sent there by the MCP server."""

READ_METHODS = frozenset(
    (
        "capabilities",
        "catalogue",
        "devices.list",
        "extensions.list",
        "graphics.templates",
        "job.result",
        "media.cutdowns",
        "media.list",
        "media.music",
        "media.qc",
        "media.scenes",
        "plugins.describe",
        "plugins.list",
        "project.get",
        "project.list",
        "speech.range",
        "sync.status",
        "timeline.cuts",
        "timeline.export",
    )
)
