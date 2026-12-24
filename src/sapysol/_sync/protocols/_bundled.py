# Generated from src/sapysol/_async/protocols/_bundled.py by scripts/generateSync.py. Do not edit.
"""The IDLs that come with sapysol."""

from __future__ import annotations

import json
from importlib.resources import files
from typing import Any

from solders.pubkey import Pubkey

from ...idl.model import ReadIdl
from ..client import Sapysol
from ..program import Program


def BundledProgram(solana: Sapysol, name: str, address: Pubkey) -> Program:
    """A program with one of the IDLs in ``sapysol/idls``. Loaded once per connection."""
    known: Program | None = solana.programs.get(address)

    if known is not None:
        return known

    idl: dict[str, Any] = json.loads(files("sapysol").joinpath("idls", f"{name}.json").read_text())
    program: Program = Program(solana=solana, idl=ReadIdl(idl), address=address)
    solana.programs[address] = program
    return program
