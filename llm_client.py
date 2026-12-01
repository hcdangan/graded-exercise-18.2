"""LLM plumbing: section-aware .env loading, OpenAI-compatible client, System One (Laya) client.

The repository ``.env`` defines two sections::

    # Main LLM
    MODEL_API_KEY=...
    MODEL_BASE_URL=...
    MODEL_NAME=...

    # System One Model
    LAYA_API_KEY=...
    LAYA_BASE_URL=...
    MODEL_NAME=laya

``MODEL_NAME`` appears twice, so a flat dotenv parse is ambiguous.  ``load_settings``
therefore parses sections and treats the Main LLM section as the source of the shared
``MODEL_*`` variables (this is what ``baseline.py`` reads) while the System One section
provides the reviewer configuration.

Secrets are never logged: only variable *names* and provenance labels are reported.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DEFAULT_ENV_FILE = ROOT / ".env"

_KV_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")
_UNSUPPORTED_MARKER = "*"


class ConfigurationError(RuntimeError):
    """Raised when credentials/model configuration is missing or rejected."""


class ProviderError(RuntimeError):
    """Sanitized provider failure: carries an HTTP status, never a response body."""


@dataclass(frozen=True)
class EndpointConfig:
    """One OpenAI-compatible or System One endpoint."""

    api_key: str
    base_url: str
    model: str
    label: str

    @property
    def chat_url(self) -> str:
        return self.base_url.rstrip("/") + "/chat/completions"


@dataclass(frozen=True)
class Settings:
    main: EndpointConfig
    system_one: EndpointConfig | None
    provenance: dict[str, str]


@dataclass
class ChatResult:
    content: str
    usage: dict[str, Any] | None
    model: str
    response_id: str | None = None
    tool_calls: list[dict[str, Any]] | None = None


@dataclass
class LayaResult:
    answers: dict[str, Any]
    usage: dict[str, Any] | None
    model: str | None


def parse_env_sections(path: Path | None = None) -> dict[str, dict[str, str]]:
    """Parse ``.env`` into ``{section: {key: value}}``.

    Comment lines (``# Main LLM``) act as section headers; duplicate keys across
    sections stay separate.  Values keep inline text as-is except matching surrounding
    quotes, which are stripped.
    """
    env_path = Path(path) if path else DEFAULT_ENV_FILE
    sections: dict[str, dict[str, str]] = {}
    if not env_path.exists():
        return sections
    current = "(top)"
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            current = line.lstrip("#").strip() or current
            sections.setdefault(current, {})
            continue
        match = _KV_RE.match(line)
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        sections.setdefault(current, {})[key] = value
    return sections


def _pick(name: str, section: dict[str, str], section_name: str, env_path: Path, provenance: dict[str, str]) -> str:
    """Environment variables win over .env values; record where each value came from."""
    env_value = os.getenv(name)
    if env_value:
        provenance[name] = "environment"
        return env_value
    value = section.get(name, "")
    if value:
        provenance[name] = f"{env_path.name}:{section_name}"
    return value


def load_settings(env_path: Path | None = None, *, apply_environ: bool = False) -> Settings:
    """Build typed settings from the process environment and the sectioned ``.env`` file."""
    path = Path(env_path) if env_path else DEFAULT_ENV_FILE
    sections = parse_env_sections(path)
    main_section = sections.get("Main LLM", {})
    system_section = sections.get("System One Model", {})
    provenance: dict[str, str] = {}

    main_key = _pick("MODEL_API_KEY", main_section, "Main LLM", path, provenance)
    main_base = _pick("MODEL_BASE_URL", main_section, "Main LLM", path, provenance)
    main_model = _pick("MODEL_NAME", main_section, "Main LLM", path, provenance)

    system_key = _pick("LAYA_API_KEY", system_section, "System One Model", path, provenance)
    system_base = _pick("LAYA_BASE_URL", system_section, "System One Model", path, provenance)
    system_model = _pick("LAYA_MODEL_NAME", system_section, "System One Model", path, provenance)
    if not system_model:
        # The supplied .env repeats MODEL_NAME inside the System One section.
        system_model = system_section.get("MODEL_NAME", "")
        if system_model:
            provenance["LAYA_MODEL_NAME"] = f"{path.name}:System One Model"

    missing = [name for name, value in (("MODEL_API_KEY", main_key), ("MODEL_BASE_URL", main_base), ("MODEL_NAME", main_model)) if not value]
    if missing:
        raise ConfigurationError("Missing Main LLM configuration: " + ", ".join(missing))

    if apply_environ:
        # Fill only absent variables so an explicitly exported value is never overwritten.
        for name, value in (
            ("MODEL_API_KEY", main_key),
            ("MODEL_BASE_URL", main_base),
            ("MODEL_NAME", main_model),
            ("LAYA_API_KEY", system_key),
            ("LAYA_BASE_URL", system_base),
            ("LAYA_MODEL_NAME", system_model),
        ):
            if value and not os.getenv(name):
                os.environ[name] = value

    system_one: EndpointConfig | None = None
    if system_key and system_base and system_model:
        system_one = EndpointConfig(api_key=system_key, base_url=system_base.rstrip("/"), model=system_model, label="system_one")

    return Settings(
        main=EndpointConfig(api_key=main_key, base_url=main_base.rstrip("/"), model=main_model, label="main"),
        system_one=system_one,
        provenance=provenance,
    )


def describe_settings(settings: Settings) -> dict[str, bool]:
    """Presence-only description safe to print (no values)."""
    return {
        "main_configured": bool(settings.main.api_key and settings.main.base_url and settings.main.model),
        "system_one_configured": settings.system_one is not None,
    }


# ---------------------------------------------------------------------------
# Model catalog / resolution
# ---------------------------------------------------------------------------

_CATALOG_CACHE: dict[str, list[str]] = {}


def fetch_model_ids(config: EndpointConfig) -> list[str]:
    """Return model ids advertised by ``GET {base}/models`` (cached per endpoint)."""
    cache_key = config.base_url
    if cache_key in _CATALOG_CACHE:
        return list(_CATALOG_CACHE[cache_key])
    status, raw = _request(
        "GET",
        config.base_url + "/models",
        {"Authorization": "Bearer " + config.api_key, "Accept": "application/json"},
        None,
        timeout=30.0,
        max_retries=1,
    )
    body = json.loads(raw.decode("utf-8"))
    ids = [entry["id"] for entry in body.get("data", []) if isinstance(entry, dict) and entry.get("id")]
    _CATALOG_CACHE[cache_key] = ids
    return list(ids)


def resolve_model(model: str, config: EndpointConfig, *, allow_network: bool = True) -> str:
    """Validate a configured model name against the provider catalog.

    A trailing ``*`` is treated as an explicit wildcard request (e.g. ``LongCat-2.5*``)
    and resolves to the best catalog match: the exact base id first, otherwise the
    shortest matching id.  Anything else that the provider does not advertise raises a
    :class:`ConfigurationError` listing valid ids.
    """
    name = (model or "").strip().strip("\"'")
    if not name:
        raise ConfigurationError("MODEL_NAME is empty; set it in the Main LLM section of .env")
    ids = fetch_model_ids(config) if allow_network else []
    if name in ids:
        return name
    if name.endswith(_UNSUPPORTED_MARKER) and ids:
        prefix = name[: -len(_UNSUPPORTED_MARKER)]
        exact = [candidate for candidate in ids if candidate == prefix]
        if exact:
            return exact[0]
        candidates = sorted((candidate for candidate in ids if candidate.startswith(prefix)), key=lambda item: (len(item), item))
        if candidates:
            return candidates[0]
    valid = ", ".join(ids) if ids else "(catalog unavailable)"
    raise ConfigurationError(f"Unsupported model {name!r} at {config.base_url}. Advertised ids: {valid}")


# ---------------------------------------------------------------------------
# HTTP plumbing
# ---------------------------------------------------------------------------

_RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


def _request(
    method: str,
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any] | None,
    *,
    timeout: float,
    max_retries: int,
) -> tuple[int, bytes]:
    """HTTP request with capped exponential backoff on 429/5xx/network errors.

    Response bodies are never included in exceptions; only the status code is kept.
    """
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    delay = 1.0
    last_status: int | None = None
    for attempt in range(max_retries + 1):
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            last_status = exc.code
            if exc.code in _RETRYABLE_STATUSES and attempt < max_retries:
                time.sleep(delay)
                delay = min(delay * 2.0, 8.0)
                continue
            raise ProviderError(f"Provider returned HTTP {exc.code} for {method} {url.split('?')[0]}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_status = None
            if attempt < max_retries:
                time.sleep(delay)
                delay = min(delay * 2.0, 8.0)
                continue
            raise ProviderError(f"Network error calling provider: {type(exc).__name__}") from None
    raise ProviderError(f"Provider request failed (last HTTP status {last_status})")


def chat(
    config: EndpointConfig,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.0,
    timeout: float = 120.0,
    max_retries: int = 2,
    tools: list[dict[str, Any]] | None = None,
) -> ChatResult:
    """Call an OpenAI-compatible ``/chat/completions`` endpoint."""
    payload: dict[str, Any] = {"model": config.model, "messages": messages, "temperature": temperature}
    if tools:
        payload["tools"] = tools
    status, raw = _request(
        "POST",
        config.chat_url,
        {"Authorization": "Bearer " + config.api_key, "Content-Type": "application/json", "Accept": "application/json"},
        payload,
        timeout=timeout,
        max_retries=max_retries,
    )
    body = json.loads(raw.decode("utf-8"))
    choices = body.get("choices") or [{}]
    message = choices[0].get("message") or {} if isinstance(choices[0], dict) else {}
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else None
    return ChatResult(
        content=_extract_content(message),
        usage=usage,
        model=body.get("model") or config.model,
        response_id=body.get("id"),
        tool_calls=_extract_tool_calls(message),
    )


def _extract_content(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and part.get("type") == "text":
                parts.append(str(part.get("text", "")))
        return "".join(parts)
    return ""


def _extract_tool_calls(message: dict[str, Any]) -> list[dict[str, Any]] | None:
    calls = message.get("tool_calls")
    if not isinstance(calls, list) or not calls:
        return None
    parsed: list[dict[str, Any]] = []
    for call in calls:
        if not isinstance(call, dict):
            continue
        function = call.get("function") or {}
        name = function.get("name")
        if name:
            parsed.append({"name": name, "arguments": function.get("arguments", "{}")})
    return parsed or None


# ---------------------------------------------------------------------------
# System One (Laya) client
# ---------------------------------------------------------------------------


def laya_decide(
    config: EndpointConfig,
    state: dict[str, Any],
    questions: dict[str, dict[str, Any]],
    *,
    timeout: float = 180.0,
    max_retries: int = 2,
) -> LayaResult:
    """Ask the System One (Laya) typed-decision model a batch of questions.

    ``questions`` maps an id to ``{"instructions": str, "type": "choice", "criteria": [...]}``.
    The endpoint returns ``{"answers": {id: {"type": ..., "choice"|"score": ...}}}``.
    """
    payload = {"state": state, "questions": questions}
    status, raw = _request(
        "POST",
        config.base_url,
        {"Authorization": "Bearer " + config.api_key, "Content-Type": "application/json", "Accept": "application/json"},
        payload,
        timeout=timeout,
        max_retries=max_retries,
    )
    body = json.loads(raw.decode("utf-8"))
    answers = body.get("answers")
    if not isinstance(answers, dict):
        raise ProviderError("System One response contained no answers object")
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else None
    return LayaResult(answers=answers, usage=usage, model=body.get("model"))


def estimate_tokens(text: str) -> int:
    """Cheap deterministic token estimate (characters / 4, rounded up)."""
    return max(1, (len(text) + 3) // 4)
