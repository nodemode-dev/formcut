"""Which process holds the other end of a loopback connection, read from the system's socket table."""

import ipaddress
import os
import socket
import sys
import threading
import time

import httpx
import pytest
import uvicorn
from app import agent_access, extensions, peer_process, seal
from app.main import app

HERE = (ipaddress.ip_address("127.0.0.1"), 50123)
THERE = (ipaddress.ip_address("127.0.0.1"), 8040)


def test_the_process_on_the_other_end_of_a_real_connection_is_this_one():
    server = socket.create_server(("127.0.0.1", 0))
    client = socket.create_connection(server.getsockname())
    accepted, _ = server.accept()
    try:
        assert peer_process.owner(client.getsockname(), server.getsockname()) == os.getpid()
    finally:
        for end in (accepted, client, server):
            end.close()


def test_a_connection_that_is_not_there_has_no_process():
    server = socket.create_server(("127.0.0.1", 0))
    try:
        assert peer_process.owner(("127.0.0.1", 1), server.getsockname()) is None
    finally:
        server.close()


def test_an_end_off_this_computer_or_malformed_has_no_process():
    assert peer_process.owner(("192.0.2.4", 5000), ("127.0.0.1", 8040)) is None
    assert peer_process.owner(("testclient", 50000), ("127.0.0.1", 8040)) is None
    assert peer_process.owner(None, ("127.0.0.1", 8040)) is None
    assert peer_process.owner(("127.0.0.1", 0), ("127.0.0.1", 8040)) is None


def test_lsof_output_gives_the_process_whose_socket_runs_from_this_end():
    text = "p111\nf4\nn127.0.0.1:8040->127.0.0.1:50123\np222\nf9\nn127.0.0.1:50123->127.0.0.1:8040\n"
    assert peer_process.lsof_owner(text, HERE, THERE) == 222
    assert peer_process.lsof_owner(text, (HERE[0], 50124), THERE) is None


def test_netstat_output_gives_the_process_whose_socket_runs_from_this_end():
    text = (
        "Active Connections\n\n  Proto  Local Address          Foreign Address        State           PID\n"
        "  TCP    127.0.0.1:8040         127.0.0.1:50123        ESTABLISHED     111\n"
        "  TCP    127.0.0.1:50123        127.0.0.1:8040         ESTABLISHED     222\n"
        "  TCP    [::1]:50123            [::1]:8040             ESTABLISHED     333\n"
    )
    assert peer_process.netstat_owner(text, HERE, THERE) == 222
    six = (ipaddress.ip_address("::1"), 50123), (ipaddress.ip_address("::1"), 8040)
    assert peer_process.netstat_owner(text, *six) == 333


@pytest.mark.skipif(sys.byteorder != "little", reason="the sample table is written as a little-endian machine writes it")
def test_a_proc_net_tcp_table_gives_the_socket_of_the_connection():
    text = (
        "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
        "   0: 0100007F:1F68 0100007F:C3CB 01 00000000:00000000 00:00000000 00000000  1000        0 7001 1\n"
        "   1: 0100007F:C3CB 0100007F:1F68 01 00000000:00000000 00:00000000 00000000  1000        0 7002 1\n"
        "   2: 0100007F:C3CB 0100007F:1F68 06 00000000:00000000 00:00000000 00000000  1000        0 7003 1\n"
    )
    assert peer_process.proc_inode(text, HERE, THERE) == "7002"


def test_a_real_request_for_a_session_is_offered_one_only_from_its_own_process(monkeypatch, tmp_path):
    """Through a real listener, so the connection's ends come from the server as they do in the app."""
    monkeypatch.setattr(agent_access, "STORE", tmp_path / "agent-access.json")
    monkeypatch.setattr(seal, "available", lambda: False)
    seen = {}

    def window_answer(action, payload, seconds):
        seen.update(payload)
        return {"result": "deny"}

    monkeypatch.setattr(extensions, "ask_window", window_answer)
    listener = socket.create_server(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="off"))
    running = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    running.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        url = f"http://127.0.0.1:{listener.getsockname()[1]}/api/agent-access/request"
        body = {"tool": "formcut_render", "agent": "test", "session": True}
        with httpx.Client(headers={"x-formcut-local": "1"}, timeout=10) as client:
            client.post(url, json={**body, "pid": os.getpid()})
            assert "session" in seen["offers"]
            client.post(url, json={**body, "pid": os.getppid()})
            assert "session" not in seen["offers"]
    finally:
        server.should_exit = True
        running.join(10)
        listener.close()


@pytest.mark.skipif(sys.platform == "win32" or sys.byteorder != "little", reason="a stand-in /proc needs symbolic links")
def test_the_proc_table_and_a_process_folder_give_the_owner(monkeypatch, tmp_path):
    (tmp_path / "net").mkdir()
    (tmp_path / "net" / "tcp").write_text(
        "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
        "   1: 0100007F:C3CB 0100007F:1F68 01 00000000:00000000 00:00000000 00000000  1000        0 7002 1\n"
    )
    for pid, inode in (("41", "7001"), ("42", "7002")):
        (tmp_path / pid / "fd").mkdir(parents=True)
        os.symlink(f"socket:[{inode}]", tmp_path / pid / "fd" / "3")
    monkeypatch.setattr(peer_process, "PROC", str(tmp_path))
    monkeypatch.setattr(peer_process.sys, "platform", "linux")
    assert peer_process.owner(("127.0.0.1", 50123), ("127.0.0.1", 8040)) == 42
    assert peer_process.owner(("127.0.0.1", 50124), ("127.0.0.1", 8040)) is None
