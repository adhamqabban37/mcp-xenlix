// __NAME__: MCP server for local files, commands or databases. Use console.error, never console.log.
import { execFile } from "node:child_process";
import { McpServer } from "@modelcontextprotocol/server";
import { serveStdio } from "@modelcontextprotocol/server/stdio";
import * as z from "zod/v4";

const READ = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false };
const WRITE = { readOnlyHint: false, destructiveHint: true, idempotentHint: false, openWorldHint: false };

// Run one fixed program. Arguments are a list and never pass through a shell.
// A rejected promise reaches the model as the tool's error text.
function run(program: string, args: string[], timeoutSeconds = 30): Promise<string> {
  return new Promise((resolve, reject) => {
    const child = execFile(program, args, { timeout: timeoutSeconds * 1000, maxBuffer: 10_000_000 }, (e, out, err) => {
      if (!e) return resolve(out);
      if (e.code === "ENOENT") return reject(new Error(`${program} is not installed`));
      if (e.killed) return reject(new Error(`${program} was stopped (over ${timeoutSeconds}s or too much output)`));
      reject(new Error(`${program} failed (${e.code}): ${err.slice(-300)}`));
    });
    child.stdin?.end();
  });
}

const json = (data: unknown) => ({ content: [{ type: "text" as const, text: JSON.stringify(data) }] });

function createServer(): McpServer {
  const server = new McpServer({ name: "__NAME__", version: "1.0.0" });

  server.registerTool(
    "example_disk_usage",
    {
      description: "REPLACE ME: say what it returns and when to use it.",
      inputSchema: z.object({
        path: z.string().regex(/^\//).describe("Absolute path to check, e.g. /home")
      }),
      annotations: READ
    },
    async ({ path }) => {
      const fields = (await run("df", ["-Pk", "--", path])).trim().split("\n").at(-1)!.split(/\s+/);
      return json({ path, used_percent: parseInt(fields[4]!, 10) });
    }
  );

  return server;
}

serveStdio(createServer);
