"""Shared pytest fixtures.

`mock_api` starts the FastAPI mock API (mock_api/app.py) once per test session in a background
thread and gives tests its base URL. Any test can use it:

    def test_something(mock_api):
        httpx.get(f"{mock_api.base_url}/health")
"""

from __future__ import annotations

import copy
import socket
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
import uvicorn

DEFAULT_URL = "http://127.0.0.1:8765"  # the base URL written in docs and reference manifests


@dataclass
class MockApi:
    base_url: str

    def rebase(self, manifest: dict[str, Any]) -> dict[str, Any]:
        """Return a copy of `manifest` pointed at this server instead of the default port.

        Only needed when port 8765 was busy and the fixture fell back to a free port.
        """
        if self.base_url == DEFAULT_URL:
            return manifest
        text = repr(manifest)  # cheap deep search for the URL string
        if DEFAULT_URL not in text:
            return manifest
        return _replace_strings(copy.deepcopy(manifest), DEFAULT_URL, self.base_url)


def _replace_strings(node: Any, old: str, new: str) -> Any:
    if isinstance(node, str):
        return node.replace(old, new)
    if isinstance(node, list):
        return [_replace_strings(item, old, new) for item in node]
    if isinstance(node, dict):
        return {key: _replace_strings(value, old, new) for key, value in node.items()}
    return node


def _port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        return sock.connect_ex(("127.0.0.1", port)) != 0


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _is_mock_api(base_url: str) -> bool:
    try:
        return httpx.get(f"{base_url}/health", timeout=1).json() == {"ok": True}
    except (httpx.HTTPError, ValueError):
        return False


@pytest.fixture(scope="session")
def mock_api() -> Iterator[MockApi]:
    """Run the mock API for the whole test session (reuses one already running on 8765)."""
    if _is_mock_api(DEFAULT_URL):
        yield MockApi(DEFAULT_URL)
        return

    from mock_api.app import app

    port = 8765 if _port_is_free(8765) else _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started:
        if time.time() > deadline:
            raise RuntimeError("mock API did not start within 10 seconds")
        time.sleep(0.05)
    try:
        yield MockApi(f"http://127.0.0.1:{port}")
    finally:
        server.should_exit = True
        thread.join(timeout=5)
