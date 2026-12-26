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

A pass lasts fifteen minutes, time asleep included. A job started with it
inside those minutes (a render, a transcription) keeps it past them while the
job is queued or running, six hours at most, but then only for that job's
status and cancel: no other write, and no new job. An agent that says it keeps
one pass for its whole connection (session: true, with its process id) is also offered Allow
for this session when that id is the process at the other end of the
request's connection; that pass lasts until the agent ends it, that process
(the same id and start time) is gone or formcut quits, with no fifteen-minute
limit. Choosing Blocked ends every pass at once.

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

from . import peer_process, seal, startup, window_key
from .durable import read_json, write_json
from .paths import DATA_DIR

router = APIRouter(prefix="/api/agent-access", tags=["agent-access"])

STORE = DATA_DIR / "agent-access.json"
CHOICES = ("ask", "allowed", "blocked")
PASS_HEADER = "x-formcut-agent-pass"  # noqa: S105 - the header's name, not a password
TAB_HEADER = "x-formcut-agent-tab"
TAB_ENV = "FORMCUT_AGENT_TAB"
PASS_LIFE = 900.0
PASS_MOST = 6 * 3600.0  # the longest a job keeps a pass for its own status and cancel
ALL = "all"
JOB_METHODS = ("job.status", "job.result", "job.cancel", "sync.status", "sync.cancel")
ASK_SECONDS = 120.0
PID_MOST = 2**31 - 1  # the largest process id a POSIX or Windows system hands out
BROKEN = "Outside agent access was changed outside formcut, so it is back to Ask."
NO_WINDOW = (
    "formcut asks before an outside agent changes anything, and no formcut window is open: open formcut, or choose Allowed in Settings"
)
_lock = threading.Lock()
_passes: dict[str, dict] = {}
# (job id, pass) -> how many submitted jobs with that id hold that pass
_holds: dict[tuple[str, str], int] = {}
ADMITTED: contextvars.ContextVar[str] = contextvars.ContextVar("agent_pass_admitted", default="")
# The jobs a request may reach when only a pass held by those jobs let it in; None when nothing limits it.
JOBS_ONLY: contextvars.ContextVar[frozenset | None] = contextvars.ContextVar("agent_pass_jobs_only", default=None)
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
            _holds.clear()
    return state()


def _process_live(entry: dict) -> bool:
    """A session pass's process is the one that asked: same id and same start time. No id is no process."""
    if entry.get("pid") is None or not entry.get("born"):
        return False
    try:
        return startup.same(entry["pid"], entry["born"])
    except (OSError, OverflowError, ValueError, TypeError):
        return False  # a process that cannot be looked at is treated as gone


def _reach(value: str, entry: dict, now: float):
    """What a pass still covers: ALL writes, only the jobs that hold it (a frozenset of their ids), or None.
    A session pass covers all while its process lives. Any other covers all for PASS_LIFE; after that only the status
    and cancel of the jobs it started, and never past PASS_MOST from when it was given."""
    if entry["session"]:
        return ALL if _process_live(entry) else None
    # The steady clock stops while the computer sleeps, so the clock on the wall counts too: the larger age wins.
    age = max(now - entry["at"], time.time() - entry.get("wall", time.time()))
    if age <= PASS_LIFE:
        return ALL
    with _lock:
        held = frozenset(job for job, kept in _holds if kept == value)
    return held if held and age <= PASS_MOST else None


def _grant(owner: tuple[int, float] | None = None) -> str:
    """A new pass; owner is the (pid, start time) of the process a session pass belongs to."""
    value = secrets.token_urlsafe(24)
    now = time.monotonic()
    with _lock:
        known = list(_passes.items())
    ended = [p for p, entry in known if _reach(p, entry, now) is None]
    with _lock:
        for old in ended:
            _passes.pop(old, None)
        for key in [k for k in _holds if k[1] in ended]:
            _holds.pop(key, None)
        _passes[value] = {
            "at": now,
            "wall": time.time(),
            "session": owner is not None,
            "pid": owner[0] if owner else None,
            "born": owner[1] if owner else 0.0,
        }
    return value


def _find(value) -> tuple[str, dict] | None:
    if not isinstance(value, str) or not value:
        return None
    with _lock:
        return next(((k, e) for k, e in _passes.items() if hmac.compare_digest(k.encode(), value.encode())), None)


def reach(value):
    """ALL when value is a pass good for any write, the ids of the jobs it may still check and cancel, or None."""
    found = _find(value)
    return None if found is None else _reach(found[0], found[1], time.monotonic())


def pass_valid(value) -> bool:
    """Whether value is a pass good for any write."""
    return reach(value) == ALL


def job_scope(value) -> frozenset[str] | None:
    """The job ids a pass past its fifteen minutes still reaches (their status and cancel only), or None."""
    found = reach(value)
    return found if isinstance(found, frozenset) else None


def session_pass(value) -> bool:
    """Whether value is a live pass given for the asking agent's whole session."""
    found = _find(value)
    return found is not None and found[1]["session"] and pass_valid(value)


def hold(job_id: str) -> str:
    """A job submitted on a request that came in with a pass inside its fifteen minutes keeps that pass for the job's
    own status and cancel until the job ends, PASS_MOST at the latest. A pass already past its fifteen minutes cannot
    start a job, so a job never stretches a pass further. Answers the pass held, for job_ended, or ""."""
    found = _find(ADMITTED.get())
    if found is None or found[1]["session"] or _reach(found[0], found[1], time.monotonic()) != ALL:
        return ""
    with _lock:
        if found[0] not in _passes:
            return ""
        key = (job_id, found[0])
        _holds[key] = _holds.get(key, 0) + 1
    return found[0]


def job_ended(job_id: str, held: str) -> None:
    """The job that hold tied to the pass held has ended; other jobs with the same id, or other passes, keep theirs."""
    key = (job_id, held)
    with _lock:
        if _holds.get(key, 0) > 1:
            _holds[key] -= 1
        else:
            _holds.pop(key, None)


def release(value: str) -> None:
    with _lock:
        _passes.pop(value, None)
        for key in [k for k in _holds if k[1] == value]:
            _holds.pop(key, None)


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


def decide(tool: str, agent: str, tab: str | None = None, client: str = "", owner: tuple[int, float] | None = None) -> dict:
    """A pass for one tool call, or for the agent's session when the person says so, or ValueError with the sentence
    to show the agent. owner is the (pid, start time) of the asking process when it keeps one pass for its connection
    and that pid is the one at the other end of the request's socket; only then is a session offered."""
    session = owner is not None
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
        return {"pass": _grant(owner), "session": True}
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


def _session_owner(body: AgentRequest, scope: dict) -> tuple[int, float] | None:
    """(pid, start time) when the request asks for a session and its pid owns the other end of this connection."""
    if not body.session or body.pid is None:
        return None
    if peer_process.owner(scope.get("client"), scope.get("server")) != body.pid:
        return None
    born = startup.created(body.pid)
    return (body.pid, born) if born > 0 else None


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
            _session_owner(body, request.scope),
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
