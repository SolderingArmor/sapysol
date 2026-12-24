"""A server for tests that does what it is told."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from solders.signature import Signature


class FakeClient:
    """A server that takes transactions, and answers what a test tells it to."""

    def __init__(self, statuses: list[object], heights: list[int]) -> None:
        self.statuses: list[object] = statuses
        self.heights: list[int] = heights
        self.sent: list[bytes] = []
        self.searchedHistory: list[bool] = []

    async def send_raw_transaction(self, raw: bytes, opts: object) -> None:
        """Take a transaction."""
        self.sent.append(raw)

    async def get_signature_statuses(self, signatures: list[Signature], search_transaction_history: bool) -> Any:
        """The next status; the last one again and again."""
        self.searchedHistory.append(search_transaction_history)
        status: object = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]

        if isinstance(status, Exception):
            raise status

        return SimpleNamespace(value=[status])

    async def get_block_height(self, commitment: object = None) -> Any:
        """The next height; the last one again and again."""
        return SimpleNamespace(value=self.heights.pop(0) if len(self.heights) > 1 else self.heights[0])
