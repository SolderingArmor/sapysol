# Generated from src/sapysol/_async/protocols/jupiterDao.py by scripts/generateSync.py. Do not edit.
"""Votes of the Jupiter DAO, for one wallet or many::

    solana.jupiterDao.Vote(wallet, proposal="6txW...", side=2)
    ForEach(wallets, lambda wallet: solana.jupiterDao.Vote(wallet, proposal="6txW...", side=2))

Staking and everything else is in ``solana.jupiterDao.governor`` and ``.voter``."""

from __future__ import annotations

from solders.instruction import Instruction
from solders.pubkey import Pubkey

from ..._protocolData import (
    GOVERNOR_PROGRAM,
    VOTER_PROGRAM,
    EscrowAddress,
    VoteAddress,
    VoteInfo,
)
from ...idl.codec import Record
from ...keys import AddressLike, ToAddress
from ...transactions import Receipt, SendOptions
from ..client import Sapysol
from ..program import Program
from ..wallet import Wallet
from ._bundled import BundledProgram


class JupiterDao:
    """``solana.jupiterDao``."""

    def __init__(self, solana: Sapysol) -> None:
        self._solana: Sapysol = solana

    @property
    def governor(self) -> Program:
        """The program with the proposals."""
        return BundledProgram(solana=self._solana, name="jupiter_governor", address=GOVERNOR_PROGRAM)

    @property
    def voter(self) -> Program:
        """The program with the staked JUP."""
        return BundledProgram(solana=self._solana, name="jupiter_voter", address=VOTER_PROGRAM)

    def VoteOf(self, proposal: AddressLike, owner: AddressLike) -> VoteInfo | None:
        """How a wallet voted; None if it did not."""
        record: Record | None = self.governor.Vote.Find(VoteAddress(proposal=proposal, owner=owner))

        if record is None or record.votingPower == 0:
            return None

        return VoteInfo(side=record.side, power=record.votingPower)

    def Vote(self, wallet: Wallet, proposal: AddressLike, side: int, *, mayChange: bool = False,
             options: SendOptions | None = None) -> Receipt | None:
        """Vote with the staked JUP of a wallet.

        None if there is nothing to do, because the wallet voted for this side
        already. A vote for another side is only changed with ``mayChange``."""
        target: Pubkey = ToAddress(proposal)
        recordAddress: Pubkey = VoteAddress(proposal=target, owner=wallet)
        record: Record | None = self.governor.Vote.Find(recordAddress)

        if record is not None and record.votingPower > 0:
            if record.side == side:
                return None

            if not mayChange:
                raise ValueError(f"{wallet.address} voted for side {record.side} already: pass mayChange=True")

        dao: Pubkey = self.governor.Proposal.At(target).governor
        locker: Pubkey = self.governor.Governor.At(dao).locker
        escrow: Pubkey = EscrowAddress(locker=locker, owner=wallet)

        if self.voter.Escrow.Find(escrow) is None:
            raise ValueError(f"{wallet.address} has no staked JUP, so it cannot vote")

        instructions: list[Instruction] = []

        if record is None:
            instructions.append(self.governor.NewVote.Instruction(
                proposal=target, vote=recordAddress, payer=wallet, voter=wallet))

        instructions.append(self.voter.CastVote.Instruction(
            locker=locker, escrow=escrow, voteDelegate=wallet, proposal=target, vote=recordAddress, governor=dao,
            governProgram=GOVERNOR_PROGRAM, side=side))
        return wallet.Send(*instructions, options=options)


