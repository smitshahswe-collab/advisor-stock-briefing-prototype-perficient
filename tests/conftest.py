import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(Path(__file__).resolve().parent)):
    if p not in sys.path:
        sys.path.insert(0, p)


@pytest.fixture(autouse=True)
def _no_network(request, monkeypatch):
    """Offline guard: any real outbound connection fails the test (live-marked tests are exempt)."""
    if request.node.get_closest_marker("live"):
        return

    def blocked(self, *a, **k):
        raise RuntimeError("network access attempted in offline test")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)


def pytest_collection_modifyitems(config, items):
    import os
    if os.environ.get("RUN_LIVE") == "1":
        return
    skip = pytest.mark.skip(reason="live test; set RUN_LIVE=1 to run")
    for it in items:
        if "live" in it.keywords:
            it.add_marker(skip)
