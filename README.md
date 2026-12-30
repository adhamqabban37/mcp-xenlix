# mcp-forge

A [Hermes Agent](https://github.com/NousResearch/hermes-agent) skill that builds, tests and registers MCP servers in Python, TypeScript or any other language.

## Install

```bash
git clone https://github.com/adhamqabban37/mcp-xenlix.git ~/mcp-forge-src
mkdir -p ~/.hermes/skills/mcp
rm -rf ~/.hermes/skills/mcp/mcp-forge
cp -r ~/mcp-forge-src/mcp-forge ~/.hermes/skills/mcp/
hermes skills list | grep mcp-forge
```

Then start a new Hermes chat and ask: "Use the mcp-forge skill to build an MCP for X."

Needs Python 3.11+, and Node 20.3+ for TypeScript servers.
