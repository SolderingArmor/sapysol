# Generated from src/sapysol/_async/protocols/metaplex.py by scripts/generateSync.py. Do not edit.
"""Metaplex Token Metadata: names and pictures of most tokens and NFTs."""

from __future__ import annotations

from solders.pubkey import Pubkey

from ...idl.codec import Record
from ...keys import AddressLike, ToAddress
from ...tokens import TokenMetadata as TokenMetadataType
from ..client import Sapysol
from ..program import Program
from ._bundled import BundledProgram

PROGRAM: Pubkey = Pubkey.from_string("metaqbxxUerdq28cj1RbAWkYQm3ybzjb6a8bt518x1s")


class Metaplex:
    """``solana.metaplex``."""

    def __init__(self, solana: Sapysol) -> None:
        self._solana: Sapysol = solana

    @property
    def program(self) -> Program:
        """Everything that the program offers."""
        return BundledProgram(solana=self._solana, name="metaplex_metadata", address=PROGRAM)

    def Metadata(self, mint: AddressLike) -> Record | None:
        """All metadata of a token: creators, collection, royalties and so on. None if it has none."""
        record: Record | None = self.program.Metadata.Find(MetadataAddress(mint))
        return record

    def TokenMetadata(self, mint: AddressLike) -> TokenMetadataType | None:
        """The name, symbol and link of a token. None if it has none."""
        record: Record | None = self.Metadata(mint)

        if record is None:
            return None

        # The program fills texts up with zeros.
        name, symbol, uri = (record.data[field].rstrip("\0") for field in ("name", "symbol", "uri"))
        return TokenMetadataType(name=name, symbol=symbol, uri=uri, updateAuthority=record.updateAuthority)


def MetadataAddress(mint: AddressLike) -> Pubkey:
    """Where the metadata of a token is stored."""
    return Pubkey.find_program_address([b"metadata", bytes(PROGRAM), bytes(ToAddress(mint))], PROGRAM)[0]
