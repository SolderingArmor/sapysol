"""SolMail: mail on Solana. Texts are stored as the sender encrypted them.

``await solana.solmail.program.SolMail.At(address)`` reads a mail."""

from __future__ import annotations

from solders.pubkey import Pubkey

from ..client import AsyncSapysol
from ..program import AsyncProgram
from ._bundled import BundledProgram

PROGRAM: Pubkey = Pubkey.from_string("Mai1UbiFBUvDnE2DDRxp765sRtX792zw24cgSpcgrz1")


class AsyncSolmail:
    """``solana.solmail``."""

    def __init__(self, solana: AsyncSapysol) -> None:
        self._solana: AsyncSapysol = solana

    @property
    def program(self) -> AsyncProgram:
        """Everything that the program offers."""
        return BundledProgram(solana=self._solana, name="solmail", address=PROGRAM)
