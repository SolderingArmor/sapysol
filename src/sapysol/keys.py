"""Addresses and keypairs, from everything they are usually stored as."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Protocol, runtime_checkable

from mnemonic import Mnemonic
from solders.keypair import Keypair
from solders.pubkey import Pubkey


@runtime_checkable
class HasAddress(Protocol):
    """Something with an address, such as a ``Wallet`` or a ``Token``."""

    @property
    def address(self) -> Pubkey:
        """The address."""


AddressLike = Pubkey | str | bytes | Keypair | HasAddress
"""An address: as text, as 32 bytes, or something that has one."""


@runtime_checkable
class HasKeypair(Protocol):
    """Something with a keypair: a ``Wallet``."""

    @property
    def keypair(self) -> Keypair:
        """The keypair."""


KeypairLike = Keypair | str | Path | bytes | HasKeypair
"""A keypair, a wallet, the path of a JSON file, 64 bytes, or base58 text."""

PHANTOM_PATH: str = "m/44'/501'/0'/0'"
"""Where Phantom, Solflare and most other wallets derive their first account."""

_KEYPAIR_LENGTH: int = 64

_BASE58_KEYPAIR: re.Pattern[str] = re.compile(r"[1-9A-HJ-NP-Za-km-z]{86,88}")


def ToAddress(value: AddressLike) -> Pubkey:
    """Any ``AddressLike`` as a ``Pubkey``."""
    if isinstance(value, Pubkey):
        return value

    if isinstance(value, Keypair):
        return value.pubkey()

    if isinstance(value, bytes):
        return Pubkey.from_bytes(value)

    if isinstance(value, str):
        try:
            return Pubkey.from_string(value)
        except ValueError:
            raise ValueError(f"{value!r} is not an address") from None

    if isinstance(value, HasAddress):
        return value.address

    raise TypeError(f"an address is needed, not {type(value).__name__}")


def ToKeypair(value: KeypairLike) -> Keypair:
    """Any ``KeypairLike`` as a ``Keypair``.

    Errors never repeat the value, because it may be a secret."""
    if isinstance(value, Keypair):
        return value

    if isinstance(value, HasKeypair):
        return value.keypair

    if isinstance(value, bytes):
        return _FromBytes(secret=value, origin="the bytes")

    if isinstance(value, Path):
        return LoadKeypair(value)

    if not isinstance(value, str):
        raise TypeError(f"a keypair is needed, not {type(value).__name__}")

    if value.lstrip().startswith("["):
        return _FromJson(text=value, origin="the text")

    if _BASE58_KEYPAIR.fullmatch(value):
        return Keypair.from_base58_string(value)

    if len(value.split()) >= 12:
        raise ValueError("this looks like a seed phrase: use KeypairFromPhrase(...)")

    path: Path = Path(value).expanduser()

    if not path.is_file():
        raise ValueError("this is neither the path of a file, nor a keypair in base58 or JSON")

    return LoadKeypair(path)


def LoadKeypair(path: str | Path = "~/.config/solana/id.json") -> Keypair:
    """The keypair in a JSON file, as ``solana-keygen`` writes it."""
    file: Path = Path(path).expanduser()
    return _FromJson(text=file.read_text(), origin=str(file))


def LoadKeypairs(folder: str | Path) -> list[Keypair]:
    """All keypairs of a folder with ``.json`` files, in the order of their names."""
    files: list[Path] = sorted(Path(folder).expanduser().glob("*.json"))
    return [LoadKeypair(file) for file in files]


def SaveKeypair(keypair: Keypair, path: str | Path) -> None:
    """Write a keypair to a new file that only you can read. Never replaces a file."""
    file: Path = Path(path).expanduser()
    file.parent.mkdir(parents=True, exist_ok=True)
    descriptor: int = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)

    with os.fdopen(descriptor, "w") as output:
        json.dump(obj=list(bytes(keypair)), fp=output)


def KeypairFromPhrase(phrase: str, password: str = "", path: str = PHANTOM_PATH) -> Keypair:
    """The keypair of a seed phrase. Other accounts of the same wallet have
    another ``path``: ``m/44'/501'/1'/0'`` is the second one."""
    words: str = " ".join(phrase.split())
    checker: Mnemonic = Mnemonic("english")

    if not checker.check(words):
        raise ValueError("this is not a valid seed phrase: is there a typo?")

    seed: bytes = Mnemonic.to_seed(words, passphrase=password)
    return Keypair.from_seed_and_derivation_path(seed, path)


def _FromJson(text: str, origin: str) -> Keypair:
    """A keypair from a JSON list of numbers."""
    try:
        secret: bytes = bytes(json.loads(text))
    except (ValueError, TypeError):
        raise ValueError(f"{origin} is not a keypair in JSON") from None

    return _FromBytes(secret=secret, origin=origin)


def _FromBytes(secret: bytes, origin: str) -> Keypair:
    """A keypair from its 64 bytes."""
    if len(secret) != _KEYPAIR_LENGTH:
        raise ValueError(f"{origin}: a keypair has {_KEYPAIR_LENGTH} bytes, not {len(secret)}")

    try:
        return Keypair.from_bytes(secret)
    except ValueError:
        raise ValueError(f"{origin}: the two halves of the keypair do not fit together") from None
