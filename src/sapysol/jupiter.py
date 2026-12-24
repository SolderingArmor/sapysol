"""Swaps through Jupiter, which looks for the best price on all exchanges.

https://developers.jup.ag/docs/swap"""

from __future__ import annotations

import base64
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx2
from solders.address_lookup_table_account import AddressLookupTableAccount
from solders.instruction import AccountMeta, Instruction
from solders.pubkey import Pubkey

from .errors import ApiError


@dataclass(frozen=True)
class SwapQuote:
    """What a swap would give at the moment."""

    pay: Pubkey
    receive: Pubkey
    amount: int
    """What you pay, in smallest units."""

    amountOut: int
    """What you receive, in smallest units."""

    priceImpactPercent: float
    """How much the swap itself moves the price."""


@dataclass(frozen=True)
class SwapPlan:
    """A swap that is ready to be sent, on its own or with other instructions."""

    amountOut: int
    """What you probably receive, in smallest units."""

    minimumOut: int
    """The swap fails if you would receive less than this."""

    instructions: list[Instruction] = field(repr=False)
    lookupTables: list[AddressLookupTableAccount] = field(repr=False)


def ReadPlan(answer: Mapping[str, Any], owner: Pubkey) -> SwapPlan:
    """Jupiter's answer as instructions.

    Its compute budget is left out: ``Sapysol.Send`` measures its own, and the
    priority fee is up to ``SendOptions``."""
    raw: list[Any] = [*answer["setupInstructions"], answer["swapInstruction"], answer.get("cleanupInstruction"),
                      *(answer.get("otherInstructions") or [])]
    instructions: list[Instruction] = [_ReadInstruction(entry) for entry in raw if entry is not None]

    for instruction in instructions:
        others: list[Pubkey] = [meta.pubkey for meta in instruction.accounts
                                if meta.is_signer and meta.pubkey != owner]

        if others:
            raise ApiError(f"Jupiter's swap needs a signature of {others[0]}, which is not your wallet")

    tables: Mapping[str, list[str]] = answer.get("addressesByLookupTableAddress") or {}
    lookupTables: list[AddressLookupTableAccount] = [
        AddressLookupTableAccount(Pubkey.from_string(key), [Pubkey.from_string(address) for address in addresses])
        for key, addresses in tables.items()]
    return SwapPlan(amountOut=int(answer["outAmount"]), minimumOut=int(answer["otherAmountThreshold"]),
                    instructions=instructions, lookupTables=lookupTables)


def _ReadInstruction(entry: Mapping[str, Any]) -> Instruction:
    """An instruction in Jupiter's JSON."""
    accounts: list[AccountMeta] = [
        AccountMeta(pubkey=Pubkey.from_string(account["pubkey"]), is_signer=bool(account["isSigner"]),
                    is_writable=bool(account["isWritable"]))
        for account in entry["accounts"]]
    return Instruction(program_id=Pubkey.from_string(entry["programId"]), accounts=accounts,
                       data=base64.b64decode(entry["data"]))


def ReadAnswer(response: httpx2.Response) -> dict[str, Any]:
    """The JSON of an answer, or its error."""
    try:
        answer: Any = response.json()
    except ValueError:
        raise ApiError(f"Jupiter answered {response.status_code} without JSON") from None

    if not isinstance(answer, dict):
        raise ApiError(f"Jupiter gave an answer of an unknown form ({response.status_code})")

    problem: object = answer.get("error") or answer.get("errorMessage")

    if problem or response.status_code >= 400:
        raise ApiError(f"Jupiter: {problem or response.status_code}")

    return answer
