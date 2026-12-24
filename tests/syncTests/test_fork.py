# Generated from tests/asyncTests/test_fork.py by scripts/generateSync.py. Do not edit.
"""The bundled protocols, on a local copy of mainnet. Run with SAPYSOL_FORK=1."""

from __future__ import annotations

import hashlib
import secrets
import time
from typing import Any

import httpx2
import pytest
from solders.account import Account
from spl.token.constants import TOKEN_2022_PROGRAM_ID
from spl.token.instructions import get_associated_token_address

from sapysol import (
    Program,
    Sapysol,
    Token,
    Wallet,
    Coins,
    Keypair,
    Pubkey,
    Receipt,
    Sol,
    TransactionFailed,
)
from sapysol._sync.protocols._bundled import BundledProgram
from sapysol.protocols import (
    DISTRIBUTOR_PROGRAMS,
    GOVERNOR,
    Exchange,
    MeteoraPool,
    PumpCurve,
    RaydiumPool,
    EscrowAddress,
    Share,
)

from .helpers import RichWallet

pytestmark = pytest.mark.mainnet_fork

AMOUNT: int = 5_000_000
MAYHEM_PROGRAM: Pubkey = Pubkey.from_string("MAyhSmzXzV1pTf7LsNkrNwkWKTo4ougAJ1PPg47MD4e")


@pytest.fixture
def fork(forkUrl: str) -> Sapysol:
    """A connection to a local copy of mainnet."""
    return Sapysol(forkUrl)


def Cheat(solana: Sapysol, method: str, *params: Any) -> None:
    """Change the fork in a way that no transaction could."""
    request: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "method": method, "params": list(params)}
    answer: dict[str, Any] = httpx2.post(solana.network.url, json=request, timeout=60).json()
    assert "error" not in answer, answer


def Give(solana: Sapysol, owner: Wallet, token: Token, amount: int) -> None:
    """Tokens out of nothing."""
    Cheat(solana, "surfnet_setTokenAccount", str(owner.address), str(token.address), {"amount": amount},
          str(token.program))


def TradeThereAndBack(exchange: Exchange, wallet: Wallet, mint: Pubkey) -> None:
    """Buy and sell again; the quotes must be exactly right."""
    quote: int = exchange.Quote(owner=wallet, pay=Coins.SOL, amount=Sol(0.05))
    exchange.Swap(wallet=wallet, pay=Coins.SOL, amount=Sol(0.05))
    bought: int = wallet.TokenBalance(mint)
    assert bought == quote > 0

    quote = exchange.Quote(owner=wallet, pay=mint, amount=bought)
    before: int = wallet.Balance()
    receipt: Receipt = exchange.Swap(wallet=wallet, pay=mint, amount=bought)
    assert wallet.Balance() - before + (receipt.fee or 0) >= quote > 0
    assert wallet.TokenBalance(mint) == 0
    assert wallet.TokenBalance(Coins.SOL) == 0


def TestRaydium(fork: Sapysol) -> None:
    pool: RaydiumPool = fork.raydium.Pool("879F697iuDJGMevRkRcnW21fcXiAeLJK1ffsw2ATebce")
    [mint] = [mint for mint in pool.mints if mint != Coins.SOL]
    TradeThereAndBack(exchange=pool, wallet=RichWallet(fork), mint=mint)


def TestMeteora(fork: Sapysol) -> None:
    pool: MeteoraPool = fork.meteora.Pool("BGm1tav58oGcsQJehL9WXBFXF7D27vZsKefj4xJKD5Y")
    assert pool.Price() > 0
    TradeThereAndBack(exchange=pool, wallet=RichWallet(fork), mint=Coins.USDC)


def TestMinimumIsEnforced(fork: Sapysol) -> None:
    pool: RaydiumPool = fork.raydium.Pool("879F697iuDJGMevRkRcnW21fcXiAeLJK1ffsw2ATebce")

    with pytest.raises(TransactionFailed):
        pool.Swap(wallet=RichWallet(fork), pay=Coins.SOL, amount=Sol(0.05), minimum=2**63)


def TestPump(fork: Sapysol) -> None:
    wallet: Wallet = RichWallet(fork)
    mint: Keypair = Keypair()
    program: Program = fork.pump.program
    mayhemVault: Pubkey = Pubkey.find_program_address([b"sol-vault"], MAYHEM_PROGRAM)[0]
    program.CreateV2(
        mint=mint, user=wallet, name="Test", symbol="TEST", uri="https://example.com", creator=wallet.address,
        isMayhemMode=False, isCashbackEnabled=[False], creatorFeeBps=[0], isHolderReward=[False],
        mayhemTokenVault=get_associated_token_address(owner=mayhemVault, mint=mint.pubkey(),
                                                      token_program_id=TOKEN_2022_PROGRAM_ID))
    curve: PumpCurve = fork.pump.Curve(mint)
    assert not curve.isComplete
    TradeThereAndBack(exchange=curve, wallet=wallet, mint=mint.pubkey())


def TestMetadata(fork: Sapysol) -> None:
    metadata = fork.metaplex.TokenMetadata(Coins.USDC)
    assert metadata is not None
    assert (metadata.name, metadata.symbol) == ("USD Coin", "USDC")


def RootFor(claimant: Pubkey) -> list[int]:
    """The root of a Merkle tree with a single leaf, which needs no proof."""
    amounts: bytes = AMOUNT.to_bytes(length=8, byteorder="little") + bytes(8)
    inner: bytes = hashlib.sha256(bytes(claimant) + amounts).digest()
    return list(hashlib.sha256(b"\0" + inner).digest())


def CreateDistributor(solana: Sapysol, admin: Wallet, claimant: Pubkey, version: int, token: Token,
                      claimType: int = 0) -> Share:
    """Offer tokens to one wallet, in the way of a version of the program."""
    name: str = f"merkle_distributor_v{version}"
    [address] = [address for address, idl in DISTRIBUTOR_PROGRAMS.items() if idl == name]
    program: Program = BundledProgram(solana=solana, name=name, address=address)
    base: Keypair = Keypair()
    now: int = solana.Clock().unixTime
    tree: dict[str, Any] = {"version": 0, "root": RootFor(claimant), "maxNumNodes": 1,
                            "startVestingTs": now + 3_600, "endVestingTs": now + 7_200,
                            "clawbackStartTs": now + 10 * 86_400, "closable": False}
    locker: Pubkey = solana.jupiterDao.governor.Governor.At(GOVERNOR).locker
    seeds: list[bytes | str | Pubkey] = ["MerkleDistributor", base.pubkey(), token.address, bytes(8)]
    accounts: dict[str, Any] = {"mint": token.address, "admin": admin, "tokenProgram": token.program,
                                "clawbackReceiver": token.AccountOf(admin)}

    if version == 1:
        # Without a base, only the version makes the address unique.
        unique: int = secrets.randbits(63)
        seeds = ["MerkleDistributor", token.address, unique.to_bytes(length=8, byteorder="little")]
        tree |= {"version": unique}
        tree |= {"maxTotalClaim": AMOUNT, "enableSlot": 0}
    elif version == 2:
        tree |= {"maxTotalClaim": AMOUNT, "activationPoint": 0, "activationType": 0}
    elif version == 3:
        tree |= {"maxTotalClaim": AMOUNT, "enableSlot": 0, "locker": locker}
    else:
        tree |= {"totalClaim": AMOUNT, "activationPoint": 0, "activationType": 0, "totalBonus": 0,
                 "bonusVestingDuration": 0, "claimType": claimType, "operator": Pubkey.default(),
                 "locker": locker if claimType == 2 else Pubkey.default()}
        tree = {"params": tree}

    distributor: Pubkey = program.Derive(*seeds)

    if version > 1:
        accounts["base"] = base

    admin.Send(token.CreateAccountInstruction(owner=distributor, payer=admin))
    program.NewDistributor(distributor=distributor, tokenVault=token.AccountOf(distributor), **accounts, **tree)
    admin.SendToken(token.address, to=distributor, amount=AMOUNT)
    return Share(distributor=distributor, amount=AMOUNT, proof=[])


@pytest.mark.parametrize(("version", "claimType"), [(1, 0), (2, 0), (3, 0), (4, 0), (4, 2)])
def TestClaims(fork: Sapysol, version: int, claimType: int) -> None:
    admin, claimant = RichWallet(fork), RichWallet(fork)
    token: Token = fork.Token(Coins.JUP)
    Give(solana=fork, owner=admin, token=token, amount=AMOUNT)
    share: Share = CreateDistributor(solana=fork, admin=admin, claimant=claimant.address, version=version,
                                     token=token, claimType=claimType)
    assert not fork.jupiterClaims.IsClaimed(distributor=share.distributor, owner=claimant)

    assert fork.jupiterClaims.Claim(wallet=claimant, share=share) is not None
    assert fork.jupiterClaims.IsClaimed(distributor=share.distributor, owner=claimant)
    assert fork.jupiterClaims.Claim(wallet=claimant, share=share) is None

    locker: Pubkey = fork.jupiterDao.governor.Governor.At(GOVERNOR).locker
    escrow = fork.jupiterDao.voter.Escrow.Find(EscrowAddress(locker=locker, owner=claimant))

    if version == 3 or claimType == 2:
        assert escrow is not None
        assert (escrow.amount, escrow.isMaxLock) == (AMOUNT, True)
        assert claimant.TokenBalance(Coins.JUP) == 0
    else:
        assert claimant.TokenBalance(Coins.JUP) == AMOUNT

    if claimType == 2:
        CheckVoting(solana=fork, wallet=claimant)


def CheckVoting(solana: Sapysol, wallet: Wallet) -> None:
    """Vote with staked JUP on the newest proposal, which is opened again."""
    governor: Program = solana.jupiterDao.governor
    index: int = governor.Governor.At(GOVERNOR).proposalCount - 1
    proposal: Pubkey = governor.Derive("Proposal", GOVERNOR, index.to_bytes(length=8, byteorder="little"))
    account: Account | None = solana.Account(proposal)
    assert account is not None
    data: bytes = bytes(account.data)
    endsAt: int = governor.Proposal.Decode(data).votingEndsAt
    later: int = int(time.time()) + 7 * 86_400
    old, new = (moment.to_bytes(length=8, byteorder="little") for moment in (endsAt, later))
    assert data.count(old) == 1
    Cheat(solana, "surfnet_setAccount", str(proposal), {"data": data.replace(old, new).hex()})

    assert solana.jupiterDao.VoteOf(proposal=proposal, owner=wallet) is None
    assert solana.jupiterDao.Vote(wallet=wallet, proposal=proposal, side=1) is not None
    assert solana.jupiterDao.Vote(wallet=wallet, proposal=proposal, side=1) is None

    with pytest.raises(ValueError, match="mayChange"):
        solana.jupiterDao.Vote(wallet=wallet, proposal=proposal, side=2)

    solana.jupiterDao.Vote(wallet=wallet, proposal=proposal, side=2, mayChange=True)
    vote = solana.jupiterDao.VoteOf(proposal=proposal, owner=wallet)
    assert vote is not None
    assert vote.side == 2
    assert vote.power > 0
