"""Doing the same for many wallets, or anything else, in parallel."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Generic, TypeVar

from .errors import ApiError, RpcError, SapysolError, TransactionExpired

logger: logging.Logger = logging.getLogger("sapysol")

Item = TypeVar("Item")
Result = TypeVar("Result")

_SECONDS_BEFORE_RETRY: float = 1

# Nothing happened on the chain after these, so trying again cannot do it twice.
_SAFE_TO_RETRY: tuple[type[SapysolError], ...] = (RpcError, ApiError, TransactionExpired)


@dataclass(frozen=True)
class Outcome(Generic[Item, Result]):
    """What happened to one item: either ``result`` or ``error``."""

    item: Item
    result: Result | None = None
    error: Exception | None = None

    @property
    def isOk(self) -> bool:
        """True if there was no error."""
        return self.error is None


class Outcomes(list[Outcome[Item, Result]]):
    """The outcomes of all items, in their order."""

    @property
    def succeeded(self) -> list[Outcome[Item, Result]]:
        """Those without an error."""
        return [outcome for outcome in self if outcome.isOk]

    @property
    def failed(self) -> list[Outcome[Item, Result]]:
        """Those with an error."""
        return [outcome for outcome in self if not outcome.isOk]

    def RaiseIfFailed(self) -> None:
        """Raise all errors together, if there are any."""
        errors: list[Exception] = [outcome.error for outcome in self if outcome.error is not None]

        if errors:
            raise ExceptionGroup(f"{len(errors)} of {len(self)} failed", errors)


def Chunks(items: Sequence[Item], size: int) -> list[Sequence[Item]]:
    """Cut a list into pieces of at most ``size`` items."""
    return [items[start:start + size] for start in range(0, len(items), size)]
