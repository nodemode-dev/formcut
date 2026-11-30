"""How long an outside agent's pass lasts.

A pass lasts fifteen minutes. Past that, a job started with it keeps it for that
job's status and cancel only, while the job is queued or running and six hours
at most. An agent that keeps one pass for its connection, and is the process at
the other end of the request's connection, may be allowed for the session: that
pass has no fifteen-minute limit and ends when the agent ends it, when its
process (the same id and start time) is gone, or when the person chooses Blocked.
"""

import os
import sys
import threading
import time
import types

import pytest
from app import agent_access, agent_mcp, model_manager, seal
from app.main import app
from conftest import bare as as_any_program
from conftest import window_headers
from fastapi.testclient import TestClient

OWN = "http://127.0.0.1:8123"
LOCAL = {"x-formcut-local": "1"}
RPC = {"jsonrpc": "2.0", "id": 1, "method": "project.list"}


@pytest.fixture(scope="module")
def bare():
    return as_any_program(TestClient(app, base_url=OWN))


@pytest.fixture(scope="module")
def window():
    return TestClient(app, base_url=OWN, headers=window_headers())


@pytest.fixture
def keychain(monkeypatch):
    store: dict = {}
    fake = types.SimpleNamespace(get_password=lambda s, a: store.get((s, a)), set_password=lambda s, a, v: store.__setitem__((s, a), v))
    monkeypatch.setitem(sys.modules, "keyring", fake)
    seal.reset()
    agent_access.STORE.unlink(missing_ok=True)
    yield store
    agent_access.STORE.unlink(missing_ok=True)
    seal.reset()


@pytest.fixture
def clock(monkeypatch):
    """agent_access's monotonic clock, moved on by hand."""
    now = {"t": time.monotonic()}
    monkeypatch.setattr(agent_access.time, "monotonic", lambda: now["t"])
    return now


def answered(monkeypatch, answer):
    from app import extensions

    seen = {}

    def window_answer(action, payload, seconds):
        seen.update(payload)
        return {"result": answer}

    monkeypatch.setattr(extensions, "ask_window", window_answer)
    return seen


def ask(client, **body):
    return client.post("/api/agent-access/request", headers=LOCAL, json={"tool": "formcut_render", "agent": "test", **body})


def call(client, value, method, **params):
    return client.post("/api/rpc", headers={**LOCAL, agent_access.PASS_HEADER: value}, json={**RPC, "method": method, "params": params})


def writes(client, value):
    sent = call(client, value, "project.list")
    return sent.status_code == 200 and "error" not in sent.json()


@pytest.fixture
def agent(monkeypatch):
    """The asking process as the engine sees it: who owns the request's connection, and each process's start time."""
    seen = {"peer": os.getpid(), "born": {}, "gone": set()}
    monkeypatch.setattr(agent_access.peer_process, "owner", lambda client, server: seen["peer"])
    monkeypatch.setattr(agent_access.startup, "created", lambda pid: seen["born"].get(pid, 1000.0))
    monkeypatch.setattr(agent_access.startup, "alive", lambda pid: pid not in seen["gone"])
    return seen


def test_a_pass_ends_after_fifteen_minutes_with_no_job(bare, keychain, clock, monkeypatch):
    answered(monkeypatch, "once")
    given = ask(bare).json()["pass"]
    assert writes(bare, given)
    clock["t"] += agent_access.PASS_LIFE + 1
    assert not writes(bare, given)


def started_job(bare, given, monkeypatch):
    """A download started on the pass given, still running until the returned event is set."""
    started, finish = threading.Event(), threading.Event()

    def long_download(model, report, cancelled):
        started.set()
        finish.wait(10)
        return {}

    monkeypatch.setattr(model_manager, "download", long_download)
    job = bare.post("/api/models/krea-2/filter", headers={**LOCAL, agent_access.PASS_HEADER: given}).json()["job_id"]
    assert started.wait(5)
    return job, finish


def settled(bare, job):
    for _ in range(100):
        if bare.get(f"/api/jobs/{job}").json()["status"] in ("done", "cancelled"):
            break
        time.sleep(0.05)
    time.sleep(0.1)


def holding(value, job_id):
    carried = agent_access.ADMITTED.set(value)
    try:
        return agent_access.hold(job_id)
    finally:
        agent_access.ADMITTED.reset(carried)


def test_a_job_started_with_a_pass_keeps_it_for_that_job_until_the_job_ends(bare, keychain, clock, monkeypatch):
    answered(monkeypatch, "once")
    given = ask(bare).json()["pass"]
    job, finish = started_job(bare, given, monkeypatch)
    clock["t"] += agent_access.PASS_LIFE * 3
    status = call(bare, given, "job.status", id=job).json()
    assert status["result"]["id"] == job
    finish.set()
    settled(bare, job)
    assert call(bare, given, "job.status", id=job).status_code == 403


def test_a_pass_kept_by_its_job_reaches_only_that_job(bare, keychain, clock, monkeypatch):
    answered(monkeypatch, "once")
    given = ask(bare).json()["pass"]
    other = ask(bare).json()["pass"]
    job, finish = started_job(bare, given, monkeypatch)
    another, finish_other = started_job(bare, other, monkeypatch)
    clock["t"] += agent_access.PASS_LIFE + 1
    carrying = {**LOCAL, agent_access.PASS_HEADER: given}
    try:
        assert not writes(bare, given)
        assert "error" in call(bare, given, "job.cancel", id=another).json()
        assert bare.delete(f"/api/jobs/{another}", headers=carrying).status_code == 403
        assert bare.post("/api/models/krea-2/filter", headers=carrying).status_code == 403
        assert bare.get("/api/agent-access/pass", headers=carrying).json()["valid"] is False
        assert bare.delete(f"/api/jobs/{job}", headers=carrying).json() == {"cancel_requested": True}
    finally:
        finish.set()
        finish_other.set()
    settled(bare, job)
    settled(bare, another)


def test_a_job_kept_pass_does_not_narrow_the_reads_any_program_may_make(bare, keychain, clock, monkeypatch):
    answered(monkeypatch, "once")
    given = ask(bare).json()["pass"]
    job, finish = started_job(bare, given, monkeypatch)
    clock["t"] += agent_access.PASS_LIFE + 1
    try:
        read = bare.post("/api/rpc/read", headers={**LOCAL, agent_access.PASS_HEADER: given}, json=RPC).json()
        assert "result" in read
    finally:
        finish.set()
    settled(bare, job)


def test_a_job_kept_pass_can_cancel_its_job_over_json_rpc(bare, keychain, clock, monkeypatch):
    answered(monkeypatch, "once")
    given = ask(bare).json()["pass"]
    job, finish = started_job(bare, given, monkeypatch)
    clock["t"] += agent_access.PASS_LIFE + 1
    try:
        assert call(bare, given, "job.cancel", job_id=job).json()["result"] == {"cancel_requested": True}
    finally:
        finish.set()
    settled(bare, job)


def test_a_job_started_after_fifteen_minutes_does_not_keep_the_pass_longer(bare, keychain, clock, monkeypatch):
    answered(monkeypatch, "once")
    given = ask(bare).json()["pass"]
    assert holding(given, "first") == given
    clock["t"] += agent_access.PASS_LIFE + 1
    assert holding(given, "second") == ""
    assert agent_access.job_scope(given) == frozenset({"first"})
    agent_access.job_ended("first", given)
    assert agent_access.reach(given) is None


def test_a_job_keeps_its_pass_six_hours_at_most(bare, keychain, clock, monkeypatch):
    answered(monkeypatch, "once")
    given = ask(bare).json()["pass"]
    holding(given, "long")
    clock["t"] += agent_access.PASS_MOST - 1
    assert agent_access.job_scope(given) == frozenset({"long"})
    clock["t"] += 2
    assert agent_access.reach(given) is None
    agent_access.job_ended("long", given)


def test_a_hold_belongs_to_its_job_and_its_pass_together(bare, keychain, clock, monkeypatch):
    answered(monkeypatch, "once")
    first, second = ask(bare).json()["pass"], ask(bare).json()["pass"]
    holding(first, "same")
    holding(second, "same")
    clock["t"] += agent_access.PASS_LIFE + 1
    agent_access.job_ended("same", first)
    assert agent_access.reach(first) is None
    assert agent_access.job_scope(second) == frozenset({"same"})
    agent_access.job_ended("same", second)
    assert agent_access.reach(second) is None


def test_a_request_let_in_for_its_jobs_stays_limited_to_them_when_they_end_meanwhile(bare, keychain, monkeypatch):
    """The answer that lets a request in is the one that limits it, even when its jobs end in between."""
    answers = iter([frozenset({"ending"}), frozenset({"ending"})])
    monkeypatch.setattr(agent_access, "reach", lambda value: next(answers, None))
    sent = call(bare, "a pass kept by a job", "project.list").json()
    assert sent["error"]["code"] == -32601


def test_a_pass_is_read_once_per_request(bare, keychain, monkeypatch):
    """One read of the pass both lets the request in and sets what it may reach."""
    read = []
    monkeypatch.setattr(agent_access, "reach", lambda value: read.append(value) or frozenset({"kept"}))
    assert call(bare, "a pass kept by a job", "job.status", id="other").json()["error"]["code"] == -32601
    assert read == ["a pass kept by a job"]


def test_the_key_check_answers_the_jobs_a_request_is_let_in_for(monkeypatch):
    from app import security

    monkeypatch.setattr(agent_access, "reach", lambda value: frozenset({"kept"}))
    scope = {"type": "http", "method": "POST", "path": "/api/rpc"}
    headers = {agent_access.PASS_HEADER: "a pass kept by a job"}
    assert security._without_key(scope, headers, False) == (True, frozenset({"kept"}))
    monkeypatch.setattr(agent_access, "reach", lambda value: agent_access.ALL)
    assert security._without_key(scope, headers, False) == (True, None)
    monkeypatch.setattr(agent_access, "reach", lambda value: None)
    assert security._without_key(scope, headers, False) == (False, None)


def test_a_request_let_in_for_jobs_with_no_job_list_reaches_nothing(bare, keychain, monkeypatch):
    """Let in on the job route, a request is limited even when no job list came with it: to no job at all."""
    from app import security

    monkeypatch.setattr(agent_access, "reach", lambda value: None)
    monkeypatch.setattr(security, "_job_call", lambda scope, jobs: True)
    sent = call(bare, "a pass kept by a job", "project.list").json()
    assert sent["error"]["code"] == -32601


def test_a_pass_ends_by_the_wall_clock_when_the_computer_slept(keychain, clock, monkeypatch):
    """The steady clock stands still while the computer sleeps; the time on the wall still ends a pass."""
    once, kept = agent_access._grant(), agent_access._grant()
    holding(kept, "asleep")
    awake = time.time()
    monkeypatch.setattr(agent_access.time, "time", lambda: awake + agent_access.PASS_LIFE + 1)
    assert not agent_access.pass_valid(once)
    assert agent_access.job_scope(kept) == frozenset({"asleep"})
    monkeypatch.setattr(agent_access.time, "time", lambda: awake + agent_access.PASS_MOST + 1)
    assert agent_access.reach(kept) is None
    agent_access.job_ended("asleep", kept)


def test_an_agent_process_id_out_of_range_is_refused_and_later_passes_still_come(bare, keychain, agent, monkeypatch):
    answered(monkeypatch, "session")
    assert ask(bare, session=True, pid=2**40).status_code == 422
    answered(monkeypatch, "once")
    assert writes(bare, ask(bare).json()["pass"])


def test_a_session_pass_whose_process_cannot_be_checked_counts_as_ended(bare, keychain, agent, monkeypatch):
    answered(monkeypatch, "session")
    agent["peer"] = 424242
    given = ask(bare, session=True, pid=424242).json()["pass"]

    def unreadable(pid):
        raise OverflowError("pid out of range")

    monkeypatch.setattr(agent_access.startup, "alive", unreadable)
    assert not writes(bare, given)
    answered(monkeypatch, "once")
    assert writes(bare, ask(bare).json()["pass"])


def test_a_job_started_by_the_window_holds_no_pass(window, keychain, clock, monkeypatch):
    answered(monkeypatch, "once")
    given = ask(window).json()["pass"]
    finish = threading.Event()
    monkeypatch.setattr(model_manager, "download", lambda model, report, cancelled: (finish.wait(10), {})[1])
    window.post("/api/models/krea-2/filter")
    clock["t"] += agent_access.PASS_LIFE + 1
    assert agent_access.reach(given) is None
    finish.set()


def test_allow_for_this_session_is_offered_only_to_an_agent_that_keeps_its_pass(bare, keychain, agent, monkeypatch):
    seen = answered(monkeypatch, "deny")
    ask(bare)
    assert "session" not in seen["offers"]
    ask(bare, session=True, pid=os.getpid())
    assert seen["offers"] == ["deny", "once", "session", "always"]


def test_a_session_is_offered_only_to_the_process_on_the_other_end_of_the_connection(bare, keychain, agent, monkeypatch):
    seen = answered(monkeypatch, "deny")
    agent["peer"] = os.getpid() + 1
    ask(bare, session=True, pid=os.getpid())
    assert "session" not in seen["offers"]
    agent["peer"] = None
    ask(bare, session=True, pid=os.getpid())
    assert "session" not in seen["offers"]
    answered(monkeypatch, "session")
    assert ask(bare, session=True, pid=os.getpid()).status_code == 403


def test_a_session_is_not_offered_when_the_process_start_time_is_unknown(bare, keychain, agent, monkeypatch):
    seen = answered(monkeypatch, "deny")
    agent["born"][os.getpid()] = 0.0
    ask(bare, session=True, pid=os.getpid())
    assert "session" not in seen["offers"]


def test_a_session_pass_outlasts_fifteen_minutes_and_ends_when_asked(bare, keychain, agent, clock, monkeypatch):
    answered(monkeypatch, "session")
    told = ask(bare, session=True, pid=os.getpid()).json()
    assert told["session"] is True and told["seconds"] is None
    clock["t"] += agent_access.PASS_LIFE * 10
    carrying = {**LOCAL, agent_access.PASS_HEADER: told["pass"]}
    assert writes(bare, told["pass"])
    assert bare.get("/api/agent-access/pass", headers=carrying).json() == {"valid": True, "session": True}
    bare.delete("/api/agent-access/pass", headers=carrying)
    assert not writes(bare, told["pass"])
    assert bare.get("/api/agent-access/pass", headers=carrying).json() == {"valid": False, "session": False}


def test_a_session_answer_to_an_agent_that_did_not_ask_for_one_gives_nothing(bare, keychain, monkeypatch):
    answered(monkeypatch, "session")
    assert ask(bare).status_code == 403


def test_a_session_pass_ends_when_its_agent_process_is_gone(bare, keychain, agent, monkeypatch):
    answered(monkeypatch, "session")
    agent["peer"] = 424242
    given = ask(bare, session=True, pid=424242).json()["pass"]
    assert writes(bare, given)
    agent["gone"].add(424242)
    assert not writes(bare, given)


def test_a_session_pass_ends_when_its_process_id_is_taken_by_a_new_process(bare, keychain, agent, monkeypatch):
    answered(monkeypatch, "session")
    agent["peer"] = 424242
    agent["born"][424242] = 1000.0
    given = ask(bare, session=True, pid=424242).json()["pass"]
    assert writes(bare, given)
    agent["born"][424242] = 5000.0
    assert not writes(bare, given)


def test_a_session_pass_with_no_process_id_is_not_live(keychain):
    value = "session-with-no-process"
    agent_access._passes[value] = {"at": time.monotonic(), "session": True, "pid": None}
    try:
        assert not agent_access.pass_valid(value)
    finally:
        agent_access.release(value)


def test_blocked_ends_every_pass_at_once(bare, window, keychain, agent, monkeypatch):
    answered(monkeypatch, "session")
    kept = ask(bare, session=True, pid=os.getpid()).json()["pass"]
    answered(monkeypatch, "once")
    once = ask(bare).json()["pass"]
    assert window.put("/api/agent-access", json={"choice": "blocked"}).status_code == 200
    assert not writes(bare, kept) and not writes(bare, once)


def test_the_mcp_server_keeps_a_session_pass_across_tool_calls_and_ends_it_on_exit(monkeypatch):
    asked, ended = [], []
    given = "kept-pass"
    monkeypatch.setattr(agent_mcp, "_kept", {})

    def engine_ask(tool):
        asked.append(tool)
        agent_mcp._kept.update(dict.fromkeys(["pass"], given))
        return True, given

    monkeypatch.setattr(agent_mcp, "_ask", engine_ask)
    monkeypatch.setattr(agent_mcp, "_end", ended.append)
    good = {"yes": True}
    monkeypatch.setattr(agent_mcp, "_session_pass", lambda: agent_mcp._kept.get("pass", "") if good["yes"] else "")
    sent = []

    def engine_rpc(method, params=None, identify=True, timeout=agent_mcp.TIMEOUT):
        ok, why = agent_mcp._need_pass()
        sent.append(agent_mcp._pass.get().get("x-formcut-agent-pass"))
        return (True, {"job_id": "j"}) if ok else (False, why)

    monkeypatch.setattr(agent_mcp, "_rpc", engine_rpc)
    agent_mcp.formcut_cancel_render(job_id="a")
    agent_mcp.formcut_cancel_render(job_id="b")
    assert asked == ["formcut_cancel_render"] and sent == ["kept-pass", "kept-pass"] and ended == []
    agent_mcp.end_session()
    assert ended == ["kept-pass"] and agent_mcp._kept == {}


def test_the_mcp_server_says_it_keeps_its_pass_and_gives_its_process(monkeypatch):
    sent = {}

    class Reply:
        status_code = 200

        def json(self):
            return {"pass": "p", "session": False}

    class Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def post(self, url, json):
            sent.update(json)
            return Reply()

    monkeypatch.setattr(agent_mcp.httpx, "Client", Client)
    monkeypatch.setattr(agent_mcp, "_kept", {})
    assert agent_mcp._ask("formcut_edit") == (True, "p")
    assert sent["session"] is True and sent["pid"] == os.getpid() and agent_mcp._kept == {}
