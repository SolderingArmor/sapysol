# Generated from tests/asyncTests/test_sending.py by scripts/generateSync.py. Do not edit.
"""What happens to transactions when a server misbehaves."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fakes import FakeClient

from sapysol import (
    Sapysol,
    RpcError,
    SendOptions,
    Signature,
    TransactionExpired,
    TransactionUnknown,
)

PROGRAM: str = "Count3AcZucFDPSFBAeHkQ6AvttieKUkyJ8HiQGhQwe"


@pytest.fixture
def solana(monkeypatch: pytest.MonkeyPatch) -> Sapysol:
    """A connection that does not lose time."""
    monkeypatch.setattr("sapysol._sync.client._SECONDS_BETWEEN_CHECKS", 0.001)
    monkeypatch.setattr("sapysol._sync.client._SECONDS_BETWEEN_EXPIRY_CHECKS", 0)
    monkeypatch.setattr("sapysol._sync.client._RETRY_WAITS", ())
    return Sapysol("http://127.0.0.1:1")


def Wait(solana: Sapysol, client: FakeClient, timeout: float = 5) -> Any:
    """Wait for a transaction that is valid until block 100."""
    solana._client = client  # type: ignore[assignment]
    options: SendOptions = SendOptions(timeout=timeout, resendEvery=0)
    return solana._Wait(signature=Signature.default(), raw=b"raw", lastBlock=100, options=options)


def Status(level: str) -> Any:
    """A status with this confirmation level."""
    return SimpleNamespace(confirmation_status=f"TransactionConfirmationStatus.{level}", err=None)


def TestWaitsForTheRightLevelAndSendsAgain(solana: Sapysol) -> None:
    client: FakeClient = FakeClient(statuses=[None, None, None, Status("Processed"), Status("Confirmed")],
                                    heights=[50])
    assert (Wait(solana=solana, client=client)).confirmation_status.endswith("Confirmed")
    assert len(client.sent) >= 2


def TestExpiredOnlyAfterALastThoroughLook(solana: Sapysol) -> None:
    client: FakeClient = FakeClient(statuses=[None], heights=[50, 100, 101])

    with pytest.raises(TransactionExpired):
        Wait(solana=solana, client=client)

    assert client.searchedHistory[-1] is True


def TestFoundInTheLastLook(solana: Sapysol) -> None:
    client: FakeClient = FakeClient(statuses=[None, Status("Finalized")], heights=[101])
    assert Wait(solana=solana, client=client) is not None


def TestAnInterruptionIsNotAnExpiry(solana: Sapysol) -> None:
    # The server fails exactly when the transaction should be looked up for the last time.
    from solana.rpc.core import RPCException

    client: FakeClient = FakeClient(statuses=[None, RPCException("down"), RPCException("down"), Status("Confirmed")],
                                    heights=[101])
    assert Wait(solana=solana, client=client) is not None


def TestUnknownAfterTheTimeout(solana: Sapysol) -> None:
    with pytest.raises(TransactionUnknown, match="look it up"):
        Wait(solana=solana, client=FakeClient(statuses=[None], heights=[50]), timeout=0.05)


def TestUnreachableServer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sapysol._sync.client._RETRY_WAITS", (0,))

    with pytest.raises(RpcError):
        Sapysol("http://127.0.0.1:1").Balance(PROGRAM)
