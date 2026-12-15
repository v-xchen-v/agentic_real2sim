"""Probe an explicitly selected Astra Responses endpoint without changing AR2S.

Run from the repo root: python -m scripts.astra_local_smoke
Optional: --image path/to/image.png (repeat for multiple labelled images).
Only requests is required; no OpenAI/LangChain SDK, Blender or robot tools run.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import time

import requests


def output_text(response: dict) -> str:
    return "".join(
        part.get("text", "")
        for item in response.get("output", [])
        if item.get("type") == "message"
        for part in item.get("content", [])
        if part.get("type") == "output_text"
    )


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def summarize_request(value: object) -> object:
    """Keep exact text/schema/tool history, but replace large image data URLs."""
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


class Probe:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.records: list[dict] = []
        self.session = requests.Session()
        self.session.trust_env = False  # Local endpoint must not use a shell proxy.
        api_key = os.environ.get("ASTRA_API_KEY")
        if api_key:
            self.session.headers["Authorization"] = f"Bearer {api_key}"

    def call(self, name: str, **fields: object) -> dict:
        payload = {"model": self.args.model, "stream": False,
                   "max_output_tokens": 1024, **fields}
        write_json(self.args.output / f"{name}.request.json", summarize_request(payload))
        start = time.monotonic()
        response = self.session.post(
            self.args.base_url.rstrip("/") + "/responses",
            json=payload, timeout=(10, self.args.timeout), allow_redirects=False,
        )
        record = {"name": name, "http_status": response.status_code,
                  "elapsed_seconds": round(time.monotonic() - start, 3)}
        self.records.append(record)
        if response.status_code != 200:
            # Do not echo arbitrary gateway errors that might contain credentials.
            raise RuntimeError(f"{name}: HTTP {response.status_code}; no model fallback")
        data = response.json()
        # Preserve evidence without copying reasoning ciphertext or transport IDs.
        record.update({"model": data.get("model"), "status": data.get("status"),
                       "usage": data.get("usage"), "text": output_text(data)})
        write_json(self.args.output / f"{name}.response.json", {
            **record,
            "function_calls": [
                {key: item.get(key) for key in ("type", "name", "arguments", "call_id")}
                for item in data.get("output", []) if item.get("type") == "function_call"
            ],
        })
        if data.get("status") != "completed":
            raise RuntimeError(f"{name}: response not completed: {data.get('status')}")
        if data.get("model") != self.args.model:
            raise RuntimeError(f"{name}: returned model differs from requested model")
        print(f"{name}: HTTP 200, completed, {record['elapsed_seconds']}s", flush=True)
        return data

    def run(self) -> None:
        response = self.call("text", input="Reply with exactly ASTRA_CONNECTION_OK.")
        if output_text(response).strip() != "ASTRA_CONNECTION_OK":
            raise RuntimeError("Unexpected text probe result")

        schema = {"type": "object", "properties": {
            "connection": {"type": "string", "enum": ["ok"]},
            "value": {"type": "integer"},
        }, "required": ["connection", "value"], "additionalProperties": False}
        response = self.call(
            "structured", input="Return connection=ok and value=17 using the required schema.",
            text={"format": {"type": "json_schema", "name": "probe_result",
                             "strict": True, "schema": schema}},
        )
        if json.loads(output_text(response)) != {"connection": "ok", "value": 17}:
            raise RuntimeError("Structured output validation failed")

        if self.args.image:
            content: list[dict] = [{"type": "input_text", "text": (
                "This is an image-input connectivity check, not a reconstruction. "
                "For each labelled image briefly describe visible objects/colors and "
                "transcribe any clear text. Do not infer physical dimensions."
            )}]
            for index, path in enumerate(self.args.image):
                raw = path.read_bytes()
                if raw.startswith(b"\x89PNG\r\n\x1a\n"):
                    mime = "image/png"
                elif raw.startswith(b"\xff\xd8\xff"):
                    mime = "image/jpeg"
                else:
                    raise ValueError(f"Unsupported image format: {path.name}; use PNG/JPEG")
                content.extend([
                    {"type": "input_text", "text": f"Image {index + 1}: {path.name}"},
                    {"type": "input_image", "detail": "high",
                     "image_url": f"data:{mime};base64,{base64.b64encode(raw).decode()}"},
                ])
            response = self.call("images", input=[{"role": "user", "content": content}])
            if not output_text(response).strip():
                raise RuntimeError("Image probe returned no text")
            if self.args.expect_image_text and self.args.expect_image_text not in output_text(response):
                raise RuntimeError("Image-only verification marker not found in response")

        tool = {"type": "function", "name": "get_probe_value",
                "description": "Read a test value from the local connectivity probe.",
                "parameters": {"type": "object", "properties": {},
                               "required": [], "additionalProperties": False}, "strict": True}
        history: list[dict] = [{"role": "user", "content": (
            "Call get_probe_value. After receiving its result, reply with only its value."
        )}]
        response = self.call("tool_call", input=history, tools=[tool],
                             tool_choice={"type": "function", "name": "get_probe_value"})
        calls = [item for item in response.get("output", []) if item.get("type") == "function_call"]
        if len(calls) != 1 or calls[0].get("name") != "get_probe_value":
            raise RuntimeError("Expected exactly one get_probe_value call")
        call = calls[0]
        if json.loads(call["arguments"]) != {}:
            raise RuntimeError("Unexpected tool arguments")
        value = secrets.token_hex(8)  # Known only after the model asks for the tool.
        # Replay explicit tool history; do not rely on proxy-side response storage.
        history.append({"type": "function_call", "name": call["name"],
                        "call_id": call["call_id"], "arguments": call["arguments"]})
        history.append({"type": "function_call_output", "call_id": call["call_id"],
                        "output": json.dumps({"value": value})})
        response = self.call("tool_result", input=history, tools=[tool], tool_choice="none")
        if output_text(response).strip() != value:
            raise RuntimeError("Model did not return the actual local tool result")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("ASTRA_BASE_URL", "http://127.0.0.1:4142/v1"))
    parser.add_argument("--model", default=os.environ.get("ASTRA_MODEL", "gpt-6.3-astra"))
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--image", type=Path, action="append", default=[])
    parser.add_argument("--expect-image-text", help="Optional marker visible only in an image; not sent in the prompt")
    parser.add_argument("--output", type=Path, default=Path("outputs/astra63_droid_checkpoint1/connectivity") /
                        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ"))
    args = parser.parse_args()
    if args.expect_image_text and not args.image:
        parser.error("--expect-image-text requires --image")
    args.output.mkdir(parents=True, exist_ok=False)
    probe = Probe(args)
    success = False
    error = None
    try:
        probe.run()
        success = True
    except Exception as exc:
        # Requests exceptions may contain a configured URL; avoid exposing credentials.
        error = type(exc).__name__
        print(f"FAILED ({error}); see recorded probe stages in {args.output}")
    finally:
        probe.session.close()
        write_json(args.output / "summary.json", {
            "success": success, "error_type": error, "requested_model": args.model,
            "transport": "Responses API, non-streaming", "image_check": bool(args.image),
            "image_marker_verified": bool(success and args.expect_image_text),
            "checks": probe.records,
        })
    print(f"{'PASS' if success else 'FAIL'}: {args.output}")
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
