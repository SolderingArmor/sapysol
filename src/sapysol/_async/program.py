"""``Program``: call a program by the names in its IDL."""

from __future__ import annotations

import base64
import difflib
import json
import re
import zlib
from collections.abc import Collection, Iterable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from solana.rpc.models import MemcmpOpts
from solders.account import Account
from solders.instruction import AccountMeta
from solders.instruction import Instruction as InstructionData
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.sysvar import CLOCK, INSTRUCTIONS, RENT
from spl.token.constants import ASSOCIATED_TOKEN_PROGRAM_ID, TOKEN_PROGRAM_ID

from ..idl.codec import Codec, Record, TypeText
from ..idl.model import AccountSpec, CamelCase, Idl, IdlType, InstructionSpec, ReadIdl
from ..keys import AddressLike, HasKeypair, ToAddress
from ..transactions import Receipt, SendOptions, Simulation

if TYPE_CHECKING:
    from .client import AsyncSapysol

# Accounts that have the same address everywhere. Newer IDLs name the address, older ones do not.
_WELL_KNOWN: dict[str, Pubkey] = {
    "systemProgram": Pubkey.default(),
    "tokenProgram": TOKEN_PROGRAM_ID,  # for tokens of Token-2022, pass its address
    "associatedTokenProgram": ASSOCIATED_TOKEN_PROGRAM_ID,
    "rent": RENT,
    "clock": CLOCK,
    "sysvarInstructions": INSTRUCTIONS,
}

_BASE58_DIGITS: str = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_IDL_HEADER_SIZE: int = 44  # discriminator, authority, length
_MAX_IDL_SIZE: int = 20_000_000
_OPTIONS: tuple[str, ...] = ("signers", "feePayer", "options", "remainingAccounts")

_INVOKE: re.Pattern[str] = re.compile(r"Program (\w+) invoke \[\d+\]$")
_FINISHED: re.Pattern[str] = re.compile(r"Program \w+ (success$|failed: )")
_EVENT_PREFIX: str = "Program data: "


class AsyncProgram:
    """A program, from ``await solana.Program(...)``. Its instructions are methods,
    and its types of accounts are attributes::

        counter = await solana.Program("Count...")
        await counter.Increment(authority=wallet, counter=address, amount=5)
        print(await counter.Counter.At(address).count)

    ``print(counter.Increment)`` shows what to pass. If a name is taken by
    ``Program`` itself, use ``counter.instructions["name"]``."""

    def __init__(self, solana: AsyncSapysol, idl: Idl, address: Pubkey) -> None:
        self.solana: AsyncSapysol = solana
        self.idl: Idl = idl
        self.address: Pubkey = address
        self.errors: dict[int, str] = idl.errors
        self.codec: Codec = Codec(idl.types)
        self.instructions: dict[str, AsyncInstructionCall] = {
            name: AsyncInstructionCall(program=self, spec=spec) for name, spec in idl.instructions.items()}
        self.accounts: dict[str, AsyncAccountType] = {
            name: AsyncAccountType(program=self, name=name, discriminator=discriminator)
            for name, discriminator in idl.accounts.items()}

    def __getattr__(self, name: str) -> Any:
        """An instruction or a type of account."""
        if name.startswith("__") or "accounts" not in self.__dict__:
            raise AttributeError(name)

        if name in self.instructions and name in self.accounts:
            raise AttributeError(f"{name} is an instruction and a type of account: "
                                 f"use .instructions[{name!r}] or .accounts[{name!r}]")

        if name in self.instructions:
            return self.instructions[name]

        if name in self.accounts:
            return self.accounts[name]

        hint: str = _Suggestion(name=name, known=[*self.instructions, *self.accounts])
        raise AttributeError(f"{self.idl.name} has no {name!r}{hint}")

    def __dir__(self) -> list[str]:
        return [*super().__dir__(), *self.instructions, *self.accounts]

    def __repr__(self) -> str:
        return f"<Program {self.idl.name} at {self.address}>"

    def Derive(self, *seeds: bytes | str | Pubkey) -> Pubkey:
        """The address that the program owns for these seeds (PDA)."""
        parts: list[bytes] = [seed.encode() if isinstance(seed, str) else bytes(seed) for seed in seeds]
        return Pubkey.find_program_address(parts, self.address)[0]

    def ReadEvent(self, data: bytes) -> Record | None:
        """An event from the logs, or None if it is not one of this program."""
        name: str | None = self.idl.events.get(data[:8])

        if name is None:
            return None

        fields, _ = self.codec.Decode(type_={"defined": name}, data=data, offset=8)
        return Record({"event": name, **fields})


class AsyncInstructionCall:
    """An instruction. Calling it sends a transaction."""

    def __init__(self, program: AsyncProgram, spec: InstructionSpec) -> None:
        self._program: AsyncProgram = program
        self.spec: InstructionSpec = spec
        self.__doc__ = "\n".join([self.usage, *spec.docs])

    @property
    def usage(self) -> str:
        """What to pass. Names in brackets are found automatically."""
        names: list[str] = [f"[{account.name}]" if self._IsAutomatic(account) else account.name
                            for account in self.spec.accounts]
        names += [f"{argument.name}: {TypeText(argument.type)}" for argument in self.spec.args]
        return f"{self.spec.name}({', '.join(names)})"

    def __repr__(self) -> str:
        return f"<{self._program.idl.name}.{self.usage}>"

    async def __call__(self, /, *, signers: Sequence[Keypair] = (), feePayer: Keypair | None = None,
                       options: SendOptions | None = None, remainingAccounts: Sequence[AccountMeta] = (),
                       **values: Any) -> Receipt:
        """Send the instruction in a transaction of its own.

        Keypairs and wallets that are passed as accounts sign it. The first
        wallet pays the fee, or the first keypair if there is no wallet,
        unless there is a ``feePayer``."""
        keypairs: list[Keypair] = [*_Keypairs(values.values()), *signers]
        payer: Keypair | None = feePayer or (keypairs[0] if keypairs else None)

        if payer is None:
            raise TypeError(f"{self.spec.name}: nobody signs; pass a Wallet or Keypair, not only its address")

        instruction: InstructionData = await self.Instruction(remainingAccounts=remainingAccounts, **values)
        return await self._program.solana.Send(instruction, payer=payer, signers=keypairs, options=options)

    async def Simulate(self, /, *, feePayer: AddressLike | None = None, remainingAccounts: Sequence[AccountMeta] = (),
                       **values: Any) -> Simulation:
        """Try the instruction without changing anything. Addresses are enough, no keypairs are needed."""
        instruction: InstructionData = await self.Instruction(remainingAccounts=remainingAccounts, **values)
        signing: list[Pubkey] = [meta.pubkey for meta in instruction.accounts if meta.is_signer]
        wallets: list[Pubkey] = [keypair.pubkey() for keypair in _WalletKeypairs(values.values())]
        candidates: list[Pubkey] = [*wallets, *signing]
        payer: AddressLike | None = feePayer or (candidates[0] if candidates else None)

        if payer is None:
            raise TypeError(f"{self.spec.name}: pass feePayer=address")

        return await self._program.solana.Simulate(instruction, payer=payer)

    async def Instruction(self, /, *, remainingAccounts: Sequence[AccountMeta] = (), **values: Any) -> InstructionData:
        """Only the instruction, to send it together with others: ``await wallet.Send(a, b)``."""
        # Python does not allow some names, so `from` can be passed as `from_`.
        given: dict[str, Any] = {name.removesuffix("_"): value for name, value in values.items()}
        self._CheckNames(given)
        data: bytes = self.spec.discriminator

        for argument in self.spec.args:
            data += self._program.codec.Encode(type_=argument.type, value=given[argument.name], what=argument.name)

        addresses: dict[str, Pubkey] = await _Resolver(program=self._program, call=self, values=given).Resolve()
        metas: list[AccountMeta] = []

        for account in self.spec.accounts:
            isThere: bool = not _IsLeftOut(account=account, values=given)
            metas.append(AccountMeta(pubkey=addresses[account.name], is_signer=account.isSigner and isThere,
                                     is_writable=account.isWritable and isThere))

        return InstructionData(program_id=self._program.address, accounts=[*metas, *remainingAccounts], data=data)

    def _CheckNames(self, given: Mapping[str, Any]) -> None:
        """Errors for names that are wrong or missing."""
        arguments: list[str] = [argument.name for argument in self.spec.args]
        known: list[str] = [*(account.name for account in self.spec.accounts), *arguments]

        for name in given:
            if name not in known:
                hint: str = _Suggestion(name=name, known=[*known, *_OPTIONS])
                raise TypeError(f"{self.spec.name} has no parameter {name!r}{hint}\nusage: {self.usage}")

        for name in arguments:
            if name not in given:
                raise TypeError(f"{self.spec.name} needs {name!r}\nusage: {self.usage}")

    @staticmethod
    def _IsAutomatic(account: AccountSpec) -> bool:
        """True if the account usually does not have to be passed."""
        return (account.address is not None or account.pda is not None or account.isOptional
                or account.name in _WELL_KNOWN or account.name in ("program", "eventAuthority"))


class _Resolver:
    """Finds the addresses of the accounts of one call."""

    def __init__(self, program: AsyncProgram, call: AsyncInstructionCall, values: Mapping[str, Any]) -> None:
        self._program: AsyncProgram = program
        self._call: AsyncInstructionCall = call
        self._values: Mapping[str, Any] = values
        self._found: dict[str, Pubkey] = {}
        self._fetched: dict[str, Any] = {}

    async def Resolve(self) -> dict[str, Pubkey]:
        """The address of every account, by name."""
        waiting: list[AccountSpec] = []

        for account in self._call.spec.accounts:
            address: Pubkey | None = self._Direct(account)

            if address is not None:
                self._found[account.name] = address
            else:
                waiting.append(account)

        # An address can depend on others, in any order: go around until nothing new is found.
        while waiting:
            stillWaiting: list[AccountSpec] = []

            for account in waiting:
                derived: Pubkey | None = await self._Derived(account)

                if derived is None:
                    stillWaiting.append(account)
                else:
                    self._found[account.name] = derived

            if len(stillWaiting) == len(waiting):
                names: str = ", ".join(repr(account.name) for account in waiting)
                raise TypeError(f"{self._call.spec.name} needs the accounts {names}\nusage: {self._call.usage}")

            waiting = stillWaiting

        return self._found

    def _Direct(self, account: AccountSpec) -> Pubkey | None:
        """An address that depends on nothing else."""
        if _IsLeftOut(account=account, values=self._values):
            return self._program.address  # this is how Anchor writes "no account"

        if account.name in self._values:
            return ToAddress(self._values[account.name])

        if account.address is not None:
            return account.address

        if account.pda is not None:
            return None

        if account.name == "program":
            return self._program.address

        if account.name == "eventAuthority":
            return self._program.Derive("__event_authority")

        return _WELL_KNOWN.get(account.name)

    async def _Derived(self, account: AccountSpec) -> Pubkey | None:
        """An address from seeds; None if one of them is not known (yet)."""
        if account.pda is None:
            return None

        seeds: list[bytes] = []

        for seed in account.pda["seeds"]:
            value: bytes | None = await self._Seed(seed)

            if value is None:
                return None

            seeds.append(value)

        owner: Mapping[str, Any] | None = account.pda.get("program") or account.pda.get("programId")
        program: bytes | None = bytes(self._program.address) if owner is None else await self._Seed(owner)

        if program is None:
            return None

        return Pubkey.find_program_address(seeds, Pubkey.from_bytes(program))[0]

    async def _Seed(self, seed: Mapping[str, Any]) -> bytes | None:
        """The bytes of a seed; None if they are not known (yet)."""
        if seed["kind"] == "const":
            return self._Constant(seed)

        name, *fields = [CamelCase(part) for part in seed["path"].split(".")]

        if seed["kind"] == "arg":
            return self._Argument(name=name, fields=fields)

        if name not in self._found:
            return None

        if not fields:
            return bytes(self._found[name])

        return await self._AccountField(name=name, fields=fields, typeName=seed.get("account"))

    def _Constant(self, seed: Mapping[str, Any]) -> bytes:
        """A seed that is always the same."""
        value: Any = seed["value"]

        if isinstance(value, str):
            isAddress: bool = seed.get("type") in ("pubkey", "publicKey")
            return bytes(Pubkey.from_string(value)) if isAddress else value.encode()

        if isinstance(value, list):
            return bytes(value)

        return self._program.codec.Encode(type_=seed["type"], value=value, what="seed")

    def _Argument(self, name: str, fields: list[str]) -> bytes | None:
        """A seed from the arguments of the call; None if the IDL names one that does not exist."""
        types: dict[str, IdlType] = {argument.name: argument.type for argument in self._call.spec.args}

        if name not in types:
            return None

        return self._Inside(type_=types[name], value=self._values[name], fields=fields)

    async def _AccountField(self, name: str, fields: list[str], typeName: str | None) -> bytes:
        """A seed that is stored in another account, which has to be read."""
        if typeName is None:
            raise TypeError(f"{self._call.spec.name}: the IDL does not say what is in {name!r}, "
                            f"so pass the accounts that depend on it\nusage: {self._call.usage}")

        if name not in self._fetched:
            address: Pubkey = self._found[name]
            self._fetched[name] = await self._program.accounts[typeName].At(address)

        return self._Inside(type_={"defined": typeName}, value=self._fetched[name], fields=fields)

    def _Inside(self, type_: IdlType, value: Any, fields: list[str]) -> bytes:
        """Follow a path such as ``params.owner``, and encode what is there."""
        for fieldName in fields:
            inner: Any = type_["defined"]
            struct: str = inner["name"] if isinstance(inner, Mapping) else inner
            type_ = next(field.type for field in self._program.codec.types[struct]["fields"]
                         if field.name == fieldName)
            value = value[fieldName]

        encoded: bytes = self._program.codec.Encode(type_=type_, value=value, what="seed")
        hasLength: bool = type_ in ("string", "bytes") or (isinstance(type_, Mapping) and "vec" in type_)
        return encoded[4:] if hasLength else encoded


class AsyncAccountType:
    """A type of account of a program, to find and read its accounts."""

    def __init__(self, program: AsyncProgram, name: str, discriminator: bytes) -> None:
        self._program: AsyncProgram = program
        self.name: str = name
        self.discriminator: bytes = discriminator

    def __repr__(self) -> str:
        return f"<account type {self._program.idl.name}.{self.name}>"

    async def At(self, address: AddressLike) -> Record:
        """Read the account at an address. ``LookupError`` if there is none."""
        record: Record | None = await self.Find(address)

        if record is None:
            raise LookupError(f"there is no {self.name} at {ToAddress(address)}")

        return record

    async def Find(self, address: AddressLike) -> Record | None:
        """Read the account at an address, or None if there is none."""
        return (await self.AtMany([address]))[0]

    async def AtMany(self, addresses: Sequence[AddressLike]) -> list[Record | None]:
        """Read many accounts at once, in the same order. None where there is none."""
        accounts: list[Account | None] = await self._program.solana.Accounts(addresses)
        return [None if account is None or _IsUnused(account)
                else self._Read(address=ToAddress(address), account=account)
                for address, account in zip(addresses, accounts)]

    async def All(self, filters: Sequence[int | MemcmpOpts] = ()) -> dict[Pubkey, Record]:
        """Every account of this type, by address. Many public servers refuse this for large programs."""
        chosen: list[int | MemcmpOpts] = list(filters)

        if self.discriminator:
            chosen.append(MemcmpOpts(offset=0, bytes=_Base58(self.discriminator)))

        found: dict[Pubkey, Account] = await self._program.solana.ProgramAccounts(self._program.address, filters=chosen)
        return {address: self.Decode(bytes(account.data)) for address, account in found.items()}

    def Decode(self, data: bytes) -> Record:
        """The fields in the data of an account."""
        record, _ = self._program.codec.Decode(type_={"defined": self.name}, data=data,
                                               offset=len(self.discriminator))
        assert isinstance(record, Record)
        return record

    def _Read(self, address: Pubkey, account: Account) -> Record:
        """Decode an account, after a check that it is of this type."""
        data: bytes = bytes(account.data)

        if account.owner != self._program.address or not data.startswith(self.discriminator):
            raise ValueError(f"the account at {address} is not a {self.name} of {self._program.idl.name}")

        return self.Decode(data)


async def LoadProgram(solana: AsyncSapysol, address: AddressLike | None,
                      idl: Mapping[str, Any] | str | Path | None) -> AsyncProgram:
    """See ``Sapysol.Program``."""
    if idl is None:
        if address is None:
            raise TypeError("pass the address of the program, or an IDL")

        raw: Mapping[str, Any] = await FetchIdl(solana=solana, program=address)
    elif isinstance(idl, Mapping):
        raw = idl
    else:
        raw = json.loads(Path(idl).expanduser().read_text())

    parsed: Idl = ReadIdl(raw)
    target: Pubkey | None = parsed.address if address is None else ToAddress(address)

    if target is None:
        raise TypeError("the IDL has no address: pass the address of the program")

    return AsyncProgram(solana=solana, idl=parsed, address=target)


async def FetchIdl(solana: AsyncSapysol, program: AddressLike) -> dict[str, Any]:
    """The IDL that the authors of a program stored on the chain with Anchor."""
    owner: Pubkey = ToAddress(program)
    base: Pubkey = Pubkey.find_program_address([], owner)[0]
    account: Account | None = await solana.Account(Pubkey.create_with_seed(base, "anchor:idl", owner))

    if account is None:
        raise LookupError(f"there is no IDL for {owner} on the chain: pass idl=\"path/to/idl.json\"")

    data: bytes = bytes(account.data)
    size: int = int.from_bytes(data[40:_IDL_HEADER_SIZE], byteorder="little")
    unpacked: bytes = zlib.decompressobj().decompress(data[_IDL_HEADER_SIZE:_IDL_HEADER_SIZE + size], _MAX_IDL_SIZE)
    idl: dict[str, Any] = json.loads(unpacked)
    return idl


def ReadEvents(programs: Mapping[Pubkey, AsyncProgram], logs: Iterable[str]) -> list[dict[str, Any]]:
    """The events of these programs in the logs of a transaction."""
    byAddress: dict[str, AsyncProgram] = {str(address): program for address, program in programs.items()}
    events: list[dict[str, Any]] = []
    running: list[str] = []

    for line in logs:
        started: re.Match[str] | None = _INVOKE.match(line)

        if started:
            running.append(started[1])
        elif _FINISHED.match(line) and running:
            running.pop()
        elif line.startswith(_EVENT_PREFIX) and running and running[-1] in byAddress:
            data: bytes = b"".join(base64.b64decode(part) for part in line.removeprefix(_EVENT_PREFIX).split())
            event: Record | None = byAddress[running[-1]].ReadEvent(data)

            if event is not None:
                events.append(event)

    return events


def _Keypairs(values: Collection[Any]) -> list[Keypair]:
    """The keypairs among the values of a call. Those of wallets come first:
    other keypairs are often of accounts that do not exist yet, and cannot pay."""
    return [*_WalletKeypairs(values), *(value for value in values if isinstance(value, Keypair))]


def _WalletKeypairs(values: Collection[Any]) -> list[Keypair]:
    """The keypairs of the wallets among the values of a call."""
    return [value.keypair for value in values if isinstance(value, HasKeypair)]


def _Base58(data: bytes) -> str:
    """Up to 32 bytes in base58, the form that RPC filters need."""
    zeros: int = len(data) - len(data.lstrip(b"\0"))
    number: int = int.from_bytes(data, byteorder="big")
    text: str = ""

    while number:
        number, digit = divmod(number, len(_BASE58_DIGITS))
        text = _BASE58_DIGITS[digit] + text

    return "1" * zeros + text


def _IsUnused(account: Account) -> bool:
    """True if there is only some SOL at an address. Anybody can send it
    there, so it does not mean that the program created the account."""
    return account.owner == _WELL_KNOWN["systemProgram"] and not account.data


def _IsLeftOut(account: AccountSpec, values: Mapping[str, Any]) -> bool:
    """True for an optional account that is None or was not passed."""
    return account.isOptional and values.get(account.name) is None


def _Suggestion(name: str, known: Iterable[str]) -> str:
    """The name that was probably meant."""
    close: list[str] = difflib.get_close_matches(word=name, possibilities=list(known), n=1)
    return f"; did you mean {close[0]!r}?" if close else ""
