"""Run an Airbyte low-code manifest with the pinned CDK and collect a RunResult.

Verified on airbyte-cdk 7.49.0 (see SPIKE.md). What this module adds on top of the CDK:

- Static validation: building the source validates the manifest; an exception means Level 0.
- Page and wall-time caps: every HTTP request goes through `HttpClient._send`, which we wrap
  for the duration of one read. The wrapper counts requests, records each raw response, and
  stops the read once a cap is hit. Hitting a cap is recorded on the result, never success.
- Quiet reads: the CDK prints debug logs (every URL and body) to stdout; we swallow them.
- Errors: error-level TRACE messages and ERROR/FATAL logs are collected as plain strings.
"""

from __future__ import annotations

import contextlib
import io
import json
import threading
import time
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlsplit

import requests
from airbyte_cdk.logger import PRINT_BUFFER
from airbyte_cdk.models import (
    ConfiguredAirbyteCatalog,
    ConfiguredAirbyteStream,
    DestinationSyncMode,
    SyncMode,
)
from airbyte_cdk.models import Type as MessageType
from airbyte_cdk.sources.declarative.concurrent_declarative_source import (
    ConcurrentDeclarativeSource,
)
from airbyte_cdk.sources.streams.http.http_client import HttpClient
from airbyte_cdk.test.entrypoint_wrapper import EntrypointOutput, discover, read

from connector_eval.types import RunResult

DEFAULT_PAGE_CAP = 50
DEFAULT_TIME_CAP_SECONDS = 120.0
MAX_BODY_CHARS = 200_000  # raw bodies kept per response; enough for any small test page
MAX_REQUEST_SECONDS = 30.0  # per-request timeout when the manifest sets none

# Text placed in the exception we raise when a cap is hit. Lets us drop the CDK's resulting
# "stream failed" error, since hitting a cap is a harness decision, not a connector error.
_CAP_MARKER = "connector-eval cap reached"

# Airbyte requires a `spec` block. Models often leave it out, and it isn't what we're grading,
# so the harness adds this minimal one when it's missing.
DEFAULT_SPEC = {
    "type": "Spec",
    "connection_specification": {
        "type": "object",
        "properties": {"api_key": {"type": "string", "airbyte_secret": True}},
    },
}


class CapReached(Exception):
    """Raised inside the CDK's HTTP client when the page or time cap is hit."""


class BlockedHost(Exception):
    """Raised when a manifest tries to call a host other than the target API's."""


def with_default_spec(manifest: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of the manifest with a minimal `spec` if it has none."""
    if not isinstance(manifest, dict) or "spec" in manifest:
        return manifest
    return {**manifest, "spec": DEFAULT_SPEC}


def build_source(
    manifest: dict[str, Any], config: dict[str, Any]
) -> tuple[ConcurrentDeclarativeSource | None, str | None]:
    """Build the CDK source. Returns (source, None) or (None, validation error text)."""
    if not isinstance(manifest, dict):
        return None, f"Manifest must be a YAML mapping, got {type(manifest).__name__}"
    try:
        source = ConcurrentDeclarativeSource(
            source_config=manifest, config=config, catalog=None, state=None
        )
    except Exception as exc:  # schema validation / component construction errors
        return None, describe_validation_error(exc)
    return source, None


def describe_validation_error(exc: BaseException) -> str:
    """Turn a CDK construction error into short text a model (or a person) can act on.

    The CDK's jsonschema error just says "validation failed"; the useful part (which field,
    what was wrong) is on the chained cause. We skip the cause's full schema dump.
    """
    text = f"{type(exc).__name__}: {getattr(exc, 'message', None) or exc}"
    cause = exc.__cause__
    if cause is not None:
        detail = getattr(cause, "message", None) or str(cause)
        path = getattr(cause, "json_path", None)
        text += f"\nCause: {detail}" + (f" (at {path})" if path else "")
    return text


def validate_manifest(manifest: dict[str, Any]) -> str | None:
    """Static validation only (no HTTP). Returns None if valid, else the error text."""
    manifest = with_default_spec(manifest)
    config = {"__injected_declarative_manifest": manifest}
    with _quiet():
        _, error = build_source(manifest, config)
    return error


class _RequestRecorder:
    """Counts and records every HTTP request the CDK makes, and enforces the caps.

    The concurrent CDK sends requests from worker threads, so state is guarded by a lock.
    """

    def __init__(
        self, page_cap: int, time_cap_seconds: float, allowed_hosts: set[str] | None = None
    ) -> None:
        self.allowed_hosts = allowed_hosts
        self.page_cap = page_cap
        self.time_cap_seconds = time_cap_seconds
        self.started = time.monotonic()
        self.pages = 0
        self.responses: list[dict[str, Any]] = []
        self.hit_page_cap = False
        self.hit_time_cap = False
        self._lock = threading.Lock()

    def check_host(self, url: str | None) -> None:
        """Generated manifests are untrusted: only the target API's host may be called."""
        if self.allowed_hosts is not None and url is not None:
            host = urlsplit(url).hostname
            if host not in self.allowed_hosts:
                raise BlockedHost(f"request to host {host!r} blocked by the harness")

    def before_request(self, url: str | None = None) -> None:
        self.check_host(url)
        with self._lock:
            if time.monotonic() - self.started > self.time_cap_seconds:
                self.hit_time_cap = True
            elif self.pages >= self.page_cap:
                self.hit_page_cap = True
            if self.hit_time_cap or self.hit_page_cap:
                raise CapReached(f"{_CAP_MARKER} after {self.pages} requests")
            self.pages += 1

    def request_timeout(self) -> float:
        """Seconds one request may take: never past the wall-time cap, at least 1 second."""
        remaining = self.time_cap_seconds - (time.monotonic() - self.started)
        return max(1.0, min(MAX_REQUEST_SECONDS, remaining))

    def after_response(self, request: Any, response: Any, position: int | None = None) -> None:
        body_text = response.text[:MAX_BODY_CHARS]
        try:
            body: Any = json.loads(body_text)
        except ValueError:
            body = body_text
        entry = {
            "method": request.method,
            "url": request.url,
            "status": response.status_code,
            "headers": dict(response.headers),
            "link": response.headers.get("Link"),
            "body": body,
        }
        with self._lock:
            if position is None:
                self.responses.append(entry)
            else:
                self.responses.insert(position, entry)

    @contextlib.contextmanager
    def patched(self) -> Iterator[None]:
        """Wrap `HttpClient._send` for the duration of the `with` block.

        `_send` raises on error statuses (e.g. 401) before returning the response, so raw
        responses are recorded one level lower, on the client's `requests` session.
        """
        global _active_recorder
        original = HttpClient._send

        def _send(client, request, request_kwargs, *args, **kwargs):  # type: ignore[no-untyped-def]
            _active_recorder.before_request(request.url)
            _record_session_responses(client._session)
            # Without a timeout, a server that stops answering would hang the whole run,
            # since the time cap is only checked between requests.
            if request_kwargs.get("timeout") is None and client._request_timeout is None:
                request_kwargs = {**request_kwargs, "timeout": _active_recorder.request_timeout()}
            return original(client, request, request_kwargs, *args, **kwargs)

        # Some CDK code (e.g. OAuth token refresh) calls `requests` directly, not through
        # HttpClient, so the host check also guards every `requests.Session.send`.
        original_session_send = requests.Session.send

        def guarded_send(session, request, **kwargs):  # type: ignore[no-untyped-def]
            if _active_recorder is not None:
                _active_recorder.check_host(request.url)
            return original_session_send(session, request, **kwargs)

        _active_recorder = self
        HttpClient._send = _send  # type: ignore[method-assign]
        requests.Session.send = guarded_send  # type: ignore[method-assign]
        try:
            yield
        finally:
            HttpClient._send = original  # type: ignore[method-assign]
            requests.Session.send = original_session_send  # type: ignore[method-assign]
            _active_recorder = None


_active_recorder: _RequestRecorder | None = None
_redirects = threading.local()  # depth > 0 while `requests` is following a redirect


def _record_session_responses(session: Any) -> None:
    """Wrap one `requests` session's `send` so every response reaches the active recorder.

    When a response is a redirect, `requests` calls `session.send` again for each hop, so
    those nested calls count as requests too (they can hit the cap). The outer call records
    the first response (the redirect itself), placed before the hops it led to.
    """
    if getattr(session, "_connector_eval_wrapped", False):
        return
    inner = session.send

    def send(request, **kwargs):  # type: ignore[no-untyped-def]
        recorder = _active_recorder
        depth = getattr(_redirects, "depth", 0)
        if recorder is not None and depth > 0:
            recorder.before_request(request.url)
        position = len(recorder.responses) if recorder is not None else 0
        _redirects.depth = depth + 1
        try:
            response = inner(request, **kwargs)
        finally:
            _redirects.depth = depth
        if recorder is not None:
            first = response.history[0] if response.history and depth == 0 else response
            recorder.after_response(first.request or request, first, position)
        return response

    session.send = send
    session._connector_eval_wrapped = True


# Only one read may patch the HTTP client at a time.
_READ_LOCK = threading.Lock()


@contextlib.contextmanager
def _quiet() -> Iterator[None]:
    """Swallow anything the CDK prints (debug logs, tracebacks).

    Plain `print` calls go to sys.stdout, which `redirect_stdout` catches. The CDK's own log
    handler writes through `PRINT_BUFFER` straight to `sys.__stdout__`, so while we're quiet
    we make that buffer's flush throw its contents away. The entrypoint wrapper captures
    logs through a separate handler, so `output.logs` is unaffected.
    """

    def discard() -> None:
        with PRINT_BUFFER.lock:
            PRINT_BUFFER.buffer = io.StringIO()

    PRINT_BUFFER.flush = discard  # type: ignore[method-assign]
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            yield
    finally:
        discard()
        del PRINT_BUFFER.flush  # back to the class's own flush


def collect_errors(output: EntrypointOutput) -> list[str]:
    """Error-level messages from an Airbyte message stream, minus our own cap errors."""
    messages: list[str] = []
    for msg in output.errors:
        error = msg.trace.error
        messages.append(error.message or error.internal_message or "unknown error")
    for msg in output.logs:
        level = getattr(msg.log.level, "value", str(msg.log.level))
        if level in ("ERROR", "FATAL"):
            messages.append(msg.log.message)
    seen: set[str] = set()
    unique = []
    for text in messages:
        if _CAP_MARKER in text or CapReached.__name__ in text or text in seen:
            continue
        seen.add(text)
        unique.append(text)
    return unique


def run_manifest(
    manifest: dict[str, Any],
    config: dict[str, Any],
    page_cap: int = DEFAULT_PAGE_CAP,
    time_cap_seconds: float = DEFAULT_TIME_CAP_SECONDS,
    allowed_hosts: set[str] | None = None,
) -> RunResult:
    """Validate and read every stream in `manifest`, returning what happened.

    `allowed_hosts` (e.g. {"api.stripe.com"}) blocks requests to any other host; None allows all.
    """
    start = time.monotonic()
    manifest = with_default_spec(manifest)
    full_config = {**config, "__injected_declarative_manifest": manifest}

    with _quiet():
        source, validation_error = build_source(manifest, full_config)
    if source is None:
        return RunResult(
            records=[],
            error_messages=[],
            pages_fetched=0,
            hit_page_cap=False,
            hit_time_cap=False,
            wall_seconds=time.monotonic() - start,
            validation_error=validation_error,
        )

    recorder = _RequestRecorder(page_cap, time_cap_seconds, allowed_hosts)
    with _READ_LOCK, _quiet(), recorder.patched():
        discovered = discover(source, full_config)
        catalogs = [m for m in discovered.get_message_by_types([MessageType.CATALOG])]
        if not catalogs:
            errors = collect_errors(discovered) or ["discover returned no catalog"]
            return RunResult(
                records=[],
                error_messages=errors,
                pages_fetched=recorder.pages,
                hit_page_cap=recorder.hit_page_cap,
                hit_time_cap=recorder.hit_time_cap,
                wall_seconds=time.monotonic() - start,
                responses=recorder.responses,
            )
        catalog = ConfiguredAirbyteCatalog(
            streams=[
                ConfiguredAirbyteStream(
                    stream=s,
                    sync_mode=SyncMode.full_refresh,
                    destination_sync_mode=DestinationSyncMode.overwrite,
                )
                for s in catalogs[0].catalog.streams
            ]
        )
        output = read(source, full_config, catalog)

    return RunResult(
        records=[m.record.data for m in output.records],
        error_messages=collect_errors(output),
        pages_fetched=recorder.pages,
        hit_page_cap=recorder.hit_page_cap,
        hit_time_cap=recorder.hit_time_cap,
        wall_seconds=time.monotonic() - start,
        responses=recorder.responses,
    )
