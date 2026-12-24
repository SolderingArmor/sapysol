"""Doing the same for many items."""

from __future__ import annotations

from typing import Any

import pytest

from sapysol import (
    AsyncForEach,
    AsyncSapysol,
    AsyncWallet,
    Coins,
    Keypair,
    Receipt,
    RpcError,
    Signature,
    TransactionUnknown,
)
from sapysol._async._platform import Sleep


async def TestForEachKeepsOrderAndErrors() -> None:
    async def Halve(number: int) -> int:
        """Only for even numbers."""
        if number % 2:
            raise ValueError(f"{number} is odd")

        return number // 2

    outcomes = await AsyncForEach(items=range(6), action=Halve, workers=3)
    assert [outcome.result for outcome in outcomes] == [0, None, 1, None, 2, None]
    assert [outcome.item for outcome in outcomes.failed] == [1, 3, 5]

    with pytest.raises(ExceptionGroup, match="3 of 6 failed"):
        outcomes.RaiseIfFailed()


async def TestForEachTriesAgainOnlyIfThatCannotPayTwice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sapysol._async.many._SECONDS_BEFORE_RETRY", 0)
    calls: list[str] = []

    async def Act(kind: str) -> None:
        """Always fails."""
        calls.append(kind)

        if kind == "safe":
            raise RpcError("busy")

        raise TransactionUnknown(signature=Signature.default(), reason="test")

    outcomes = await AsyncForEach(items=["safe", "unsafe"], action=Act, attempts=3)
    assert calls.count("safe") == 3
    assert calls.count("unsafe") == 1
    assert len(outcomes.failed) == 2


async def TestForEachWorksInParallelButNotTooMuch() -> None:
    running: list[int] = []
    counts: list[int] = []

    async def Act(number: int) -> None:
        """Takes a moment."""
        running.append(number)
        counts.append(len(running))
        await Sleep(0.02)
        running.remove(number)

    outcomes = await AsyncForEach(items=range(12), action=Act, workers=4)
    assert not outcomes.failed
    assert max(counts) == 4


async def TestSellAllSellsWhatEachWalletHas(monkeypatch: pytest.MonkeyPatch) -> None:
    solana: AsyncSapysol = AsyncSapysol()
    wallets: list[AsyncWallet] = [solana.Wallet(Keypair()) for _ in range(3)]
    balances: dict[Any, int] = {wallets[0].address: 500, wallets[1].address: 100, wallets[2].address: 700}
    sold: dict[Any, int] = {}
    receipt: Receipt = Receipt(signature=Signature.default(), slot=1, link="")

    async def TokenBalance(wallet: AsyncWallet, mint: object) -> int:
        """The balance from above."""
        assert mint == Coins.BONK
        return balances[wallet.address]

    async def Swap(wallet: AsyncWallet, **values: Any) -> Receipt:
        """One wallet cannot sell."""
        if wallet is wallets[2]:
            raise RpcError("down")

        assert (values["pay"], values["receive"]) == (Coins.BONK, Coins.SOL)
        sold[wallet.address] = values["amount"]
        return receipt

    monkeypatch.setattr(AsyncWallet, "TokenBalance", TokenBalance)
    monkeypatch.setattr(AsyncWallet, "Swap", Swap)
    outcomes = await solana.SellAll(wallets, mint=Coins.BONK, keep=100, attempts=1)

    assert sold == {wallets[0].address: 400}
    assert [outcome.result for outcome in outcomes] == [receipt, None, None]
    assert [outcome.item for outcome in outcomes.failed] == [wallets[2]]
