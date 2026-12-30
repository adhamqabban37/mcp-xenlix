#!/usr/bin/env python3
"""Create, test and register MCP servers, in any language, for Hermes Agent. Standard library only.

  forge.py new NAME [--lang python|ts] [--template api|local] [--env KEY ...] [--dep PKG ...]
  forge.py new NAME --lang other --run "./server" [--build "go build -o server ."] [--env KEY ...]
  forge.py tools NAME                  start the server and list its tools
  forge.py test NAME [--allow-writes]  run cases.json against the real server
  forge.py register NAME               add it to Hermes (only after a passing test)
  forge.py list
"""
import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("MCP_FORGE_HOME", "~/mcp-servers")).expanduser()
HERMES_HOME = Path(os.environ.get("HERMES_HOME", "~/.hermes")).expanduser()
DEPS = ["mcp>=2,<3", "httpx>=0.27,<1"]
RUNNER_DEPS = "mcp>=2,<3\n"
# Generated folders. They hold no source, so they do not count as changes to a server.
SKIP = {".venv", ".build", ".forge", ".git", "node_modules", "__pycache__", "dist", "build", "target", "bin", "obj", "vendor"}


def die(msg, code=1):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def project(name):
    p = HOME / name
    if not (p / "forge.json").is_file():
        die(f"no server named {name} in {HOME}. Run: forge.py new {name}")
    return p, json.loads((p / "forge.json").read_text())


def sh(cmd, cwd=None):
    """Run a setup step; on failure stop and show its output."""
    exe = shutil.which(cmd[0])
    if not exe:
        die(f"{cmd[0]} is not installed on this machine", 3)
    r = subprocess.run([exe, *cmd[1:]], cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        die(f"`{shlex.join(cmd)}` failed:\n{(r.stdout + r.stderr)[-2500:]}")


def once(marker, content, action):
    """Run action only when content differs from the last successful run."""
    want = hashlib.sha256(content).hexdigest()
    if not marker.is_file() or marker.read_text() != want:
        action()
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(want)


def venv(folder, requirements):
    py = folder / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    folder.mkdir(parents=True, exist_ok=True)

    def install():
        print("Installing Python packages...")
        listing = folder / ".venv" / "requirements.in"
        if shutil.which("uv"):
            sh(["uv", "venv", "-q", "--allow-existing", "--python", ">=3.11", str(folder / ".venv")])
            pip = ["uv", "pip", "install", "-q", "--python", str(py)]
        else:
            sh([sys.executable, "-m", "venv", str(folder / ".venv")])
            pip = [str(py), "-m", "pip", "install", "-q"]
        listing.write_text(requirements)
        sh([*pip, "-r", str(listing)])

    once(folder / ".venv" / "forge-deps", requirements.encode(), install)
    return py


def launch(p, cfg):
    """The exact command and arguments that start the server, as absolute paths."""
    if cfg.get("lang", "python") == "python":
        return venv(p, (p / "requirements.txt").read_text()), [str(p / "server.py")]
    exe, *args = cfg["run"]
    local = p / exe
    command = str(local) if "/" in exe and local.is_file() else shutil.which(exe)
    if not command:
        die(f"cannot find {exe!r}, the program in \"run\" in {p / 'forge.json'}. Is it installed and built?", 3)
    return command, [str(p / x) if not x.startswith("-") and (p / x).exists() else x for x in args]


def build(p, cfg):
    """Install dependencies and compile, then return the launch command."""
    if cfg.get("lang") == "ts":
        def install():
            print("Installing npm packages...")
            sh(["npm", "install", "--ignore-scripts", "--no-audit", "--no-fund"], p)
        once(p / "node_modules" / ".forge-deps", (p / "package.json").read_bytes(), install)
    for step in cfg.get("build", []):
        print(f"Building: {shlex.join(step)}")
        sh(step, p)
    return launch(p, cfg)


def declared_env(cfg):
    """Values for the variables forge.json names, and no others, from the environment or Hermes' .env."""
    found, names = {}, cfg.get("env", [])
    dotenv = HERMES_HOME / ".env"
    if names and dotenv.is_file():
        for line in dotenv.read_text().splitlines():
            m = re.match(r"\s*(?:export\s+)?(\w+)\s*=\s*(.*?)\s*$", line)
            if m and m[1] in names:
                found[m[1]] = m[2].strip("'\"")
    found.update({n: os.environ[n] for n in names if os.environ.get(n)})
    return {k: v for k, v in found.items() if v}


def fingerprint(p):
    """Hash of every source file plus the file that gets launched, so any edit after a passing test is noticed."""
    h = hashlib.sha256()
    for x in json.loads((p / "forge.json").read_text()).get("run", []):
        if (p / x).is_file():
            h.update((p / x).read_bytes())
    for root, dirs, files in os.walk(p):
        dirs[:] = sorted(d for d in dirs if d not in SKIP)
        for f in sorted(files):
            path = Path(root) / f
            if path.is_symlink() or path.stat().st_size > 20_000_000:
                continue
            h.update(f"{path.relative_to(p)}\0".encode() + hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def cmd_new(a):
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", a.name) or "__" in a.name:
        die("name must be lowercase letters, digits and single underscores, e.g. acme_crm")
    for k in a.env:
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", k):
            die("--env takes variable NAMES only (e.g. ACME_API_KEY), never values")
    p = HOME / a.name
    if p.exists():
        die(f"{p} already exists; edit it or pick another name")
    if a.lang == "other" and not a.run:
        die('--lang other needs --run, the command that starts the server, e.g. --run "./server"')
    if a.lang != "other" and (a.run or a.build):
        die("--run and --build are only for --lang other")
    cfg = {"name": a.name, "lang": a.lang, "env": a.env}
    templates, main_file = SKILL / "templates", None

    def copy(src, dst):
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text((templates / src).read_text().replace("__NAME__", a.name))

    p.mkdir(parents=True)
    if a.lang == "python":
        main_file = "server.py"
        copy(f"python/{a.template}.py", p / main_file)
        (p / "requirements.txt").write_text("\n".join(DEPS + a.dep) + "\n")
    elif a.lang == "ts":
        main_file = "src/index.ts"
        cfg.update(build=[["npm", "run", "build", "--silent"]], run=["node", "dist/index.js"])
        copy(f"ts/{a.template}.ts", p / main_file)
        copy("ts/tsconfig.json", p / "tsconfig.json")
        copy("ts/package.json", p / "package.json")
        if a.dep:
            sh(["npm", "install", "--ignore-scripts", "--no-audit", "--no-fund", *a.dep], p)
    else:
        cfg.update(build=[shlex.split(b) for b in a.build], run=shlex.split(a.run))
    if main_file:
        copy(f"{a.template}_cases.json", p / "cases.json")
    else:
        (p / "cases.json").write_text("[]\n")
    (p / "forge.json").write_text(json.dumps(cfg, indent=2) + "\n")
    (p / ".gitignore").write_text("\n".join(f"{d}/" for d in sorted(SKIP - {".git", "vendor"})) + "\n")
    print(f"Created {p}\nNext: {'edit ' + main_file if main_file else 'write the server in that folder'}"
          f", fill in cases.json, then run: forge.py test {a.name}")


def run_cases(a, *flags):
    p, cfg = project(a.name)
    env = declared_env(cfg)
    missing = [n for n in cfg.get("env", []) if n not in env]
    if missing:
        die(f"missing {', '.join(missing)}. The user must add it to {HERMES_HOME / '.env'} "
            "themselves; do not ask for the value in chat.", 4)
    command, args = build(p, cfg)
    spec = {"command": str(command), "args": args, "env": env}
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "report.json"
        r = subprocess.run(
            [str(venv(HOME / ".runner", RUNNER_DEPS)), str(SKILL / "scripts" / "run_cases.py"), str(p), *flags],
            env={**os.environ, "FORGE_REPORT": str(report), "FORGE_SERVER": json.dumps(spec)},
            capture_output=True, text=True)
        out, err = r.stdout, r.stderr
        for name, secret in env.items():
            if len(secret) >= 6:
                out, err = out.replace(secret, f"[{name}]"), err.replace(secret, f"[{name}]")
        print(out, end="")
        if not report.exists():
            (p / ".forge" / "passed.json").unlink(missing_ok=True)
            die(f"the server did not start, or crashed:\n{err[-2500:]}")
        if r.returncode or "Traceback" in err:
            print(f"\nServer stderr:\n{err[-1500:]}")
        return p, json.loads(report.read_text())


def cmd_tools(a):
    run_cases(a, "--list")


def cmd_test(a):
    p, rep = run_cases(a, *(["--allow-writes"] if a.allow_writes else []))
    stamp = p / ".forge" / "passed.json"
    stamp.unlink(missing_ok=True)
    if rep["problems"]:
        print("\nRESULT: FAIL")
        for x in rep["problems"]:
            print(f"  - {x}")
        sys.exit(1)
    if rep["passed"]:
        stamp.parent.mkdir(exist_ok=True)
        stamp.write_text(json.dumps({**rep, "fingerprint": fingerprint(p)}, indent=2))
    if rep["untested"]:
        print(f"\nRESULT: PARTIAL. Not tested, because they change things: {', '.join(rep['untested'])}")
        print("Show the user the SKIP lines above. If they approve those exact calls, rerun with --allow-writes.")
        print("Registering now leaves these tools switched off.")
        sys.exit(2)
    print("\nRESULT: PASS")


def cmd_register(a):
    p, cfg = project(a.name)
    stamp = p / ".forge" / "passed.json"
    if not stamp.is_file():
        die("no passing test yet. Run: forge.py test " + a.name)
    rep = json.loads(stamp.read_text())
    command, args = launch(p, cfg)
    if rep["fingerprint"] != fingerprint(p):
        die("files changed since the last passing test. Run: forge.py test " + a.name)
    hermes = shutil.which("hermes") or die("hermes is not on PATH")

    def call(*args, stdin=None):
        return subprocess.run([hermes, *args], input=stdin, capture_output=True, text=True)

    env = {k: f"${{{k}}}" for k in cfg.get("env", [])}  # references, so no secret lands in config.yaml
    key = f"mcp_servers.{a.name}"
    settings = [(f"{key}.tools.include", json.dumps(rep["passed"]))]
    if rep["writes"]:
        settings.append((f"{key}.trust", "untrusted"))
    if f'"{a.name}"' in call("mcp", "list", "--json").stdout:
        if not a.replace:
            die(f"{a.name} is already registered. Use --replace to update it")
        settings += [(f"{key}.command", str(command)), (f"{key}.args", json.dumps(args)), (f"{key}.env", json.dumps(env))]
        settings.append((f"{key}.enabled", "true"))
    else:
        cmd = ["mcp", "add", a.name]
        if env:
            cmd += ["--env", *(f"{k}={v}" for k, v in env.items())]
        cmd += ["--command", str(command), "--args", *args]
        r = call(*cmd, stdin="y\n")
        if "Failed to connect" in r.stdout or "Saved" not in r.stdout:
            call("mcp", "remove", a.name, stdin="y\n")
            die(f"hermes mcp add failed, nothing was registered:\n{(r.stdout + r.stderr)[-1500:]}")

    for name, value in settings:
        s = call("config", "set", name, value)
        if s.returncode:
            call("mcp", "disable", a.name)
            die(f"could not set {name}, so the server was disabled:\n{(s.stdout + s.stderr)[-800:]}")
    t = call("mcp", "test", a.name)
    print(t.stdout.strip())
    if t.returncode:
        call("mcp", "disable", a.name)
        die("Hermes could not connect, so the server was disabled")
    print(f"\nREGISTERED {a.name}: {', '.join(rep['passed'])}")
    if rep["untested"]:
        print(f"Switched off (untested): {', '.join(rep['untested'])}")
    if rep["writes"]:
        print("It has write tools, so Hermes asks for approval on each call (trust: untrusted).")
    print("If the tools do not show up in this chat, run /reload mcp or start a new one.")


def cmd_list(a):
    for f in sorted(HOME.glob("*/forge.json")):
        stamp = f.parent / ".forge" / "passed.json"
        ok = stamp.is_file() and json.loads(stamp.read_text())["fingerprint"] == fingerprint(f.parent)
        print(f"{f.parent.name}: {'tested' if ok else 'needs test'} ({f.parent})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new")
    n.add_argument("--lang", choices=["python", "ts", "other"], default="python")
    n.add_argument("--run", help="for --lang other: command that starts the server")
    n.add_argument("--build", action="append", default=[], help="for --lang other: build step, repeatable")
    n.add_argument("--template", choices=["api", "local"], default="api")
    n.add_argument("--env", action="append", default=[], metavar="KEY")
    n.add_argument("--dep", action="append", default=[], metavar="PKG")
    t, r = sub.add_parser("test"), sub.add_parser("register")
    t.add_argument("--allow-writes", action="store_true")
    r.add_argument("--replace", action="store_true")
    for s in (n, t, r, sub.add_parser("tools")):
        s.add_argument("name")
    sub.add_parser("list")
    a = ap.parse_args()
    globals()[f"cmd_{a.cmd}"](a)


if __name__ == "__main__":
    main()
