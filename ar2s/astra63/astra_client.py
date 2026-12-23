"""Small, explicitly configured Responses client for the optional Astra path."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import time
from urllib.parse import urlsplit

import requests


def json_text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def write_json(path: Path, value: object) -> None:
    path.write_text(json_text(value))


def summarize_request(value: object) -> object:
    if isinstance(value, dict):
        return {key: summarize_request(item) for key, item in value.items()}
    if isinstance(value, list):
        return [summarize_request(item) for item in value]
    if isinstance(value, str) and value.startswith("data:image/"):
        header, encoded = value.split(",", 1)
        data = base64.b64decode(encoded)
        return {"data_url_header": header, "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest()}
    return value


def request_json(*, base_url: str, model: str, content: list[dict], schema: dict,
                 output: Path, timeout: float = 180, max_output_tokens: int = 128000,
                 schema_name: str = "cp1_scene_understanding", max_request_bytes: int = 4800000) -> dict:
    """One call, no automatic retries/fallback; retain a sanitized failure record."""
    url = urlsplit(base_url)
    if (url.scheme not in {"http", "https"} or not url.hostname or url.username
            or url.password or url.query or url.fragment):
        raise ValueError("Use an HTTP(S) base URL without credentials, query or fragment")
    if timeout <= 0 or max_output_tokens <= 0 or not model:
        raise ValueError("Model and positive call budgets are required")
    payload = {
        "model": model, "stream": False, "max_output_tokens": max_output_tokens,
        "input": [{"role": "user", "content": content}],
        "text": {"format": {"type": "json_schema", "name": schema_name,
                            "strict": True, "schema": schema}},
    }
    write_json(output / "request.json", summarize_request(payload))
    # The local Copilot proxy strips early images above its 5 MB wire ceiling.
    # Fail locally rather than silently accepting a different visual input set.
    encoded = json.dumps(payload, allow_nan=False).encode("utf-8")
    payload_sha256 = hashlib.sha256(encoded).hexdigest()
    write_json(output / "request_transport.json", {
        "bytes": len(encoded), "max_request_bytes": max_request_bytes,
        "image_count": sum(part.get("type") == "input_image" for part in content),
        "payload_sha256": payload_sha256,
        "under_limit": len(encoded) <= max_request_bytes,
    })
    if len(encoded) > max_request_bytes:
        raise ValueError(f"Request has {len(encoded)} bytes, exceeding local budget {max_request_bytes}; compress or batch images explicitly")
    record = {"requested_model": model, "endpoint": base_url.rstrip("/") + "/responses",
              "automatic_retries": 0, "success": False, "request_bytes": len(encoded),
              "request_payload_sha256": payload_sha256}
    start = time.monotonic()
    try:
        with requests.Session() as session:
            session.trust_env = False
            key = os.environ.get("ASTRA_API_KEY")
            if key:
                session.headers["Authorization"] = f"Bearer {key}"
            response = session.post(record["endpoint"], data=encoded, headers={"Content-Type": "application/json"},
                                    timeout=(10, timeout), allow_redirects=False)
        record["http_status"] = response.status_code
        if response.status_code != 200:
            raise RuntimeError(f"Astra returned HTTP {response.status_code}; no fallback")
        data = response.json()
        record.update({key: data.get(key) for key in ("model", "status", "usage")})
        record["text"] = "".join(
            part.get("text", "") for item in data.get("output", [])
            if item.get("type") == "message" for part in item.get("content", [])
            if part.get("type") == "output_text"
        )
        if data.get("status") != "completed":
            raise RuntimeError("Astra response is incomplete")
        if data.get("model") != model:
            raise RuntimeError("Returned model differs from requested model")
        # Refusals, prose, fenced JSON and invalid JSON fail rather than being repaired.
        result = json.loads(record["text"])
        if not isinstance(result, dict):
            raise ValueError("Expected a JSON object")
        record["success"] = True
        return result
    except Exception as exc:
        record["error_type"] = type(exc).__name__
        raise
    finally:
        record["elapsed_seconds"] = round(time.monotonic() - start, 3)
        # No headers, raw gateway errors, reasoning ciphertext or opaque IDs.
        write_json(output / "response.json", record)
