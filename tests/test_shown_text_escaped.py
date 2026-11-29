"""Text that reaches the window from a saved file or another program is escaped before it is shown as markup."""

import os
import re

UI = os.path.join(os.path.dirname(__file__), "..", "frontend", "src", "ui")


def _read(name):
    with open(os.path.join(UI, name), encoding="utf-8") as handle:
        return handle.read()


def _markup_lines(source, marker):
    return [line for line in source.splitlines() if "innerHTML" in line and marker in line]


def test_the_restore_bar_escapes_the_recovered_project_title():
    source = _read("start-screen.ts")
    lines = _markup_lines(source, "newest.title")
    assert lines, "the restore bar line moved; update this test"
    for line in lines:
        assert not re.search(r"\$\{\s*newest\.title", line), line
        assert "escapeHtml(String(newest.title" in line, line


def test_connections_escape_session_names_agents_and_job_kinds():
    source = _read("settings-popout.ts")
    assert 'import { escapeHtml } from "./safe-text";' in source
    for field in ("session.name", "session.agent", "last", "job.kind"):
        lines = [line for line in source.splitlines() if "innerHTML" in line and re.search(rf"\b{re.escape(field)}\b", line)]
        assert lines, field
        for line in lines:
            assert not re.search(rf"\$\{{\s*{re.escape(field)}\s*\}}", line), (field, line)
            assert f"escapeHtml(String({field}))" in line, (field, line)
