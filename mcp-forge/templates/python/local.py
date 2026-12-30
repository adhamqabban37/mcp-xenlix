"""__NAME__: MCP server for local files, commands or databases. Log to stderr only, never stdout."""
import asyncio
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

mcp = MCPServer("__NAME__")
READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False)


async def run(*argv: str, timeout: int = 30) -> str:
    """Run one fixed program. Arguments are a list and never pass through a shell."""
    try:
        p = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.DEVNULL,  # stdin is the protocol channel too
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as e:
        raise ToolError(f"{argv[0]} is not installed") from e
    try:
        out, err = await asyncio.wait_for(p.communicate(), timeout)
    except asyncio.TimeoutError as e:
        p.kill()
        await p.wait()
        raise ToolError(f"{argv[0]} took longer than {timeout}s and was stopped") from e
    if p.returncode:
        raise ToolError(f"{argv[0]} failed ({p.returncode}): {err.decode(errors='replace')[-300:]}")
    return out.decode(errors="replace")


@mcp.tool(annotations=READ)
async def example_disk_usage(
    path: Annotated[str, Field(description="Absolute path to check, e.g. /home", pattern=r"^/")],
) -> dict[str, Any]:
    """REPLACE ME: say what it returns and when to use it."""
    fields = (await run("df", "-Pk", "--", path)).splitlines()[-1].split()
    return {"path": path, "used_percent": int(fields[4].rstrip("%"))}


if __name__ == "__main__":
    mcp.run(transport="stdio")
