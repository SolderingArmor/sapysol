"""Metaplex Token Metadata: names and pictures of most tokens and NFTs."""

from __future__ import annotations

from solders.pubkey import Pubkey

from ...idl.codec import Record
from ...keys import AddressLike, ToAddress
from ...tokens import TokenMetadata as TokenMetadataType
from ..client import AsyncSapysol
from ..program import AsyncProgram
from ._bundled import BundledProgram

PROGRAM: Pubkey = Pubkey.from_string("metaqbxxUerdq28cj1RbAWkYQm3ybzjb6a8bt518x1s")


class AsyncMetaplex:
    """``solana.metaplex``."""

    def __init__(self, solana: AsyncSapysol) -> None:
        self._solana: AsyncSapysol = solana

    @property
    def program(self) -> AsyncProgram:
        """Everything that the program offers."""
        return BundledProgram(solana=self._solana, name="metaplex_metadata", address=PROGRAM)

    async def Metadata(self, mint: AddressLike) -> Record | None:
        """All metadata of a token: creators, collection, royalties and so on. None if it has none."""
        record: Record | None = await self.program.Metadata.Find(MetadataAddress(mint))
        return record

    async def TokenMetadata(self, mint: AddressLike) -> TokenMetadataType | None:
        """The name, symbol and link of a token. None if it has none."""
        record: Record | None = await self.Metadata(mint)

        if record is None:
            return None

        # The program fills texts up with zeros.
        name, symbol, uri = (record.data[field].rstrip("\0") for field in ("name", "symbol", "uri"))
        return TokenMetadataType(name=name, symbol=symbol, uri=uri, updateAuthority=record.updateAuthority)


def MetadataAddress(mint: AddressLike) -> Pubkey:
    """Where the metadata of a token is stored."""
    return Pubkey.find_program_address([b"metadata", bytes(PROGRAM), bytes(ToAddress(mint))], PROGRAM)[0]
