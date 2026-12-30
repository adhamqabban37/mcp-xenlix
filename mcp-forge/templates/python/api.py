"""__NAME__: MCP server wrapping a REST API. stdout is the protocol channel: log to stderr only."""
import os
from typing import Annotated, Any

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

BASE_URL = "https://api.example.com"  # EDIT
API_KEY_ENV = ""  # EDIT: e.g. "ACME_API_KEY" (also list it in forge.json), or "" for a public API

mcp = MCPServer("__NAME__")
READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=True)


async def api(method: str, path: str, **kwargs: Any) -> Any:
    """Every request goes through here, so auth and error messages stay consistent."""
    headers = {"Accept": "application/json"}
    if API_KEY_ENV:
        key = os.environ.get(API_KEY_ENV)
        if not key:
            raise ToolError(f"{API_KEY_ENV} is not set. Add it to ~/.hermes/.env.")
        headers["Authorization"] = f"Bearer {key}"  # EDIT if the API uses another scheme
    try:
        async with httpx.AsyncClient(base_url=BASE_URL, timeout=30) as client:
            r = await client.request(method, path, headers=headers, **kwargs)
            r.raise_for_status()
            return r.json() if r.content else {}
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        hint = {
            401: "the API key was rejected",
            403: "the key lacks permission for this",
            404: "not found, check the id",
            429: "rate limited, wait before retrying",
        }.get(code, e.response.text[:200])
        raise ToolError(f"API returned {code}: {hint}") from e
    except httpx.TimeoutException as e:
        # A timed-out write may still have happened. Say so, so the agent checks before retrying.
        note = "" if method == "GET" else " The change may have gone through; check before retrying."
        raise ToolError(f"API timed out after 30s.{note}") from e
    except httpx.HTTPError as e:
        raise ToolError(f"Could not reach the API: {type(e).__name__}") from e
    except ValueError as e:
        raise ToolError("API returned something that is not JSON") from e


@mcp.tool(annotations=READ)
async def example_search(
    query: Annotated[str, Field(description="Text to search for", min_length=1)],
    limit: Annotated[int, Field(description="Max results to return", ge=1, le=50)] = 10,
) -> dict[str, Any]:
    """REPLACE ME: say what it returns and when to use it. Return only the fields the agent needs."""
    data = await api("GET", "/search", params={"q": query, "limit": limit})
    items = data["items"][:limit]
    return {"count": len(items), "items": [{"id": i["id"], "name": i["name"]} for i in items]}


if __name__ == "__main__":
    mcp.run(transport="stdio")
