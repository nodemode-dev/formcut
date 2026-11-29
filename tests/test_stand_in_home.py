"""The tests run with a home folder of their own (conftest.py), so nothing they write lands in the person's folders."""

import sys
import tempfile
from pathlib import Path

import pytest
from conftest import _HOME_BEFORE, _OWN_DATA_DIR, _REAL_HOME, STAND_IN_HOME


def _inside(path: Path) -> bool:
    resolved = Path(path).resolve()
    return resolved == STAND_IN_HOME or STAND_IN_HOME in resolved.parents


def test_the_home_folder_and_the_per_user_folders_are_the_stand_in():
    from app import tools

    assert _inside(Path.home())
    assert _inside(tools.user_ffmpeg_dir())


def test_the_default_data_folder_is_inside_the_stand_in(monkeypatch):
    from app import paths

    monkeypatch.delenv("FORMCUT_DATA_DIR", raising=False)
    assert _inside(paths.data_root())


@pytest.mark.skipif(not _OWN_DATA_DIR, reason="FORMCUT_DATA_DIR was given for this run, and a given folder is used as given")
def test_the_data_folder_read_at_import_is_the_suites_own_and_not_under_the_persons_home():
    from app import paths

    assert Path(_OWN_DATA_DIR).resolve() == paths.DATA_DIR
    if _REAL_HOME.resolve() not in Path(tempfile.gettempdir()).resolve().parents:
        assert _REAL_HOME.resolve() not in paths.DATA_DIR.parents
    if sys.platform == "darwin":
        persons = _REAL_HOME / "Library" / "Application Support" / "formcut"
    elif sys.platform == "win32":
        persons = Path(_HOME_BEFORE.get("LOCALAPPDATA") or _REAL_HOME) / "formcut"
    else:
        persons = Path(_HOME_BEFORE.get("XDG_DATA_HOME") or _REAL_HOME / ".local" / "share") / "formcut"
    assert persons.resolve() != paths.DATA_DIR and persons.resolve() not in paths.DATA_DIR.parents
