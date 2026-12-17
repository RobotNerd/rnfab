import os
from pathlib import Path

import pytest
from notify_fakes import FakeServer

# Subprocesses run `python -m rnfab` from any directory, so they find the package from this checkout.
ROOT = Path(__file__).resolve().parent.parent
os.environ["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT), os.environ.get("PYTHONPATH")]))


@pytest.fixture
def servers():
    created = []

    def make(responses):
        server = FakeServer(responses)
        created.append(server)
        return server

    yield make
    for server in created:
        server.close()
