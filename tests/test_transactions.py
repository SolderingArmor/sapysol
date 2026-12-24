"""Building transactions, and reading answers."""

from __future__ import annotations

from typing import Any

import pytest
from solders.hash import Hash
from solders.system_program import TransferParams, transfer
from solders.transaction_status import (
    InstructionErrorCustom,
    InstructionErrorFieldless,
    TransactionErrorFieldless,
    TransactionErrorInstructionError,
)

from sapysol import (
    ApiError,
    Instruction,
    Keypair,
    Pubkey,
    Sapysol,
    TransactionFailed,
)
from sapysol.jupiter import ReadPlan, SwapPlan
from sapysol.transactions import BudgetInstructions, CompileMessage, Pack, ReadFailure, Sign, TransactionSize

PROGRAM: str = "Count3AcZucFDPSFBAeHkQ6AvttieKUkyJ8HiQGhQwe"


def Pay(source: Keypair, target: Pubkey, lamports: int = 1) -> Instruction:
    """A payment."""
    return transfer(TransferParams(from_pubkey=source.pubkey(), to_pubkey=target, lamports=lamports))


def TestSizeIsTheRealSize() -> None:
    payer, other = Keypair(), Keypair()
    message = CompileMessage(instructions=[Pay(payer, Pubkey.default()), Pay(other, Pubkey.default())],
                             payer=payer.pubkey(), blockhash=Hash.default())
    assert TransactionSize(message) == len(bytes(Sign(message=message, keypairs=[other, payer, Keypair()])))


def TestMissingSignatureIsNamed() -> None:
    payer, other = Keypair(), Keypair()
    message = CompileMessage(instructions=[Pay(other, Pubkey.default())], payer=payer.pubkey(),
                             blockhash=Hash.default())

    with pytest.raises(ValueError, match=str(other.pubkey())):
        Sign(message=message, keypairs=[payer])


def TestPackFillsTransactionsAndKeepsOrder() -> None:
    payer: Keypair = Keypair()
    groups: list[list[Instruction]] = [[Pay(payer, Keypair().pubkey())] for _ in range(50)]
    packed: list[list[int]] = Pack(groups=groups, payer=payer.pubkey())
    assert [position for positions in packed for position in positions] == list(range(50))
    assert len(packed) == 3

    for positions in packed:
        budget: list[Instruction] = BudgetInstructions(unitLimit=1, priorityFee=1)
        message = CompileMessage(instructions=[*budget, *(groups[position][0] for position in positions)],
                                 payer=payer.pubkey(), blockhash=Hash.default())
        assert TransactionSize(message) <= 1232


def TestPriorityFeeIsNeverExceeded() -> None:
    price: bytes = bytes(BudgetInstructions(unitLimit=77_777, priorityFee=10_000)[1].data)[1:]
    microLamports: int = int.from_bytes(price, byteorder="little") * 77_777
    assert 9_999 * 1_000_000 < microLamports <= 10_000 * 1_000_000


def TestReasonsOfFailures() -> None:
    custom = TransactionErrorInstructionError(0, InstructionErrorCustom(6000))
    logs: list[str] = [f"Program {PROGRAM} invoke [1]", "Program log: Instruction: Buy",
                       "Program log: AnchorError occurred. Error Code: Big. Error Number: 6000. "
                       "Error Message: Too big.",
                       f"Program {PROGRAM} failed: custom program error: 0x1770"]

    unknown: TransactionFailed = ReadFailure(error=custom, logs=logs, knownErrors={})
    assert (unknown.message, unknown.code) == ("Too big", 6000)

    known: TransactionFailed = ReadFailure(error=custom, logs=logs, knownErrors={PROGRAM: {6000: "from the IDL"}})
    assert known.message == "from the IDL"

    silent: TransactionFailed = ReadFailure(error=custom, logs=[logs[0], logs[1], logs[3]], knownErrors={})
    assert silent.message == "the program failed"

    noMoney = ReadFailure(error=TransactionErrorFieldless.InsufficientFundsForFee, logs=[], knownErrors={})
    assert "not enough SOL" in noMoney.message

    invalid = TransactionErrorInstructionError(0, InstructionErrorFieldless.InvalidAccountData)
    assert ReadFailure(error=invalid, logs=[], knownErrors={}).message == "invalid account data"


def TestApiKeysAreNotShown() -> None:
    assert repr(Sapysol("https://rpc.example/v2/SECRET?api-key=SECRET")) == "<Sapysol mainnet: rpc.example>"
    assert repr(Sapysol("https://user:SECRET@rpc.example")) == "<Sapysol mainnet: rpc.example>"


def JupiterAnswer(signer: Pubkey) -> dict[str, Any]:
    """The parts of an answer of Jupiter's /build that matter."""
    instruction: dict[str, Any] = {"programId": PROGRAM, "data": "AQI=", "accounts": [
        {"pubkey": str(signer), "isSigner": True, "isWritable": True}]}
    return {"outAmount": "100", "otherAmountThreshold": "99", "setupInstructions": [instruction],
            "computeBudgetInstructions": [instruction], "swapInstruction": instruction, "cleanupInstruction": None,
            "otherInstructions": [], "addressesByLookupTableAddress": {PROGRAM: [str(signer)]}}


def TestPlanOfJupiter() -> None:
    owner: Pubkey = Keypair().pubkey()
    plan: SwapPlan = ReadPlan(answer=JupiterAnswer(owner), owner=owner)
    assert (plan.amountOut, plan.minimumOut) == (100, 99)
    assert [bytes(instruction.data) for instruction in plan.instructions] == [b"\1\2"] * 2
    assert plan.lookupTables[0].addresses == [owner]

    with pytest.raises(ApiError, match="not your wallet"):
        ReadPlan(answer=JupiterAnswer(Keypair().pubkey()), owner=owner)
