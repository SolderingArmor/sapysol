"""Data of the protocols that is the same with and without async."""

from __future__ import annotations

from dataclasses import dataclass, field

from solders.pubkey import Pubkey

from .keys import AddressLike, ToAddress

DISTRIBUTOR_PROGRAMS: dict[Pubkey, str] = {
    Pubkey.from_string("meRjbQXFNf5En86FXT2YPz1dQzLj4Yb3xK8u1MVgqpb"): "merkle_distributor_v1",
    Pubkey.from_string("DiSLRwcSFvtwvMWSs7ubBMvYRaYNYupa76ZSuYLe6D7j"): "merkle_distributor_v2",
    Pubkey.from_string("Dis2TfkFnXFkrtvAktEkw37sdb7qwJgY6H7YZJwk51wK"): "merkle_distributor_v3",
    Pubkey.from_string("DiS3nNjFVMieMgmiQFm6wgJL7nevk4NrhXKLbtEH1Z2R"): "merkle_distributor_v4",
}
"""The versions of the program, with their IDLs."""

GOVERNOR_PROGRAM: Pubkey = Pubkey.from_string("GovaE4iu227srtG2s3tZzB4RmWBzw8sTwrCLZz7kN7rY")
VOTER_PROGRAM: Pubkey = Pubkey.from_string("voTpe3tHQ7AjQHMapgSue2HJFAh2cGsdokqN3XqmVSj")
GOVERNOR: Pubkey = Pubkey.from_string("EZjEbaSd1KrTUKHNGhyHj42PxnoK742aGaNNqb9Rcpgu")
"""The governor of the Jupiter DAO."""


@dataclass(frozen=True)
class Share:
    """Tokens that a wallet can claim, with the proof that they are for this wallet."""

    distributor: Pubkey
    amount: int
    proof: list[list[int]] = field(repr=False)
    lockedAmount: int = 0


@dataclass(frozen=True)
class VoteInfo:
    """The vote of a wallet."""

    side: int
    power: int
    """In smallest units of JUP."""


def EscrowAddress(locker: AddressLike, owner: AddressLike) -> Pubkey:
    """Where the staked tokens of a wallet are recorded."""
    seeds: list[bytes] = [b"Escrow", bytes(ToAddress(locker)), bytes(ToAddress(owner))]
    return Pubkey.find_program_address(seeds, VOTER_PROGRAM)[0]


def VoteAddress(proposal: AddressLike, owner: AddressLike) -> Pubkey:
    """Where the vote of a wallet is recorded."""
    seeds: list[bytes] = [b"Vote", bytes(ToAddress(proposal)), bytes(ToAddress(owner))]
    return Pubkey.find_program_address(seeds, GOVERNOR_PROGRAM)[0]
