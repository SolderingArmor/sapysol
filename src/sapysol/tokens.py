"""Tokens of the SPL Token program and of Token-2022."""

from __future__ import annotations

from dataclasses import dataclass

from solders.account import Account
from solders.instruction import Instruction
from solders.pubkey import Pubkey
from solders.system_program import TransferParams, transfer
from spl.token.constants import MINT_LEN, TOKEN_2022_PROGRAM_ID, TOKEN_PROGRAM_ID
from spl.token.instructions import (
    close_account,
    create_idempotent_associated_token_account,
    get_associated_token_address,
    sync_native,
)
from spl.token.models import (
    CloseAccountParams,
    SyncNativeParams,
)

from .keys import AddressLike, ToAddress
from .network import Coins
from .units import CheckAmount

TOKEN_PROGRAMS: tuple[Pubkey, ...] = (TOKEN_PROGRAM_ID, TOKEN_2022_PROGRAM_ID)

_AMOUNT_OFFSET: int = 64
_TOKEN_ACCOUNT_SIZE: int = 165
_EXTENSIONS_OFFSET: int = 166  # after the size of a token account, and a byte for the kind of account
_METADATA_EXTENSION: int = 19


@dataclass(frozen=True)
class TokenAccount:
    """An account that holds tokens."""

    address: Pubkey
    mint: Pubkey
    owner: Pubkey
    amount: int
    isFrozen: bool


@dataclass(frozen=True)
class TokenMetadata:
    """The name of a token, and where to find more about it."""

    name: str
    symbol: str
    uri: str
    updateAuthority: Pubkey | None = None


def WrapInstructions(owner: AddressLike, lamports: int) -> list[Instruction]:
    """Turn SOL into wrapped SOL, the form in which programs trade it."""
    wallet: Pubkey = ToAddress(owner)
    account: Pubkey = get_associated_token_address(owner=wallet, mint=Coins.SOL)
    return [
        create_idempotent_associated_token_account(payer=wallet, owner=wallet, mint=Coins.SOL),
        transfer(TransferParams(from_pubkey=wallet, to_pubkey=account, lamports=CheckAmount(lamports))),
        sync_native(SyncNativeParams(program_id=TOKEN_PROGRAM_ID, account=account)),
    ]


def UnwrapInstruction(owner: AddressLike) -> Instruction:
    """Turn all wrapped SOL of a wallet back into SOL."""
    wallet: Pubkey = ToAddress(owner)
    account: Pubkey = get_associated_token_address(owner=wallet, mint=Coins.SOL)
    return close_account(CloseAccountParams(program_id=TOKEN_PROGRAM_ID, account=account, dest=wallet, owner=wallet))


def ReadTokenAccount(address: Pubkey, data: bytes) -> TokenAccount:
    """The fields in the data of a token account."""
    return TokenAccount(address=address, mint=Pubkey.from_bytes(data[:32]), owner=Pubkey.from_bytes(data[32:64]),
                        amount=ReadAmount(data), isFrozen=data[108] == 2)


def ReadAmount(data: bytes) -> int:
    """The balance in the data of a token account."""
    return int.from_bytes(data[_AMOUNT_OFFSET:_AMOUNT_OFFSET + 8], byteorder="little")


def ReadMetadataExtension(data: bytes) -> TokenMetadata | None:
    """The name that a Token-2022 mint stores itself, if it does."""
    offset: int = _EXTENSIONS_OFFSET

    while offset + 4 <= len(data):
        kind: int = int.from_bytes(data[offset:offset + 2], byteorder="little")
        size: int = int.from_bytes(data[offset + 2:offset + 4], byteorder="little")
        offset += 4

        if kind == _METADATA_EXTENSION:
            return _ReadMetadata(data[offset:offset + size])

        if kind == 0:  # unused space
            return None

        offset += size

    return None


def _ReadMetadata(data: bytes) -> TokenMetadata:
    """The metadata extension: two addresses, then three texts with their lengths."""
    authority: Pubkey = Pubkey.from_bytes(data[:32])
    offset: int = 64
    texts: list[str] = []

    for _ in range(3):
        length: int = int.from_bytes(data[offset:offset + 4], byteorder="little")
        offset += 4
        texts.append(data[offset:offset + length].decode(errors="replace"))
        offset += length

    hasAuthority: bool = authority != Pubkey.default()
    return TokenMetadata(name=texts[0], symbol=texts[1], uri=texts[2],
                         updateAuthority=authority if hasAuthority else None)


def IsMint(account: Account) -> bool:
    """True for mints; token accounts belong to the same programs."""
    if account.owner not in TOKEN_PROGRAMS:
        return False

    data: bytes = bytes(account.data)

    if len(data) == MINT_LEN:
        return True

    # With extensions, a byte after the space of a token account tells the kind.
    return len(data) > _TOKEN_ACCOUNT_SIZE and data[_TOKEN_ACCOUNT_SIZE] == 1


def AccountAmount(account: Account | None) -> int:
    """The balance of a token account; 0 if it does not exist."""
    return 0 if account is None else ReadAmount(bytes(account.data))


def OptionalAddress(data: bytes, offset: int) -> Pubkey | None:
    """An address with four bytes before it that say if it is there."""
    isThere: bool = data[offset:offset + 4] == b"\1\0\0\0"
    return Pubkey.from_bytes(data[offset + 4:offset + 36]) if isThere else None
