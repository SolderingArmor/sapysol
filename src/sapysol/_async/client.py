"""``Sapysol``: a connection to Solana that sends transactions reliably."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Coroutine, Mapping, Sequence
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any, Self, TypeVar

from httpx2 import HTTPStatusError, TransportError
from solana.exceptions import SolanaRpcException
from solana.rpc.async_api import AsyncClient
from solana.rpc.commitment import Commitment
from solana.rpc.core import RPCException
from solana.rpc.models import MemcmpOpts, TxOpts
from solders.account import Account as AccountData
from solders.address_lookup_table_account import AddressLookupTable, AddressLookupTableAccount
from solders.hash import Hash
from solders.instruction import Instruction
from solders.keypair import Keypair
from solders.message import MessageV0
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.transaction import VersionedTransaction
from solders.transaction_status import TransactionConfirmationStatus, TransactionStatus
from spl.token.constants import TOKEN_PROGRAM_ID

from ..errors import RpcError, TransactionExpired, TransactionUnknown
from ..keys import AddressLike, KeypairFromPhrase, KeypairLike, LoadKeypairs, ToAddress, ToKeypair
from ..many import Outcomes
from ..network import ChainTime, Coins, Network
from ..transactions import (
    MAX_COMPUTE_UNITS,
    BudgetInstructions,
    CheckSize,
    CompileMessage,
    HasBudget,
    ReadFailure,
    Receipt,
    SendOptions,
    Sign,
    Simulation,
    Unsigned,
    WatchedAccount,
)
from ._platform import Run, Sleep
from .jupiter import AsyncJupiter

if TYPE_CHECKING:
    # Methods such as `Token` have the names of the classes that they return.
    from ..tokens import TokenAccount
    from .program import AsyncProgram as ProgramType
    from .protocols.jupiterClaims import AsyncJupiterClaims
    from .protocols.jupiterDao import AsyncJupiterDao
    from .protocols.metaplex import AsyncMetaplex
    from .protocols.meteora import AsyncMeteora
    from .protocols.pump import AsyncPump
    from .protocols.raydium import AsyncRaydium
    from .protocols.solmail import AsyncSolmail
    from .token import AsyncToken as TokenType
    from .wallet import AsyncWallet as WalletType

logger: logging.Logger = logging.getLogger("sapysol")

Result = TypeVar("Result")

CLOCK_SYSVAR: Pubkey = Pubkey.from_string("SysvarC1ock11111111111111111111111111111111")

_ACCOUNTS_PER_REQUEST: int = 100
_NEWEST_TRANSACTION_VERSION: int = 1
_BLOCKS_PER_BLOCKHASH: int = 150
_SECONDS_BETWEEN_CHECKS: float = 0.7
_SECONDS_BETWEEN_EXPIRY_CHECKS: float = 5
_RETRY_WAITS: tuple[float, ...] = (0.5, 1, 2, 4, 8)
_TOO_MANY_REQUESTS: int = 429
_FIRST_SERVER_ERROR: int = 500

_CONFIRMATION_LEVELS: dict[str, int] = {"processed": 0, "confirmed": 1, "finalized": 2}


class AsyncSapysol:
    """A connection to Solana. Everything starts here::

        solana = AsyncSapysol()                               # mainnet
        solana = AsyncSapysol(Network.DEVNET)
        solana = AsyncSapysol("https://my-rpc.example", rateLimit=10)

        wallet = solana.Wallet("path/to/keypair.json")
        usdc = await solana.Token(solana.coins.USDC)
        curve = await solana.pump.Curve(mint)

    One connection can be used by many threads at once.

    - ``rateLimit``: requests per second that the server allows; 0 is no limit.
    - ``broadcastUrls``: more RPC servers that every transaction is sent to.
    - ``options``: how to send transactions, unless a call says otherwise.
    - ``jupiterKey``: an API key for faster swaps, free at https://developers.jup.ag/portal.
    """

    def __init__(self, network: Network | str = Network.MAINNET, *, commitment: str = "confirmed",
                 timeout: float = 30, rateLimit: float = 0, headers: Mapping[str, str] | None = None,
                 broadcastUrls: Sequence[str] = (), options: SendOptions | None = None,
                 jupiterKey: str | None = None) -> None:
        self.network: Network = Network.Find(network) if isinstance(network, str) else network
        self.commitment: Commitment = Commitment(commitment)
        self.options: SendOptions = options or SendOptions()
        self.jupiter: AsyncJupiter = AsyncJupiter(jupiterKey)
        """Prices and swaps of Jupiter, for all wallets."""

        self.programs: dict[Pubkey, ProgramType] = {}
        """Programs loaded with ``Program(...)``: their errors and events are decoded."""

        self._tokens: dict[Pubkey, TokenType] = {}
        self._lock: threading.Lock = threading.Lock()
        self._client: AsyncClient = _Connect(url=self.network.url, commitment=self.commitment, timeout=timeout,
                                             rateLimit=rateLimit, headers=dict(headers or {}))
        self._broadcastClients: list[AsyncClient] = [
            _Connect(url=Network.Find(other).url, commitment=self.commitment, timeout=timeout, rateLimit=0, headers={})
            for other in broadcastUrls]

    @property
    def coins(self) -> Coins:
        """The mints of well-known tokens on this network."""
        return self.network.coins

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, errorType: type[BaseException] | None, error: BaseException | None,
                        traceback: TracebackType | None) -> None:
        await self.Close()

    def __repr__(self) -> str:
        # Only the host: the rest of the URL often contains an API key.
        host: str = self.network.url.partition("://")[2].partition("/")[0].partition("?")[0]
        return f"<Sapysol {self.network.name}: {host.rpartition('@')[2]}>"

    async def Close(self) -> None:
        """Close the connections. Not needed at the end of a script."""
        for client in [self._client, *self._broadcastClients]:
            await Run(client.close())

        await self.jupiter.Close()

    async def Call(self, request: Callable[[AsyncClient], Coroutine[Any, Any, Result]]) -> Result:
        """Any request of solana-py's ``AsyncClient``, without async::

            solana.Call(lambda client: client.get_epoch_info())

        Waits and tries again if the server is busy or cannot be reached."""
        for wait in (*_RETRY_WAITS, None):
            try:
                return await Run(request(self._client))
            except RPCException as error:
                raise _Refused(error) from error
            except SolanaRpcException as error:
                if wait is None or not _IsTemporary(error):
                    raise RpcError(f"{self!r}: {error.__cause__ or error}", code=_HttpStatus(error)) from error

                logger.debug("%r: %s; trying again in %s s", self, error, wait)
                await Sleep(wait)

        raise AssertionError("unreachable")

    # ---- reading ----

    async def Account(self, address: AddressLike) -> AccountData | None:
        """The account at an address, or None if there is none."""
        return (await self.Accounts([address]))[0]

    async def Accounts(self, addresses: Sequence[AddressLike]) -> list[AccountData | None]:
        """Any number of accounts, in the same order. None where there is no account."""
        keys: list[Pubkey] = [ToAddress(address) for address in addresses]
        found: list[AccountData | None] = []

        for start in range(0, len(keys), _ACCOUNTS_PER_REQUEST):
            chunk: list[Pubkey] = keys[start:start + _ACCOUNTS_PER_REQUEST]
            found += await self._AccountChunk(chunk)

        return found

    async def _AccountChunk(self, keys: list[Pubkey]) -> list[AccountData | None]:
        """Up to 100 accounts."""
        return list((await self.Call(lambda client: client.get_multiple_accounts(keys))).value)

    async def ProgramAccounts(self, program: AddressLike,
                              filters: Sequence[int | MemcmpOpts] = ()) -> dict[Pubkey, AccountData]:
        """All accounts of a program. ``filters`` are sizes in bytes, and solana-py's ``MemcmpOpts``."""
        owner: Pubkey = ToAddress(program)
        found = await self.Call(lambda client: client.get_program_accounts(owner, filters=list(filters) or None))
        return {entry.pubkey: entry.account for entry in found.value}

    async def Balance(self, address: AddressLike) -> int:
        """Lamports at an address."""
        key: Pubkey = ToAddress(address)
        return int((await self.Call(lambda client: client.get_balance(key))).value)

    async def MinimumBalance(self, size: int) -> int:
        """Lamports that an account with ``size`` bytes of data must hold."""
        return int((await self.Call(lambda client: client.get_minimum_balance_for_rent_exemption(size))).value)

    async def Clock(self) -> ChainTime:
        """The time on the chain."""
        account: AccountData | None = await self.Account(CLOCK_SYSVAR)

        if account is None:
            raise RpcError("the server has no clock account")

        data: bytes = bytes(account.data)
        return ChainTime(slot=int.from_bytes(data[0:8], byteorder="little"),
                         epoch=int.from_bytes(data[16:24], byteorder="little"),
                         unixTime=int.from_bytes(data[32:40], byteorder="little", signed=True))

    async def LookupTable(self, address: AddressLike) -> AddressLookupTableAccount:
        """An address lookup table, for ``Send(..., lookupTables=[table])``."""
        key: Pubkey = ToAddress(address)
        account: AccountData | None = await self.Account(key)

        if account is None:
            raise LookupError(f"there is no lookup table at {key}")

        table: AddressLookupTable = AddressLookupTable.deserialize(bytes(account.data))
        return AddressLookupTableAccount(key, table.addresses)

    async def TokenAccounts(self, owner: AddressLike) -> list[TokenAccount]:
        """All token accounts of a wallet, of both token programs."""
        from .token import FindTokenAccounts

        return await FindTokenAccounts(solana=self, owner=owner)

    async def Balances(self, owners: Sequence[AddressLike], mint: AddressLike | None = None) -> dict[Pubkey, int]:
        """The balances of many wallets, in smallest units, with one request per 100 wallets.

        Without ``mint``, this is their SOL plus wrapped SOL."""
        from .wallet import ReadBalances

        return await ReadBalances(solana=self, owners=owners, mint=Coins.SOL if mint is None else mint)

    # ---- wallets, tokens and programs ----

    def Wallet(self, keypair: KeypairLike) -> WalletType:
        """A wallet: ``solana.Wallet("path/to/keypair.json")``.

        Also takes a secret key in base58, its bytes, or a ``Keypair``."""
        from .wallet import AsyncWallet

        return AsyncWallet(solana=self, keypair=keypair)

    def Wallets(self, folder: str | Path) -> list[WalletType]:
        """One wallet for every ``.json`` file in a folder."""
        return [self.Wallet(keypair) for keypair in LoadKeypairs(folder)]

    def WalletFromPhrase(self, phrase: str, password: str = "") -> WalletType:
        """The first account of a seed phrase."""
        return self.Wallet(KeypairFromPhrase(phrase=phrase, password=password))

    async def SellAll(self, wallets: Sequence[WalletType], mint: AddressLike, receive: AddressLike = Coins.SOL, *,
                      keep: int = 0, slippageBps: int = 50, workers: int = 4, attempts: int = 3,
                      options: SendOptions | None = None) -> Outcomes[WalletType, Receipt | None]:
        """Sell a token from many wallets through Jupiter.

        Each wallet keeps ``keep`` units. The result is None for wallets that
        have nothing to sell. Without ``jupiterKey``, this takes at least two
        seconds per wallet."""
        from .wallet import SellFromAll

        return await SellFromAll(wallets=wallets, mint=mint, receive=receive, keep=keep, slippageBps=slippageBps,
                                 workers=workers, attempts=attempts, options=options)

    async def Token(self, mint: AddressLike) -> TokenType:
        """A token by the address of its mint. Its facts are read only once."""
        from .token import AsyncToken

        key: Pubkey = ToAddress(mint)

        with self._lock:
            known: TokenType | None = self._tokens.get(key)

        if known is not None:
            return known

        token: TokenType = await AsyncToken.Load(solana=self, mint=key)

        with self._lock:
            return self._tokens.setdefault(key, token)

    async def CreateToken(self, authority: KeypairLike, decimals: int = 9, *, mint: Keypair | None = None,
                          freezeAuthority: AddressLike | None = None, program: AddressLike = TOKEN_PROGRAM_ID,
                          options: SendOptions | None = None) -> TokenType:
        """Create a new token::

            token = await solana.CreateToken(authority=wallet, decimals=6)
            await token.MintTo(target=wallet, amount=token.Units(1000), authority=wallet)

        ``authority`` pays, and can mint."""
        from .token import CreateNewToken

        return await CreateNewToken(solana=self, authority=ToKeypair(authority), decimals=decimals, mint=mint,
                                    freezeAuthority=freezeAuthority, program=program, options=options)

    async def Program(self, address: AddressLike | None = None,
                      idl: Mapping[str, Any] | str | Path | None = None) -> ProgramType:
        """A program to call by the names in its IDL::

            counter = await solana.Program("Count...")           # with the IDL that is on the chain
            counter = await solana.Program(idl="counter.json")   # with a file

        The address can be left out if the IDL has it."""
        from .program import LoadProgram

        program: ProgramType = await LoadProgram(solana=self, address=address, idl=idl)
        self.programs[program.address] = program
        return program

    # ---- protocols ----

    @property
    def raydium(self) -> AsyncRaydium:
        """Pools of Raydium AMM v4."""
        from .protocols.raydium import AsyncRaydium

        return AsyncRaydium(self)

    @property
    def meteora(self) -> AsyncMeteora:
        """Pools of Meteora DLMM."""
        from .protocols.meteora import AsyncMeteora

        return AsyncMeteora(self)

    @property
    def pump(self) -> AsyncPump:
        """Tokens on the bonding curves of pump.fun."""
        from .protocols.pump import AsyncPump

        return AsyncPump(self)

    @property
    def jupiterDao(self) -> AsyncJupiterDao:
        """Votes of the Jupiter DAO."""
        from .protocols.jupiterDao import AsyncJupiterDao

        return AsyncJupiterDao(self)

    @property
    def jupiterClaims(self) -> AsyncJupiterClaims:
        """Tokens that Jupiter distributes."""
        from .protocols.jupiterClaims import AsyncJupiterClaims

        return AsyncJupiterClaims(self)

    @property
    def metaplex(self) -> AsyncMetaplex:
        """Metadata of tokens and NFTs."""
        from .protocols.metaplex import AsyncMetaplex

        return AsyncMetaplex(self)

    @property
    def solmail(self) -> AsyncSolmail:
        """Mail on Solana."""
        from .protocols.solmail import AsyncSolmail

        return AsyncSolmail(self)

    # ---- for tests ----

    async def Airdrop(self, address: AddressLike, lamports: int) -> None:
        """Create SOL out of nothing. Not on mainnet, sadly."""
        key: Pubkey = ToAddress(address)
        signature: Signature = (await self.Call(lambda client: client.request_airdrop(key, lamports))).value
        await self._Wait(signature=signature, raw=None, lastBlock=None, options=self.options)

    # ---- transactions ----

    async def Simulate(self, *instructions: Instruction, payer: AddressLike,
                       lookupTables: Sequence[AddressLookupTableAccount] = (),
                       watch: Sequence[AddressLike] = ()) -> Simulation:
        """Run instructions without changing anything. No signatures are needed.

        ``watch`` are accounts to show as they would be afterwards."""
        budget: list[Instruction] = [] if HasBudget(instructions) else BudgetInstructions(
            unitLimit=MAX_COMPUTE_UNITS, priorityFee=0)
        message: MessageV0 = CompileMessage(instructions=[*budget, *instructions], payer=ToAddress(payer),
                                            blockhash=Hash.default(), lookupTables=lookupTables)
        CheckSize(message)
        return await self._Simulate(message=message, watch=[ToAddress(address) for address in watch])

    async def _Simulate(self, message: MessageV0, watch: list[Pubkey]) -> Simulation:
        """Simulate a message with the newest blockhash."""
        found = (await self.Call(lambda client: client.simulate_transaction(
            Unsigned(message), replace_recent_blockhash=True, commitment=self.commitment,
            accounts_addresses=watch or None))).value
        logs: list[str] = list(found.logs or [])

        if found.err is not None:
            raise ReadFailure(error=found.err, logs=logs, knownErrors=self._KnownErrors())

        accounts: dict[Pubkey, WatchedAccount | None] = {}

        for address, account in zip(watch, found.accounts or []):
            accounts[address] = None if account is None else WatchedAccount(lamports=account.lamports,
                                                                            data=bytes(account.data))

        return Simulation(units=int(found.units_consumed or 0), logs=logs, accounts=accounts)

    async def Send(self, *instructions: Instruction, payer: KeypairLike, signers: Sequence[Keypair] = (),
                   lookupTables: Sequence[AddressLookupTableAccount] = (),
                   options: SendOptions | None = None) -> Receipt:
        """Send instructions in one transaction, and wait until it is confirmed.

        They are simulated first, so most mistakes cost no fee. Raises
        ``TransactionFailed``, ``TransactionExpired`` or ``TransactionUnknown``."""
        chosen: SendOptions = options or self.options
        payingKeypair: Keypair = ToKeypair(payer)
        complete: list[Instruction] = await self._WithBudget(
            instructions=list(instructions), payer=payingKeypair.pubkey(), lookupTables=lookupTables, options=chosen)
        latest = (await self.Call(lambda client: client.get_latest_blockhash())).value
        message: MessageV0 = CompileMessage(instructions=complete, payer=payingKeypair.pubkey(),
                                            blockhash=latest.blockhash, lookupTables=lookupTables)
        CheckSize(message)
        transaction: VersionedTransaction = Sign(message=message, keypairs=[payingKeypair, *signers])
        return await self._Deliver(transaction=transaction, lastBlock=latest.last_valid_block_height, options=chosen)

    async def _WithBudget(self, instructions: list[Instruction], payer: Pubkey,
                          lookupTables: Sequence[AddressLookupTableAccount], options: SendOptions) -> list[Instruction]:
        """Simulate the instructions, and add a compute budget that fits."""
        if HasBudget(instructions):
            await self.Simulate(*instructions, payer=payer, lookupTables=lookupTables)
            return instructions

        limit: int = options.unitLimit or MAX_COMPUTE_UNITS
        trial: list[Instruction] = [*BudgetInstructions(unitLimit=limit, priorityFee=0), *instructions]
        simulation: Simulation = await self.Simulate(*trial, payer=payer, lookupTables=lookupTables)

        if options.unitLimit is None:
            # The real run can need a little more, because the chain moves on.
            limit = min(simulation.units * 5 // 4 + 1000, MAX_COMPUTE_UNITS)

        return [*BudgetInstructions(unitLimit=limit, priorityFee=options.priorityFee), *instructions]

    async def SendTransaction(self, transaction: VersionedTransaction | bytes,
                              options: SendOptions | None = None) -> Receipt:
        """Send a transaction that is signed already, such as one from another
        program or website, and wait until it is confirmed."""
        ready: VersionedTransaction = (VersionedTransaction.from_bytes(transaction) if isinstance(transaction, bytes)
                                       else transaction)
        simulated = (await self.Call(lambda client: client.simulate_transaction(
            ready, sig_verify=True, commitment=self.commitment))).value

        if simulated.err is not None:
            raise ReadFailure(error=simulated.err, logs=list(simulated.logs or []), knownErrors=self._KnownErrors())

        height: int = (await self.Call(lambda client: client.get_block_height())).value
        return await self._Deliver(transaction=ready, lastBlock=height + _BLOCKS_PER_BLOCKHASH,
                                   options=options or self.options)

    async def _Deliver(self, transaction: VersionedTransaction, lastBlock: int, options: SendOptions) -> Receipt:
        """Send a signed transaction until its result is known."""
        signature: Signature = transaction.signatures[0]
        raw: bytes = bytes(transaction)
        logger.info("sending %s", signature)
        await self._Broadcast(raw=raw, signature=signature)
        status: TransactionStatus = await self._Wait(signature=signature, raw=raw, lastBlock=lastBlock, options=options)
        receipt: Receipt = await self._Receipt(signature=signature, status=status)
        logger.info("confirmed %s", signature)
        return receipt

    async def _Broadcast(self, raw: bytes, signature: Signature) -> None:
        """Send to all servers. Problems are only logged: the status of the
        transaction decides, because it can arrive even if no answer comes back."""
        opts: TxOpts = TxOpts(skip_preflight=True, max_retries=0, preflight_commitment=self.commitment)

        for client in [self._client, *self._broadcastClients]:
            try:
                await Run(client.send_raw_transaction(raw, opts=opts))
            except (RPCException, SolanaRpcException) as error:
                logger.warning("sending %s: %s", signature, error)

    async def _Wait(self, signature: Signature, raw: bytes | None, lastBlock: int | None,
                    options: SendOptions) -> TransactionStatus:
        """Wait until the transaction is in a block, or cannot be any more."""
        now: float = time.monotonic()
        deadline: float = now + options.timeout
        nextSending: float = now + options.resendEvery
        nextExpiryCheck: float = now + _SECONDS_BETWEEN_EXPIRY_CHECKS
        wasExpired: bool = False

        while time.monotonic() < deadline:
            try:
                # The last look also covers blocks that the server's short memory has lost.
                status: TransactionStatus | None = await self._Status(signature=signature, isThorough=wasExpired)
            except RpcError as error:
                # A short interruption proves nothing: the transaction is on its way.
                logger.warning("asking about %s: %s", signature, error)
                continue

            if status is not None and self._IsReached(status):
                return status

            # Only after asking once more: it may have run in the last possible block.
            if status is None and wasExpired:
                raise TransactionExpired(signature)

            if status is None and lastBlock is not None and time.monotonic() > nextExpiryCheck:
                wasExpired = await self._FinalizedHeight() > lastBlock
                nextExpiryCheck = time.monotonic() + _SECONDS_BETWEEN_EXPIRY_CHECKS

            if status is None and raw is not None and time.monotonic() > nextSending and not wasExpired:
                await self._Broadcast(raw=raw, signature=signature)
                nextSending = time.monotonic() + options.resendEvery

            await Sleep(_SECONDS_BETWEEN_CHECKS)

        raise TransactionUnknown(signature=signature, reason=f"not confirmed within {options.timeout:g} s")

    async def _Status(self, signature: Signature, isThorough: bool) -> TransactionStatus | None:
        """What the server knows about a transaction, or None."""
        return (await self.Call(lambda client: client.get_signature_statuses(
            [signature], search_transaction_history=isThorough))).value[0]

    async def _FinalizedHeight(self) -> int:
        """The number of the last final block; 0 if the server does not answer."""
        try:
            return int((await self.Call(lambda client: client.get_block_height(Commitment.FINALIZED))).value)
        except RpcError:
            return 0

    def _IsReached(self, status: TransactionStatus) -> bool:
        """True if the transaction is as certain as ``commitment`` asks for."""
        level: TransactionConfirmationStatus | None = status.confirmation_status

        if level is None:
            return False

        name: str = str(level).rpartition(".")[2].lower()
        return _CONFIRMATION_LEVELS[name] >= _CONFIRMATION_LEVELS[self.commitment.value]

    async def _Receipt(self, signature: Signature, status: TransactionStatus) -> Receipt:
        """The details of a transaction that is in a block."""
        # Statuses are available a little earlier than details.
        for _ in range(10):
            found = await self._Details(signature)

            if found is not None:
                break

            await Sleep(_SECONDS_BETWEEN_CHECKS)

        logs: list[str] = list(found.log_messages or []) if found is not None else []

        if status.err is not None:
            raise ReadFailure(error=status.err, logs=logs, knownErrors=self._KnownErrors(), signature=signature)

        link: str = self.network.LinkTo(signature)

        if found is None:
            return Receipt(signature=signature, slot=status.slot, link=link)

        return Receipt(signature=signature, slot=status.slot, link=link, fee=found.fee,
                       units=found.compute_units_consumed, logs=logs, events=self._Events(logs))

    async def _Details(self, signature: Signature) -> Any:
        """The ``meta`` of a transaction, or None if the server does not have it (yet)."""
        # getTransaction has no "processed" level.
        level: Commitment = (Commitment.FINALIZED if self.commitment == Commitment.FINALIZED
                             else Commitment.CONFIRMED)

        try:
            found = (await self.Call(lambda client: client.get_transaction(
                signature, commitment=level, max_supported_transaction_version=_NEWEST_TRANSACTION_VERSION))).value
        except RpcError as error:
            logger.warning("details of %s: %s", signature, error)
            return None

        return found.transaction.meta if found is not None else None

    def _KnownErrors(self) -> dict[str, Mapping[int, str]]:
        """The error messages of loaded programs, by address."""
        return {str(address): program.errors for address, program in list(self.programs.items())}

    def _Events(self, logs: list[str]) -> list[dict[str, Any]]:
        """The events of loaded programs in the logs of a transaction."""
        from .program import ReadEvents

        return ReadEvents(programs=self.programs, logs=logs)


def _Connect(url: str, commitment: Commitment, timeout: float, rateLimit: float,
                   headers: dict[str, str]) -> AsyncClient:
    """A client of solana-py."""
    return AsyncClient(endpoint=url, commitment=commitment, timeout=timeout, rate_limit=rateLimit,
                       extra_headers=headers or None)


def _HttpStatus(error: SolanaRpcException) -> int | None:
    """The HTTP status of a failed request, if there was an answer."""
    cause: BaseException | None = error.__cause__
    return cause.response.status_code if isinstance(cause, HTTPStatusError) else None


def _IsTemporary(error: SolanaRpcException) -> bool:
    """True if the same request may work a moment later."""
    status: int | None = _HttpStatus(error)

    if status is not None:
        return status == _TOO_MANY_REQUESTS or status >= _FIRST_SERVER_ERROR

    return isinstance(error.__cause__, TransportError)


def _Refused(error: RPCException) -> RpcError:
    """The server's answer in words."""
    answer: object = error.args[0] if error.args else error
    message: str = str(getattr(answer, "message", answer))
    code: object = getattr(answer, "code", None)
    return RpcError(message=message, code=code if isinstance(code, int) else None)
