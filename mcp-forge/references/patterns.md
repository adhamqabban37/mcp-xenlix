# Patterns

The examples are in Python. The TypeScript templates have the same `READ`, `WRITE`, `api()` and `run()` helpers, so the same ideas carry over: `Field(description=...)` becomes `.describe(...)`, and `ToolError` becomes `Error`.

## Pagination

Return one page and tell the model how to get the next one.

```python
@mcp.tool(annotations=READ)
async def list_orders(
    cursor: Annotated[str | None, Field(description="next_cursor from the previous call")] = None,
    limit: Annotated[int, Field(description="Results per page", ge=1, le=50)] = 20,
) -> dict[str, Any]:
    """List orders, newest first. Pass next_cursor back to get the next page."""
    data = await api("GET", "/orders", params={"limit": limit, **({"cursor": cursor} if cursor else {})})
    return {"orders": [{"id": o["id"], "total": o["total"]} for o in data["orders"]],
            "next_cursor": data.get("next_cursor")}
```

## IDs in a URL path

Quote them, so an id such as `../admin` cannot reach another endpoint.

```python
from urllib.parse import quote
await api("GET", f"/users/{quote(user_id, safe='')}")
```

## SQLite, read-only

Open the file read-only and offer specific queries with bound parameters. Do not offer a "run this SQL" tool.

```python
import sqlite3
from contextlib import closing

def query(sql: str, args: tuple = ()) -> list[dict]:
    with closing(sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute(sql, args).fetchmany(100)]
```

## Postgres or Supabase

Add `asyncpg` with `--dep asyncpg` and put the connection string in an env variable. Connect as a database role that only has SELECT on the tables needed. Bind values as `$1`, `$2`.

## A remote machine over SSH

Fix the hosts and commands in code and let the model choose only from that list.

```python
HOSTS = {"nas": "monitor@192.168.1.20"}  # EDIT
CHECKS = {"uptime": "uptime", "disk": "df -Pk /", "memory": "free -m"}

@mcp.tool(annotations=READ)
async def check_host(
    host: Annotated[Literal["nas"], Field(description="Which machine")],
    check: Annotated[Literal["uptime", "disk", "memory"], Field(description="What to look at")],
) -> str:
    """Run one health check on a machine and return its raw output."""
    return await run("ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", HOSTS[host], CHECKS[check])
```

`BatchMode=yes` makes it fail instead of waiting for a password. Import `Literal` from `typing`.

## Files inside one folder

```python
ROOT = Path("/home/me/notes").resolve()  # EDIT

def inside(name: str) -> Path:
    p = (ROOT / name).resolve()
    if not p.is_relative_to(ROOT):
        raise ToolError("path is outside the allowed folder")
    return p
```

## OAuth services (Google, Microsoft and similar)

Look for the service's official MCP server first, since Hermes handles its sign-in: `hermes mcp add NAME --url URL --auth oauth`. Build one only if that does not exist. Have the user create the OAuth client and do the sign-in themselves, and keep the token in a file only they can read.

## Slow jobs

Split anything over about a minute into `start_job`, which returns an id, and `get_job`.

## Write tools

- Take explicit ids, never "all" or a search phrase.
- Return what changed, with its id, so the agent can check it.
- Do not retry automatically. After a timeout, say that the change may have happened.
