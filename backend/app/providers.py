"""Provider keys, their state, and a real connection test for each.

Keys reach the engine three ways and are read in this order: a key stored here
by the interface, then the environment, then nothing. Storing them in the engine
rather than the browser means a key never sits in localStorage, never travels in
a project file, and survives a browser cache clear; it also means the interface
can be told a key exists without being told what it is.

Nothing here ever returns a key. State carries only whether one is configured,
where it came from, and the last four characters, which is enough for a person
to tell which key is loaded.

The language model providers (CONTRACTS.md C2: the presets, your own OpenAI-compatible one, and the Assistant switch)
are kept here too, under /api/providers/models; the Assistant's turns go through the engine, so a key only ever travels
from the key store to its own provider's address.
"""

import os

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .keys import environment, look_again, read_sealed, where, write_sealed
from .keys import get as get_key
from .keys import put as put_key
from .keys import remove as remove_key
from .keys import saved as saved_key
from .paths import DATA_DIR

router = APIRouter(prefix="/api/providers", tags=["providers"])

STORE = DATA_DIR / "providers.json"

PROVIDERS = {
    "pexels": {
        "label": "Pexels",
        "env": "PEXELS_API_KEY",
        "base_env": "PEXELS_BASE",
        "base": "https://api.pexels.com",
        "purpose": "stock",
    },
    "elevenlabs": {
        "label": "ElevenLabs",
        "env": "ELEVENLABS_API_KEY",
        "base_env": "ELEVENLABS_BASE",
        "base": "https://api.elevenlabs.io",
        "purpose": "speech",
    },
    "topaz": {
        "label": "Topaz Labs",
        "env": "TOPAZ_API_KEY",
        "base_env": "TOPAZ_BASE",
        "base": "https://api.topazlabs.com",
        "purpose": "upscale",
    },
    "civitai": {
        "label": "Civitai",
        "env": "CIVITAI_API_KEY",
        "base_env": "CIVITAI_BASE",
        "base": "https://civitai.com",
        "purpose": "loras",
    },
}


class KeyInput(BaseModel):
    key: str


SECRET_FIELDS = tuple((name,) for name in PROVIDERS)


def _read() -> dict[str, str]:
    # what is kept, never the keys themselves (key_for reads one); a plain key an earlier formcut left in
    # providers.json is sealed here
    return read_sealed(STORE, "service", SECRET_FIELDS, look=True)


def _write(data: dict[str, str]) -> None:
    write_sealed(STORE, data, "service", SECRET_FIELDS, indent=None)


def key_for(name: str) -> str:
    """The key in force for a provider: stored first, then the environment."""
    stored = (get_key(f"service.{name}") or "").strip() if _read().get(name) else ""
    if stored:
        return stored
    spec = PROVIDERS.get(name)
    return environment(spec["env"]) if spec else ""


def has_key(name: str) -> bool:
    """Whether a provider has a key, without opening the key store."""
    return name in PROVIDERS and _state(name)["configured"]


def _last4(key: str) -> str:
    return key[-4:] if len(key) >= 8 else ""


def base_for(name: str) -> str:
    """The endpoint in force, overridable for a proxy, mirror or local stub."""
    spec = PROVIDERS[name]
    return os.environ.get(spec["base_env"], "").strip().rstrip("/") or spec["base"]


def _state(name: str) -> dict:
    spec = PROVIDERS[name]
    stored = bool(_read().get(name))
    env = environment(spec["env"])
    return {
        "id": name,
        "label": spec["label"],
        "purpose": spec["purpose"],
        "configured": stored or bool(env),
        "source": "stored" if stored else ("environment" if env else "none"),
        "hint": saved_key(f"service.{name}")[1] if stored else _last4(env),
        "base": base_for(name),
        "envName": spec["env"],
    }


@router.get("")
def list_providers() -> list[dict]:
    look_again()
    return [_state(name) for name in PROVIDERS]


@router.post("/{name}/key")
def set_key(name: str, body: KeyInput) -> dict:
    if name not in PROVIDERS:
        raise HTTPException(status_code=404, detail="unknown provider")
    key = body.key.strip()
    if not key:
        raise HTTPException(status_code=422, detail="the key is empty")
    data = _read()
    data[name] = key
    _write(data)
    return _state(name)


@router.delete("/{name}/key")
def clear_key(name: str) -> dict:
    if name not in PROVIDERS:
        raise HTTPException(status_code=404, detail="unknown provider")
    data = _read()
    if data.pop(name, None) is not None:
        _write(data)
    return _state(name)


@router.post("/{name}/test")
def test_provider(name: str) -> dict:
    """Ask the provider something cheap and report exactly what came back."""
    if name not in PROVIDERS:
        raise HTTPException(status_code=404, detail="unknown provider")
    key = key_for(name)
    if not key:
        return {**_state(name), "ok": False, "detail": f"No key. Set one here or as {PROVIDERS[name]['env']} in .env."}
    base = base_for(name)
    try:
        if name == "pexels":
            response = httpx.get(f"{base}/v1/search", params={"query": "test", "per_page": 1}, headers={"Authorization": key}, timeout=20.0)
            detail = f"{len(response.json().get('photos', []))} result returned" if response.status_code == 200 else ""
        elif name == "topaz":
            # A status query for a request that cannot exist: a rejected key is
            # answered 401 or 403 and an accepted one 404, and nothing is created.
            response = httpx.get(f"{base}/video/00000000-0000-0000-0000-000000000000/status", headers={"X-API-Key": key}, timeout=20.0)
            if response.status_code in (200, 404):
                return {**_state(name), "ok": True, "detail": "Topaz accepted the key"}
            detail = ""
        elif name == "civitai":
            # the key's own account: answered with the user when the key is good
            response = httpx.get(f"{base}/api/v1/me", headers={"Authorization": f"Bearer {key}"}, timeout=20.0)
            detail = f"signed in as {response.json().get('username', 'this account')}" if response.status_code == 200 else ""
        else:
            response = httpx.get(f"{base}/v1/voices", headers={"xi-api-key": key}, timeout=20.0)
            detail = f"{len(response.json().get('voices', []))} voices available" if response.status_code == 200 else ""
    except (httpx.HTTPError, ValueError) as error:
        return {**_state(name), "ok": False, "detail": f"Could not reach {base}: {error.__class__.__name__}"}
    if response.status_code == 200:
        return {**_state(name), "ok": True, "detail": detail}
    reason = "the key was rejected" if response.status_code in (401, 403) else f"HTTP {response.status_code}"
    return {**_state(name), "ok": False, "detail": f"{PROVIDERS[name]['label']} answered: {reason}"}


# Language models (CONTRACTS.md C2) ---------------------------------------------------------------------------------
# The setting lives in this same file under "providers" (which provider is active and every entry) and "assistant"
# (the Assistant panel, off until the person turns it on). Each entry's key is in the key store under its key_ref.

LANGUAGE_PRESETS = (
    ("opencode-zen", "OpenCode", "https://opencode.ai/inference/openai/v1"),
    ("opencode-go", "OpenCode Go", "https://opencode.ai/zen/go/v1"),
    ("anthropic", "Anthropic", "https://api.anthropic.com/v1"),
    ("openai", "OpenAI", "https://api.openai.com/v1"),
    ("xai", "xAI", "https://api.x.ai/v1"),
    ("google", "Google", "https://generativelanguage.googleapis.com/v1beta/openai"),
    ("openrouter", "OpenRouter", "https://openrouter.ai/api/v1"),
    ("ollama", "Ollama", "http://127.0.0.1:11434/v1"),
    ("lmstudio", "LM Studio", "http://127.0.0.1:1234/v1"),
)
OPENCODE_MODELS = "https://opencode.ai/inference/v1/models"
OPENCODE_MESSAGES = "https://opencode.ai/inference/anthropic/v1/messages"
EDITABLE_ADDRESS = ("ollama", "lmstudio")
NO_KEY_NEEDED = ("ollama", "lmstudio")
ANTHROPIC_VERSION = "2023-06-01"
MOST_CUSTOM = 16
MOST_TOOLS = 128
MOST_TURNS = 40
SYSTEM = (
    "You are the Assistant inside formcut, a video editor. Each tool runs one of formcut's own commands in the open "
    "window, the same as its menu item. Run a command only when the person asks for what it does, then say in one "
    "short sentence what you did. Answer questions about formcut briefly."
)


def _preset(entry_id: str) -> dict:
    for preset_id, name, base in LANGUAGE_PRESETS:
        if preset_id == entry_id:
            return {"id": preset_id, "kind": "preset", "name": name, "base_url": base, "model": "", "key_ref": f"provider:{preset_id}"}
    return {}


def _address(value: str) -> str:
    base = value.strip().rstrip("/")
    if not base.startswith(("https://", "http://")) or len(base) > 400 or any(c.isspace() for c in base):
        raise HTTPException(422, "the address must start with https:// or http:// and have no spaces")
    return base


def language_setting() -> dict:
    """The C2 setting as stored, with every preset present (a preset keeps only its model, and Ollama's and LM Studio's
    address); a stored shape from before is filled in on read."""
    stored = _read()
    saved = stored.get("providers") if isinstance(stored.get("providers"), dict) else {}
    kept = {entry.get("id"): entry for entry in saved.get("list", []) if isinstance(entry, dict) and isinstance(entry.get("id"), str)}
    entries = []
    for preset_id, _name, _base in LANGUAGE_PRESETS:
        entry = _preset(preset_id)
        old = kept.get(preset_id, {})
        if isinstance(old.get("model"), str):
            entry["model"] = old["model"][:200]
        if preset_id in EDITABLE_ADDRESS and isinstance(old.get("base_url"), str) and old["base_url"].strip():
            entry["base_url"] = old["base_url"].strip().rstrip("/")
        entries.append(entry)
    for entry in kept.values():
        if entry.get("kind") == "custom" and str(entry["id"]).startswith("custom-") and isinstance(entry.get("base_url"), str):
            entries.append(
                {
                    "id": entry["id"],
                    "kind": "custom",
                    "name": str(entry.get("name") or "")[:80],
                    "base_url": entry["base_url"],
                    "model": str(entry.get("model") or "")[:200],
                    "key_ref": f"provider:{entry['id']}",
                }
            )
    ids = {entry["id"] for entry in entries}
    active = saved.get("active") if saved.get("active") in ids else "opencode-zen"
    assistant = stored.get("assistant") if isinstance(stored.get("assistant"), dict) else {}
    return {"providers": {"active": active, "list": entries}, "assistant": {"enabled": assistant.get("enabled") is True}}


def _entry(entry_id: str) -> dict:
    for entry in language_setting()["providers"]["list"]:
        if entry["id"] == entry_id:
            return entry
    raise HTTPException(404, "no such provider")


def _language_key(entry: dict) -> str:
    return get_key(entry["key_ref"]) or ""


def _described(setting: dict) -> dict:
    listed = []
    for entry in setting["providers"]["list"]:
        kept, last4 = saved_key(entry["key_ref"])
        listed.append(
            {
                **entry,
                "configured": kept,
                "hint": last4,
                "needsKey": entry["id"] not in NO_KEY_NEEDED,
                "addressEditable": entry["kind"] == "custom" or entry["id"] in EDITABLE_ADDRESS,
            }
        )
    return {"providers": {"active": setting["providers"]["active"], "list": listed}, "assistant": setting["assistant"], "keys": where()}


class LanguageEntry(BaseModel):
    id: str = ""
    name: str = ""
    base_url: str = ""
    model: str = ""


class LanguageSetting(BaseModel):
    active: str | None = None
    entry: LanguageEntry | None = None
    add: LanguageEntry | None = None
    remove: str | None = None
    assistant: bool | None = None


@router.get("/models")
def language_providers() -> dict:
    return _described(language_setting())


@router.put("/models")
def save_language_providers(body: LanguageSetting) -> dict:
    setting = language_setting()
    entries = setting["providers"]["list"]
    if body.add is not None:
        if sum(1 for entry in entries if entry["kind"] == "custom") >= MOST_CUSTOM:
            raise HTTPException(422, f"at most {MOST_CUSTOM} providers of your own")
        taken = {entry["id"] for entry in entries}
        number = next(n for n in range(1, MOST_CUSTOM * 4) if f"custom-{n}" not in taken)
        entries.append(
            {
                "id": f"custom-{number}",
                "kind": "custom",
                "name": body.add.name.strip()[:80] or f"Provider {number}",
                "base_url": _address(body.add.base_url),
                "model": body.add.model.strip()[:200],
                "key_ref": f"provider:custom-{number}",
            }
        )
        setting["providers"]["active"] = f"custom-{number}"
    if body.entry is not None:
        entry = next((e for e in entries if e["id"] == body.entry.id), None)
        if entry is None:
            raise HTTPException(404, "no such provider")
        entry["model"] = body.entry.model.strip()[:200]
        if body.entry.base_url and (entry["kind"] == "custom" or entry["id"] in EDITABLE_ADDRESS):
            entry["base_url"] = _address(body.entry.base_url)
        if entry["kind"] == "custom" and body.entry.name.strip():
            entry["name"] = body.entry.name.strip()[:80]
    if body.remove:
        gone = next((e for e in entries if e["id"] == body.remove and e["kind"] == "custom"), None)
        if gone is None:
            raise HTTPException(404, "only a provider of your own can be removed")
        remove_key(gone["key_ref"])
        entries.remove(gone)
    if body.active is not None:
        if body.active not in {entry["id"] for entry in entries}:
            raise HTTPException(404, "no such provider")
        setting["providers"]["active"] = body.active
    ids = {entry["id"] for entry in entries}
    if setting["providers"]["active"] not in ids:
        setting["providers"]["active"] = "opencode-zen"
    if body.assistant is not None:
        setting["assistant"]["enabled"] = body.assistant
    data = _read()
    data["providers"] = {"active": setting["providers"]["active"], "list": entries}
    data["assistant"] = setting["assistant"]
    _write(data)
    return _described(language_setting())


@router.post("/models/{entry_id}/key")
def set_language_key(entry_id: str, body: KeyInput) -> dict:
    entry = _entry(entry_id)
    key = body.key.strip()
    if not key:
        raise HTTPException(422, "the key is empty")
    put_key(entry["key_ref"], key)
    return _described(language_setting())


@router.delete("/models/{entry_id}/key")
def clear_language_key(entry_id: str) -> dict:
    remove_key(_entry(entry_id)["key_ref"])
    return _described(language_setting())


def _headers(entry: dict, key: str) -> dict:
    if not key:
        return {}
    if entry["id"] == "anthropic":
        return {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
    return {"Authorization": f"Bearer {key}"}


def _unsaid(text: str, key: str) -> str:
    """A provider's own error words, short, with the key taken out wherever it was echoed."""
    text = " ".join(str(text).split())[:300]
    return text.replace(key, "...") if key else text


def _failed(entry: dict, response: httpx.Response, key: str) -> HTTPException:
    try:
        body = response.json()
        error = body.get("error") if isinstance(body, dict) else None
        said = (error.get("message") if isinstance(error, dict) else error) or (body.get("message") if isinstance(body, dict) else "")
    except ValueError:
        said = ""
    reason = "the key was rejected" if response.status_code in (401, 403) else f"HTTP {response.status_code}"
    return HTTPException(502, f"{entry['name']} answered: {reason}" + (f" ({_unsaid(said, key)})" if said else ""))


def _model_list(entry: dict, key: str) -> list[dict]:
    url = (
        OPENCODE_MODELS
        if entry["id"] == "opencode-zen" and entry["base_url"].startswith("https://opencode.ai/inference/")
        else f"{entry['base_url']}/models"
    )
    try:
        response = httpx.get(url, headers=_headers(entry, key), timeout=20.0)
    except httpx.HTTPError as error:
        raise HTTPException(502, f"Could not reach {entry['name']}: {error.__class__.__name__}") from None
    if response.status_code != 200:
        raise _failed(entry, response, key)
    try:
        rows = response.json().get("data", [])
    except (ValueError, AttributeError):
        rows = []
    found = []
    for row in rows[:1000] if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            continue
        said = " ".join(str(row.get(field, "")) for field in ("owned_by", "provider", "api", "type", "endpoint")).lower()
        found.append({"id": row["id"].removeprefix("models/"), "anthropic": "anthropic" in said})
    return sorted(found, key=lambda row: row["id"])


@router.post("/models/{entry_id}/list")
def list_language_models(entry_id: str) -> dict:
    entry = _entry(entry_id)
    return {"id": entry_id, "models": _model_list(entry, _language_key(entry))}


class Turn(BaseModel):
    role: str
    text: str


class Tool(BaseModel):
    name: str
    description: str = ""


class AssistantTurn(BaseModel):
    messages: list[Turn]
    tools: list[Tool] = []


def _endpoint(entry: dict, key: str) -> tuple[str, str]:
    """Which API the model is reached through: Anthropic's Messages, OpenAI's Responses, or chat completions (C2)."""
    model, base = entry["model"], entry["base_url"]
    if entry["id"] == "anthropic":
        return "messages", f"{base}/messages"
    if entry["id"] == "opencode-zen":
        if model.startswith("gpt-"):
            return "responses", f"{base}/responses"
        anthropic = model.startswith("claude-")
        if not anthropic:
            try:
                anthropic = any(row["id"] == model and row["anthropic"] for row in _model_list(entry, key))
            except HTTPException:
                anthropic = False
        if anthropic:
            return "messages", OPENCODE_MESSAGES if base.startswith("https://opencode.ai/inference/") else f"{base}/messages"
    return "chat", f"{base}/chat/completions"


def _request(kind: str, model: str, turns: list[Turn], tools: list[Tool]) -> dict:
    said = [{"role": "assistant" if turn.role == "assistant" else "user", "content": turn.text[:20000]} for turn in turns[-MOST_TURNS:]]
    named = [(tool.name[:64], tool.description[:400]) for tool in tools[:MOST_TOOLS]]
    empty = {"type": "object", "properties": {}}
    if kind == "messages":
        body = {"model": model, "max_tokens": 1024, "system": SYSTEM, "messages": said}
        if named:
            body["tools"] = [{"name": name, "description": what, "input_schema": empty} for name, what in named]
        return body
    if kind == "responses":
        body = {"model": model, "instructions": SYSTEM, "input": said}
        if named:
            body["tools"] = [{"type": "function", "name": name, "description": what, "parameters": empty} for name, what in named]
        return body
    body = {"model": model, "messages": [{"role": "system", "content": SYSTEM}, *said]}
    if named:
        body["tools"] = [{"type": "function", "function": {"name": name, "description": what, "parameters": empty}} for name, what in named]
    return body


def _reply(kind: str, body: dict) -> dict:
    text, calls = [], []
    if kind == "messages":
        for block in body.get("content", []) or []:
            if block.get("type") == "text":
                text.append(block.get("text", ""))
            elif block.get("type") == "tool_use":
                calls.append(block.get("name", ""))
    elif kind == "responses":
        for item in body.get("output", []) or []:
            if item.get("type") == "function_call":
                calls.append(item.get("name", ""))
            for part in item.get("content", []) or [] if item.get("type") == "message" else []:
                if part.get("type") == "output_text":
                    text.append(part.get("text", ""))
    else:
        message = ((body.get("choices") or [{}])[0] or {}).get("message") or {}
        text.append(message.get("content") or "")
        calls += [((call.get("function") or {}).get("name") or "") for call in message.get("tool_calls") or []]
    return {"text": "\n".join(part for part in text if part).strip(), "commands": [name for name in calls if name]}


@router.post("/models/chat")
def assistant_turn(body: AssistantTurn) -> dict:
    """One turn of the Assistant: the active provider answers, and names the commands it wants run in the window."""
    setting = language_setting()
    if not setting["assistant"]["enabled"]:
        raise HTTPException(409, "The Assistant is off. Turn it on in Settings, AI providers.")
    entry = _entry(setting["providers"]["active"])
    if not entry["model"]:
        raise HTTPException(409, f"Choose a model for {entry['name']} in Settings, AI providers.")
    key = _language_key(entry)
    if not key and entry["id"] not in NO_KEY_NEEDED:
        raise HTTPException(409, f"{entry['name']} has no key. Add one in Settings, AI providers.")
    kind, url = _endpoint(entry, key)
    try:
        response = httpx.post(
            url, json=_request(kind, entry["model"], body.messages, body.tools), headers=_headers(entry, key), timeout=120.0
        )
    except httpx.HTTPError as error:
        raise HTTPException(502, f"Could not reach {entry['name']}: {error.__class__.__name__}") from None
    if response.status_code != 200:
        raise _failed(entry, response, key)
    try:
        answer = _reply(kind, response.json())
    except (ValueError, AttributeError, TypeError, IndexError):
        raise HTTPException(502, f"{entry['name']} sent an answer formcut cannot read") from None
    return {**answer, "provider": entry["name"], "model": entry["model"]}
