#!/usr/bin/env python3
"""Keep a provider's error in full: message, status, body, error.metadata, response headers.

Until 2026-12-06 the scripts kept the first 160 to 300 characters of an error message, and
two provider limits could then not be read from our own files. From then on every script
that calls a model, or reports an error of one, uses this module.

  describe(exc)                     -> dict with everything the exception carries
  record(exc, script, where=None)   -> describe(), and one line appended to
                                       value_axis/runs/error_log.jsonl (append only)
  full(exc)                         -> "Type: whole message" for a log line (not cut)

What is kept, where the provider returned it and the client library passes it on:
  type, message (whole), status_code, llm_provider, model,
  body (the response body as text), error (the body's "error" object),
  error_metadata (error.metadata, for OpenRouter the upstream provider's own error and
  rate-limit fields), headers (all response headers), and the same for the exception's
  cause, if it has one.

Secrets: every string passes `redact()` before it is stored. It removes the key values of
`~/keys.env` and `evaluation/config.toml`, anything of the form sk-<8 or more characters>,
the value of an Authorization, Cookie or API-key header, and the account's user id that
OpenRouter puts into an error body (`"user_id":"user_..."`). Nothing else is removed. `infra/key_check.py` still
checks every commit.
"""
from __future__ import annotations

import json
import re
import threading
import tomllib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOG = ROOT / "value_axis" / "runs" / "error_log.jsonl"
_LOCK = threading.Lock()
_SECRETS: list[str] | None = None
SECRET_HEADERS = ("authorization", "cookie", "set-cookie", "x-api-key", "api-key", "proxy-authorization")


def _secrets() -> list[str]:
    global _SECRETS
    if _SECRETS is None:
        found = set()
        env = Path.home() / "keys.env"
        if env.is_file():
            for line in env.read_text().splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    value = line.partition("=")[2].strip().strip('"').strip("'")
                    if len(value) >= 12:
                        found.add(value)
        config = ROOT / "authorization_eva_sandbox" / "evaluation" / "config.toml"
        if config.is_file():
            try:
                for profile in (tomllib.loads(config.read_text()).get("llm") or {}).values():
                    value = profile.get("api_key") if isinstance(profile, dict) else None
                    if isinstance(value, str) and len(value) >= 12:
                        found.add(value)
            except tomllib.TOMLDecodeError:
                pass
        _SECRETS = sorted(found, key=len, reverse=True)
    return _SECRETS


def redact(value):
    """The same value with every key removed. Works on strings, dicts and lists."""
    if isinstance(value, str):
        for secret in _secrets():
            value = value.replace(secret, "[key removed]")
        value = re.sub(r"sk-[A-Za-z0-9_\-]{8,}", "[key removed]", value)
        # OpenRouter adds the account's user id to an error body. It is not a key, but it names
        # the account, and a commit cannot be taken back; so it is not stored.
        value = re.sub(r"\buser_[A-Za-z0-9]{16,}", "[account id removed]", value)
        return re.sub(r"(?i)(bearer\s+)[A-Za-z0-9_\-\.=]{8,}", r"\1[key removed]", value)
    if isinstance(value, dict):
        return {str(k): ("[removed]" if str(k).lower() in SECRET_HEADERS else redact(v))
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return value


def _headers(obj) -> dict | None:
    for source in (getattr(getattr(obj, "response", None), "headers", None),
                   getattr(obj, "headers", None),
                   getattr(obj, "litellm_response_headers", None)):
        if source:
            try:
                return {str(k): str(v) for k, v in dict(source).items()}
            except (TypeError, ValueError):
                continue
    return None


def _body(obj) -> str | None:
    body = getattr(obj, "body", None)
    if body is not None:
        return body if isinstance(body, str) else json.dumps(body, ensure_ascii=False, default=str)
    response = getattr(obj, "response", None)
    try:
        text = getattr(response, "text", None)
    except Exception:  # noqa: BLE001  (a streamed or closed response has no text)
        text = None
    return text or None


def _error_object(*texts: str | None) -> dict | None:
    """The provider's {"error": {...}} object, from the body or from inside the message."""
    for text in texts:
        if not text:
            continue
        for start in [m.start() for m in re.finditer(r"\{", text)][:20]:
            try:
                parsed, _ = json.JSONDecoder().raw_decode(text[start:])
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict):
                return parsed["error"]
            if isinstance(parsed, dict) and "message" in parsed and "code" in parsed:
                return parsed
    return None


def _one(obj) -> dict:
    message = str(obj)
    body = _body(obj)
    error = _error_object(body, message)
    detail = {"type": type(obj).__name__, "message": message,
              "status_code": getattr(obj, "status_code", None) or getattr(obj, "code", None),
              "llm_provider": getattr(obj, "llm_provider", None), "model": getattr(obj, "model", None),
              "body": body, "error": error,
              "error_metadata": (error or {}).get("metadata") if isinstance(error, dict) else None,
              "headers": _headers(obj)}
    return {k: v for k, v in detail.items() if v is not None}


def describe(exc: BaseException) -> dict:
    detail = _one(exc)
    chain, seen, cause = [], {id(exc)}, exc.__cause__ or exc.__context__
    while cause is not None and id(cause) not in seen and len(chain) < 4:
        seen.add(id(cause))
        chain.append(_one(cause))
        cause = cause.__cause__ or cause.__context__
    if chain:
        detail["causes"] = chain
    return redact(detail)


def full(exc: BaseException) -> str:
    return redact(f"{type(exc).__name__}: {exc}")


def record(exc: BaseException, script: str, where: dict | None = None) -> dict:
    detail = describe(exc)
    line = {"utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), "script": script,
            "where": redact(where or {}), "error": detail}
    with _LOCK:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
    return detail
