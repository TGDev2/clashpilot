"""Fixtures shared by the acceptance tests."""

from __future__ import annotations

import gc
from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def _release_sqlite_handles_of_demo_tests(request: pytest.FixtureRequest) -> Iterator[None]:
    """Close the SQLite connections a demo server test left to the garbage collector.

    `sqlite3.connect()` used as a context manager commits but does not close; on Windows the file
    stays locked until the collector runs, and the module fixture of
    `test_demo_server_acceptance.py` then fails to remove its temporary data folder.
    """
    yield
    if request.module.__name__.endswith("test_demo_server_acceptance"):
        gc.collect()
