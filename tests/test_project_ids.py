"""Project ids name files inside formcut's own folders only when they are ids of the kind formcut issues."""

import os
import uuid

import pytest
from app import recovery, store
from fastapi import HTTPException


@pytest.mark.parametrize("project_id", [uuid.uuid4().hex, "p-first", "bare_2", "a" * 64])
def test_ids_formcut_issues_are_plain(project_id):
    assert store.safe_id(project_id)


class _Named(str):
    def __str__(self):
        return "../outside"


@pytest.mark.parametrize(
    "project_id",
    [
        "",
        "C:x",
        "c:..",
        "CON",
        "nul",
        "Com1",
        "lpt9",
        "a b",
        "a.b",
        "a" * 65,
        "ok\n",
        "ok\x00",
        "caf\u00e9",
        "../x",
        "a\\b",
        None,
        7,
        ["x"],
        _Named("ok"),
    ],
)
def test_other_ids_are_not(project_id):
    assert not store.safe_id(project_id)


def test_the_file_for_an_id_is_in_its_folder(tmp_path):
    folder = tmp_path / "covers"
    folder.mkdir()
    assert store.id_path(folder, "p-one", ".jpg") == folder / "p-one.jpg"
    assert store.id_path(folder, "C:outside", ".jpg") is None
    assert store.id_path(folder, "CON", ".json") is None


@pytest.mark.skipif(os.name != "posix", reason="links need developer mode on Windows")
def test_a_linked_file_that_leads_out_of_the_folder_is_not_used(tmp_path):
    folder = tmp_path / "covers"
    folder.mkdir()
    outside = tmp_path / "elsewhere.jpg"
    outside.write_bytes(b"kept")
    (folder / "linked.jpg").symlink_to(outside)
    assert store.id_path(folder, "linked", ".jpg") is None
    assert outside.read_bytes() == b"kept"


@pytest.mark.parametrize("key", ["ok\n", "ok\x00", "../x", ""])
def test_a_recovery_key_is_a_plain_id_with_nothing_after_it(key):
    with pytest.raises(HTTPException):
        recovery._path(key)
    assert recovery._path("unsaved") == recovery.RECOVERY_DIR / "unsaved.json"
