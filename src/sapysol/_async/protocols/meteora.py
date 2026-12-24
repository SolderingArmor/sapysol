"""Meteora's DLMM pools::

    pool = await solana.meteora.Pool("BGm1tav58oGcsQJehL9WXBFXF7D27vZsKefj4xJKD5Y")
    await pool.Swap(wallet, pay=Coins.SOL, amount=Sol(0.01))

Everything else, such as adding liquidity, is in ``solana.meteora.program``."""

from __future__ import annotations

from solana.rpc.models import MemcmpOpts
from solders.account import Account
from solders.instruction import AccountMeta, Instruction
from solders.pubkey import Pubkey

from ...idl.codec import Record
from ...keys import AddressLike, ToAddress
from ..client import AsyncSapysol
from ..program import AsyncProgram
from ..token import AsyncToken
from ._bundled import BundledProgram
from ._exchange import AsyncExchange

PROGRAM: Pubkey = Pubkey.from_string("LBUZKhRxPF3XUpBCjp4YzTKgLccjZhTSDM9YuVaPwxo")

BINS_PER_ARRAY: int = 70

_MINT_X_OFFSET: int = 88
_MINT_Y_OFFSET: int = 120
_BITMAP_WORD_BITS: int = 64
_BITMAP_ARRAYS: int = 512  # the pool itself knows the arrays from -512 to 511
_ARRAYS_PER_SWAP: int = 4
_ARRAYS_TO_TRY: int = 30


class AsyncMeteoraPool(AsyncExchange):
    """A pool of the tokens X and Y, with its liquidity in bins, one for each price."""

    def __init__(self, solana: AsyncSapysol, address: Pubkey, state: Record) -> None:
        super().__init__(solana=solana, mints=(state.tokenXMint, state.tokenYMint))
        self.address: Pubkey = address
        self.state: Record = state
        """The pool as it was when it was loaded; ``Refresh()`` reads it again."""

    @classmethod
    async def Load(cls, solana: AsyncSapysol, address: AddressLike) -> AsyncMeteoraPool:
        """The pool at an address."""
        key: Pubkey = ToAddress(address)
        return cls(solana=solana, address=key, state=await solana.meteora.program.LbPair.At(key))

    @classmethod
    async def Find(cls, solana: AsyncSapysol, mintA: AddressLike, mintB: AddressLike) -> list[AsyncMeteoraPool]:
        """All pools of two tokens. Many public servers refuse this search."""
        first, second = str(ToAddress(mintA)), str(ToAddress(mintB))
        pools: list[AsyncMeteoraPool] = []

        for mintX, mintY in ((first, second), (second, first)):
            filters: list[int | MemcmpOpts] = [MemcmpOpts(offset=_MINT_X_OFFSET, bytes=mintX),
                                               MemcmpOpts(offset=_MINT_Y_OFFSET, bytes=mintY)]
            found: dict[Pubkey, Record] = await solana.meteora.program.LbPair.All(filters)
            pools += [cls(solana=solana, address=address, state=state) for address, state in found.items()]

        return pools

    async def Refresh(self) -> None:
        """Read the pool again."""
        self.state = await self.solana.meteora.program.LbPair.At(self.address)

    async def Price(self) -> float:
        """The current price of one X in Y, roughly. Use ``Quote`` for real amounts."""
        tokenX, tokenY = [await self.solana.Token(mint) for mint in self.mints]
        raw: float = (1 + self.state.binStep / 10_000) ** self.state.activeId
        return float(raw * 10 ** (tokenX.decimals - tokenY.decimals))

    async def _SwapInstructions(self, owner: Pubkey, pay: AsyncToken, receive: AsyncToken, amount: int,
                                minimum: int) -> list[Instruction]:
        """The swap, with the bins that it can reach from the current price."""
        await self.Refresh()
        dlmm: AsyncProgram = self.solana.meteora.program
        tokenX, tokenY = [await self.solana.Token(mint) for mint in self.mints]
        isSellingX: bool = pay.address == tokenX.address
        extension: Pubkey = dlmm.Derive("bitmap", self.address)
        arrays: list[Pubkey] = [self._BinArray(index) for index in self._ArrayIndexes(isSellingX)]
        extensionAccount, *arrayAccounts = await self.solana.Accounts([extension, *arrays])
        existing: list[Pubkey] = [address for address, account in zip(arrays, arrayAccounts) if account is not None]
        instruction: Instruction = await dlmm.Swap2.Instruction(
            lbPair=self.address, binArrayBitmapExtension=_IfThere(address=extension, account=extensionAccount),
            reserveX=self.state.reserveX, reserveY=self.state.reserveY, userTokenIn=pay.AccountOf(owner),
            userTokenOut=receive.AccountOf(owner), tokenXMint=tokenX.address, tokenYMint=tokenY.address,
            oracle=self.state.oracle, user=owner, tokenXProgram=tokenX.program, tokenYProgram=tokenY.program,
            amountIn=amount, minAmountOut=minimum, remainingAccountsInfo={"slices": []},
            remainingAccounts=[AccountMeta(pubkey=address, is_signer=False, is_writable=True)
                               for address in existing[:_ARRAYS_PER_SWAP]])
        return [instruction]

    def _ArrayIndexes(self, isSellingX: bool) -> list[int]:
        """The arrays of bins that a swap comes to, nearest first. Selling X moves the price down."""
        step: int = -1 if isSellingX else 1
        current: int = self.state.activeId // BINS_PER_ARRAY
        ahead: list[int] = [current + step * distance for distance in range(1, 2 * _BITMAP_ARRAYS)]
        used: list[int] = [index for index in ahead if self._IsUsed(index)]
        outside: list[int] = [index for index in ahead if not -_BITMAP_ARRAYS <= index < _BITMAP_ARRAYS]
        return [current, *used, *outside][:_ARRAYS_TO_TRY]

    def _IsUsed(self, index: int) -> bool:
        """True if the pool says that there is liquidity in an array of bins."""
        position: int = index + _BITMAP_ARRAYS

        if not 0 <= position < 2 * _BITMAP_ARRAYS:
            return False

        word: int = self.state.binArrayBitmap[position // _BITMAP_WORD_BITS]
        return bool(word >> (position % _BITMAP_WORD_BITS) & 1)

    def _BinArray(self, index: int) -> Pubkey:
        """The address of an array of bins."""
        return self.solana.meteora.program.Derive("bin_array", self.address,
                                           index.to_bytes(length=8, byteorder="little", signed=True))


class AsyncMeteora:
    """``solana.meteora``."""

    def __init__(self, solana: AsyncSapysol) -> None:
        self._solana: AsyncSapysol = solana

    @property
    def program(self) -> AsyncProgram:
        """Everything that the program offers."""
        return BundledProgram(solana=self._solana, name="meteora_dlmm", address=PROGRAM)

    async def Pool(self, address: AddressLike) -> AsyncMeteoraPool:
        """The pool at an address."""
        return await AsyncMeteoraPool.Load(solana=self._solana, address=address)

    async def Pools(self, mintA: AddressLike, mintB: AddressLike) -> list[AsyncMeteoraPool]:
        """All pools of two tokens. Many public servers refuse this search."""
        return await AsyncMeteoraPool.Find(solana=self._solana, mintA=mintA, mintB=mintB)


def _IfThere(address: Pubkey, account: Account | None) -> Pubkey | None:
    """The address, if there is an account."""
    return address if account is not None else None
