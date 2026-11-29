"""How long an outside agent's pass lasts.

A pass lasts fifteen minutes, and past that while a job started with it is still
queued or running. An agent that keeps one pass for its connection may be
allowed for the session: that pass has no fifteen-minute limit and ends when
the agent ends it, when its process is gone, or when the person chooses Blocked.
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


def writes(client, value):
    return client.post("/api/rpc", headers={**LOCAL, agent_access.PASS_HEADER: value}, json=RPC).status_code == 200


def test_a_pass_ends_after_fifteen_minutes_with_no_job(bare, keychain, clock, monkeypatch):
    answered(monkeypatch, "once")
    given = ask(bare).json()["pass"]
    assert writes(bare, given)
    clock["t"] += agent_access.PASS_LIFE + 1
    assert not writes(bare, given)


def test_a_job_started_with_a_pass_keeps_it_until_the_job_ends(bare, keychain, clock, monkeypatch):
    answered(monkeypatch, "once")
    given = ask(bare).json()["pass"]
    started, finish = threading.Event(), threading.Event()

    def long_download(model, report, cancelled):
        started.set()
        finish.wait(10)
        return {}

    monkeypatch.setattr(model_manager, "download", long_download)
    job = bare.post("/api/models/krea-2/filter", headers={**LOCAL, agent_access.PASS_HEADER: given}).json()["job_id"]
    assert started.wait(5)
    clock["t"] += agent_access.PASS_LIFE * 3
    assert writes(bare, given)
    finish.set()
    for _ in range(100):
        if bare.get(f"/api/jobs/{job}").json()["status"] == "done":
            break
        time.sleep(0.05)
    time.sleep(0.1)
    assert not writes(bare, given)


def test_a_job_started_after_fifteen_minutes_does_not_keep_the_pass_longer(bare, keychain, clock, monkeypatch):
    answered(monkeypatch, "once")
    given = ask(bare).json()["pass"]
    carried = agent_access.ADMITTED.set(given)
    try:
        agent_access.hold("first")
        clock["t"] += agent_access.PASS_LIFE + 1
        agent_access.hold("second")
    finally:
        agent_access.ADMITTED.reset(carried)
    assert agent_access.pass_valid(given)
    agent_access.job_ended("first")
    assert not agent_access.pass_valid(given)
    agent_access.job_ended("second")


def test_an_agent_process_id_out_of_range_is_refused_and_later_passes_still_come(bare, keychain, monkeypatch):
    answered(monkeypatch, "session")
    assert ask(bare, session=True, pid=2**40).status_code == 422
    answered(monkeypatch, "once")
    assert writes(bare, ask(bare).json()["pass"])


def test_a_session_pass_whose_process_cannot_be_checked_counts_as_ended(bare, keychain, monkeypatch):
    answered(monkeypatch, "session")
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
    assert not agent_access.pass_valid(given)
    finish.set()


def test_allow_for_this_session_is_offered_only_to_an_agent_that_keeps_its_pass(bare, keychain, monkeypatch):
    seen = answered(monkeypatch, "deny")
    ask(bare)
    assert "session" not in seen["offers"]
    ask(bare, session=True, pid=os.getpid())
    assert seen["offers"] == ["deny", "once", "session", "always"]


def test_a_session_pass_outlasts_fifteen_minutes_and_ends_when_asked(bare, keychain, clock, monkeypatch):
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


def test_a_session_pass_ends_when_its_agent_process_is_gone(bare, keychain, monkeypatch):
    answered(monkeypatch, "session")
    gone = {"pid": 0}
    monkeypatch.setattr(agent_access.startup, "alive", lambda pid: pid != gone["pid"])
    given = ask(bare, session=True, pid=424242).json()["pass"]
    assert writes(bare, given)
    gone["pid"] = 424242
    assert not writes(bare, given)


def test_blocked_ends_every_pass_at_once(bare, window, keychain, monkeypatch):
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
