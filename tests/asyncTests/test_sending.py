"""What happens to transactions when a server misbehaves."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fakes import FakeClient

from sapysol import (
    AsyncSapysol,
    RpcError,
    SendOptions,
    Signature,
    TransactionExpired,
    TransactionUnknown,
)

PROGRAM: str = "Count3AcZucFDPSFBAeHkQ6AvttieKUkyJ8HiQGhQwe"


@pytest.fixture
def solana(monkeypatch: pytest.MonkeyPatch) -> AsyncSapysol:
    """A connection that does not lose time."""
    monkeypatch.setattr("sapysol._async.client._SECONDS_BETWEEN_CHECKS", 0.001)
    monkeypatch.setattr("sapysol._async.client._SECONDS_BETWEEN_EXPIRY_CHECKS", 0)
    monkeypatch.setattr("sapysol._async.client._RETRY_WAITS", ())
    return AsyncSapysol("http://127.0.0.1:1")


async def Wait(solana: AsyncSapysol, client: FakeClient, timeout: float = 5) -> Any:
    """Wait for a transaction that is valid until block 100."""
    solana._client = client  # type: ignore[assignment]
    options: SendOptions = SendOptions(timeout=timeout, resendEvery=0)
    return await solana._Wait(signature=Signature.default(), raw=b"raw", lastBlock=100, options=options)


def Status(level: str) -> Any:
    """A status with this confirmation level."""
    return SimpleNamespace(confirmation_status=f"TransactionConfirmationStatus.{level}", err=None)


async def TestWaitsForTheRightLevelAndSendsAgain(solana: AsyncSapysol) -> None:
    client: FakeClient = FakeClient(statuses=[None, None, None, Status("Processed"), Status("Confirmed")],
                                    heights=[50])
    assert (await Wait(solana=solana, client=client)).confirmation_status.endswith("Confirmed")
    assert len(client.sent) >= 2


async def TestExpiredOnlyAfterALastThoroughLook(solana: AsyncSapysol) -> None:
    client: FakeClient = FakeClient(statuses=[None], heights=[50, 100, 101])

    with pytest.raises(TransactionExpired):
        await Wait(solana=solana, client=client)

    assert client.searchedHistory[-1] is True


async def TestFoundInTheLastLook(solana: AsyncSapysol) -> None:
    client: FakeClient = FakeClient(statuses=[None, Status("Finalized")], heights=[101])
    assert await Wait(solana=solana, client=client) is not None


async def TestAnInterruptionIsNotAnExpiry(solana: AsyncSapysol) -> None:
    # The server fails exactly when the transaction should be looked up for the last time.
    from solana.rpc.core import RPCException

    client: FakeClient = FakeClient(statuses=[None, RPCException("down"), RPCException("down"), Status("Confirmed")],
                                    heights=[101])
    assert await Wait(solana=solana, client=client) is not None


async def TestUnknownAfterTheTimeout(solana: AsyncSapysol) -> None:
    with pytest.raises(TransactionUnknown, match="look it up"):
        await Wait(solana=solana, client=FakeClient(statuses=[None], heights=[50]), timeout=0.05)


async def TestUnreachableServer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sapysol._async.client._RETRY_WAITS", (0,))

    with pytest.raises(RpcError):
        await AsyncSapysol("http://127.0.0.1:1").Balance(PROGRAM)
