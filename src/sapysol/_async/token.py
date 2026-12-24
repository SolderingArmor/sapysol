"""``Token``: what a token is, who has it, and what its authorities can do."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING

from solders.account import Account
from solders.instruction import Instruction
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.system_program import CreateAccountParams, create_account
from spl.token.constants import MINT_LEN, TOKEN_PROGRAM_ID
from spl.token.instructions import (
    burn_checked,
    close_account,
    create_idempotent_associated_token_account,
    freeze_account,
    get_associated_token_address,
    initialize_mint2,
    mint_to_checked,
    thaw_account,
    transfer_checked,
)
from spl.token.models import (
    BurnCheckedParams,
    CloseAccountParams,
    FreezeAccountParams,
    InitializeMint2Params,
    MintToCheckedParams,
    ThawAccountParams,
    TransferCheckedParams,
)

from ..keys import AddressLike, KeypairLike, ToAddress, ToKeypair
from ..transactions import Receipt, SendOptions
from ..units import CheckAmount, FromUnits, Number, ToUnits

if TYPE_CHECKING:
    from .client import AsyncSapysol


from ..tokens import (
    TOKEN_PROGRAMS,
    AccountAmount,
    IsMint,
    OptionalAddress,
    ReadMetadataExtension,
    ReadTokenAccount,
    TokenAccount,
    TokenMetadata,
)


@dataclass(frozen=True)
class AsyncToken:
    """A token. Create it with ``await solana.Token(mint)``."""

    solana: AsyncSapysol = field(repr=False, compare=False)
    address: Pubkey
    """The address of its mint."""

    program: Pubkey
    """The token program it belongs to."""

    decimals: int

    @classmethod
    async def Load(cls, solana: AsyncSapysol, mint: AddressLike) -> AsyncToken:
        """Read a mint. ``await solana.Token(mint)`` does this only once per token."""
        address: Pubkey = ToAddress(mint)
        account: Account | None = await solana.Account(address)

        if account is None:
            raise LookupError(f"there is no token at {address} on {solana.network.name}")

        if not IsMint(account):
            raise ValueError(f"the account at {address} is not the mint of a token")

        return cls(solana=solana, address=address, program=account.owner, decimals=bytes(account.data)[44])

    # ---- amounts ----

    def Units(self, amount: Number) -> int:
        """A readable amount in smallest units: ``usdc.Units("1.5")`` is 1500000."""
        return ToUnits(amount=amount, decimals=self.decimals)

    def Readable(self, units: int) -> Decimal:
        """Smallest units as a readable amount."""
        return FromUnits(units=units, decimals=self.decimals)

    # ---- reading ----

    def AccountOf(self, owner: AddressLike) -> Pubkey:
        """The address of the token account of a wallet. It may not exist yet."""
        return get_associated_token_address(owner=ToAddress(owner), mint=self.address, token_program_id=self.program)

    async def Balance(self, owner: AddressLike) -> int:
        """The balance of a wallet, in smallest units."""
        return (await self.Balances([owner]))[ToAddress(owner)]

    async def Balances(self, owners: Sequence[AddressLike]) -> dict[Pubkey, int]:
        """The balances of many wallets, with one request per 100 wallets."""
        wallets: list[Pubkey] = [ToAddress(owner) for owner in owners]
        accounts: list[Account | None] = await self.solana.Accounts([self.AccountOf(wallet) for wallet in wallets])
        return {wallet: AccountAmount(account) for wallet, account in zip(wallets, accounts)}

    async def Supply(self) -> int:
        """How much of the token there is, in smallest units."""
        return int.from_bytes((await self._MintData())[36:44], byteorder="little")

    async def MintAuthority(self) -> Pubkey | None:
        """Who can create more of the token; None if nobody can."""
        return OptionalAddress(data=await self._MintData(), offset=0)

    async def FreezeAuthority(self) -> Pubkey | None:
        """Who can freeze accounts of the token; None if nobody can."""
        return OptionalAddress(data=await self._MintData(), offset=46)

    async def Metadata(self) -> TokenMetadata | None:
        """The name, symbol and link of the token, from Token-2022 or from
        Metaplex. None if it has none."""
        own: TokenMetadata | None = ReadMetadataExtension(await self._MintData())
        return own or await self.solana.metaplex.TokenMetadata(self.address)

    async def _MintData(self) -> bytes:
        """The current data of the mint."""
        account: Account | None = await self.solana.Account(self.address)

        if account is None:
            raise LookupError(f"there is no token at {self.address}")

        return bytes(account.data)

    # ---- instructions ----

    def CreateAccountInstruction(self, owner: AddressLike, payer: AddressLike) -> Instruction:
        """Create the token account of a wallet; does nothing if it exists."""
        return create_idempotent_associated_token_account(payer=ToAddress(payer), owner=ToAddress(owner),
                                                          mint=self.address, token_program_id=self.program)

    def TransferInstructions(self, source: AddressLike, target: AddressLike, amount: int) -> list[Instruction]:
        """Move tokens between two wallets. ``source`` pays for the account of ``target``, if it has none."""
        params: TransferCheckedParams = TransferCheckedParams(
            program_id=self.program, source=self.AccountOf(source), mint=self.address, dest=self.AccountOf(target),
            owner=ToAddress(source), amount=CheckAmount(amount), decimals=self.decimals)
        return [self.CreateAccountInstruction(owner=target, payer=source), transfer_checked(params)]

    def CloseInstruction(self, owner: AddressLike) -> Instruction:
        """Close the empty token account of a wallet, which gives its rent back.
        For wrapped SOL, this also unwraps the balance."""
        wallet: Pubkey = ToAddress(owner)
        return close_account(CloseAccountParams(program_id=self.program, account=self.AccountOf(wallet), dest=wallet,
                                                owner=wallet))

    # ---- for the authorities of a token ----

    async def MintTo(self, target: AddressLike, amount: int, authority: KeypairLike,
                     options: SendOptions | None = None) -> Receipt:
        """Create tokens in the wallet ``target``. ``authority`` pays the fee."""
        keypair: Keypair = ToKeypair(authority)
        params: MintToCheckedParams = MintToCheckedParams(
            program_id=self.program, mint=self.address, dest=self.AccountOf(target),
            mint_authority=keypair.pubkey(), amount=CheckAmount(amount), decimals=self.decimals)
        account: Instruction = self.CreateAccountInstruction(owner=target, payer=keypair)
        return await self.solana.Send(account, mint_to_checked(params), payer=keypair, options=options)

    async def Burn(self, amount: int, owner: KeypairLike, options: SendOptions | None = None) -> Receipt:
        """Destroy tokens of the wallet ``owner``."""
        keypair: Keypair = ToKeypair(owner)
        params: BurnCheckedParams = BurnCheckedParams(
            program_id=self.program, mint=self.address, account=self.AccountOf(keypair), owner=keypair.pubkey(),
            amount=CheckAmount(amount), decimals=self.decimals)
        return await self.solana.Send(burn_checked(params), payer=keypair, options=options)

    async def Freeze(self, owner: AddressLike, authority: KeypairLike, options: SendOptions | None = None) -> Receipt:
        """Freeze the token account of a wallet."""
        keypair: Keypair = ToKeypair(authority)
        params: FreezeAccountParams = FreezeAccountParams(
            program_id=self.program, account=self.AccountOf(owner), mint=self.address, authority=keypair.pubkey())
        return await self.solana.Send(freeze_account(params), payer=keypair, options=options)

    async def Thaw(self, owner: AddressLike, authority: KeypairLike, options: SendOptions | None = None) -> Receipt:
        """Undo ``Freeze``."""
        keypair: Keypair = ToKeypair(authority)
        params: ThawAccountParams = ThawAccountParams(
            program_id=self.program, account=self.AccountOf(owner), mint=self.address, authority=keypair.pubkey())
        return await self.solana.Send(thaw_account(params), payer=keypair, options=options)


async def CreateNewToken(solana: AsyncSapysol, authority: Keypair, decimals: int = 9, *, mint: Keypair | None = None,
                freezeAuthority: AddressLike | None = None, program: AddressLike = TOKEN_PROGRAM_ID,
                options: SendOptions | None = None) -> AsyncToken:
    """See ``Sapysol.CreateToken``."""
    keypair: Keypair = mint or Keypair()
    owner: Pubkey = ToAddress(program)
    freezer: Pubkey | None = None if freezeAuthority is None else ToAddress(freezeAuthority)
    account: Instruction = create_account(CreateAccountParams(
        from_pubkey=authority.pubkey(), to_pubkey=keypair.pubkey(), lamports=await solana.MinimumBalance(MINT_LEN),
        space=MINT_LEN, owner=owner))
    initialize: Instruction = initialize_mint2(InitializeMint2Params(
        decimals=decimals, program_id=owner, mint=keypair.pubkey(), mint_authority=authority.pubkey(),
        freeze_authority=freezer))
    await solana.Send(account, initialize, payer=authority, signers=[keypair], options=options)
    return await solana.Token(keypair)


async def FindTokenAccounts(solana: AsyncSapysol, owner: AddressLike) -> list[TokenAccount]:
    """See ``Sapysol.TokenAccounts``."""
    from solana.rpc.models import TokenAccountOpts

    wallet: Pubkey = ToAddress(owner)
    accounts: list[TokenAccount] = []

    for program in TOKEN_PROGRAMS:
        opts: TokenAccountOpts = TokenAccountOpts(program_id=program)
        found = (await solana.Call(lambda client: client.get_token_accounts_by_owner(wallet, opts))).value
        accounts += [ReadTokenAccount(address=entry.pubkey, data=bytes(entry.account.data)) for entry in found]

    return accounts
