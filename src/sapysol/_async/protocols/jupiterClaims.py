"""Claiming tokens that Jupiter distributes: LFG launches and Active Staking Rewards (ASR)::

    for share in await solana.jupiterClaims.StakingRewards(wallet, timeline="apr-2025"):
        await solana.jupiterClaims.Claim(wallet, share)

There are four versions of the distributor program; the right one is chosen automatically."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import httpx2
from solders.account import Account
from solders.instruction import Instruction
from solders.pubkey import Pubkey

from ..._protocolData import DISTRIBUTOR_PROGRAMS, VOTER_PROGRAM, EscrowAddress, Share
from ...errors import ApiError
from ...idl.codec import Record
from ...keys import AddressLike, ToAddress
from ...network import Coins
from ...transactions import Receipt, SendOptions
from .._platform import HttpClient
from ..client import AsyncSapysol
from ..program import AsyncProgram
from ..token import AsyncToken
from ..wallet import AsyncWallet
from ._bundled import BundledProgram

_REWARDS_URL: str = "https://worker.jup.ag/asr-claim-proof/"
_VERSION_WITH_ESCROW: str = "merkle_distributor_v3"
_VERSION_WITH_TYPES: str = "merkle_distributor_v4"
_PERMISSIONED_TYPES: tuple[int, ...] = (1, 3)
_STAKING_TYPES: tuple[int, ...] = (2, 3)


class AsyncJupiterClaims:
    """``solana.jupiterClaims``."""

    def __init__(self, solana: AsyncSapysol) -> None:
        self._solana: AsyncSapysol = solana

    async def StakingRewards(self, owner: AddressLike, timeline: str,
                             mints: Sequence[AddressLike] = (Coins.JUP,)) -> list[Share]:
        """The staking rewards of a wallet, from Jupiter's website. ``timeline`` is a name such as ``"apr-2025"``."""
        params: dict[str, str] = {"asrTimeline": timeline, "mints": ",".join(str(ToAddress(mint)) for mint in mints)}

        try:
            async with HttpClient(timeout=30) as http:
                response: httpx2.Response = await http.get(url=_REWARDS_URL + str(ToAddress(owner)), params=params)

            response.raise_for_status()
            answer: dict[str, Any] = response.json() if response.text else {}
        except (httpx2.HTTPError, ValueError) as error:
            raise ApiError(f"Jupiter's rewards: {error}") from error

        return [Share(distributor=Pubkey.from_string(entry["merkle_tree"]), amount=int(entry["amount"]),
                      proof=entry["proof"]) for entry in answer.get("claim") or []]

    async def IsClaimed(self, distributor: AddressLike, owner: AddressLike) -> bool:
        """True if the wallet claimed already."""
        program, _ = await _Load(solana=self._solana, distributor=distributor)
        status: Record | None = await program.ClaimStatus.Find(
            _StatusAddress(program=program, distributor=distributor, owner=owner))
        return status is not None

    async def Claim(self, wallet: AsyncWallet, share: Share, options: SendOptions | None = None) -> Receipt | None:
        """Claim tokens. None if the wallet claimed them already.

        Some distributors, such as those of staking rewards, stake what they pay
        out. If the wallet has nothing staked yet, this opens a stake that is
        locked for as long as possible, as Jupiter's website does."""
        if await self.IsClaimed(distributor=share.distributor, owner=wallet):
            return None

        instructions: list[Instruction] = await self.ClaimInstructions(owner=wallet, share=share)
        return await wallet.Send(*instructions, options=options)

    async def ClaimInstructions(self, owner: AddressLike, share: Share) -> list[Instruction]:
        """The instructions of ``Claim``."""
        wallet: Pubkey = ToAddress(owner)
        program, state = await _Load(solana=self._solana, distributor=share.distributor)
        version: str = DISTRIBUTOR_PROGRAMS[program.address]
        common: dict[str, Any] = {
            "distributor": share.distributor, "from": state.tokenVault, "claimant": wallet,
            "claimStatus": _StatusAddress(program=program, distributor=share.distributor, owner=wallet),
            "amountUnlocked": share.amount, "amountLocked": share.lockedAmount, "proof": share.proof}

        hasTypes: bool = version == _VERSION_WITH_TYPES

        if hasTypes and state.claimType in _PERMISSIONED_TYPES:
            raise ValueError(f"{share.distributor} only pays out with a signature of its operator, {state.operator}")

        if hasTypes and state.claimType in _STAKING_TYPES:
            return [*await _OpenEscrow(solana=self._solana, state=state, owner=wallet),
                    await program.NewClaimAndStake.Instruction(
                        **common, **await _EscrowAccounts(solana=self._solana, state=state, owner=wallet))]

        token: AsyncToken = await self._solana.Token(state.mint)
        common["to"] = token.AccountOf(wallet)
        common["tokenProgram"] = token.program

        setup: list[Instruction] = []

        if version == _VERSION_WITH_ESCROW:
            common.update(await _EscrowAccounts(solana=self._solana, state=state, owner=wallet))
            setup = await _OpenEscrow(solana=self._solana, state=state, owner=wallet)

        createAccount: Instruction = token.CreateAccountInstruction(owner=wallet, payer=wallet)
        return [*setup, createAccount, await program.NewClaim.Instruction(**common)]


async def _Load(solana: AsyncSapysol, distributor: AddressLike) -> tuple[AsyncProgram, Record]:
    """A distributor, and its version of the program."""
    address: Pubkey = ToAddress(distributor)
    account: Account | None = await solana.Account(address)

    if account is None:
        raise LookupError(f"there is no distributor at {address}")

    if account.owner not in DISTRIBUTOR_PROGRAMS:
        raise ValueError(f"the account at {address} is not a distributor of Jupiter")

    program: AsyncProgram = BundledProgram(solana=solana, name=DISTRIBUTOR_PROGRAMS[account.owner],
                                           address=account.owner)
    return program, program.MerkleDistributor.Decode(bytes(account.data))


def _StatusAddress(program: AsyncProgram, distributor: AddressLike, owner: AddressLike) -> Pubkey:
    """The account that exists once a wallet has claimed."""
    return program.Derive("ClaimStatus", ToAddress(owner), ToAddress(distributor))


async def _EscrowAccounts(solana: AsyncSapysol, state: Record, owner: Pubkey) -> dict[str, Pubkey]:
    """The accounts of a wallet's staked tokens."""
    escrow: Pubkey = EscrowAddress(locker=state.locker, owner=owner)
    return {"voterProgram": VOTER_PROGRAM, "locker": state.locker, "escrow": escrow,
            "escrowTokens": (await solana.Token(state.mint)).AccountOf(escrow)}


async def _OpenEscrow(solana: AsyncSapysol, state: Record, owner: Pubkey) -> list[Instruction]:
    """Prepare a wallet for its first stake; nothing to do if it has one."""
    voter: AsyncProgram = solana.jupiterDao.voter
    escrow: Pubkey = EscrowAddress(locker=state.locker, owner=owner)
    token: AsyncToken = await solana.Token(state.mint)
    # The account for the staked tokens must exist, and creating it twice does no harm.
    instructions: list[Instruction] = [token.CreateAccountInstruction(owner=escrow, payer=owner)]

    if await voter.Escrow.Find(escrow) is None:
        instructions += [
            await voter.NewEscrow.Instruction(locker=state.locker, escrow=escrow, escrowOwner=owner, payer=owner),
            await voter.ToggleMaxLock.Instruction(locker=state.locker, escrow=escrow, escrowOwner=owner,
                                                  isMaxLock=True)]

    return instructions
