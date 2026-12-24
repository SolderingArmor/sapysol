"""IDLs in one form. There are three in use: of Anchor since 0.30, of Anchor
before that, and of Shank (Metaplex)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any

from solders.pubkey import Pubkey

IdlType = Any  # nested JSON: "u64", {"vec": "u8"}, {"defined": {"name": "Pool"}}

_DISCRIMINATOR_SIZE: int = 8


@dataclass(frozen=True)
class AccountSpec:
    """An account that an instruction needs."""

    name: str
    isSigner: bool
    isWritable: bool
    isOptional: bool
    address: Pubkey | None
    pda: Mapping[str, Any] | None


@dataclass(frozen=True)
class Field:
    """A name with a type."""

    name: str
    type: IdlType


@dataclass(frozen=True)
class InstructionSpec:
    """An instruction of a program."""

    name: str
    discriminator: bytes
    accounts: list[AccountSpec]
    args: list[Field]
    docs: list[str]


@dataclass(frozen=True)
class Idl:
    """What a program offers. Names of instructions, accounts, arguments and fields are in snakeCase."""

    name: str
    address: Pubkey | None
    instructions: dict[str, InstructionSpec]
    accounts: dict[str, bytes]
    """The types of accounts, with the bytes that their data starts with."""

    events: dict[bytes, str]
    errors: dict[int, str]
    types: dict[str, Mapping[str, Any]] = field(repr=False)


def SnakeCase(name: str) -> str:
    """``NewClaimAndStake`` as ``NewClaimAndStake``."""
    spaced: str = re.sub(pattern=r"([a-z0-9])([A-Z])", repl=r"\1_\2", string=name)
    spaced = re.sub(pattern=r"([A-Z]+)([A-Z][a-z])", repl=r"\1_\2", string=spaced)
    return spaced.lower()


def CamelCase(name: str) -> str:
    """``new_claim_and_stake`` or ``NewClaimAndStake`` as ``newClaimAndStake``."""
    snake: str = SnakeCase(name)
    text: str = snake.lstrip("_")
    first, *others = text.split("_")
    prefix: str = "_" * (len(snake) - len(text))
    return prefix + first + "".join(part.capitalize() for part in others)


def PascalCase(name: str) -> str:
    """``new_claim_and_stake`` as ``NewClaimAndStake``."""
    camel: str = CamelCase(name)
    return camel[:1].upper() + camel[1:]


def ReadIdl(raw: Mapping[str, Any]) -> Idl:
    """An IDL of any form."""
    metadata: Mapping[str, Any] = raw.get("metadata") or {}
    address: str | None = raw.get("address") or metadata.get("address")
    types: dict[str, Mapping[str, Any]] = {}

    # Older IDLs define accounts and events where they list them.
    for entry in [*raw.get("types", []), *raw.get("accounts", []), *raw.get("events", [])]:
        definition: Mapping[str, Any] | None = _Definition(entry)

        if definition is not None:
            types[entry["name"]] = definition

    instructions: list[InstructionSpec] = [_Instruction(entry) for entry in raw["instructions"]]
    isShank: bool = metadata.get("origin") == "shank"
    return Idl(
        name=str(metadata.get("name") or raw.get("name") or "program"),
        address=Pubkey.from_string(address) if address else None,
        instructions={instruction.name: instruction for instruction in instructions},
        accounts={entry["name"]: b"" if isShank else _Discriminator(entry=entry, kind="account")
                  for entry in raw.get("accounts", [])},
        events={_Discriminator(entry=entry, kind="event"): entry["name"] for entry in raw.get("events", [])},
        errors={entry["code"]: entry.get("msg") or entry["name"] for entry in raw.get("errors") or []},
        types=types)


def _Definition(entry: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The type that an entry defines, with its fields in snakeCase."""
    if "type" in entry:
        definition: Mapping[str, Any] = entry["type"]
    elif "fields" in entry:  # an event of an older IDL
        definition = {"kind": "struct", "fields": entry["fields"]}
    else:
        return None

    if definition["kind"] == "struct":
        return {"kind": "struct", "fields": _Fields(definition.get("fields") or [])}

    if definition["kind"] == "enum":
        variants: list[dict[str, Any]] = [
            {"name": variant["name"], "fields": _Fields(variant.get("fields") or [])}
            for variant in definition["variants"]]
        return {"kind": "enum", "variants": variants}

    return definition


def _Fields(fields: Sequence[Any]) -> list[Any]:
    """Fields with names as ``Field``, and fields without names as types."""
    return [Field(name=CamelCase(entry["name"]), type=entry["type"]) if _IsNamed(entry) else entry
            for entry in fields]


def _IsNamed(entry: Any) -> bool:
    """True for ``{"name": ..., "type": ...}``."""
    return isinstance(entry, Mapping) and "name" in entry and "type" in entry


def _Instruction(entry: Mapping[str, Any]) -> InstructionSpec:
    """An instruction of any form of IDL."""

    if "discriminant" in entry:  # Shank
        discriminator: bytes = bytes([entry["discriminant"]["value"]])
    elif "discriminator" in entry:
        discriminator = bytes(entry["discriminator"])
    else:
        discriminator = sha256(f"global:{SnakeCase(entry['name'])}".encode()).digest()[:_DISCRIMINATOR_SIZE]

    return InstructionSpec(
        name=PascalCase(entry["name"]), discriminator=discriminator, accounts=_Accounts(entry["accounts"]),
        args=[Field(name=CamelCase(argument["name"]), type=argument["type"]) for argument in entry["args"]],
        docs=list(entry.get("docs") or []))


def _Accounts(entries: Sequence[Mapping[str, Any]]) -> list[AccountSpec]:
    """The accounts of an instruction, with groups of accounts flattened."""
    accounts: list[AccountSpec] = []

    for entry in entries:
        if "accounts" in entry:
            accounts += _Accounts(entry["accounts"])
            continue

        address: str | None = entry.get("address")
        accounts.append(AccountSpec(
            name=CamelCase(entry["name"]),
            isSigner=bool(entry.get("signer", entry.get("isSigner"))),
            isWritable=bool(entry.get("writable", entry.get("isMut"))),
            isOptional=bool(entry.get("optional", entry.get("isOptional"))),
            address=Pubkey.from_string(address) if address else None,
            pda=entry.get("pda")))

    return accounts


def _Discriminator(entry: Mapping[str, Any], kind: str) -> bytes:
    """The bytes that mark an account or event."""
    if "discriminator" in entry:
        return bytes(entry["discriminator"])

    return sha256(f"{kind}:{entry['name']}".encode()).digest()[:_DISCRIMINATOR_SIZE]
