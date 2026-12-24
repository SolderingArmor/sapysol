"""Votes of the Jupiter DAO, for one wallet or many::

    await solana.jupiterDao.Vote(wallet, proposal="6txW...", side=2)
    AsyncForEach(wallets, lambda wallet: solana.jupiterDao.Vote(wallet, proposal="6txW...", side=2))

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
from ..client import AsyncSapysol
from ..program import AsyncProgram
from ..wallet import AsyncWallet
from ._bundled import BundledProgram


class AsyncJupiterDao:
    """``solana.jupiterDao``."""

    def __init__(self, solana: AsyncSapysol) -> None:
        self._solana: AsyncSapysol = solana

    @property
    def governor(self) -> AsyncProgram:
        """The program with the proposals."""
        return BundledProgram(solana=self._solana, name="jupiter_governor", address=GOVERNOR_PROGRAM)

    @property
    def voter(self) -> AsyncProgram:
        """The program with the staked JUP."""
        return BundledProgram(solana=self._solana, name="jupiter_voter", address=VOTER_PROGRAM)

    async def VoteOf(self, proposal: AddressLike, owner: AddressLike) -> VoteInfo | None:
        """How a wallet voted; None if it did not."""
        record: Record | None = await self.governor.Vote.Find(VoteAddress(proposal=proposal, owner=owner))

        if record is None or record.votingPower == 0:
            return None

        return VoteInfo(side=record.side, power=record.votingPower)

    async def Vote(self, wallet: AsyncWallet, proposal: AddressLike, side: int, *, mayChange: bool = False,
                   options: SendOptions | None = None) -> Receipt | None:
        """Vote with the staked JUP of a wallet.

        None if there is nothing to do, because the wallet voted for this side
        already. A vote for another side is only changed with ``mayChange``."""
        target: Pubkey = ToAddress(proposal)
        recordAddress: Pubkey = VoteAddress(proposal=target, owner=wallet)
        record: Record | None = await self.governor.Vote.Find(recordAddress)

        if record is not None and record.votingPower > 0:
            if record.side == side:
                return None

            if not mayChange:
                raise ValueError(f"{wallet.address} voted for side {record.side} already: pass mayChange=True")

        dao: Pubkey = (await self.governor.Proposal.At(target)).governor
        locker: Pubkey = (await self.governor.Governor.At(dao)).locker
        escrow: Pubkey = EscrowAddress(locker=locker, owner=wallet)

        if await self.voter.Escrow.Find(escrow) is None:
            raise ValueError(f"{wallet.address} has no staked JUP, so it cannot vote")

        instructions: list[Instruction] = []

        if record is None:
            instructions.append(await self.governor.NewVote.Instruction(
                proposal=target, vote=recordAddress, payer=wallet, voter=wallet))

        instructions.append(await self.voter.CastVote.Instruction(
            locker=locker, escrow=escrow, voteDelegate=wallet, proposal=target, vote=recordAddress, governor=dao,
            governProgram=GOVERNOR_PROGRAM, side=side))
        return await wallet.Send(*instructions, options=options)


