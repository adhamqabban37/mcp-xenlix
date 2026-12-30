// __NAME__: MCP server wrapping a REST API. stdout is the protocol channel: use console.error, never console.log.
import { McpServer } from "@modelcontextprotocol/server";
import { serveStdio } from "@modelcontextprotocol/server/stdio";
import * as z from "zod/v4";

const BASE_URL = "https://api.example.com"; // EDIT
const API_KEY_ENV: string = ""; // EDIT: e.g. "ACME_API_KEY" (also list it in forge.json), or "" for a public API

const READ = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true };
const WRITE = { readOnlyHint: false, destructiveHint: true, idempotentHint: false, openWorldHint: true };

type Options = { params?: Record<string, string | number>; body?: unknown };

// Every request goes through here, so auth and error messages stay consistent.
// Anything thrown reaches the model as the tool's error text, so say how to fix it.
async function api(method: string, path: string, { params = {}, body }: Options = {}): Promise<unknown> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (API_KEY_ENV) {
    const key = process.env[API_KEY_ENV];
    if (!key) throw new Error(`${API_KEY_ENV} is not set. Add it to ~/.hermes/.env.`);
    headers.Authorization = `Bearer ${key}`; // EDIT if the API uses another scheme
  }
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const url = new URL(BASE_URL + path);
  for (const [k, v] of Object.entries(params)) url.searchParams.set(k, String(v));

  let status: number, ok: boolean, text: string;
  try {
    const r = await fetch(url, {
      method,
      headers,
      signal: AbortSignal.timeout(30_000),
      ...(body === undefined ? {} : { body: JSON.stringify(body) })
    });
    ({ status, ok } = r);
    text = await r.text();
  } catch (e) {
    if (e instanceof Error && e.name === "TimeoutError") {
      // A timed-out write may still have happened. Say so, so the agent checks before retrying.
      const note = method === "GET" ? "" : " The change may have gone through; check before retrying.";
      throw new Error(`API timed out after 30s.${note}`);
    }
    throw new Error("Could not reach the API");
  }
  if (!ok) {
    const hints: Record<number, string> = {
      401: "the API key was rejected",
      403: "the key lacks permission for this",
      404: "not found, check the id",
      429: "rate limited, wait before retrying"
    };
    throw new Error(`API returned ${status}: ${hints[status] ?? text.slice(0, 200)}`);
  }
  try {
    return text ? JSON.parse(text) : {};
  } catch {
    throw new Error("API returned something that is not JSON");
  }
}

const json = (data: unknown) => ({ content: [{ type: "text" as const, text: JSON.stringify(data) }] });

function createServer(): McpServer {
  const server = new McpServer({ name: "__NAME__", version: "1.0.0" });

  server.registerTool(
    "example_search",
    {
      description: "REPLACE ME: say what it returns and when to use it.",
      inputSchema: z.object({
        query: z.string().min(1).describe("Text to search for"),
        limit: z.number().int().min(1).max(50).default(10).describe("Max results to return")
      }),
      annotations: READ
    },
    async ({ query, limit }) => {
      const Page = z.object({ items: z.array(z.object({ id: z.number(), name: z.string() })) });
      const { items } = Page.parse(await api("GET", "/search", { params: { q: query, limit } }));
      const page = items.slice(0, limit);
      return json({ count: page.length, items: page });
    }
  );

  return server;
}

serveStdio(createServer);
