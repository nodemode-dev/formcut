"""formcut's stored keys and tokens, in the family's shared key store (form_secrets.py, CONTRACTS.md C5).

The desktop engine opens the store once at start: the system keychain where one answers, else an AES-GCM sealed file
in the data folder (0600) whose key lives in the user config folder. formcut for Android opens it from
formcut_android.py with the data key the Android Keystore unwraps; an engine started there without that key keeps and
reads no key, and says so.

A JSON store that used to hold a key in plain text (providers.json, tiktok.json, instagram.json) names its secret
fields; they are sealed here and left out of the file, and a plain copy found in the file or its backup is sealed on
first read and removed. A key that cannot be read is an error with a plain message, never an absent key. Keys given in
the environment (ENVIRONMENT) are taken out of it at start, so they never reach a child process.
"""

from __future__ import annotations

import contextlib
import json
import os
import threading
from pathlib import Path

from . import form_secrets
from .durable import read_json, write_json
from .paths import DATA_DIR

APP_ID = "formcut"
ENVIRONMENT = ("PEXELS_API_KEY", "ELEVENLABS_API_KEY", "TOPAZ_API_KEY", "CIVITAI_API_KEY", "TIKTOK_CLIENT_SECRET", "FORMCUT_REMOTE_TOKEN")
_lock = threading.RLock()
_state: dict = {"open": False, "problem": ""}
_given: dict[str, str] = {}


class KeyStoreError(RuntimeError):
    """A key or the key store cannot be used; the message says why and never holds a value."""


def on_android() -> bool:
    return os.environ.get("FORMCUT_PLATFORM") == "android"


def use_android_key(key: bytes) -> None:
    """Android only: open the store with the data key the Keystore unwrapped (formcut_android.py)."""
    with _lock:
        form_secrets.configure(APP_ID, DATA_DIR, android_key=key)
        _state.update(open=True, problem="")


def take_environment() -> None:
    """Keys handed to the engine in its environment (.env through the launchers, or the shell) are taken out of it, so
    no program the engine starts inherits them; environment() answers them for this run."""
    with _lock:
        for name in ENVIRONMENT:
            value = os.environ.pop(name, None)
            if value is not None and value.strip():
                _given[name] = value.strip()


def environment(name: str) -> str:
    take_environment()
    return _given.get(name, "")


def start() -> None:
    """Open the store once, before the first key is read."""
    take_environment()
    with _lock:
        if _state["open"]:
            return
        if on_android():
            _state["problem"] = "formcut for Android was started without the key that opens its saved keys, so no key can be read or saved."
            return
        try:
            form_secrets.configure(APP_ID, DATA_DIR)
        except form_secrets.SecretsError as exc:
            _state["problem"] = str(exc)
            return
        _state.update(open=True, problem="")


def _store():
    start()
    if not _state["open"]:
        raise KeyStoreError(_state["problem"] or "the key store is not open")
    return form_secrets


def get(name: str) -> str | None:
    try:
        return _store().get(name)
    except form_secrets.SecretsError as exc:
        raise KeyStoreError(f"a saved key cannot be read: {exc}") from None


def put(name: str, value: str) -> None:
    try:
        _store().set(name, value)
    except form_secrets.SecretsError as exc:
        raise KeyStoreError(f"the key was not saved: {exc}") from None


def remove(name: str) -> None:
    try:
        if name in _store().names():
            _store().delete(name)
    except form_secrets.SecretsError as exc:
        raise KeyStoreError(f"the key was not removed: {exc}") from None


def where() -> str:
    """One line for Settings: where keys are kept."""
    try:
        kept = _store().where()
    except (KeyStoreError, form_secrets.SecretsError) as exc:
        return f"Keys cannot be kept right now: {exc}"
    if kept["store"] == "system":
        return "Keys are kept in this computer's keychain and are sent only to their own service."
    if on_android():
        return "Keys are kept in an encrypted file in formcut's own storage, its key held by the Android Keystore, and are sent only to their own service."
    return (
        f"This computer has no keychain, so keys are kept in an encrypted file readable only by you ({DATA_DIR / form_secrets.FILE_NAME}), "
        f"its key in {form_secrets.config_dir(APP_ID) / form_secrets.KEY_NAME}, and are sent only to their own service."
    )


Field = tuple[str, ...]


def _name(prefix: str, field: Field) -> str:
    return ".".join((prefix, *field))


def _take(data: dict, field: Field):
    node = data
    for part in field[:-1]:
        node = node.get(part) if isinstance(node, dict) else None
    if not isinstance(node, dict):
        return None
    return node.pop(field[-1], None)


def _place(data: dict, field: Field, value: str) -> None:
    node = data
    for part in field[:-1]:
        node = node.get(part)
        if not isinstance(node, dict):
            return
    node[field[-1]] = value


def _strip_backup(path: Path, fields: tuple[Field, ...]) -> None:
    backup = path.with_name(path.name + ".bak")
    try:
        data = json.loads(backup.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(data, dict) and any(_take(data, field) is not None for field in fields):
        with contextlib.suppress(OSError):
            write_json(backup, data, private=True, keep_backup=False)


def read_sealed(path: Path, prefix: str, fields: tuple[Field, ...], default: dict | None = None) -> dict:
    """A JSON store with its secret fields filled from the key store; plain copies in the file are sealed and removed."""
    data = read_json(path, default if default is not None else {})
    if not isinstance(data, dict):
        return data
    plain = {field: value for field in fields if isinstance(value := _take(data, field), str) and value}
    if plain:
        with _lock:
            for field, value in plain.items():
                try:
                    _store().migrate_plain(_name(prefix, field), value)
                except form_secrets.SecretsError as exc:
                    raise KeyStoreError(
                        f"a key kept in plain text in {path.name} could not be sealed, so it was left there: {exc}"
                    ) from None
            write_json(path, data, private=True, keep_backup=False)
            _strip_backup(path, fields)
    for field in fields:
        value = get(_name(prefix, field))
        if value:
            _place(data, field, value)
    return data


def write_sealed(path: Path, data: dict, prefix: str, fields: tuple[Field, ...], **options) -> None:
    """The store written without its secret fields; each is sealed, or removed from the key store when empty."""
    copy = json.loads(json.dumps(data))
    with _lock:
        for field in fields:
            value = _take(copy, field)
            if isinstance(value, str) and value:
                put(_name(prefix, field), value)
            else:
                remove(_name(prefix, field))
        write_json(path, copy, private=True, **options)
