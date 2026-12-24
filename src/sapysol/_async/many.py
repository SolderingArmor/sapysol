"""Doing the same for many wallets, or anything else, in parallel."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Iterable
from typing import TypeVar

from ..errors import ApiError, RpcError, SapysolError, TransactionExpired
from ..many import Outcome, Outcomes
from ._platform import MapInParallel, Sleep

logger: logging.Logger = logging.getLogger("sapysol")

Item = TypeVar("Item")
Result = TypeVar("Result")

_SECONDS_BEFORE_RETRY: float = 1

# Nothing happened on the chain after these, so trying again cannot do it twice.
_SAFE_TO_RETRY: tuple[type[SapysolError], ...] = (RpcError, ApiError, TransactionExpired)


async def AsyncForEach(items: Iterable[Item], action: Callable[[Item], Awaitable[Result]], *, workers: int = 10,
                       attempts: int = 1) -> Outcomes[Item, Result]:
    """Call ``action`` with every item, ``workers`` at a time::

        outcomes = await AsyncForEach(wallets, lambda wallet: wallet.SendAllSol(to=bank), workers=20)
        for outcome in outcomes.failed:
            print(outcome.item.address, outcome.error)

    An error of one item does not stop the others. With ``attempts``, items are
    tried again after errors that prove that nothing happened on the chain, but
    never after ``TransactionUnknown``, which could pay twice."""
    if workers < 1 or attempts < 1:
        raise ValueError("workers and attempts must be at least 1")

    found: list[Outcome[Item, Result]] = await MapInParallel(
        items=items, action=lambda item: _Attempt(item=item, action=action, attempts=attempts), workers=workers)
    return Outcomes(found)


async def _Attempt(item: Item, action: Callable[[Item], Awaitable[Result]], attempts: int) -> Outcome[Item, Result]:
    """Do one item, more than once if that is safe."""
    for remaining in reversed(range(attempts)):
        try:
            return Outcome(item=item, result=await action(item))
        except _SAFE_TO_RETRY as error:
            if remaining == 0:
                return Outcome(item=item, error=error)

            logger.warning("%s; trying again", error)
            await Sleep(_SECONDS_BEFORE_RETRY)
        except Exception as error:
            return Outcome(item=item, error=error)

    raise AssertionError("unreachable")
