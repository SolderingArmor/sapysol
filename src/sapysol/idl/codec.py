"""Values as bytes and back (Borsh), by the types of an IDL."""

from __future__ import annotations

import re
import struct
from collections.abc import Mapping, Sequence
from typing import Any

from solders.pubkey import Pubkey

from ..keys import ToAddress
from .model import Field, IdlType

_INTEGER: re.Pattern[str] = re.compile(r"([ui])(8|16|32|64|128|256)")
_FLOATS: dict[str, tuple[str, int]] = {"f32": ("<f", 4), "f64": ("<d", 8)}
_COPTION_SIZE: int = 4
_ADDRESS_SIZE: int = 32


class Record(dict[str, Any]):
    """A struct: ``pool.fee`` or ``pool["fee"]``. If a field has the name of a
    method of dict, such as ``items``, only the second form gives the field."""

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError:
            raise AttributeError(f"no field {name!r}; there are: {', '.join(self)}") from None


class Codec:
    """Encodes and decodes the types of one IDL.

    In Python, structs are ``Record``s or dicts, enums are the name of the
    variant (``"Active"``) or ``{"Swap": {...}}`` if it has fields, and lists
    of ``u8`` are bytes."""

    def __init__(self, types: Mapping[str, Mapping[str, Any]]) -> None:
        self.types: Mapping[str, Mapping[str, Any]] = types

    # ---- encoding ----

    def Encode(self, type_: IdlType, value: Any, what: str = "value") -> bytes:
        """A value as bytes. ``what`` names it in errors."""
        if isinstance(type_, str):
            return _EncodeSimple(type_=type_, value=value, what=what)

        (kind, inner), = type_.items()

        if kind == "defined":
            return self._EncodeDefined(name=_TypeName(inner), value=value, what=what)

        if kind == "option":
            return b"\0" if value is None else b"\1" + self.Encode(type_=inner, value=value, what=what)

        if kind == "vec":
            return _Length(len(value)) + self._EncodeItems(type_=inner, values=value, what=what)

        if kind == "array":
            item, count = inner

            if len(value) != count:
                raise ValueError(f"{what} needs exactly {count} items, not {len(value)}")

            return self._EncodeItems(type_=item, values=value, what=what)

        raise ValueError(f"{what} has the type {kind!r}, which sapysol cannot encode")

    def _EncodeItems(self, type_: IdlType, values: Sequence[Any], what: str) -> bytes:
        """The items of a list, one after another."""
        return b"".join(self.Encode(type_=type_, value=value, what=f"{what}[{position}]")
                        for position, value in enumerate(values))

    def _EncodeDefined(self, name: str, value: Any, what: str) -> bytes:
        """A struct or enum of the program."""
        definition: Mapping[str, Any] = self._Definition(name)

        if definition["kind"] == "struct":
            return self._EncodeFields(fields=definition["fields"], value=value, what=what)

        if definition["kind"] != "enum":
            raise ValueError(f"{what} has the type {name}, which sapysol cannot encode")

        variantName, content = _Variant(value=value, what=what)
        names: list[str] = [variant["name"] for variant in definition["variants"]]

        if variantName not in names:
            raise ValueError(f"{what}: {name} has no variant {variantName!r}; there are: {', '.join(names)}")

        index: int = names.index(variantName)
        fields: list[Any] = definition["variants"][index]["fields"]
        return bytes([index]) + self._EncodeFields(fields=fields, value=content, what=f"{what}.{variantName}")

    def _EncodeFields(self, fields: Sequence[Any], value: Any, what: str) -> bytes:
        """Fields with names from a dict, and fields without names from a list."""
        if not fields:
            return b""

        if not isinstance(fields[0], Field):
            # A single field without a name does not need a list around it.
            isList: bool = isinstance(value, (list, tuple))
            values: Sequence[Any] = value if isList else [value]

            if len(values) != len(fields):
                raise ValueError(f"{what} needs {len(fields)} values, not {len(values)}")

            return b"".join(self.Encode(type_=type_, value=item, what=what) for type_, item in zip(fields, values))

        if not isinstance(value, Mapping):
            raise TypeError(f"{what} must be a dict, not {value!r}")

        names: list[str] = [field.name for field in fields]
        wrong: list[str] = [f"unknown {name!r}" for name in value if name not in names]
        wrong += [f"missing {name!r}" for name in names if name not in value]

        if wrong:
            raise ValueError(f"{what}: {', '.join(wrong)}")

        return b"".join(self.Encode(type_=field.type, value=value[field.name], what=f"{what}.{field.name}")
                        for field in fields)

    # ---- decoding ----

    def Decode(self, type_: IdlType, data: bytes, offset: int = 0) -> tuple[Any, int]:
        """The value at ``offset``, and the offset after it."""
        if isinstance(type_, str):
            return _DecodeSimple(type_=type_, data=data, offset=offset)

        (kind, inner), = type_.items()

        if kind == "defined":
            return self._DecodeDefined(name=_TypeName(inner), data=data, offset=offset)

        if kind == "option":
            isThere: bool = _Take(data=data, offset=offset, size=1) != b"\0"
            return self.Decode(type_=inner, data=data, offset=offset + 1) if isThere else (None, offset + 1)

        if kind == "coption":
            return self._DecodeCoption(type_=inner, data=data, offset=offset)

        if kind == "vec":
            count, offset = _ReadLength(data=data, offset=offset)
            return self._DecodeItems(type_=inner, count=count, data=data, offset=offset)

        if kind == "array":
            item, size = inner
            return self._DecodeItems(type_=item, count=size, data=data, offset=offset)

        raise ValueError(f"sapysol cannot decode the type {kind!r}")

    def _DecodeCoption(self, type_: IdlType, data: bytes, offset: int) -> tuple[Any, int]:
        """An option of the token program, which takes the same space if it is empty."""
        isThere: bool = _Take(data=data, offset=offset, size=_COPTION_SIZE) != bytes(_COPTION_SIZE)
        value, end = self.Decode(type_=type_, data=data, offset=offset + _COPTION_SIZE)
        return (value if isThere else None), end

    def _DecodeItems(self, type_: IdlType, count: int, data: bytes, offset: int) -> tuple[Any, int]:
        """The items of a list."""
        if type_ == "u8":
            return _Take(data=data, offset=offset, size=count), offset + count

        items: list[Any] = []

        for _ in range(count):
            item, offset = self.Decode(type_=type_, data=data, offset=offset)
            items.append(item)

        return items, offset

    def _DecodeDefined(self, name: str, data: bytes, offset: int) -> tuple[Any, int]:
        """A struct or enum of the program."""
        definition: Mapping[str, Any] = self._Definition(name)

        if definition["kind"] == "struct":
            return self._DecodeFields(fields=definition["fields"], data=data, offset=offset)

        if definition["kind"] != "enum":
            raise ValueError(f"sapysol cannot decode the type {name}")

        index: int = _Take(data=data, offset=offset, size=1)[0]
        variants: list[Mapping[str, Any]] = definition["variants"]

        if index >= len(variants):
            raise ValueError(f"{name} has no variant number {index}: is the IDL too old?")

        variant: Mapping[str, Any] = variants[index]

        if not variant["fields"]:
            return variant["name"], offset + 1

        content, end = self._DecodeFields(fields=variant["fields"], data=data, offset=offset + 1)
        return Record({variant["name"]: content}), end

    def _DecodeFields(self, fields: Sequence[Any], data: bytes, offset: int) -> tuple[Any, int]:
        """A ``Record``, or a list if the fields have no names."""
        if fields and not isinstance(fields[0], Field):
            items: list[Any] = []

            for type_ in fields:
                item, offset = self.Decode(type_=type_, data=data, offset=offset)
                items.append(item)

            return items, offset

        record: Record = Record()

        for field in fields:
            record[field.name], offset = self.Decode(type_=field.type, data=data, offset=offset)

        return record, offset

    def _Definition(self, name: str) -> Mapping[str, Any]:
        """The definition of a type."""
        if name not in self.types:
            raise ValueError(f"the IDL does not define the type {name}")

        return self.types[name]


def TypeText(type_: IdlType) -> str:
    """A type in the way Python writes it, for help and errors."""
    if isinstance(type_, str):
        return {"pubkey": "address", "publicKey": "address", "string": "str"}.get(type_, type_)

    (kind, inner), = type_.items()

    if kind == "defined":
        return _TypeName(inner)

    if kind in ("option", "coption"):
        return f"{TypeText(inner)} | None"

    if kind in ("vec", "array"):
        item: IdlType = inner[0] if kind == "array" else inner
        return "bytes" if item == "u8" else f"list[{TypeText(item)}]"

    return str(kind)


def _EncodeSimple(type_: str, value: Any, what: str) -> bytes:
    """Numbers, text, addresses and the like."""
    if type_ == "bool":
        _Expect(isRight=isinstance(value, bool), what=what, wanted="True or False", value=value)
        return bytes([value])

    if type_ == "string":
        _Expect(isRight=isinstance(value, str), what=what, wanted="text", value=value)
        content: bytes = value.encode()
        return _Length(len(content)) + content

    if type_ == "bytes":
        _Expect(isRight=isinstance(value, (bytes, bytearray, list)), what=what, wanted="bytes", value=value)
        return _Length(len(value)) + bytes(value)

    if type_ in ("pubkey", "publicKey"):
        return bytes(ToAddress(value))

    if type_ in _FLOATS:
        _Expect(isRight=isinstance(value, (int, float)), what=what, wanted=f"a number ({type_})", value=value)
        return struct.pack(_FLOATS[type_][0], value)

    size, isSigned = _Integer(type_)
    isNumber: bool = isinstance(value, int) and not isinstance(value, bool)
    _Expect(isRight=isNumber, what=what, wanted=f"a whole number ({type_})", value=value)

    try:
        return int(value).to_bytes(length=size, byteorder="little", signed=isSigned)
    except OverflowError:
        raise ValueError(f"{what}: {value} does not fit in {type_}") from None


def _DecodeSimple(type_: str, data: bytes, offset: int) -> tuple[Any, int]:
    """Numbers, text, addresses and the like."""
    if type_ == "bool":
        return _Take(data=data, offset=offset, size=1) != b"\0", offset + 1

    if type_ in ("string", "bytes"):
        size, offset = _ReadLength(data=data, offset=offset)
        content: bytes = _Take(data=data, offset=offset, size=size)
        return (content.decode(errors="replace") if type_ == "string" else content), offset + size

    if type_ in ("pubkey", "publicKey"):
        return Pubkey.from_bytes(_Take(data=data, offset=offset, size=_ADDRESS_SIZE)), offset + _ADDRESS_SIZE

    if type_ in _FLOATS:
        layout, size = _FLOATS[type_]
        return struct.unpack(layout, _Take(data=data, offset=offset, size=size))[0], offset + size

    size, isSigned = _Integer(type_)
    number: bytes = _Take(data=data, offset=offset, size=size)
    return int.from_bytes(number, byteorder="little", signed=isSigned), offset + size


def _Variant(value: Any, what: str) -> tuple[str, Any]:
    """The name and content of an enum's value."""
    if isinstance(value, str):
        return value, []

    if isinstance(value, Mapping) and len(value) == 1:
        (name, content), = value.items()
        return str(name), content

    raise TypeError(f"{what} must be the name of a variant, or {{name: fields}}, not {value!r}")


def _TypeName(inner: Any) -> str:
    """The name in ``{"defined": ...}``, which has two forms."""
    return str(inner["name"] if isinstance(inner, Mapping) else inner)


def _Integer(type_: str) -> tuple[int, bool]:
    """The size of an integer type in bytes, and if it can be negative."""
    match: re.Match[str] | None = _INTEGER.fullmatch(type_)

    if match is None:
        raise ValueError(f"unknown type {type_!r}")

    return int(match[2]) // 8, match[1] == "i"


def _Length(count: int) -> bytes:
    """The number of items, as it stands before them."""
    return count.to_bytes(length=4, byteorder="little")


def _ReadLength(data: bytes, offset: int) -> tuple[int, int]:
    """The number of items, and the offset of the first one."""
    count: int = int.from_bytes(_Take(data=data, offset=offset, size=4), byteorder="little")
    return count, offset + 4


def _Take(data: bytes, offset: int, size: int) -> bytes:
    """``size`` bytes; an error if there are not so many."""
    content: bytes = data[offset:offset + size]

    if len(content) != size:
        raise ValueError("the data ends too early: is the IDL of another version of the program?")

    return content


def _Expect(isRight: bool, what: str, wanted: str, value: Any) -> None:
    """An error if the value has the wrong type."""
    if not isRight:
        raise TypeError(f"{what} must be {wanted}, not {value!r}")
