"""Amounts. Inside sapysol every amount is a whole number of the smallest unit
(lamports for SOL), so nothing is ever lost to rounding."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

Number = int | float | str | Decimal
"""A readable amount, such as ``0.5`` or ``"0.5"``."""

LAMPORTS_PER_SOL: int = 1_000_000_000
"""1 SOL is 1,000,000,000 lamports."""

SOL_DECIMALS: int = 9


def ToUnits(amount: Number, decimals: int) -> int:
    """A readable amount in smallest units: ``ToUnits(amount="1.5", decimals=6)`` is 1500000."""
    try:
        units: Decimal = Decimal(str(amount)).scaleb(decimals)
    except InvalidOperation:
        raise ValueError(f"{amount!r} is not a number") from None

    if not units.is_finite() or units != units.to_integral_value():
        raise ValueError(f"{amount} has more than {decimals} decimal places")

    return int(units)


def FromUnits(units: int, decimals: int) -> Decimal:
    """The readable amount: ``FromUnits(1_500_000, decimals=6)`` is ``Decimal("1.5")``."""
    amount: Decimal = Decimal(units).scaleb(-decimals)
    isWhole: bool = amount == amount.to_integral_value()

    # Without zeros at the end, but never as 1E+2.
    return amount.quantize(Decimal(1)) if isWhole else amount.normalize()


def Sol(amount: Number) -> int:
    """SOL in lamports: ``Sol(0.5)`` is 500000000."""
    return ToUnits(amount=amount, decimals=SOL_DECIMALS)


def ToSol(lamports: int) -> Decimal:
    """Lamports in SOL: ``ToSol(500000000)`` is ``Decimal("0.5")``."""
    return FromUnits(units=lamports, decimals=SOL_DECIMALS)


def CheckAmount(amount: object) -> int:
    """The amount, if it is a positive whole number. Otherwise an error that says what to do."""
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise TypeError(f"an amount is a whole number of smallest units, not {amount!r}: "
                        "convert it with Sol(0.5), or token.Units(0.5)")

    if amount <= 0:
        raise ValueError(f"the amount must be more than zero, not {amount}")

    return amount
