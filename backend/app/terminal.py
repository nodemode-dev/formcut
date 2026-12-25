"""The embedded terminal: a real shell inside the editor.

A WebSocket at /api/terminal/ws opens the person's shell on a pseudo-terminal
(the POSIX pty; on Windows a plain pipe-driven cmd.exe, which has no resize
and no colours but does run claude and codex) and relays bytes both ways.
The shell starts with FORMCUT_URL, FORMCUT_MCP_COMMAND and FORMCUT_MCP_ARGS
in its environment, so an agent started in it can be pointed at this
engine's MCP server without leaving the app, and the same LocalOnly rule that
guards every route guards this one: the socket accepts only a loopback origin.
One shell per socket; closing the pane ends the shell.
"""

import asyncio
import contextlib
import json
import os
import queue
import shlex
import signal
import struct
import sys
import threading

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect

from . import agent_access, agent_lookup
from .agent_connect import server_command

router = APIRouter(prefix="/api/terminal", tags=["terminal"])
POSIX = os.name == "posix"
DOCK_CONTRACT = "2.0.1"


def _environment(tab: str = "") -> dict:
    command, args = server_command()
    env = dict(os.environ)
    env["FORMCUT_URL"] = os.environ.get("FORMCUT_URL", "http://127.0.0.1:8040")
    env["FORMCUT_MCP_COMMAND"] = command
    env["FORMCUT_MCP_ARGS"] = " ".join(shlex.quote(a) for a in args)
    env["FORMCUT_MCP"] = " ".join(shlex.quote(a) for a in [command, *args])
    env.pop(agent_access.TAB_ENV, None)
    if tab:
        env[agent_access.TAB_ENV] = tab
    env.setdefault("TERM", "xterm-256color")
    env["COLORTERM"] = "truecolor"
    if getattr(sys, "frozen", False):
        for key in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
            original = env.get(key + "_ORIG")
            if original is None:
                env.pop(key, None)
            else:
                env[key] = original
    return env


def _shell() -> list[str]:
    if POSIX:
        shell = os.environ.get("SHELL") or "/bin/bash"
        return [shell, "-l"] if os.path.basename(shell) in ("bash", "zsh") else [shell]
    named = os.environ.get("COMSPEC", "").strip().strip('"')
    if named and os.path.isfile(named):
        return [named]
    system = os.path.join(os.environ.get("SYSTEMROOT") or "C:\\Windows", "System32", "cmd.exe")
    return [system if os.path.isfile(system) else "cmd.exe"]


class Session:
    """One shell on one socket."""

    def __init__(self, cols: int, rows: int, tab: str = "", argv: list[str] | None = None, env: dict | None = None, cwd: str | None = None):
        argv = argv or _shell()
        env = agent_lookup.shell_env(_environment(tab)) if env is None else env
        cwd = cwd or os.path.expanduser("~")
        self.cols, self.rows = max(20, min(400, cols)), max(5, min(200, rows))
        self.pid = None
        self.fd = None
        self.process = None
        if POSIX:
            import pty

            pid, fd = pty.fork()
            if pid == 0:
                os.chdir(cwd)
                os.execvpe(argv[0], argv, env)  # noqa: S606 the shell is the feature
            self.pid, self.fd = pid, fd
            self.resize(self.cols, self.rows)
        else:
            import subprocess

            self.process = subprocess.Popen(
                argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=env,
                cwd=cwd,
            )
        self.inbox: queue.SimpleQueue = queue.SimpleQueue()
        self.closed = False
        threading.Thread(target=self._feed, daemon=True).start()

    def resize(self, cols: int, rows: int) -> None:
        self.cols, self.rows = max(20, min(400, cols)), max(5, min(200, rows))
        if POSIX and self.fd is not None:
            import fcntl
            import termios

            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", self.rows, self.cols, 0, 0))

    def write(self, data: bytes) -> None:
        if not self.closed:
            self.inbox.put(data)

    def _feed(self) -> None:
        while (data := self.inbox.get()) is not None:
            with contextlib.suppress(OSError, ValueError):
                if POSIX and self.fd is not None:
                    view = memoryview(data)
                    while view and not self.closed:
                        view = view[os.write(self.fd, view) :]
                elif self.process and self.process.stdin:
                    self.process.stdin.write(data)
                    self.process.stdin.flush()

    def read(self) -> bytes:
        if POSIX and self.fd is not None:
            return os.read(self.fd, 65536)
        if self.process and self.process.stdout:
            return self.process.stdout.read1(65536) if hasattr(self.process.stdout, "read1") else self.process.stdout.readline()
        return b""

    def close(self) -> None:
        self.closed = True
        self.inbox.put(None)
        if POSIX and self.pid:
            with contextlib.suppress(OSError):
                os.kill(self.pid, signal.SIGHUP)
            with contextlib.suppress(OSError):
                os.close(self.fd)

            def reap(pid: int) -> None:
                with contextlib.suppress(OSError):
                    os.waitpid(pid, 0)

            threading.Thread(target=reap, args=(self.pid,), daemon=True).start()
        elif self.process:
            self.process.kill()


@router.get("/status")
def status(request: Request) -> dict:
    from . import dock_tabs

    if request.scope.get("formcut.remote"):
        raise HTTPException(403, "the terminal is open to the desktop only")

    return {
        "available": True,
        "pty": POSIX,
        "shell": _shell()[0],
        "claude": dock_tabs.located("claude").state == "runs",
        "codex": dock_tabs.located("codex").state == "runs",
        "mcp": _environment()["FORMCUT_MCP"],
        "contract": DOCK_CONTRACT,
    }


@router.websocket("/ws")
async def terminal(socket: WebSocket) -> None:
    if socket.scope.get("formcut.remote"):
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        cols = int(socket.query_params.get("cols", "100"))
        rows = int(socket.query_params.get("rows", "30"))
    except ValueError:
        cols, rows = 100, 30
    tab = agent_access.open_tab()
    try:
        session = Session(cols, rows, tab)
    except OSError:
        agent_access.close_tab(tab)
        raise
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()
    stop = threading.Event()

    def pump() -> None:
        while not stop.is_set():
            try:
                data = session.read()
            except OSError:
                break
            if not data:
                break
            loop.call_soon_threadsafe(queue.put_nowait, data)
        loop.call_soon_threadsafe(queue.put_nowait, None)

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()

    async def send() -> None:
        while True:
            data = await queue.get()
            if data is None:
                with contextlib.suppress(RuntimeError, OSError, WebSocketDisconnect):
                    await socket.close()
                break
            await socket.send_text(data.decode("utf-8", errors="replace"))

    sender = asyncio.create_task(send())
    try:
        while True:
            message = await socket.receive_text()
            if message.startswith("{"):
                try:
                    control = json.loads(message)
                except ValueError:
                    control = {}
                if isinstance(control.get("resize"), list) and len(control["resize"]) == 2:
                    session.resize(int(control["resize"][0]), int(control["resize"][1]))
                    continue
            try:
                session.write(message.encode("utf-8"))
            except OSError:
                break
    except WebSocketDisconnect:
        pass
    finally:
        stop.set()
        agent_access.close_tab(tab)
        session.close()
        sender.cancel()
        if sys.platform != "win32":
            reader.join(timeout=1)
