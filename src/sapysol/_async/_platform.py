"""What the async version does in its own way. ``_sync/_platform.py`` has the same names."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Coroutine, Iterable
from typing import Any, TypeVar

import httpx2

Item = TypeVar("Item")
Result = TypeVar("Result")

HttpClient = httpx2.AsyncClient


async def Run(coroutine: Coroutine[Any, Any, Result]) -> Result:
    """Wait for a request of solana-py."""
    return await coroutine


async def Sleep(seconds: float) -> None:
    """Wait, while other tasks go on."""
    await asyncio.sleep(seconds)


async def CloseHttp(client: HttpClient) -> None:
    """Close an HTTP client."""
    await client.aclose()


async def MapInParallel(items: Iterable[Item], action: Callable[[Item], Awaitable[Result]],
                        workers: int) -> list[Result]:
    """The results of ``action`` for all items, in their order, ``workers`` at a time."""
    slots: asyncio.Semaphore = asyncio.Semaphore(workers)

    async def Act(item: Item) -> Result:
        """Do one item when it is its turn."""
        async with slots:
            return await action(item)

    async with asyncio.TaskGroup() as group:
        tasks: list[asyncio.Task[Result]] = [group.create_task(Act(item)) for item in items]

    return [task.result() for task in tasks]
