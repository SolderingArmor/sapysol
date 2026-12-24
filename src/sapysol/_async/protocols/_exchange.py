"""What all exchanges have in common.

Quotes do not come from a copy of an exchange's math, which would be wrong
after its next update. They are simulations of the real swap."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar

from solders.instruction import Instruction
from solders.pubkey import Pubkey

from ...keys import AddressLike, ToAddress
from ...network import Coins
from ...tokens import ReadAmount, UnwrapInstruction, WrapInstructions
from ...transactions import Receipt, SendOptions, Simulation, WatchedAccount
from ...units import CheckAmount
from ..client import AsyncSapysol
from ..token import AsyncToken
from ..wallet import AsyncWallet

_ALL_BPS: int = 10_000
_FEE_PER_SIGNATURE: int = 5000


class AsyncExchange(ABC):
    """A place to swap two tokens. ``Coins.SOL`` stands for SOL: it is wrapped and unwrapped as needed."""

    smallestMinimum: ClassVar[int] = 0
    """The smallest "at least this much" that the program accepts."""

    usesWrappedSol: ClassVar[bool] = True
    """False if the program takes and gives SOL itself."""

    def __init__(self, solana: AsyncSapysol, mints: tuple[Pubkey, Pubkey]) -> None:
        self.solana: AsyncSapysol = solana
        self.mints: tuple[Pubkey, Pubkey] = mints
        """The two tokens."""

    @abstractmethod
    async def _SwapInstructions(self, owner: Pubkey, pay: AsyncToken, receive: AsyncToken, amount: int,
                                minimum: int) -> list[Instruction]:
        """The swap itself, between the token accounts of ``owner``."""

    async def Quote(self, owner: AddressLike, pay: AddressLike, amount: int) -> int:
        """What the wallet ``owner`` would receive now, in smallest units.

        This simulates the swap, so ``owner`` must have what it pays."""
        wallet: Pubkey = ToAddress(owner)
        paid, received = await self._Tokens(pay)
        instructions: list[Instruction] = await self._PreparedSwap(owner=wallet, pay=paid, receive=received,
                                                                   amount=amount, minimum=self.smallestMinimum)

        if received.address == Coins.SOL and not self.usesWrappedSol:
            return await self._QuoteSol(owner=wallet, instructions=instructions)

        account: Pubkey = received.AccountOf(wallet)
        before: int = await received.Balance(wallet)
        simulation: Simulation = await self.solana.Simulate(*instructions, payer=wallet, watch=[account])
        after: WatchedAccount | None = simulation.accounts.get(account)
        return (ReadAmount(after.data) if after is not None else 0) - before

    async def _QuoteSol(self, owner: Pubkey, instructions: list[Instruction]) -> int:
        """The SOL that a swap gives to the wallet itself."""
        before: int = await self.solana.Balance(owner)
        simulation: Simulation = await self.solana.Simulate(*instructions, payer=owner, watch=[owner])
        after: WatchedAccount | None = simulation.accounts.get(owner)
        # The wallet pays the fee as well, which is not part of the price.
        return (after.lamports if after is not None else 0) - before + _FEE_PER_SIGNATURE

    async def SwapInstructions(self, owner: AddressLike, pay: AddressLike, amount: int,
                               minimum: int) -> list[Instruction]:
        """The complete swap, to send it together with other instructions.

        It fails if ``owner`` would receive less than ``minimum``."""
        wallet: Pubkey = ToAddress(owner)
        paid, received = await self._Tokens(pay)
        instructions: list[Instruction] = await self._PreparedSwap(
            owner=wallet, pay=paid, receive=received, amount=amount, minimum=max(minimum, self.smallestMinimum))

        if self.usesWrappedSol and Coins.SOL in self.mints:
            instructions.append(UnwrapInstruction(wallet))

        return instructions

    async def Swap(self, wallet: AsyncWallet, pay: AddressLike, amount: int, *, slippageBps: int = 100,
                   minimum: int | None = None, options: SendOptions | None = None) -> Receipt:
        """Swap, and wait until it is confirmed.

        ``slippageBps`` is how much worse than quoted the price may get, in
        hundredths of a percent. ``minimum`` sets a limit directly instead,
        and saves the quote. If SOL is traded, all wrapped SOL of the wallet
        is unwrapped at the end."""
        if not 0 <= slippageBps < _ALL_BPS:
            raise ValueError(f"slippageBps must be from 0 to {_ALL_BPS - 1}, not {slippageBps}")

        limit: int = minimum if minimum is not None else (
            await self.Quote(owner=wallet, pay=pay, amount=amount) * (_ALL_BPS - slippageBps) // _ALL_BPS)
        instructions: list[Instruction] = await self.SwapInstructions(
            owner=wallet, pay=pay, amount=amount, minimum=limit)
        return await wallet.Send(*instructions, options=options)

    async def _PreparedSwap(self, owner: Pubkey, pay: AsyncToken, receive: AsyncToken, amount: int,
                            minimum: int) -> list[Instruction]:
        """The swap, after wrapping SOL and creating the token account to receive in."""
        setup: list[Instruction] = []

        if self.usesWrappedSol or receive.address != Coins.SOL:
            setup.append(receive.CreateAccountInstruction(owner=owner, payer=owner))

        if self.usesWrappedSol and pay.address == Coins.SOL:
            setup += WrapInstructions(owner=owner, lamports=amount)

        return [*setup, *await self._SwapInstructions(owner=owner, pay=pay, receive=receive, amount=CheckAmount(amount),
                                                      minimum=minimum)]

    async def _Tokens(self, pay: AddressLike) -> tuple[AsyncToken, AsyncToken]:
        """The token to pay with, and the other one."""
        mint: Pubkey = ToAddress(pay)

        if mint not in self.mints:
            raise ValueError(f"{mint} is not traded here, only {self.mints[0]} and {self.mints[1]}")

        other: Pubkey = self.mints[1] if mint == self.mints[0] else self.mints[0]
        return await self.solana.Token(mint), await self.solana.Token(other)
