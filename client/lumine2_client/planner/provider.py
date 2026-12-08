"""DeepSeek Responses transport. No automatic retries or unbounded tool loop."""
import json
import socket
import threading
import time

import requests


class ProviderFailure(RuntimeError):
    def __init__(self, message, evidence=None):
        super().__init__(message)
        self.evidence = evidence or {}


class PlannerDeadlineExceeded(ProviderFailure):
    """A live stream exhausted its compute window; no decision may be committed."""


class PlannerRequestCancelled(ProviderFailure):
    """One request was superseded or stopped; this is not a peer failure."""


class RequestCancellation:
    """Per-request cancellation, independent of the actor/runtime stop signal."""
    def __init__(self, parent):
        self.parent=parent
        self.event=threading.Event()
        self.lock=threading.Lock()
        self.response=None
        self.reason=None

    def is_set(self):
        return self.event.is_set() or self.parent.is_set()

    def wait(self,timeout=None):
        return self.event.wait(timeout) or self.parent.is_set()

    @staticmethod
    def _interrupt(response):
        # Response.close() may wait on a blocked buffered read. Shut down the
        # underlying requests/urllib3 socket first; the worker owns final close.
        raw=getattr(response,'raw',None)
        connection=getattr(raw,'_connection',None)
        fp=getattr(getattr(raw,'_fp',None),'fp',None)
        sockets=(getattr(connection,'sock',None),getattr(getattr(fp,'raw',None),'_sock',None))
        for sock in sockets:
            if callable(getattr(sock,'shutdown',None)):
                try:sock.shutdown(socket.SHUT_RDWR)
                except (OSError,ValueError):pass

    def bind(self,response):
        with self.lock:
            self.response=response
            if self.is_set():self._interrupt(response)

    def unbind(self,response):
        with self.lock:
            if self.response is response:self.response=None

    def cancel(self,reason):
        with self.lock:
            self.reason=reason
            self.event.set()
            if self.response is not None:self._interrupt(self.response)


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
        live_response=None
        try:
            if cancelled.is_set():raise PlannerRequestCancelled('Request cancelled before sending',evidence)
            with self.session.post(
                self.config.api_url, json=request, stream=True, allow_redirects=False,
                headers={"Authorization": "Bearer " + self.api_key,
                         "X-Request-Id": request_id, "Content-Type": "application/json"},
                timeout=(min(5, self.config.request_timeout_seconds), self.config.request_timeout_seconds),
            ) as response:
                live_response=response
                if isinstance(cancelled,RequestCancellation):cancelled.bind(response)
                if cancelled.is_set():raise PlannerRequestCancelled('Request superseded',evidence)
                evidence["transport"]["http_status"] = response.status_code
                if response.status_code != 200:
                    # Bodies may contain useful schema errors; headers/credentials
                    # never enter either the evidence or exception text.
                    evidence["error_body"] = response.raw.read(8192).decode("utf-8", errors="replace")
                    raise ProviderFailure(f"Model API returned HTTP {response.status_code}", evidence)
                for raw in response.iter_lines(chunk_size=1024):
                    if cancelled.is_set():
                        raise PlannerRequestCancelled("Request superseded", evidence)
                    if time.monotonic()-started > self.config.request_timeout_seconds:
                        raise PlannerDeadlineExceeded("Model request exceeded compute deadline", evidence)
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
                if cancelled.is_set():raise PlannerRequestCancelled('Request superseded',evidence)
                raise ProviderFailure("Stream ended without a terminal response", evidence)
        except ProviderFailure:
            raise
        except (requests.RequestException, ValueError, OSError) as exc:
            if cancelled.is_set():raise PlannerRequestCancelled('Request superseded',evidence) from None
            raise ProviderFailure(f"Model transport failed: {type(exc).__name__}", evidence) from None
        except Exception:
            if cancelled.is_set():raise PlannerRequestCancelled('Request superseded',evidence) from None
            raise
        finally:
            if live_response is not None and isinstance(cancelled,RequestCancellation):cancelled.unbind(live_response)
            evidence["transport"].update(http_ms=(time.monotonic()-started)*1000, received_bytes=size)

    def close(self):
        self.session.close()
