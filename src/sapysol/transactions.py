"""Building transactions, and reading what became of them."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from solders.address_lookup_table_account import AddressLookupTableAccount
from solders.compute_budget import ID as COMPUTE_BUDGET_PROGRAM
from solders.compute_budget import set_compute_unit_limit, set_compute_unit_price
from solders.hash import Hash
from solders.instruction import Instruction
from solders.keypair import Keypair
from solders.message import MessageV0
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.transaction import VersionedTransaction
from solders.transaction_status import InstructionErrorCustom, TransactionErrorInstructionError

from .errors import TransactionFailed

MAX_TRANSACTION_SIZE: int = 1232
"""The size of a transaction in bytes that Solana accepts."""

MAX_COMPUTE_UNITS: int = 1_400_000
"""The compute units that one transaction can use at most."""

_MICROLAMPORTS_PER_LAMPORT: int = 1_000_000
_SIGNATURE_SIZE: int = 64

_REASONS: dict[str, str] = {
    "AccountNotFound": "the wallet that pays the fee has no SOL",
    "InsufficientFundsForFee": "the wallet that pays the fee has not enough SOL",
    "InsufficientFundsForRent": "an account would hold less SOL than the rent for its size",
    "ProgramAccountNotFound": "there is no program at this address: is it deployed on this network?",
    "UnsupportedProgramId": "there is no program at this address: is it deployed on this network?",
    "InvalidProgramForExecution": "there is no program at this address: is it deployed on this network?",
    "MissingRequiredSignature": "a signature is missing",
    "BlockhashNotFound": "the transaction is too old: create it again",
    "ComputationalBudgetExceeded": "the program needs more compute units",
    "ProgramFailedToComplete": "the program crashed, or needs more compute units: see the logs",
}

# Programs that many swaps go through, and that do not log their reason.
_COMMON_ERRORS: dict[str, dict[int, str]] = {
    "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4": {
        6001: "the price moved more than slippageBps allows",
    },
}

_ANCHOR_MESSAGE: re.Pattern[str] = re.compile(r"Error Message: (.*?)\.?$")
_BOOKKEEPING: re.Pattern[str] = re.compile(r"Program \w+ (invoke|consumed|success|failed|return)")
_FAILED_PROGRAM: re.Pattern[str] = re.compile(r"Program (\w+) failed: ")


@dataclass(frozen=True)
class SendOptions:
    """How to send transactions. ``Sapysol(options=...)`` sets the default."""

    priorityFee: int = 0
    """Lamports to pay on top of the normal fee, in total, to be faster than others."""

    unitLimit: int | None = None
    """Compute units the transaction may use. None measures it with a simulation."""

    timeout: float = 120
    """Seconds to wait for the result."""

    resendEvery: float = 2
    """Seconds between sending the same transaction again, because networks lose some.
    It still runs only once."""


@dataclass(frozen=True)
class Receipt:
    """A transaction that ran successfully."""

    signature: Signature
    slot: int
    link: str = field(repr=False)
    """The transaction in a block explorer."""

    fee: int | None = None
    """Lamports; None if the server had no details."""

    units: int | None = None
    """Compute units used; None if the server had no details."""

    logs: list[str] = field(default_factory=list, repr=False)
    events: list[dict[str, Any]] = field(default_factory=list)
    """Events of programs loaded with ``solana.Program(...)``; the name is under ``"event"``."""


@dataclass(frozen=True)
class Simulation:
    """What a transaction would do. Nothing changed on the chain."""

    units: int
    logs: list[str] = field(repr=False)
    accounts: dict[Pubkey, WatchedAccount | None] = field(default_factory=dict, repr=False)
    """The accounts that were asked for with ``watch``, as they would be afterwards."""


@dataclass(frozen=True)
class WatchedAccount:
    """An account after a simulation."""

    lamports: int
    data: bytes = field(repr=False)


def CompileMessage(instructions: Sequence[Instruction], payer: Pubkey, blockhash: Hash,
                   lookupTables: Sequence[AddressLookupTableAccount] = ()) -> MessageV0:
    """Instructions as a message that can be signed."""
    return MessageV0.try_compile(payer, list(instructions), list(lookupTables), blockhash)


def RequiredSigners(message: MessageV0) -> list[Pubkey]:
    """The addresses that must sign, in order."""
    return message.account_keys[:message.header.num_required_signatures]


def Sign(message: MessageV0, keypairs: Iterable[Keypair]) -> VersionedTransaction:
    """Sign with the keypairs that are needed; others are ignored."""
    available: dict[Pubkey, Keypair] = {keypair.pubkey(): keypair for keypair in keypairs}
    needed: list[Pubkey] = RequiredSigners(message)
    missing: list[str] = [str(address) for address in needed if address not in available]

    if missing:
        raise ValueError(f"the keypair of {', '.join(missing)} must sign too: pass signers=[...]")

    return VersionedTransaction(message, [available[address] for address in needed])


def Unsigned(message: MessageV0) -> VersionedTransaction:
    """A transaction without signatures, for simulations."""
    count: int = message.header.num_required_signatures
    return VersionedTransaction.populate(message, [Signature.default()] * count)


def TransactionSize(message: MessageV0) -> int:
    """The size of the signed transaction, in bytes."""
    return 1 + _SIGNATURE_SIZE * message.header.num_required_signatures + _MessageSize(message)


def _MessageSize(message: MessageV0) -> int:
    """The size of a message, with the byte that gives its version."""
    signatureCount: int = message.header.num_required_signatures
    return len(bytes(Unsigned(message))) - 1 - _SIGNATURE_SIZE * signatureCount


def CheckSize(message: MessageV0) -> None:
    """Raise an error if the transaction is too large to send."""
    size: int = TransactionSize(message)

    if size > MAX_TRANSACTION_SIZE:
        raise ValueError(f"the transaction has {size} bytes, and Solana accepts {MAX_TRANSACTION_SIZE}: "
                         "use fewer instructions, or lookupTables=[...]")


def BudgetInstructions(unitLimit: int, priorityFee: int) -> list[Instruction]:
    """Limit the compute units, and spread the priority fee over them."""
    instructions: list[Instruction] = [set_compute_unit_limit(unitLimit)]

    if priorityFee > 0:
        # Rounded down: never pay more than asked for.
        price: int = priorityFee * _MICROLAMPORTS_PER_LAMPORT // unitLimit
        instructions.append(set_compute_unit_price(price))

    return instructions


def HasBudget(instructions: Iterable[Instruction]) -> bool:
    """True if the caller set the compute budget already."""
    return any(instruction.program_id == COMPUTE_BUDGET_PROGRAM for instruction in instructions)


def Pack(groups: Iterable[Sequence[Instruction]], payer: Pubkey) -> list[list[int]]:
    """Fit groups of instructions into as few transactions as possible, in order.

    A group is never split. Gives the positions of the groups in each transaction."""
    packed: list[list[int]] = []
    current: list[Instruction] = []

    for position, group in enumerate(groups):
        extended: list[Instruction] = [*current, *group]

        if packed and _Fits(instructions=extended, payer=payer):
            packed[-1].append(position)
            current = extended
        else:
            packed.append([position])
            current = list(group)

    return packed


def _Fits(instructions: Sequence[Instruction], payer: Pubkey) -> bool:
    """True if a transaction has room for the instructions and the compute budget."""
    budget: list[Instruction] = BudgetInstructions(unitLimit=MAX_COMPUTE_UNITS, priorityFee=1)
    message: MessageV0 = CompileMessage(instructions=[*budget, *instructions], payer=payer, blockhash=Hash.default())
    return TransactionSize(message) <= MAX_TRANSACTION_SIZE


def ReadFailure(error: object, logs: list[str], knownErrors: Mapping[str, Mapping[int, str]],
                signature: Signature | None = None) -> TransactionFailed:
    """Solana's error in words. ``knownErrors`` has the error messages of loaded programs, by address."""
    if not isinstance(error, TransactionErrorInstructionError):
        return TransactionFailed(message=_Explain(error), logs=logs, signature=signature)

    cause: object = error.err

    if not isinstance(cause, InstructionErrorCustom):
        logged: str | None = _LoggedReason(logs)
        reason: str = _Explain(cause)
        message: str = f"{reason}: {logged}" if logged else reason
        return TransactionFailed(message=message, logs=logs, signature=signature)

    program: str = _FailedProgram(logs)
    common: str | None = _COMMON_ERRORS.get(program, {}).get(cause.code)
    known: str | None = knownErrors.get(program, {}).get(cause.code) or common
    customMessage: str = known or _LoggedReason(logs) or "the program failed"
    return TransactionFailed(message=customMessage, code=cause.code, logs=logs, signature=signature)


def _Explain(error: object) -> str:
    """The name of an error, such as ``InsufficientFundsForRent``, in words."""
    name: str = str(error).partition("(")[0].strip().split(".")[-1]
    name = name.removeprefix("TransactionError").removeprefix("InstructionError")

    if name in _REASONS:
        return _REASONS[name]

    return re.sub(pattern=r"(?<!^)(?=[A-Z])", repl=" ", string=name).lower()


def _FailedProgram(logs: list[str]) -> str:
    """The address of the program that failed first."""
    for line in logs:
        match: re.Match[str] | None = _FAILED_PROGRAM.match(line)

        if match:
            return match[1]

    return ""


def _LoggedReason(logs: list[str]) -> str | None:
    """What the program said right before it stopped."""
    reasons: list[str] = [line for line in logs if not _BOOKKEEPING.match(line)]
    reasons = [line.removeprefix("Program log: ") for line in reasons if line.startswith("Program log: ")]
    # Anchor logs the name of every instruction that starts, which explains nothing.
    reasons = [reason for reason in reasons if not reason.startswith("Instruction: ")]

    if not reasons:
        return None

    reason: str = reasons[-1]
    anchor: re.Match[str] | None = _ANCHOR_MESSAGE.search(reason)
    return anchor[1] if anchor else reason
