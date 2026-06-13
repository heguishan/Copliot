__all__ = ["ToolManager", "ToolSummaryHub", "ToolUseHub"]


def __getattr__(name):
    if name == "ToolManager":
        from .tool_manager import ToolManager

        return ToolManager
    if name == "ToolSummaryHub":
        from .tool_summary_hub import ToolSummaryHub

        return ToolSummaryHub
    if name == "ToolUseHub":
        from .tool_use_hub import ToolUseHub

        return ToolUseHub
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
