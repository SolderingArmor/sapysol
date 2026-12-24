"""The IDLs that come with sapysol."""

from __future__ import annotations

import json
from importlib.resources import files
from typing import Any

from solders.pubkey import Pubkey

from ...idl.model import ReadIdl
from ..client import AsyncSapysol
from ..program import AsyncProgram


def BundledProgram(solana: AsyncSapysol, name: str, address: Pubkey) -> AsyncProgram:
    """A program with one of the IDLs in ``sapysol/idls``. Loaded once per connection."""
    known: AsyncProgram | None = solana.programs.get(address)

    if known is not None:
        return known

    idl: dict[str, Any] = json.loads(files("sapysol").joinpath("idls", f"{name}.json").read_text())
    program: AsyncProgram = AsyncProgram(solana=solana, idl=ReadIdl(idl), address=address)
    solana.programs[address] = program
    return program
