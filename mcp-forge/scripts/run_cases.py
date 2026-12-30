#!/usr/bin/env python3
"""Start an MCP server the way Hermes does and run its cases. Works for a server in any language.

Called by forge.py inside the runner's own venv, which is separate from the server's dependencies.
"""
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp.client import Client
from mcp.client.stdio import StdioServerParameters, get_default_environment

MISSING = object()


def dig(value, path):
    for part in path.split("."):
        try:
            value = value[int(part)] if isinstance(value, list) else value[part]
        except (KeyError, IndexError, ValueError, TypeError):
            return MISSING
    return value


async def stray_stdout(params):
    """Do the MCP handshake by hand and return any stdout line that is not JSON, which would corrupt the protocol."""
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "forge", "version": "1"}}}
    p = await asyncio.create_subprocess_exec(
        params.command, *params.args, env={**get_default_environment(), **params.env}, limit=10_000_000,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    stray = []
    try:
        p.stdin.write(json.dumps(hello).encode() + b"\n")
        await p.stdin.drain()
        async with asyncio.timeout(60):
            while line := await p.stdout.readline():
                try:
                    if json.loads(line).get("id") == 1:
                        break
                except (ValueError, AttributeError):
                    stray.append(line.decode(errors="replace").strip()[:120])
    except (OSError, TimeoutError):
        pass  # the real client reports a server that dies or hangs, with its stderr
    finally:
        if p.returncode is None:
            p.kill()
        await p.wait()
    return stray


def judge(result, expect):
    """Return the reasons a result misses its expectation (an empty list means pass)."""
    text = "\n".join(getattr(c, "text", "") for c in result.content)
    want_ok = expect.get("ok", True)
    if bool(result.is_error) == want_ok:
        return [f"expected {'success' if want_ok else 'an error'}, got: {text[:300]}"]
    bad = [f"missing text {s!r} in: {text[:300]}" for s in expect.get("contains", []) if s not in text]
    if expect.get("json"):
        data = result.structured_content
        if data is None:
            try:
                data = json.loads(text)
            except ValueError:
                data = {}
        if isinstance(data, dict) and set(data) == {"result"}:
            data = data["result"]
        for path, want in expect["json"].items():
            got = dig(data, path)
            if got is MISSING:
                bad.append(f"{path} is missing from the result")
            elif want != "*" and got != want:
                bad.append(f"{path}: expected {want!r}, got {got!r}")
    return bad


async def main(project, allow_writes, only_list):
    problems, untested = [], []
    spec = json.loads(os.environ.pop("FORGE_SERVER"))
    params = StdioServerParameters(command=spec["command"], args=spec["args"], env=spec["env"])
    for line in await stray_stdout(params):
        problems.append(f"the server wrote {line!r} to stdout; log to stderr instead")

    async with Client(params, read_timeout_seconds=90) as client:
        tools, cursor = {}, None
        while True:
            page = await client.list_tools(cursor=cursor)
            tools.update({t.name: t for t in page.tools})
            cursor = page.next_cursor
            if not cursor:
                break
        reads = {n for n, t in tools.items() if t.annotations and t.annotations.read_only_hint}
        print(f"Server started, {len(tools)} tool(s):")
        for n in tools:
            print(f"  {n} [{'read' if n in reads else 'WRITE'}]")
        if only_list:
            return {"passed": [], "writes": sorted(set(tools) - reads), "problems": [], "untested": []}

        if not tools:
            problems.append("server exposes no tools")
        for n, t in tools.items():
            if n.startswith("example_") or "REPLACE ME" in (t.description or ""):
                problems.append(f"{n}: template placeholder is still there")
            if len(t.description or "") < 20:
                problems.append(f"{n}: description is too short for a model to pick the tool")
            if not t.annotations or t.annotations.read_only_hint is None:
                problems.append(f"{n}: no read_only_hint annotation")
            for p, schema in (t.input_schema.get("properties") or {}).items():
                if not schema.get("description"):
                    problems.append(f"{n}.{p}: parameter has no description")

        cases = json.loads((project / "cases.json").read_text())
        good, failed, skipped = set(), set(), set()
        print("\nCases:")
        for c in cases:
            label, tool, expect = c.get("name", "unnamed"), c["tool"], c.get("expect", {})
            if tool not in tools:
                problems.append(f"case {label!r}: no tool named {tool}")
                continue
            if tool not in reads and not allow_writes:
                skipped.add(tool)
                print(f"  SKIP {label}: would call WRITE tool {tool}({json.dumps(c.get('args', {}))})")
                continue
            try:
                bad = judge(await client.call_tool(tool, c.get("args", {})), expect)
            except Exception as e:  # protocol error, timeout or crash: report it as this case's failure
                bad = [f"{type(e).__name__}: {e}"]
            print(f"  {'FAIL' if bad else 'PASS'} {label}")
            for b in bad:
                print(f"       {b}")
            if bad:
                failed.add(tool)
                problems.append(f"case {label!r} failed")
            elif expect.get("ok", True) and (expect.get("contains") or expect.get("json")):
                good.add(tool)

        for n in tools:
            if n in skipped:
                untested.append(n)
            elif n not in good and n not in failed:
                problems.append(f"{n}: needs a success case that checks the output (contains or json)")
        takes_input = any(t.input_schema.get("properties") for t in tools.values())
        if takes_input and not any(c.get("expect", {}).get("ok") is False for c in cases):
            problems.append("no error case: add one with \"ok\": false (bad id, bad input)")
        return {"passed": sorted(good - failed), "writes": sorted(set(tools) - reads),
                "problems": problems, "untested": untested}


def leaves(e):
    return [x for sub in e.exceptions for x in leaves(sub)] if hasattr(e, "exceptions") else [e]


if __name__ == "__main__":
    try:
        report = asyncio.run(main(Path(sys.argv[1]), "--allow-writes" in sys.argv, "--list" in sys.argv))
    except Exception as e:  # keep the server's own stderr readable instead of burying it in a client traceback
        sys.exit("\n".join(f"{type(x).__name__}: {x}" for x in leaves(e)))
    Path(os.environ["FORGE_REPORT"]).write_text(json.dumps(report))
