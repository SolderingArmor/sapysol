# Generated from src/sapysol/_async/protocols/solmail.py by scripts/generateSync.py. Do not edit.
"""SolMail: mail on Solana. Texts are stored as the sender encrypted them.

``solana.solmail.program.SolMail.At(address)`` reads a mail."""

from __future__ import annotations

from solders.pubkey import Pubkey

from ..client import Sapysol
from ..program import Program
from ._bundled import BundledProgram

PROGRAM: Pubkey = Pubkey.from_string("Mai1UbiFBUvDnE2DDRxp765sRtX792zw24cgSpcgrz1")


class Solmail:
    """``solana.solmail``."""

    def __init__(self, solana: Sapysol) -> None:
        self._solana: Sapysol = solana

    @property
    def program(self) -> Program:
        """Everything that the program offers."""
        return BundledProgram(solana=self._solana, name="solmail", address=PROGRAM)
