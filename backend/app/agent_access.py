"""Outside agents: what they may do, and the window's answer when they ask.

An outside agent (the MCP server, the command line, any local program) asks
POST /api/agent-access/request before a tool that changes something. The
stored choice decides: blocked refuses, allowed gives a pass at once, ask puts
the request in front of the window (Deny, Allow once, Always allow) and waits
up to two minutes, refusing at once when no window is open. A pass is sent as
the x-formcut-agent-pass header on the writes of that one tool call; it never
opens a terminal, answers a prompt or changes the choice, which take the
window key. The Agent terminal's shell carries its own tab token in its
environment; a request with a live tab token gets a pass without a question,
except under blocked, which refuses every agent, formcut's own tabs included.

A pass lasts fifteen minutes, and longer while a job started with it (a
render, a transcription) is still queued or running: it ends with the last
such job. An agent that says it keeps one pass for its whole connection
(session: true, with its process id) is also offered Allow for this session;
that pass lasts until the agent ends it, its process is gone or formcut quits,
with no fifteen-minute limit. Choosing Blocked ends every pass at once.

The choice lives in agent-access.json in formcut's data folder, sealed with a
key in the system keychain (seal.py). A choice edited outside the app reads as
ask, and the window says so; without a keychain the engine starts, reports the
seal as unavailable, and a stored allowed is not honoured.
"""

from __future__ import annotations

import contextvars
import hmac
import secrets
import threading
import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from . import seal, startup, window_key
from .durable import read_json, write_json
from .paths import DATA_DIR

router = APIRouter(prefix="/api/agent-access", tags=["agent-access"])

STORE = DATA_DIR / "agent-access.json"
CHOICES = ("ask", "allowed", "blocked")
PASS_HEADER = "x-formcut-agent-pass"  # noqa: S105 - the header's name, not a password
TAB_HEADER = "x-formcut-agent-tab"
TAB_ENV = "FORMCUT_AGENT_TAB"
PASS_LIFE = 900.0
ASK_SECONDS = 120.0
PID_MOST = 2**31 - 1  # the largest process id a POSIX or Windows system hands out
BROKEN = "Outside agent access was changed outside formcut, so it is back to Ask."
NO_WINDOW = (
    "formcut asks before an outside agent changes anything, and no formcut window is open: open formcut, or choose Allowed in Settings"
)
_lock = threading.Lock()
_passes: dict[str, dict] = {}
_jobs: dict[str, str] = {}
ADMITTED: contextvars.ContextVar[str] = contextvars.ContextVar("agent_pass_admitted", default="")
_tabs: set[str] = set()
EVENTS_KEPT = 200
_news = threading.Condition()
_events: list[dict] = []
_seq = {"last": 0}


def _withdraw(rid: str, reason: str) -> None:
    """Every window learns that a question is over: answered, expired, or never shown."""
    with _news:
        _seq["last"] += 1
        _events.append({"seq": _seq["last"], "type": "withdrawn", "id": rid, "reason": reason, "at": int(time.time() * 1000)})
        del _events[:-EVENTS_KEPT]
        _news.notify_all()


def _consent(tool: str, agent: str, client: str, notice: str, session: bool = False) -> dict:
    """The question as the window gets it; tool, agent and notice are what the page has always read."""
    return {
        "tool": tool,
        "agent": agent,
        "notice": notice,
        "client": client,
        "what": f"run {tool}",
        "offers": ["deny", "once", *(["session"] if session else []), *(["always"] if seal.available() else [])],
        "always": "all",
        "expires": int((time.time() + ASK_SECONDS) * 1000),
        "escape": "deny",
        "notes": [notice] if notice else [],
    }


def _stored() -> dict:
    data = read_json(STORE, {})
    return data if isinstance(data, dict) else {}


def state() -> dict:
    """The choice as it stands, with the seal's verdict."""
    stored = _stored()
    values = {"outsideAgents": stored.get("outsideAgents") if stored.get("outsideAgents") in CHOICES else "ask"}
    if "seal" in stored:
        values["seal"] = stored["seal"]
    found = seal.effective(values)
    choice = found["outsideAgents"]
    if found["seal"] == "unavailable" and choice == "allowed":
        choice = "ask"
    return {
        "choice": choice,
        "stored": values["outsideAgents"],
        "seal": found["seal"],
        "sealBroken": found["sealBroken"],
        "notice": BROKEN if found["sealBroken"] else "",
    }


def _store(choice: str) -> dict:
    signed = seal.sign({"outsideAgents": choice})
    write_json(STORE, signed, private=True)
    if choice == "blocked":
        with _lock:
            _passes.clear()
            _jobs.clear()
    return state()


def _live(value: str, entry: dict, now: float) -> bool:
    """A session pass lives while its agent's process does; any other for PASS_LIFE, or longer while a job holds it."""
    if entry["session"]:
        if entry["pid"] is None:
            return True
        try:
            return startup.alive(entry["pid"])
        except (OSError, OverflowError, ValueError, TypeError):
            return False  # a process that cannot be looked at is treated as gone
    return now - entry["at"] <= PASS_LIFE or value in _jobs.values()


def _grant(session: bool = False, pid: int | None = None) -> str:
    value = secrets.token_urlsafe(24)
    now = time.monotonic()
    with _lock:
        for old in [p for p, entry in _passes.items() if not _live(p, entry, now)]:
            _passes.pop(old, None)
        _passes[value] = {"at": now, "session": session, "pid": pid if session else None}
    return value


def _find(value) -> tuple[str, dict] | None:
    if not isinstance(value, str) or not value:
        return None
    with _lock:
        return next(((k, e) for k, e in _passes.items() if hmac.compare_digest(k.encode(), value.encode())), None)


def pass_valid(value) -> bool:
    found = _find(value)
    if found is None:
        return False
    with _lock:
        return _live(found[0], found[1], time.monotonic())


def session_pass(value) -> bool:
    """Whether value is a live pass given for the asking agent's whole session."""
    found = _find(value)
    return found is not None and found[1]["session"] and pass_valid(value)


def hold(job_id: str) -> None:
    """A job submitted on a request that came in with a pass inside its fifteen minutes keeps that pass alive until
    the job ends. A job started later, while only an earlier job keeps the pass, does not keep it any longer."""
    found = _find(ADMITTED.get())
    if found is None or found[1]["session"]:
        return
    with _lock:
        if time.monotonic() - found[1]["at"] <= PASS_LIFE and found[0] in _passes:
            _jobs[job_id] = found[0]


def job_ended(job_id: str) -> None:
    with _lock:
        _jobs.pop(job_id, None)


def release(value: str) -> None:
    with _lock:
        _passes.pop(value, None)
        for job_id in [j for j, held in _jobs.items() if held == value]:
            _jobs.pop(job_id, None)


def open_tab() -> str:
    """A token for one Agent terminal tab, live until close_tab."""
    value = secrets.token_urlsafe(24)
    with _lock:
        _tabs.add(value)
    return value


def close_tab(value: str) -> None:
    with _lock:
        _tabs.discard(value)


def tab_live(value) -> bool:
    if not isinstance(value, str) or not value:
        return False
    with _lock:
        return any(hmac.compare_digest(t.encode(), value.encode()) for t in _tabs)


def decide(tool: str, agent: str, tab: str | None = None, client: str = "", session: bool = False, pid: int | None = None) -> dict:
    """A pass for one tool call, or for the agent's session when the person says so, or ValueError with the sentence
    to show the agent. session says the agent keeps one pass for its connection and ends it when it disconnects."""
    current = state()
    if current["choice"] == "blocked":
        raise ValueError("Outside agents are blocked in formcut's Settings, so nothing was changed")
    if tab_live(tab) or current["choice"] == "allowed":
        return {"pass": _grant(), "session": False}
    from .extensions import ENDED, WindowAbsentError, ask_window

    ENDED["consent"] = _withdraw

    try:
        answer = ask_window("consent", _consent(tool, agent, client, current["notice"], session), ASK_SECONDS)
    except WindowAbsentError as exc:
        if "did not answer" in str(exc):
            raise ValueError(f"Nobody answered in the formcut window within {ASK_SECONDS:.0f} s, so nothing was changed") from exc
        raise ValueError(NO_WINDOW) from exc
    result = answer.get("result")
    if result == "always" and seal.available():
        _store("allowed")
    if result == "session" and session:
        return {"pass": _grant(session=True, pid=pid), "session": True}
    if result in ("always", "once"):
        return {"pass": _grant(), "session": False}
    raise ValueError("The person said no in the formcut window, so nothing was changed")


class Choice(BaseModel):
    choice: str


class AgentRequest(BaseModel):
    tool: str = ""
    agent: str = ""
    client: str = ""
    session: bool = False
    pid: int | None = Field(default=None, gt=0, le=PID_MOST)


@router.get("")
def read_choice() -> dict:
    return state()


@router.put("")
def set_choice(body: Choice, request: Request) -> dict:
    window_key.require(request)
    if body.choice not in CHOICES:
        raise HTTPException(422, f"choice must be one of {', '.join(CHOICES)}")
    if body.choice == "allowed" and not seal.available():
        raise HTTPException(409, "Allowed cannot be kept without the system keychain; formcut will ask each time")
    return _store(body.choice)


@router.post("/request")
def request_pass(body: AgentRequest, request: Request) -> dict:
    if request.scope.get("formcut.remote"):
        raise HTTPException(403, "Outside agents are served on this computer only")
    try:
        given = decide(
            body.tool[:120] or "a tool",
            body.agent[:120] or "an outside agent",
            request.headers.get(TAB_HEADER),
            body.client[:120],
            body.session,
            body.pid,
        )
    except ValueError as exc:
        raise HTTPException(403, str(exc)) from exc
    return {"pass": given["pass"], "header": PASS_HEADER, "seconds": None if given["session"] else PASS_LIFE, "session": given["session"]}


@router.get("/pass")
def read_pass(request: Request) -> dict:
    """Whether the pass this request carries is still good, and whether it is a session's, so an agent can ask again."""
    if request.scope.get("formcut.remote"):
        raise HTTPException(403, "Outside agents are served on this computer only")
    value = request.headers.get(PASS_HEADER, "")
    return {"valid": pass_valid(value), "session": session_pass(value)}


@router.get("/waiting")
def waiting_requests(request: Request) -> dict:
    if request.scope.get("formcut.remote"):
        raise HTTPException(403, "Outside agents are answered on this computer only")
    from .extensions import waiting

    with _news:
        seq = _seq["last"]
    return {"seq": seq, "requests": waiting("consent")}


@router.get("/events")
def events(request: Request, after: int = -1, wait: float = 25.0) -> dict:
    if request.scope.get("formcut.remote"):
        raise HTTPException(403, "Outside agents are answered on this computer only")
    deadline = time.monotonic() + max(0.0, min(wait, 30.0))
    with _news:
        while after >= 0 and _seq["last"] <= after:
            left = deadline - time.monotonic()
            if left <= 0:
                break
            _news.wait(left)
        return {"seq": _seq["last"], "events": [dict(e) for e in _events if after >= 0 and e["seq"] > after]}


@router.delete("/pass")
def end_pass(request: Request) -> dict:
    value = request.headers.get(PASS_HEADER, "")
    release(value)
    return {"ok": True}
