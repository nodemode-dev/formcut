"""THIRD-PARTY-NOTICES.txt: it covers what ships, setup/notices.py --check fails when it does not, it is bundled with the
app and the frozen engine, and Settings, About reads it from the engine."""

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from app import notices_api
from app.main import app
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "setup" / "notices.py"
FILE = ROOT / "THIRD-PARTY-NOTICES.txt"


@pytest.fixture(scope="module")
def notices():
    spec = importlib.util.spec_from_file_location("formcut_notices", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _without(text: str, header: str) -> str:
    head = text.index(f"\n{header}\n")
    stop = text.index("\n" + "=" * 78 + "\n", head + 1)
    return text[:head] + text[stop:]


def test_the_check_passes_on_the_committed_file():
    done = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, timeout=120, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "cover everything that ships" in done.stdout


def test_every_kind_that_ships_is_listed_with_its_licence_text(notices):
    sections = notices.parse(FILE.read_text(encoding="utf-8"))
    kinds = {section.kind for section in sections}
    assert kinds == {"runtime", "python", "npm", "crate", "binary"}
    names = {(section.kind, section.name) for section in sections}
    for wanted in [
        ("runtime", "python"),
        ("runtime", "pyinstaller-bootloader"),
        ("python", "fastapi"),
        ("python", "av"),
        ("npm", "@xterm/xterm"),
    ]:
        assert wanted in names
    assert {"ffmpeg", "ffmpeg-libraries-for-pyav", "openh264"} <= {s.name for s in sections if s.kind == "binary"}
    assert ("crate", "tauri") in names and ("crate", "pyo3") in names
    lgpl = next(s for s in sections if s.name == "ffmpeg").files
    assert any("GNU LESSER GENERAL PUBLIC LICENSE" in body for _name, body in lgpl)


@pytest.mark.parametrize("header", ["crate: tauri", "python: fastapi", "npm: @xterm/xterm", "binary: ffmpeg", "runtime: python"])
def test_the_check_fails_when_a_component_that_ships_is_left_out(notices, tmp_path, header):
    text = FILE.read_text(encoding="utf-8")
    line = next(found for found in text.split("\n") if found.startswith(header + " "))
    edited = tmp_path / "notices.txt"
    edited.write_text(_without(text, line), encoding="utf-8")
    problems = notices.check(str(edited))
    assert problems
    assert any(header.split(": ", 1)[1] in problem for problem in problems)


def test_the_check_fails_when_a_listed_component_lost_its_licence_text(notices, tmp_path):
    text = FILE.read_text(encoding="utf-8")
    section = re.search(r"\ncrate: (\S+) (\S+)\nLicence: [^\n]*\nSource: [^\n]*\n(?:\[\[ (?:begin )?file[^\n]*\n)", text)
    name, version = section.group(1), section.group(2)
    stripped = notices.render(
        [
            notices.Section(
                s.kind,
                s.name,
                s.version,
                s.licence,
                s.source,
                [] if s.name == name else s.files,
                notices.CRATE_NOTES["missing"] if s.name == name else s.note,
            )
            for s in notices.parse(text)
        ]
    )
    edited = tmp_path / "notices.txt"
    edited.write_text(stripped, encoding="utf-8")
    assert any(problem.startswith(f"crate {name} {version} has no licence text") for problem in notices.check(str(edited)))


def test_the_file_reads_back_as_it_was_written(notices):
    text = FILE.read_text(encoding="utf-8")
    assert notices.render(notices.parse(text)) == text


def test_a_missing_file_is_a_problem(notices, tmp_path):
    assert notices.check(str(tmp_path / "absent.txt"))


def test_a_missing_file_on_another_drive_is_named_in_full(notices, tmp_path, monkeypatch):
    def other_drive(path, start=None):
        raise ValueError("path is on another mount")

    monkeypatch.setattr(notices.os.path, "relpath", other_drive)
    absent = tmp_path / "absent.txt"
    assert notices.check(str(absent)) == [f"{absent} is missing"]


def test_the_installers_and_the_frozen_engine_carry_it():
    resources = json.loads((ROOT / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))["bundle"]["resources"]
    assert resources.get("../THIRD-PARTY-NOTICES.txt") == "THIRD-PARTY-NOTICES.txt"
    assert "'THIRD-PARTY-NOTICES.txt') + os.pathsep + '.'" in (ROOT / "backend" / "freeze.py").read_text(encoding="utf-8")


def test_the_engine_serves_it_for_settings_about():
    answer = TestClient(app, base_url="http://127.0.0.1:8123").get("/api/notices")
    assert answer.status_code == 200
    assert answer.text == FILE.read_text(encoding="utf-8")
    assert answer.headers["cache-control"] == "no-store"


def test_a_build_without_it_answers_not_found(monkeypatch, tmp_path):
    monkeypatch.setattr(notices_api, "notices_path", lambda: tmp_path / "absent.txt")
    answer = TestClient(app, base_url="http://127.0.0.1:8123").get("/api/notices")
    assert answer.status_code == 404


def test_the_frozen_engine_reads_it_from_beside_itself(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert notices_api.notices_path() == tmp_path / "THIRD-PARTY-NOTICES.txt"


def test_packages_without_a_licence_file_carry_the_kept_text_and_its_source(notices):
    sections = {(s.kind, s.name, s.version): s for s in notices.parse(FILE.read_text(encoding="utf-8"))}
    kept = notices.notices_vendored.kept(set(sections))
    assert kept
    for kind, name, version in kept:
        folder = notices.notices_vendored.folder(kind, name, version)
        assert (Path(folder) / "SOURCE.txt").is_file()
        section = sections[(kind, name, version)]
        assert section.files and "SOURCE.txt" not in {file for file, _body in section.files}
        assert "setup/licence_texts/" in section.note and ("https://" in section.note)
    assert not [s for s in sections.values() if s.kind in ("crate", "npm", "python") and not s.files]


def test_the_check_fails_when_a_kept_text_is_dropped(notices, tmp_path):
    text = FILE.read_text(encoding="utf-8")
    kind, name, version = notices.notices_vendored.kept()[0]
    stripped = notices.render(
        [
            notices.Section(
                s.kind,
                s.name,
                s.version,
                s.licence,
                s.source,
                [] if (s.kind, s.name, s.version) == (kind, name, version) else s.files,
                s.note,
            )
            for s in notices.parse(text)
        ]
    )
    edited = tmp_path / "notices.txt"
    edited.write_text(stripped, encoding="utf-8")
    assert any(f"{kind} {name} {version} does not carry the licence texts" in p for p in notices.check(str(edited)))


def test_the_check_fails_on_a_kept_folder_whose_package_no_longer_ships(notices, monkeypatch, tmp_path):
    stale = tmp_path / "crate" / "gone-crate-1.2.3"
    stale.mkdir(parents=True)
    (stale / "LICENSE").write_text("text\n", encoding="utf-8")
    (stale / "SOURCE.txt").write_text("reconstructed from SPDX MIT\n", encoding="utf-8")
    monkeypatch.setattr(notices.notices_vendored, "ROOT", str(tmp_path))
    found = notices.notices_vendored.problems(notices.parse(FILE.read_text(encoding="utf-8")))
    assert any("gone-crate-1.2.3 is kept but crate gone-crate 1.2.3 no longer ships" in p for p in found)


def test_a_kept_text_fills_a_section_without_a_licence_file(notices):
    kind, name, version = notices.notices_vendored.kept()[0]
    bare = notices.Section(kind, name, version, "MIT", "https://example.invalid", [], notices.CRATE_NOTES["no-files"])
    filled = notices.notices_vendored.fill(notices.Section, bare)
    assert filled.files and filled.note.startswith(notices.notices_vendored.NO_FILE[kind])
    assert notices.notices_vendored.fill(notices.Section, filled) is filled
