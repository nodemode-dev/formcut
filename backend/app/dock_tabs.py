"""Terminal tabs by id, for the family's shared dock.

A tab is a program on a pseudo-terminal that outlives the socket that shows
it: a plain shell, or Claude Code, Codex, Cursor's agent, Antigravity, Grok Build,
OpenCode or Ollama when the program is found on this computer. The window opens, lists, restarts and closes tabs over
routes under /api/terminal/ (all of them the window's only, and closed to a
paired device), and attaches to one with a socket that replays the tab's
scrollback and then relays typed JSON frames both ways.

An agent tab gets its own tab token (agent_access.open_tab) in its program's
environment as FORMCUT_AGENT_TAB, and a private file (mode 0600, named by
FORMCUT_TAB_MCP_CONFIG) with the MCP entry formcut_tab, which holds the name
of that variable and never its value. The token is never on a command line,
a plain shell tab gets none, and it stops working when the program ends, when
the tab is restarted and when the tab is closed.

GET /api/terminal/agents says which agent programs are found, in one call.
"""

from __future__ import annotations

import asyncio
import codecs
import contextlib
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from . import agent_access, agent_lookup, terminal, window_key
from .agent_connect import server_command
from .paths import DATA_DIR

router = APIRouter(prefix="/api/terminal", tags=["terminal"])

MCP_NAME = "formcut_tab"
CONFIG_ENV = "FORMCUT_TAB_MCP_CONFIG"
FOLDER = DATA_DIR / "dock"
SCROLLBACK = 262144
BACKLOG = 512
MOST_TABS = 12
PROMPT_LIMIT = 4000
RESUME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{7,63}$")
KEPT_FROM_CHILD = ("FORMCUT_REMOTE_TOKEN", window_key.STDOUT_ENV, CONFIG_ENV)
REMOTE = "the terminal is open to the desktop only"
# The family's finder is held to its hash, so formcut's own entries are registered here (C3): OpenCode and Ollama,
# and Grok under its name, Grok Build.
agent_lookup.register(
    "opencode",
    "OpenCode",
    ("opencode",),
    setting="opencodeBin",
    install="curl -fsSL https://opencode.ai/install | bash",
    install_windows="npm install -g opencode-ai",
    home=(".opencode/bin",),
    windows=("home:.opencode/bin",),
)
agent_lookup.register(
    "ollama",
    "Ollama",
    ("ollama",),
    setting="ollamaBin",
    install="curl -fsSL https://ollama.com/install.sh | sh",
    install_windows="irm https://ollama.com/install.ps1 | iex",
    windows=("local:Programs/Ollama",),
)
_grok = {name: value for name, value in agent_lookup.PROGRAMS["grok"].items() if name not in ("title", "names")}
agent_lookup.register("grok", "Grok Build", agent_lookup.PROGRAMS["grok"]["names"], **_grok)
PROGRAMS = {
    "claude": {
        "bin": "claude",
        "title": "Claude Code",
        "install": agent_lookup.install("claude"),
        "key": "ANTHROPIC_API_KEY",
        "kept": (".claude", ".credentials.json"),
    },
    "codex": {
        "bin": "codex",
        "title": "Codex",
        "install": agent_lookup.install("codex"),
        "key": "OPENAI_API_KEY",
        "kept": (".codex", "auth.json"),
    },
    "cursor": {
        "bin": "cursor-agent",
        "title": "Cursor",
        "install": agent_lookup.install("cursor"),
        "key": "CURSOR_API_KEY",
        "kept": None,
    },
    "antigravity": {
        "bin": "agy",
        "title": "Antigravity",
        "install": agent_lookup.install("antigravity"),
        "key": "",
        "kept": None,
    },
    "grok": {
        "bin": "grok",
        "title": "Grok Build",
        "install": agent_lookup.install("grok"),
        "key": "",
        "kept": None,
    },
    "opencode": {
        "bin": "opencode",
        "title": "OpenCode",
        "install": agent_lookup.install("opencode"),
        "key": "",
        "kept": (".local", "share", "opencode", "auth.json"),
    },
    "ollama": {
        "bin": "ollama",
        "title": "Ollama",
        "install": agent_lookup.install("ollama"),
        "key": "",
        "kept": None,
    },
}
KINDS = ("shell", *PROGRAMS)
OVERRIDES = {
    "claude": ("FORMCUT_CLAUDE_BIN",),
    "codex": ("FORMCUT_CODEX_BIN",),
    "cursor": ("FORMCUT_CURSOR_BIN",),
    "antigravity": ("FORMCUT_ANTIGRAVITY_BIN",),
    "grok": ("FORMCUT_GROK_BIN",),
    "opencode": ("FORMCUT_OPENCODE_BIN",),
    "ollama": ("FORMCUT_OLLAMA_BIN",),
}
OTHERWISE = ""
TAB_FOLDER = DATA_DIR / "agent-tabs" / "antigravity"
TAB_FOLDERS = {"antigravity": TAB_FOLDER, "grok": DATA_DIR / "agent-tabs" / "grok", "opencode": DATA_DIR / "agent-tabs" / "opencode"}
TAB_FILES = {"antigravity": (".agents", "mcp_config.json"), "grok": (".mcp.json",), "opencode": ("opencode.json",)}
SECTION = {"opencode": "mcp"}

_lock = threading.Lock()
_tabs: dict[str, Tab] = {}


def _fail(status: int, code: str, message: str, **more) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message, **more})


def _desktop_only(scope) -> None:
    if scope.get("formcut.remote"):
        raise _fail(403, "refused", REMOTE)


def _child_env(tab: str = "") -> dict:
    env = terminal._environment(tab)
    for name in KEPT_FROM_CHILD:
        env.pop(name, None)
    return env


def agent_env(path: str | None = None, tab: str = "") -> dict:
    """The environment an agent program is checked and started with: the family's, on top of the terminal's own."""
    return agent_lookup.child_env(path, base=_child_env(tab), shell_timeout=10.0)


def located(kind: str, fresh: bool = False) -> agent_lookup.Found:
    """Where an agent program is and whether it starts, by the family's finder."""
    found = agent_lookup.find(kind, override_vars=OVERRIDES.get(kind, ()), shell_timeout=10.0, fresh=fresh)
    return agent_lookup.check(found, agent_env(found.path), 15.0, fresh)


def find(kind: str) -> str | None:
    """Where an agent program is, wherever the family's finder looks."""
    return located(kind).path


def usable(kind: str) -> agent_lookup.Found:
    """The program that starts, asked once more when the first look did not give one."""
    found = located(kind)
    return found if found.state == "runs" else located(kind, True)


def said(kind: str, found: agent_lookup.Found) -> str:
    return agent_lookup.sentence(found, PROGRAMS[kind]["install"], OTHERWISE)


PASTE = ("\x1b[200~", "\x1b[201~")


def toml_value(value) -> str:
    """A TOML value in single-quoted literal strings, which hold no character cmd.exe reads; JSON when one cannot."""
    if isinstance(value, list):
        return "[" + ", ".join(toml_value(item) for item in value) + "]"
    text = str(value)
    return json.dumps(text) if "'" in text or any(ord(c) < 32 for c in text) else f"'{text}'"


def near(path: str, folder: str) -> str:
    """The path as the program sees it from its folder, when that is shorter and has no space: the short name, or the
    path relative to the folder. Otherwise the path itself."""
    short = agent_lookup.short_name(path)
    if " " not in short:
        return short
    with contextlib.suppress(ValueError):
        relative = os.path.relpath(path, folder)
        if " " not in relative and not relative.startswith(".."):
            return relative
    return path


def _mcp_file(folder: Path, kind: str = "antigravity") -> Path:
    return folder.joinpath(*TAB_FILES[kind])


def _servers(path: Path, section: str = "mcpServers") -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}") if path.exists() else {}
    except ValueError:
        data = None
    if not isinstance(data, dict) or not isinstance(data.get(section, {}), dict):
        raise OSError(f"{path} is not an MCP servers file formcut can read, so it was left alone")
    return data


def _replace(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + f".part-{os.getpid()}")
    with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
        file.write(json.dumps(data, indent=2) + "\n")
    os.replace(part, path)


def write_tab_entry(folder: Path, token: str, kind: str = "antigravity") -> None:
    """The tab's own entry, formcut_tab, where the program reads its MCP servers in its folder: Antigravity's
    <folder>/.agents/mcp_config.json, Grok Build's <folder>/.mcp.json, which has Claude Code's format, or
    OpenCode's <folder>/opencode.json, under "mcp" as a local server.

    Every other entry and key in the file is kept; the file is replaced whole and is the user's alone.
    """
    command, args = server_command()
    env = {agent_access.TAB_ENV: token}
    if os.environ.get("FORMCUT_ENGINE", "").strip():
        env["FORMCUT_ENGINE"] = os.environ["FORMCUT_ENGINE"].strip()
    path = _mcp_file(folder, kind)
    section = SECTION.get(kind, "mcpServers")
    data = _servers(path, section)
    if kind == "opencode":
        data.setdefault(section, {})[MCP_NAME] = {"type": "local", "command": [command, *args], "environment": env, "enabled": True}
    else:
        data.setdefault(section, {})[MCP_NAME] = {"command": command, "args": args, "env": env}
    _replace(path, data)


def remove_tab_entry(folder: Path, token: str, kind: str = "antigravity") -> None:
    """Takes the tab's entry out when the tab closes, only while it still carries this tab's token; nothing else is touched."""
    path = _mcp_file(folder, kind)
    section = SECTION.get(kind, "mcpServers")
    try:
        data = _servers(path, section)
        entry = data.get(section, {}).get(MCP_NAME)
        if not isinstance(entry, dict) or (entry.get("env") or entry.get("environment") or {}).get(agent_access.TAB_ENV) != token:
            return
        del data[section][MCP_NAME]
        _replace(path, data)
    except OSError:
        return


def _retire(kind: str, token: str) -> None:
    agent_access.close_tab(token)
    if kind in TAB_FOLDERS and token:
        remove_tab_entry(TAB_FOLDERS[kind], token, kind)


def _signed_in(kind: str) -> bool | None:
    """True when a sign-in is plainly there; None when formcut cannot tell without running the program."""
    program = PROGRAMS[kind]
    if program["key"] and os.environ.get(program["key"], "").strip():
        return True
    if program["kept"]:
        with contextlib.suppress(OSError):
            if os.path.getsize(os.path.join(os.path.expanduser("~"), *program["kept"])) > 2:
                return True
    return None


def ollama_entry() -> dict:
    """The Ollama provider from Settings, AI providers (C2): its address and the model a tab runs."""
    from .providers import language_setting

    return next(entry for entry in language_setting()["providers"]["list"] if entry["id"] == "ollama")


def _ollama_answers(base: str) -> bool:
    try:
        return httpx.get(f"{base}/models", timeout=1.5).status_code == 200
    except httpx.HTTPError:
        return False


def agent_status() -> dict:
    out: dict = {"contract": terminal.DOCK_CONTRACT}
    for kind, program in PROGRAMS.items():
        found = located(kind)
        runs = found.state == "runs"
        out[kind] = agent_lookup.answer(found, program["install"], OTHERWISE) | {
            "install": "" if runs else program["install"],
            "signedIn": _signed_in(kind) if runs else None,
            "title": program["title"],
        }
    base = ollama_entry()["base_url"]
    if out["ollama"]["finding"] != "runs" and _ollama_answers(base):
        out["ollama"] |= {
            "server": True,
            "said": f"Ollama answers at {base}: choose it in Settings, AI providers, Language models for the Assistant.",
        }
    return out


def _reap(pid: int) -> None:
    """Wait for a closed tab's program; one that ignored the hang-up is killed after a second."""
    for _ in range(20):
        try:
            done, _status = os.waitpid(pid, os.WNOHANG)
        except OSError:
            return
        if done:
            return
        time.sleep(0.05)
    try:
        os.killpg(pid, signal.SIGKILL)
    except OSError:
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)
    with contextlib.suppress(OSError):
        os.waitpid(pid, 0)


class Attachment:
    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=BACKLOG)

    def offer(self, message: dict | None) -> None:
        try:
            self.queue.put_nowait(message)
        except asyncio.QueueFull:
            while not self.queue.empty():
                self.queue.get_nowait()
            self.queue.put_nowait(None)


class Tab:
    """One program on one pseudo-terminal, shown by any number of sockets."""

    def __init__(self, kind: str, cols: int, rows: int, prompt: str = "", resume: str = "", install: str = ""):
        self.id = secrets.token_urlsafe(9)
        self.kind = kind
        self.install = install
        self.title = PROGRAMS[kind]["title"] if kind in PROGRAMS else f"Install {PROGRAMS[install]['title']}" if install else "Terminal"
        self.cols, self.rows = cols, rows
        self.lock = threading.Lock()
        self.listeners: list[Attachment] = []
        self.scroll = ""
        self.alive = False
        self.code: int | None = None
        self.token = ""
        self.session: terminal.Session | None = None
        self.generation = 0
        self.folder = FOLDER / self.id
        self.start(prompt, resume)

    def describe(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "alive": self.alive,
            "kind": self.kind,
            "tip": os.path.expanduser("~"),
            "code": self.code,
        }

    def _config(self) -> str:
        command, args = server_command()
        env = {agent_access.TAB_ENV: "${" + agent_access.TAB_ENV + "}"}
        if os.environ.get("FORMCUT_ENGINE", "").strip():
            env["FORMCUT_ENGINE"] = os.environ["FORMCUT_ENGINE"].strip()
        body = {"mcpServers": {MCP_NAME: {"command": command, "args": args, "env": env}}}
        FOLDER.mkdir(parents=True, exist_ok=True)
        self.folder.mkdir(mode=0o700, exist_ok=True)
        path = self.folder / "mcp.json"
        with contextlib.suppress(OSError):
            path.unlink()
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(body, file, indent=2)
        return str(path)

    def _argv(self, path: str, config: str, prompt: str, resume: str, literal: bool = False) -> list[str]:
        argv = [path]
        if self.kind == "claude":
            argv += ["--mcp-config", config]
            if resume:
                argv += ["--resume", resume]
            if prompt:
                argv.append(prompt)
        elif self.kind == "codex":
            command, args = server_command()
            forwarded = [agent_access.TAB_ENV, "FORMCUT_ENGINE"]
            if literal:
                command = agent_lookup.short_name(command)
            for key, value in (("command", command), ("args", args), ("env_vars", forwarded)):
                argv += ["-c", f"mcp_servers.{MCP_NAME}.{key}={toml_value(value) if literal else json.dumps(value)}"]
        elif self.kind == "ollama":
            model = ollama_entry()["model"]
            argv += ["run", model] if model else ["list"]
        return agent_lookup.start_argv(argv)

    def _launch(self, path: str, config: str, prompt: str, resume: str) -> tuple[list[str], str]:
        """The words that start the program, and a first message to type once it is ready when cmd.exe would refuse it."""
        try:
            return self._argv(path, config, prompt, resume), ""
        except agent_lookup.CommandLineRefused:
            if not agent_lookup.windows():
                raise
        config = near(config, os.path.expanduser("~"))
        try:
            return self._argv(path, config, prompt, resume, True), ""
        except agent_lookup.CommandLineRefused:
            if not prompt:
                raise
        return self._argv(path, config, "", resume, True), prompt

    def _type_when_ready(self, generation: int, text: str, limit: float = 45.0) -> None:
        def wait() -> None:
            started, seen, still = time.monotonic(), "", 0.0
            while generation == self.generation and self.alive and time.monotonic() - started < limit:
                time.sleep(0.3)
                now = self.scroll[-2000:]
                still = still + 0.3 if now and now == seen else 0.0
                seen = now
                if still >= 1.5:
                    if generation == self.generation:
                        self.write(PASTE[0] + text + PASTE[1] + "\r")
                    return

        threading.Thread(target=wait, name=f"first-message-{self.id}", daemon=True).start()

    def start(self, prompt: str = "", resume: str = "") -> None:
        argv, token, path, own, later = None, "", None, None, ""
        if self.kind in PROGRAMS:
            found = usable(self.kind)
            if found.state != "runs":
                raise LookupError(said(self.kind, found))
            path = found.path
            token = agent_access.open_tab()
            own = TAB_FOLDERS.get(self.kind)
        env = agent_env(path, token) if path else agent_lookup.shell_env(_child_env(token))
        if self.kind == "ollama":
            env["OLLAMA_HOST"] = ollama_entry()["base_url"].removesuffix("/v1")
        first = ""
        if self.install:
            argv = agent_lookup.install_argv(self.install, env)
            first = agent_lookup.install(self.install) + "\r\n"
        try:
            if self.kind in PROGRAMS:
                env[CONFIG_ENV] = self._config()
                argv, later = self._launch(path, env[CONFIG_ENV], prompt, resume)
            if own:
                write_tab_entry(own, token, self.kind)
            session = terminal.Session(self.cols, self.rows, argv=argv, env=env, cwd=str(own) if own else None)
        except OSError:
            _retire(self.kind, token)
            raise
        with self.lock:
            self.generation += 1
            generation = self.generation
            self.session, self.token = session, token
            self.alive, self.code, self.scroll = True, None, first
            self.cols, self.rows = session.cols, session.rows
        threading.Thread(target=self._pump, args=(session, generation, token), daemon=True).start()
        if later:
            self._type_when_ready(generation, later)

    def _emit(self, message: dict, generation: int, text: str = "") -> None:
        with self.lock:
            if generation != self.generation:
                return
            if text:
                self.scroll = (self.scroll + text)[-SCROLLBACK:]
            for listener in self.listeners:
                listener.loop.call_soon_threadsafe(listener.offer, message)

    def _pump(self, session: terminal.Session, generation: int, token: str) -> None:
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        while generation == self.generation:
            try:
                data = session.read()
            except (OSError, ValueError):
                break
            if not data:
                break
            text = decoder.decode(data)
            if text:
                self._emit({"type": "data", "data": text}, generation, text)
        _retire(self.kind, token)
        code = None
        for _ in range(40):
            with self.lock:
                if generation != self.generation or not (terminal.POSIX and session.pid):
                    break
                try:
                    pid, status = os.waitpid(session.pid, os.WNOHANG)
                except OSError:
                    break
                if pid:
                    code = os.waitstatus_to_exitcode(status)
                    with contextlib.suppress(OSError):
                        os.close(session.fd)
                    session.pid = None
                    break
            time.sleep(0.05)
        if session.process:
            with contextlib.suppress(subprocess.SubprocessError):
                code = session.process.wait(timeout=2)
        with self.lock:
            if generation != self.generation:
                return
            self.alive, self.code = False, code
            for listener in self.listeners:
                listener.loop.call_soon_threadsafe(listener.offer, {"type": "exit", "code": code})

    def _end(self) -> None:
        with self.lock:
            self.generation += 1
            session, token = self.session, self.token
            self.session, self.token, self.alive = None, "", False
        _retire(self.kind, token)
        if session is not None and terminal.POSIX and session.pid:
            pid, session.pid = session.pid, None
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGHUP)
            with contextlib.suppress(OSError):
                os.close(session.fd)
            threading.Thread(target=_reap, args=(pid,), daemon=True).start()
        elif session is not None:
            session.close()
        shutil.rmtree(self.folder, ignore_errors=True)

    def restart(self) -> None:
        self._end()
        with self.lock:
            self.scroll = ""
            for listener in self.listeners:
                listener.loop.call_soon_threadsafe(listener.offer, {"type": "restart"})
        self.start()

    def close(self) -> None:
        self._end()
        with self.lock:
            listeners, self.listeners = self.listeners, []
        for listener in listeners:
            listener.loop.call_soon_threadsafe(listener.offer, None)

    def attach(self, loop: asyncio.AbstractEventLoop) -> tuple[Attachment, dict]:
        listener = Attachment(loop)
        with self.lock:
            self.listeners.append(listener)
            first = {"type": "replay", "data": self.scroll, "alive": self.alive, "code": self.code, "cols": self.cols, "rows": self.rows}
        return listener, first

    def detach(self, listener: Attachment) -> None:
        with self.lock:
            if listener in self.listeners:
                self.listeners.remove(listener)

    def write(self, text: str) -> None:
        session = self.session
        if session is not None and self.alive:
            with contextlib.suppress(OSError, ValueError):
                session.write(text.encode("utf-8"))

    def resize(self, cols: int, rows: int) -> None:
        session = self.session
        if session is not None and self.alive:
            with contextlib.suppress(OSError, ValueError):
                session.resize(cols, rows)
                self.cols, self.rows = session.cols, session.rows


class OpenTab(BaseModel):
    kind: str = "shell"
    cols: int = 100
    rows: int = 30
    prompt: str = ""
    resume: str = ""


class InstallProgram(BaseModel):
    kind: str
    cols: int = 100
    rows: int = 30


def _clear_stale() -> None:
    if not FOLDER.is_dir():
        return
    with _lock:
        live = set(_tabs)
    for entry in FOLDER.iterdir():
        if entry.name not in live:
            shutil.rmtree(entry, ignore_errors=True)


@router.get("/agents")
def agents(request: Request) -> dict:
    _desktop_only(request.scope)
    return agent_status()


@router.get("/tabs")
def list_tabs(request: Request) -> dict:
    _desktop_only(request.scope)
    with _lock:
        tabs = list(_tabs.values())
    return {"contract": terminal.DOCK_CONTRACT, "kinds": list(KINDS), "tabs": [tab.describe() for tab in tabs]}


@router.post("/tabs")
def open_tab(body: OpenTab, request: Request) -> dict:
    _desktop_only(request.scope)
    window_key.require(request)
    if body.kind not in KINDS:
        raise _fail(422, "unknownKind", f"kind must be one of {', '.join(KINDS)}")
    if body.resume and (body.kind != "claude" or not RESUME.match(body.resume)):
        raise _fail(422, "badResume", "resume is a Claude Code session id, for a Claude Code tab")
    if body.prompt and body.kind != "claude":
        raise _fail(422, "badPrompt", "prompt is a first message for a Claude Code tab")
    with _lock:
        count = len(_tabs)
    if count >= MOST_TABS:
        raise _fail(409, "busy", f"formcut keeps at most {MOST_TABS} terminal tabs open; close one first")
    _clear_stale()
    try:
        tab = Tab(body.kind, body.cols, body.rows, body.prompt[:PROMPT_LIMIT], body.resume)
    except LookupError as exc:
        raise _fail(409, "notInstalled", str(exc), install=PROGRAMS[body.kind]["install"]) from exc
    except OSError as exc:
        raise _fail(500, "unreachable", f"the program could not be started: {exc.__class__.__name__}") from exc
    with _lock:
        _tabs[tab.id] = tab
    return tab.describe()


@router.post("/install")
def install_program(body: InstallProgram, request: Request) -> dict:
    """A shell tab, "Install <Program>", running the maker's install line for this system (PowerShell on Windows, the
    login shell elsewhere), the line shown at its top. A second press while it runs answers the same tab."""
    _desktop_only(request.scope)
    window_key.require(request)
    if body.kind not in PROGRAMS:
        raise _fail(422, "unknownKind", f"kind must be one of {', '.join(PROGRAMS)}")
    line = agent_lookup.install(body.kind)
    if not line or not agent_lookup.install_argv(body.kind):
        raise _fail(409, "noInstaller", f"there is no install command for {PROGRAMS[body.kind]['title']} on this system")
    with _lock:
        running = next((tab for tab in _tabs.values() if tab.install == body.kind and tab.alive), None)
        count = len(_tabs)
    if running is not None:
        return running.describe() | {"install": line}
    if count >= MOST_TABS:
        raise _fail(409, "busy", f"formcut keeps at most {MOST_TABS} terminal tabs open; close one first")
    _clear_stale()
    try:
        tab = Tab("shell", body.cols, body.rows, install=body.kind)
    except OSError as exc:
        raise _fail(500, "unreachable", f"the program could not be started: {exc.__class__.__name__}") from exc
    with _lock:
        _tabs[tab.id] = tab
    return tab.describe() | {"install": line}


@router.post("/tabs/{tab_id}/restart")
def restart_tab(tab_id: str, request: Request) -> dict:
    _desktop_only(request.scope)
    window_key.require(request)
    with _lock:
        tab = _tabs.get(tab_id)
    if tab is None:
        raise _fail(404, "gone", "that terminal tab has closed")
    try:
        tab.restart()
    except LookupError as exc:
        raise _fail(409, "notInstalled", str(exc), install=PROGRAMS[tab.kind]["install"]) from exc
    except OSError as exc:
        raise _fail(500, "unreachable", f"the program could not be started: {exc.__class__.__name__}") from exc
    return tab.describe()


@router.delete("/tabs/{tab_id}")
def close_tab(tab_id: str, request: Request) -> dict:
    _desktop_only(request.scope)
    window_key.require(request)
    with _lock:
        tab = _tabs.pop(tab_id, None)
    if tab is not None:
        tab.close()
    return {"ok": True}


@router.websocket("/tabs/{tab_id}/ws")
async def attach(socket: WebSocket, tab_id: str) -> None:
    if socket.scope.get("formcut.remote"):
        await socket.close(code=1008)
        return
    await socket.accept()
    with _lock:
        tab = _tabs.get(tab_id)
    if tab is None:
        await socket.send_text(json.dumps({"type": "gone"}))
        await socket.close()
        return
    listener, first = tab.attach(asyncio.get_running_loop())
    await socket.send_text(json.dumps(first))
    if not first["alive"]:
        await socket.send_text(json.dumps({"type": "exit", "code": first["code"]}))

    async def send() -> None:
        while True:
            message = await listener.queue.get()
            if message is None:
                with contextlib.suppress(RuntimeError, OSError, WebSocketDisconnect):
                    await socket.close()
                break
            await socket.send_text(json.dumps(message))

    sender = asyncio.create_task(send())
    try:
        while True:
            raw = await socket.receive_text()
            try:
                message = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(message, dict):
                continue
            if message.get("type") == "input" and isinstance(message.get("data"), str):
                tab.write(message["data"])
            elif message.get("type") == "resize":
                with contextlib.suppress(TypeError, ValueError):
                    tab.resize(int(message.get("cols")), int(message.get("rows")))
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        tab.detach(listener)
        sender.cancel()
