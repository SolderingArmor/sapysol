"""Runs solana-py's async client for code that is not async.

solana-py has no sync client since version 0.40. All connections share one event
loop in a background thread, so any number of threads can use one solana, and
their requests share its connections."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Coroutine
from concurrent.futures import Future
from typing import Any, TypeVar

Result = TypeVar("Result")

_lock: threading.Lock = threading.Lock()
_loop: asyncio.AbstractEventLoop | None = None


def _SharedLoop() -> asyncio.AbstractEventLoop:
    """The event loop; started when it is needed for the first time."""
    global _loop

    with _lock:
        if _loop is None:
            _loop = asyncio.new_event_loop()
            threading.Thread(target=_loop.run_forever, name="sapysol", daemon=True).start()

        return _loop


def Run(coroutine: Coroutine[Any, Any, Result]) -> Result:
    """Run a coroutine in the background, and wait for its result."""
    future: Future[Result] = asyncio.run_coroutine_threadsafe(coro=coroutine, loop=_SharedLoop())

    try:
        return future.result()
    except BaseException:
        future.cancel()  # for Ctrl+C; does nothing if it is done
        raise
