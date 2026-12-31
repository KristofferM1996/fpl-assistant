"""The same tools as an MCP server, for programs such as Claude Code and Claude Desktop."""

import functools
import inspect
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from fpl.agent import SYSTEM
from fpl.api import FplError
from fpl.tools import ToolProblem, Tools

RESULT = dict[str, Any]


def for_mcp(function: Callable) -> Callable:
    @functools.wraps(function)
    def call(*args, **kwargs):
        try:
            result = function(*args, **kwargs)
        except (ToolProblem, FplError) as error:  # MCP hides the text of all other errors from the model
            raise ToolError(str(error)) from error
        if isinstance(result, list):
            return {"sections": [{"source": s.source, "title": s.title, "text": s.text} for s in result]}
        return result

    call.__annotations__ = function.__annotations__ | {"return": RESULT}
    del call.__wrapped__  # so that MCP sees the new return type, and not the one of the function inside
    call.__signature__ = inspect.signature(function).replace(return_annotation=RESULT)
    return call


def make_server(tools: Tools) -> MCPServer:
    server = MCPServer("fpl", instructions=SYSTEM, log_level="WARNING")
    for function in tools.all():
        server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))(for_mcp(function))
    return server
