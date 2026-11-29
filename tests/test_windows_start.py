"""How an agent program installed as a .cmd shim is started on Windows: what the shim points at, run directly, or the
command interpreter with only words it passes on as text."""

import pytest
from app import agent_lookup

NPM_SHIM = r"""@ECHO off
GOTO start
:find_dp0
SET dp0=%~dp0
EXIT /b
:start
SETLOCAL
CALL :find_dp0

IF EXIST "%dp0%\node.exe" (
  SET "_prog=%dp0%\node.exe"
) ELSE (
  SET "_prog=node"
  SET PATHEXT=%PATHEXT:;.JS;=;%
)

endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & "%_prog%"  "%dp0%\node_modules\@anthropic-ai\claude-code\cli.js" %*
"""

ENV = {"COMSPEC": "C:\\Windows\\system32\\cmd.exe", "PATH": ""}


def _npm(tmp_path, node_beside=True):
    script = tmp_path / "node_modules" / "@anthropic-ai" / "claude-code" / "cli.js"
    script.parent.mkdir(parents=True)
    script.write_text("", encoding="utf-8")
    if node_beside:
        (tmp_path / "node.exe").write_bytes(b"")
    shim = tmp_path / "claude.cmd"
    shim.write_text(NPM_SHIM, encoding="utf-8")
    return shim, script


def test_an_npm_shim_runs_node_and_its_script_directly(tmp_path):
    shim, script = _npm(tmp_path)
    prompt = 'fix the "title" & 100% of it!\nthen stop'
    assert agent_lookup.start_argv([shim, prompt], ENV, "win32") == [str(tmp_path / "node.exe"), str(script), prompt]


@pytest.mark.parametrize("name", ["agent.cmd.", "agent.CMD", "agent.bat .", "agent.Bat"])
def test_a_batch_file_name_in_any_case_or_with_a_trailing_dot_is_still_a_batch_file(name):
    assert agent_lookup.start_argv([f"C:\\tools\\{name}", "--version"], ENV, "win32")[:2] == [ENV["COMSPEC"], "/c"]
    with pytest.raises(OSError):
        agent_lookup.start_argv([f"C:\\tools\\{name}", "a&b"], ENV, "win32")


def test_a_shim_that_points_at_a_program_runs_it(tmp_path):
    program = tmp_path / "bin" / "agent.exe"
    program.parent.mkdir()
    program.write_bytes(b"")
    shim = tmp_path / "agent.cmd"
    shim.write_text('@"%~dp0\\bin\\agent.exe" %*\n', encoding="utf-8")
    assert agent_lookup.start_argv([shim, "-p", "a&b"], ENV, "win32") == [str(program), "-p", "a&b"]


def _plain(tmp_path):
    batch = tmp_path / "agent.bat"
    batch.write_text("@echo off\nrem started some other way\n", encoding="utf-8")
    return str(batch)


def test_a_batch_file_it_cannot_follow_goes_through_the_interpreter_with_plain_words(tmp_path):
    batch = _plain(tmp_path)
    words = [batch, "--version", "say hello and wave", "C:\\work\\a file.txt", "--model=x-1", ""]
    assert agent_lookup.start_argv(words, ENV, "win32") == [ENV["COMSPEC"], "/c", *words]


@pytest.mark.parametrize(
    "word",
    [
        "a&b",
        "say hello & wave",
        "(in quotes) ^ <fine>",
        "two words | more",
        "a (b)",
        "wow !",
        "a|b",
        "a>b",
        "a<b",
        "a^b",
        "(a)",
        "50%",
        "%PATH%",
        "two words 50%",
        'say "hi"',
        "hi!",
        "one\ntwo",
        "tab\x1b",
        "nul\x00",
        "del\x7f",
    ],
)
def test_words_the_interpreter_would_read_as_more_than_text_are_refused(tmp_path, word):
    with pytest.raises(OSError) as refused:
        agent_lookup.start_argv([_plain(tmp_path), word], ENV, "win32")
    assert "command interpreter" in str(refused.value)
    assert "standard input or a file" in str(refused.value)


@pytest.mark.parametrize("word", ["a&b", "a (b)", "50% of it", 'say "hi"', "line\nbreak"])
def test_the_program_path_is_held_to_the_same_rule(tmp_path, word):
    batch = tmp_path / "agent.bat"
    batch.write_text("@echo off\n", encoding="utf-8")
    with pytest.raises(OSError):
        agent_lookup.cmd_words([str(batch) + word, "--version"])


def test_a_followed_shim_passes_every_character_through_unchanged(tmp_path):
    shim, script = _npm(tmp_path)
    words = ["a & b", "(x) ^ <y>", "100% !", 'say "hi"', "one\ttwo"]
    assert agent_lookup.start_argv([shim, *words], ENV, "win32") == [str(tmp_path / "node.exe"), str(script), *words]
    assert ENV["COMSPEC"] not in agent_lookup.start_argv([shim, *words], ENV, "win32")


def test_a_shim_without_node_falls_back_to_the_checked_interpreter_line(tmp_path):
    shim, _script = _npm(tmp_path, node_beside=False)
    assert agent_lookup.start_argv([shim, "--version"], ENV, "win32") == [ENV["COMSPEC"], "/c", str(shim), "--version"]
    with pytest.raises(OSError):
        agent_lookup.start_argv([shim, "a&b"], ENV, "win32")


def test_a_program_that_is_not_a_batch_file_is_started_as_it_is(tmp_path):
    assert agent_lookup.start_argv(["C:\\tools\\agent.exe", "a&b"], ENV, "win32") == ["C:\\tools\\agent.exe", "a&b"]
