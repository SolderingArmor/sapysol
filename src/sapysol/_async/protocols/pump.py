"""pump.fun: tokens that are still on their bonding curve::

    curve = await solana.pump.Curve(mint)
    await curve.Swap(wallet, pay=Coins.SOL, amount=Sol(0.01))   # buy
    await curve.Swap(wallet, pay=mint, amount=...)             # sell

Tokens leave the curve when it is complete. After that, use ``Wallet.Swap``."""

from __future__ import annotations

from solders.instruction import Instruction
from solders.pubkey import Pubkey

from ...idl.codec import Record
from ...keys import AddressLike, ToAddress
from ...network import Coins
from ..client import AsyncSapysol
from ..program import AsyncProgram
from ..token import AsyncToken
from ._bundled import BundledProgram
from ._exchange import AsyncExchange

PROGRAM: Pubkey = Pubkey.from_string("6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P")


class AsyncPumpCurve(AsyncExchange):
    """The bonding curve of a token."""

    smallestMinimum = 1
    usesWrappedSol = False

    def __init__(self, solana: AsyncSapysol, mint: Pubkey, state: Record) -> None:
        self.quoteMint: Pubkey = Coins.SOL if state.quoteMint == Pubkey.default() else state.quoteMint
        """What the token is traded for; nearly always SOL."""

        super().__init__(solana=solana, mints=(mint, self.quoteMint))
        self.mint: Pubkey = mint
        self.state: Record = state

    @classmethod
    async def Load(cls, solana: AsyncSapysol, mint: AddressLike) -> AsyncPumpCurve:
        """The curve of a token. ``LookupError`` if it is not a token of pump.fun."""
        key: Pubkey = ToAddress(mint)
        pump: AsyncProgram = solana.pump.program
        return cls(solana=solana, mint=key, state=await pump.BondingCurve.At(pump.Derive("bonding-curve", key)))

    @property
    def isComplete(self) -> bool:
        """True if the token has left the curve, and cannot be traded here any more."""
        return bool(self.state.complete)

    async def _SwapInstructions(self, owner: Pubkey, pay: AsyncToken, receive: AsyncToken, amount: int,
                                minimum: int) -> list[Instruction]:
        """Buy for an exact amount of SOL, or sell an exact amount of tokens."""
        pump: AsyncProgram = self.solana.pump.program
        settings: Record = await pump.Global.At(pump.Derive("global"))
        feeRecipient: Pubkey = settings.reservedFeeRecipient if self.state.isMayhemMode else settings.feeRecipient
        base, quote = [await self.solana.Token(mint) for mint in self.mints]
        # Everything that is not here is derived from the IDL.
        accounts: dict[str, Pubkey] = {
            "baseMint": base.address, "quoteMint": quote.address, "baseTokenProgram": base.program,
            "quoteTokenProgram": quote.program, "feeRecipient": feeRecipient,
            "buybackFeeRecipient": settings.buybackFeeRecipients[0], "user": owner,
            "associatedBaseUser": base.AccountOf(owner), "associatedQuoteUser": quote.AccountOf(owner)}

        if pay.address == quote.address:
            return [await pump.BuyExactQuoteInV2.Instruction(**accounts, spendableQuoteIn=amount,
                                                             minTokensOut=minimum)]

        return [await pump.SellV2.Instruction(**accounts, amount=amount, minSolOutput=minimum)]


class AsyncPump:
    """``solana.pump``."""

    def __init__(self, solana: AsyncSapysol) -> None:
        self._solana: AsyncSapysol = solana

    @property
    def program(self) -> AsyncProgram:
        """Everything that the program offers, such as creating tokens."""
        return BundledProgram(solana=self._solana, name="pump", address=PROGRAM)

    async def Curve(self, mint: AddressLike) -> AsyncPumpCurve:
        """The curve of a token. ``LookupError`` if it is not a token of pump.fun."""
        return await AsyncPumpCurve.Load(solana=self._solana, mint=mint)
