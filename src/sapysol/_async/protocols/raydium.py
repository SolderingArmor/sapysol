"""Raydium's standard pools (AMM v4), without Raydium's web API::

    pool = await solana.raydium.Pool("879F697iuDJGMevRkRcnW21fcXiAeLJK1ffsw2ATebce")
    await pool.Swap(wallet, pay=Coins.SOL, amount=Sol(0.01))

The address of a pool can also be calculated from its OpenBook market, before
the pool exists: ``await solana.raydium.PoolOfMarket(...)``."""

from __future__ import annotations

from solders.account import Account
from solders.instruction import AccountMeta, Instruction
from solders.pubkey import Pubkey

from ...keys import AddressLike, ToAddress
from ..client import AsyncSapysol
from ..token import AsyncToken
from ._exchange import AsyncExchange

PROGRAM: Pubkey = Pubkey.from_string("675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8")
AUTHORITY: Pubkey = Pubkey.find_program_address([b"amm authority"], PROGRAM)[0]

_POOL_SIZE: int = 752
_BASE_VAULT: int = 336
_QUOTE_VAULT: int = 368
_BASE_MINT: int = 400
_QUOTE_MINT: int = 432

_MARKET_BASE_MINT: int = 53
_MARKET_QUOTE_MINT: int = 85

_SWAP_BASE_IN_V2: int = 16  # needs no accounts of the OpenBook market, unlike number 9


class AsyncRaydiumPool(AsyncExchange):
    """A pool of two tokens."""

    def __init__(self, solana: AsyncSapysol, address: Pubkey, mints: tuple[Pubkey, Pubkey],
                 vaults: tuple[Pubkey, Pubkey]) -> None:
        super().__init__(solana=solana, mints=mints)
        self.address: Pubkey = address
        self.vaults: tuple[Pubkey, Pubkey] = vaults

    @classmethod
    async def Load(cls, solana: AsyncSapysol, address: AddressLike) -> AsyncRaydiumPool:
        """The pool at an address."""
        key: Pubkey = ToAddress(address)
        account: Account | None = await solana.Account(key)

        if account is None:
            raise LookupError(f"there is no pool at {key}")

        data: bytes = bytes(account.data)

        if account.owner != PROGRAM or len(data) != _POOL_SIZE:
            raise ValueError(f"the account at {key} is not a pool of Raydium AMM v4")

        return cls(solana=solana, address=key,
                   mints=(_AddressAt(data=data, offset=_BASE_MINT), _AddressAt(data=data, offset=_QUOTE_MINT)),
                   vaults=(_AddressAt(data=data, offset=_BASE_VAULT), _AddressAt(data=data, offset=_QUOTE_VAULT)))

    @classmethod
    async def FromMarket(cls, solana: AsyncSapysol, market: AddressLike) -> AsyncRaydiumPool:
        """The pool of an OpenBook market. The market must exist; the pool need
        not, but swaps fail until it does."""
        key: Pubkey = ToAddress(market)
        account: Account | None = await solana.Account(key)

        if account is None:
            raise LookupError(f"there is no market at {key}")

        data: bytes = bytes(account.data)
        return cls(solana=solana, address=_Derive(market=key, seed="amm_associated_seed"),
                   mints=(_AddressAt(data=data, offset=_MARKET_BASE_MINT),
                          _AddressAt(data=data, offset=_MARKET_QUOTE_MINT)),
                   vaults=(_Derive(market=key, seed="coin_vault_associated_seed"),
                           _Derive(market=key, seed="pc_vault_associated_seed")))

    async def _SwapInstructions(self, owner: Pubkey, pay: AsyncToken, receive: AsyncToken, amount: int,
                                minimum: int) -> list[Instruction]:
        """Raydium takes the direction from the token accounts."""
        accounts: list[AccountMeta] = [
            AccountMeta(pubkey=pay.program, is_signer=False, is_writable=False),
            AccountMeta(pubkey=self.address, is_signer=False, is_writable=True),
            AccountMeta(pubkey=AUTHORITY, is_signer=False, is_writable=False),
            AccountMeta(pubkey=self.vaults[0], is_signer=False, is_writable=True),
            AccountMeta(pubkey=self.vaults[1], is_signer=False, is_writable=True),
            AccountMeta(pubkey=pay.AccountOf(owner), is_signer=False, is_writable=True),
            AccountMeta(pubkey=receive.AccountOf(owner), is_signer=False, is_writable=True),
            AccountMeta(pubkey=owner, is_signer=True, is_writable=False),
        ]
        data: bytes = bytes([_SWAP_BASE_IN_V2]) + _U64(amount) + _U64(minimum)
        return [Instruction(program_id=PROGRAM, accounts=accounts, data=data)]


class AsyncRaydium:
    """``solana.raydium``."""

    def __init__(self, solana: AsyncSapysol) -> None:
        self._solana: AsyncSapysol = solana

    async def Pool(self, address: AddressLike) -> AsyncRaydiumPool:
        """The pool at an address."""
        return await AsyncRaydiumPool.Load(solana=self._solana, address=address)

    async def PoolOfMarket(self, market: AddressLike) -> AsyncRaydiumPool:
        """The pool of an OpenBook market, which may not exist yet."""
        return await AsyncRaydiumPool.FromMarket(solana=self._solana, market=market)


def _Derive(market: Pubkey, seed: str) -> Pubkey:
    """An address that belongs to the pool of a market."""
    return Pubkey.find_program_address([bytes(PROGRAM), bytes(market), seed.encode()], PROGRAM)[0]


def _AddressAt(data: bytes, offset: int) -> Pubkey:
    """An address in the data of an account."""
    return Pubkey.from_bytes(data[offset:offset + 32])


def _U64(value: int) -> bytes:
    """A number as eight bytes."""
    return value.to_bytes(length=8, byteorder="little")
