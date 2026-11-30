"""Which local process holds the other end of a loopback TCP connection.

The engine asks this of a request that says which process it comes from, so a
pass given for a process's session is tied to the process that asked, not to
any id the request names. The answer comes from the system's own socket table:
/proc on Linux, lsof on macOS, netstat on Windows. Anything that cannot be read
answers None, and a caller treats None as no process.
"""

from __future__ import annotations

import ipaddress
import os
import subprocess
import sys

PROC = "/proc"
WAIT = 5.0
NO_WINDOW = 0x08000000
ESTABLISHED = "01"


def _address(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        found = ipaddress.ip_address(host.strip("[]").split("%")[0])
    except (ValueError, AttributeError):
        return None
    mapped = getattr(found, "ipv4_mapped", None)
    return mapped or found


def _end(value) -> tuple | None:
    """(address, port) of one end, from an ASGI scope's client or server pair."""
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        return None
    host, port = value
    found = _address(host) if isinstance(host, str) else None
    if found is None or not isinstance(port, int) or not 0 < port < 65536:
        return None
    return (found, port)


def _run(command: list[str]) -> str:
    try:
        done = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=WAIT,
            check=False,
            creationflags=NO_WINDOW if sys.platform == "win32" else 0,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.decode("utf-8", "replace")


def _split(text: str) -> tuple | None:
    """'127.0.0.1:5000' or '[::1]:5000' as (address, port)."""
    host, _, port = text.strip().rpartition(":")
    return _end((host, int(port))) if port.isdigit() else None


def lsof_owner(text: str, near: tuple, far: tuple) -> int | None:
    """The pid in lsof -Fpn output whose socket runs from near to far."""
    pid = None
    for line in text.splitlines():
        if line.startswith("p") and line[1:].isdigit():
            pid = int(line[1:])
        elif line.startswith("n") and "->" in line:
            here, _, there = line[1:].partition("->")
            if pid is not None and _split(here) == near and _split(there) == far:
                return pid
    return None


def netstat_owner(text: str, near: tuple, far: tuple) -> int | None:
    """The pid in netstat -ano output whose TCP socket runs from near to far."""
    for line in text.splitlines():
        parts = line.split()
        tcp = len(parts) >= 4 and parts[0].upper() == "TCP" and parts[-1].isdigit()
        if tcp and _split(parts[1]) == near and _split(parts[2]) == far:
            return int(parts[-1])
    return None


def _proc_address(text: str) -> tuple | None:
    """A /proc/net/tcp address: the address as 32-bit words in host order, then the port, both in hex."""
    raw, _, port = text.partition(":")
    try:
        words = bytes.fromhex(raw)
        packed = b"".join(words[i : i + 4][::-1] for i in range(0, len(words), 4)) if sys.byteorder == "little" else words
        return _end((str(ipaddress.ip_address(packed)), int(port, 16)))
    except ValueError:
        return None


def proc_inode(text: str, near: tuple, far: tuple) -> str | None:
    """The socket inode in a /proc/net/tcp table for the connection from near to far."""
    for line in text.splitlines()[1:]:
        parts = line.split()
        if len(parts) > 9 and parts[3] == ESTABLISHED and _proc_address(parts[1]) == near and _proc_address(parts[2]) == far:
            return parts[9]
    return None


def _proc_owner(near: tuple, far: tuple) -> int | None:
    inode = None
    for table in ("tcp", "tcp6"):
        try:
            with open(os.path.join(PROC, "net", table)) as source:
                inode = proc_inode(source.read(), near, far)
        except OSError:
            continue
        if inode:
            break
    if not inode:
        return None
    wanted = f"socket:[{inode}]"
    for name in os.listdir(PROC):
        if not name.isdigit():
            continue
        folder = os.path.join(PROC, name, "fd")
        try:
            if any(os.readlink(os.path.join(folder, fd)) == wanted for fd in os.listdir(folder)):
                return int(name)
        except OSError:
            continue
    return None


def owner(client, server) -> int | None:
    """The pid of the process whose socket runs from client to server, both ends on this computer, or None."""
    near, far = _end(client), _end(server)
    if near is None or far is None or not near[0].is_loopback or not far[0].is_loopback:
        return None
    if sys.platform == "win32":
        return netstat_owner(_run(["netstat", "-ano", "-p", "TCP"]) + _run(["netstat", "-ano", "-p", "TCPv6"]), near, far)
    if os.path.isdir(os.path.join(PROC, "net")):
        return _proc_owner(near, far)
    host = f"[{near[0]}]" if near[0].version == 6 else str(near[0])
    return lsof_owner(_run(["lsof", "-nP", "-a", f"-iTCP@{host}:{near[1]}", "-sTCP:ESTABLISHED", "-Fpn"]), near, far)
