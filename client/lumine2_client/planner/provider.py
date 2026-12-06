"""DeepSeek Responses transport. No automatic retries or unbounded tool loop."""
import json
import time

import requests


class ProviderFailure(RuntimeError):
    def __init__(self, message, evidence=None):
        super().__init__(message)
        self.evidence = evidence or {}


class DeepSeekProvider:
    def __init__(self, config, api_key):
        if not api_key:
            raise ValueError("DEEPSEEK_API_KEY is required; no API requests have been made")
        self.config, self.api_key = config, api_key
        self.session = requests.Session()

    def infer(self, request, request_id, cancelled):
        started = time.monotonic()
        events, size = [], 0
        evidence = {"response": None, "stream_events": events, "transport": {}}
        try:
            with self.session.post(
                self.config.api_url, json=request, stream=True, allow_redirects=False,
                headers={"Authorization": "Bearer " + self.api_key,
                         "X-Request-Id": request_id, "Content-Type": "application/json"},
                timeout=(min(5, self.config.request_timeout_seconds), self.config.request_timeout_seconds),
            ) as response:
                evidence["transport"]["http_status"] = response.status_code
                if response.status_code != 200:
                    # Bodies may contain useful schema errors; headers/credentials
                    # never enter either the evidence or exception text.
                    evidence["error_body"] = response.raw.read(8192).decode("utf-8", errors="replace")
                    raise ProviderFailure(f"Model API returned HTTP {response.status_code}", evidence)
                for raw in response.iter_lines(chunk_size=1024):
                    if cancelled.is_set():
                        raise ProviderFailure("Request cancelled", evidence)
                    if time.monotonic()-started > self.config.request_timeout_seconds:
                        raise ProviderFailure("Model request exceeded deadline", evidence)
                    size += len(raw)
                    if size > 4 * 1024**2:
                        raise ProviderFailure("Model response exceeded 4 MiB", evidence)
                    if not raw.startswith(b"data:"):
                        continue
                    data = raw[5:].strip()
                    if data == b"[DONE]":
                        continue
                    event = json.loads(data)
                    if not isinstance(event, dict):
                        raise ValueError("Invalid SSE event")
                    elapsed = (time.monotonic()-started)*1000
                    evidence["transport"].setdefault("first_event_ms", elapsed)
                    if event.get("type") == "response.output_text.delta":
                        evidence["transport"].setdefault("first_output_text_ms", elapsed)
                    events.append(event)
                    if event.get("type") in {"response.completed", "response.incomplete", "response.failed"}:
                        evidence["response"] = event.get("response")
                        return evidence
                raise ProviderFailure("Stream ended without a terminal response", evidence)
        except ProviderFailure:
            raise
        except (requests.RequestException, ValueError, OSError) as exc:
            raise ProviderFailure(f"Model transport failed: {type(exc).__name__}", evidence) from None
        finally:
            evidence["transport"].update(http_ms=(time.monotonic()-started)*1000, received_bytes=size)

    def close(self):
        self.session.close()
