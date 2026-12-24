"""What the sync version does in its own way. ``_async/_platform.py`` has the same names."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import TypeVar

import httpx2

from ._loop import Run as Run  # for the other modules

Item = TypeVar("Item")
Result = TypeVar("Result")

HttpClient = httpx2.Client


def Sleep(seconds: float) -> None:
    """Wait."""
    time.sleep(seconds)


def CloseHttp(client: HttpClient) -> None:
    """Close an HTTP client."""
    client.close()


def MapInParallel(items: Iterable[Item], action: Callable[[Item], Result], workers: int) -> list[Result]:
    """The results of ``action`` for all items, in their order, ``workers`` at a time."""
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="sapysol") as pool:
        futures: list[Future[Result]] = [pool.submit(action, item) for item in items]

        try:
            return [future.result() for future in futures]
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)  # Ctrl+C: do not start the rest
            raise
