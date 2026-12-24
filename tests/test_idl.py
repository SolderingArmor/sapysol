"""IDLs of all three forms, and their values as bytes."""

from __future__ import annotations

import json
from importlib.resources import files
from typing import Any

import pytest
from solders.instruction import Instruction

from sapysol import Keypair, Program, Pubkey, Sapysol
from sapysol._sync.program import ReadEvents, _Base58
from sapysol.idl import Codec, Idl, ReadIdl
from sapysol.idl.model import CamelCase, PascalCase

ADDRESS: str = "11111111111111111111111111111112"
VAULT: Pubkey = Pubkey.from_string("SysvarC1ock11111111111111111111111111111111")

MODERN: dict[str, Any] = {
    "address": ADDRESS, "metadata": {"name": "bank", "version": "0.1.0", "spec": "0.1.0"},
    "instructions": [{
        "name": "deposit", "discriminator": [1, 2, 3, 4, 5, 6, 7, 8],
        "accounts": [
            # The receipt comes before the accounts that its address depends on.
            {"name": "receipt", "writable": True, "pda": {"seeds": [
                {"kind": "const", "value": [114]}, {"kind": "account", "path": "vault"},
                {"kind": "arg", "path": "params.label"}]}},
            {"name": "vault", "writable": True, "pda": {"seeds": [
                {"kind": "const", "value": [118]}, {"kind": "account", "path": "owner"}]}},
            {"name": "owner", "writable": True, "signer": True},
            {"name": "referrer", "writable": True, "optional": True},
            {"name": "system_program", "address": "11111111111111111111111111111111"}],
        "args": [{"name": "amount", "type": "u64"},
                 {"name": "params", "type": {"defined": {"name": "Params"}}}]}],
    "types": [
        {"name": "Params", "type": {"kind": "struct", "fields": [{"name": "label", "type": "string"}]}},
        {"name": "Side", "type": {"kind": "enum", "variants": [
            {"name": "Buy"}, {"name": "Limit", "fields": [{"name": "price", "type": "u128"}]},
            {"name": "Pair", "fields": ["u8", "bool"]}]}},
        {"name": "Flag", "type": {"kind": "struct", "fields": ["bool"]}},
        {"name": "Paid", "type": {"kind": "struct", "fields": [{"name": "amount", "type": "u64"}]}}],
    "events": [{"name": "Paid", "discriminator": [9, 9, 9, 9, 9, 9, 9, 9]}],
    "errors": [{"code": 6000, "name": "TooMuch", "msg": "that is too much"}]}


@pytest.fixture
def bank() -> Program:
    """A program that is never called, so the server does not have to exist."""
    idl: Idl = ReadIdl(MODERN)
    return Program(solana=Sapysol("http://127.0.0.1:1"), idl=idl, address=Pubkey.from_string(ADDRESS))


@pytest.mark.parametrize(("type_", "value", "encoded"), [
    ("u8", 255, "ff"),
    ("i32", -2809, "07f5ffff"),
    ("u128", 1, "01" + "00" * 15),
    ("f64", 1.5, "000000000000f83f"),
    ("bool", True, "01"),
    ("string", "hé", "0300000068c3a9"),
    ({"option": "u8"}, None, "00"),
    ({"option": "u8"}, 7, "0107"),
    ({"vec": "u16"}, [1, 2], "0200000001000200"),
    ({"array": ["u8", 3]}, b"abc", "616263"),
    ({"defined": {"name": "Side"}}, "Buy", "00"),
    ({"defined": "Side"}, {"Limit": {"price": 2}}, "01" + "02" + "00" * 15),
    ({"defined": "Side"}, {"Pair": [5, True]}, "020501"),
])
def TestValuesAsBytesAndBack(type_: Any, value: object, encoded: str) -> None:
    codec: Codec = Codec(ReadIdl(MODERN).types)
    data: bytes = codec.Encode(type_=type_, value=value)
    assert data.hex() == encoded
    assert codec.Decode(type_=type_, data=data) == (value, len(data))


@pytest.mark.parametrize(("type_", "value", "message"), [
    ("u8", 256, "does not fit"),
    ("u64", 0.5, "whole number"),
    ("u64", True, "whole number"),
    ({"array": ["u8", 32]}, b"short", "exactly 32"),
    ({"defined": "Side"}, "Sell", "Buy, Limit, Pair"),
    ({"defined": "Params"}, {"lable": "x"}, "unknown 'lable', missing 'label'"),
])
def TestWrongValues(type_: Any, value: object, message: str) -> None:
    codec: Codec = Codec(ReadIdl(MODERN).types)

    with pytest.raises((TypeError, ValueError), match=message):
        codec.Encode(type_=type_, value=value)


def TestDataThatEndsTooEarly() -> None:
    with pytest.raises(ValueError, match="ends too early"):
        Codec({}).Decode(type_="u64", data=b"1234")


def TestStructWithOneUnnamedField() -> None:
    codec: Codec = Codec(ReadIdl(MODERN).types)
    assert codec.Encode(type_={"defined": "Flag"}, value=True) == b"\1"
    assert codec.Encode(type_={"defined": "Flag"}, value=[False]) == b"\0"


def TestAddressesAreDerivedInAnyOrder(bank: Program) -> None:
    owner: Keypair = Keypair()
    instruction: Instruction = bank.Deposit.Instruction(owner=owner, amount=5, params={"label": "hi"})
    vault: Pubkey = bank.Derive("v", owner.pubkey())
    receipt: Pubkey = bank.Derive("r", vault, "hi")  # text has no length in seeds

    assert [meta.pubkey for meta in instruction.accounts] == [receipt, vault, owner.pubkey(), bank.address,
                                                              Pubkey.default()]
    assert [meta.is_signer for meta in instruction.accounts] == [False, False, True, False, False]
    assert [meta.is_writable for meta in instruction.accounts] == [True, True, True, False, False]
    assert bytes(instruction.data).hex() == "0102030405060708" + "0500000000000000" + "020000006869"


def TestHelpForWrongCalls(bank: Program) -> None:
    assert bank.Deposit.usage == ("Deposit([receipt], [vault], owner, [referrer], [systemProgram], amount: u64, "
                                  "params: Params)")

    with pytest.raises(TypeError, match="did you mean 'amount'"):
        bank.Deposit.Instruction(owner=VAULT, amuont=5, params={"label": ""})

    with pytest.raises(TypeError, match="needs 'params'"):
        bank.Deposit.Instruction(owner=VAULT, amount=5)

    with pytest.raises(TypeError, match="needs the accounts .*'owner'"):
        bank.Deposit.Instruction(amount=5, params={"label": ""})

    with pytest.raises(TypeError, match="nobody signs"):
        bank.Deposit(owner=VAULT, amount=5, params={"label": ""})

    with pytest.raises(AttributeError, match="did you mean 'Deposit'"):
        bank.Depositt


def TestEventsOnlyFromTheProgramThatRuns(bank: Program) -> None:
    event: str = "Program data: CQkJCQkJCQkFAAAAAAAAAA=="  # Paid(amount=5)
    other: str = str(VAULT)
    logs: list[str] = [f"Program {ADDRESS} invoke [1]", f"Program {other} invoke [2]", event,
                       f"Program {other} success", event, f"Program {ADDRESS} success", event]
    assert ReadEvents(programs={bank.address: bank}, logs=logs) == [{"event": "Paid", "amount": 5}]


def TestOlderIdlOfAnchor() -> None:
    idl: Idl = ReadIdl(json.loads(files("sapysol").joinpath("idls", "merkle_distributor_v4.json").read_text()))
    # sha256("global:new_claim")[:8], as in the client that Anchor generates
    assert idl.instructions["NewClaim"].discriminator.hex() == "4eb1627bd215bb53"
    assert "tokenVault" in [field.name for field in idl.types["MerkleDistributor"]["fields"]]


@pytest.mark.parametrize(("name", "camel", "pascal"), [
    ("new_claim_and_stake", "newClaimAndStake", "NewClaimAndStake"),
    ("newClaimAndStake", "newClaimAndStake", "NewClaimAndStake"),
    ("tokenXMint", "tokenXMint", "TokenXMint"),
    ("create_v2", "createV2", "CreateV2"),
    ("_padding1", "_padding1", "_padding1"),
])
def TestNames(name: str, camel: str, pascal: str) -> None:
    assert CamelCase(name) == camel
    assert PascalCase(name) == pascal


def TestAllBundledIdlsAreComplete() -> None:
    for file in files("sapysol").joinpath("idls").iterdir():
        idl: Idl = ReadIdl(json.loads(file.read_text()))
        assert idl.instructions, file.name
        assert not set(idl.instructions) & set(idl.accounts), file.name
        names: list[str] = [account.name for spec in idl.instructions.values() for account in spec.accounts]
        assert all("_" not in name.strip("_") for name in names), file.name
        assert set(idl.accounts) <= set(idl.types), file.name
        assert set(idl.events.values()) <= set(idl.types), file.name


def TestBase58() -> None:
    for data in (b"\0\0\1", bytes(VAULT), bytes(32)):
        padded: bytes = data.rjust(32, b"\0")
        assert _Base58(padded) == str(Pubkey.from_bytes(padded))
