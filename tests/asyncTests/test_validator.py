"""Real transactions on an empty chain."""

from __future__ import annotations

import pytest
from solana.constants import SYSTEM_PROGRAM_ID
from solders.hash import Hash
from solders.system_program import TransferParams, transfer
from spl.token.constants import TOKEN_2022_PROGRAM_ID, TOKEN_PROGRAM_ID

from sapysol import (
    AsyncSapysol,
    AsyncToken,
    AsyncWallet,
    Coins,
    Instruction,
    Keypair,
    Pubkey,
    Receipt,
    SendOptions,
    Sol,
    TransactionFailed,
)
from sapysol.transactions import BudgetInstructions, CompileMessage, Sign

from .helpers import RichWallet

pytestmark = pytest.mark.validator


@pytest.fixture
def validator(validatorUrl: str) -> AsyncSapysol:
    """A connection to an empty chain."""
    return AsyncSapysol(validatorUrl)


@pytest.fixture
async def wallet(validator: AsyncSapysol) -> AsyncWallet:
    """A wallet with SOL."""
    return await RichWallet(solana=validator, lamports=Sol(1000))


def NewAddress() -> Pubkey:
    """An address that nobody used."""
    return Keypair().pubkey()


async def TestSendSol(wallet: AsyncWallet) -> None:
    friend: Pubkey = NewAddress()
    before: int = await wallet.Balance()
    receipt: Receipt = await wallet.SendSol(to=friend, amount=Sol(0.5))
    assert await wallet.solana.Balance(friend) == Sol(0.5)
    assert await wallet.Balance() == before - Sol(0.5) - (receipt.fee or 0)


async def TestPriorityFeeIsAdded(wallet: AsyncWallet) -> None:
    receipt: Receipt = await wallet.SendSol(to=NewAddress(), amount=Sol(1), options=SendOptions(priorityFee=10_000))
    assert receipt.fee == 15_000
    assert str(receipt.signature) in receipt.link
    assert "cluster=custom" in receipt.link


@pytest.mark.parametrize("priorityFee", [0, 12_345])
async def TestSendAllSolLeavesNothing(validator: AsyncSapysol, priorityFee: int) -> None:
    source: AsyncWallet = await RichWallet(solana=validator, lamports=Sol(1))
    target: Pubkey = NewAddress()
    await source.SendAllSol(to=target, options=SendOptions(priorityFee=priorityFee))
    assert await source.Balance() == 0
    assert await validator.Balance(target) == Sol(1) - 5_000 - priorityFee


async def TestFailureCostsNothing(wallet: AsyncWallet) -> None:
    before: int = await wallet.Balance()

    with pytest.raises(TransactionFailed):
        await wallet.SendSol(to=NewAddress(), amount=before * 2)

    assert await wallet.Balance() == before


async def TestManyPayments(wallet: AsyncWallet) -> None:
    payments: dict[Pubkey, int] = {NewAddress(): Sol(0.01) + number for number in range(45)}
    outcomes = await wallet.SendSolToMany(payments)
    outcomes.RaiseIfFailed()
    assert len(outcomes) == 3
    assert await wallet.solana.Balances(list(payments)) == payments


async def TestSendATransactionThatIsSignedAlready(wallet: AsyncWallet) -> None:
    friend: Pubkey = NewAddress()
    payment: Instruction = transfer(TransferParams(from_pubkey=wallet.address, to_pubkey=friend, lamports=Sol(1)))
    latest: Hash = (await wallet.solana.Call(lambda client: client.get_latest_blockhash())).value.blockhash
    message = CompileMessage(instructions=[*BudgetInstructions(unitLimit=1000, priorityFee=0), payment],
                             payer=wallet.address, blockhash=latest)
    await wallet.solana.SendTransaction(bytes(Sign(message=message, keypairs=[wallet.keypair])))
    assert await wallet.solana.Balance(friend) == Sol(1)


async def TestSeveralServers(validator: AsyncSapysol) -> None:
    broken: str = "http://127.0.0.1:1"
    solana: AsyncSapysol = AsyncSapysol(validator.network.url, broadcastUrls=[validator.network.url, broken])
    friend: Pubkey = NewAddress()
    await (await RichWallet(solana=solana)).SendSol(to=friend, amount=Sol(1))
    assert await solana.Balance(friend) == Sol(1)


@pytest.mark.parametrize("program", [TOKEN_PROGRAM_ID, TOKEN_2022_PROGRAM_ID])
async def TestLifeOfAToken(wallet: AsyncWallet, program: Pubkey) -> None:
    solana: AsyncSapysol = wallet.solana
    token: AsyncToken = await solana.CreateToken(authority=wallet, decimals=6, program=program, freezeAuthority=wallet)
    assert (token.program, token.decimals, await token.Supply()) == (program, 6, 0)
    assert await token.MintAuthority() == await token.FreezeAuthority() == wallet.address
    assert await token.Balance(wallet) == 0

    await token.MintTo(target=wallet, amount=token.Units(100), authority=wallet)
    friend: AsyncWallet = await RichWallet(solana)
    await wallet.SendToken(token.address, to=friend, amount=token.Units("1.5"))
    assert await friend.TokenBalance(token.address) == 1_500_000

    [account] = await friend.TokenAccounts()
    assert (account.mint, account.owner, account.amount, account.isFrozen) == (
        token.address, friend.address, 1_500_000, False)

    await token.Freeze(owner=friend, authority=wallet)
    assert (await friend.TokenAccounts())[0].isFrozen

    with pytest.raises(TransactionFailed, match="(?i)frozen"):
        await friend.SendToken(token.address, to=wallet, amount=1)

    await token.Thaw(owner=friend, authority=wallet)
    await token.Burn(amount=1_500_000, owner=friend)
    assert await token.Supply() == token.Units("98.5")

    await friend.Send(token.CloseInstruction(friend))
    assert await friend.TokenAccounts() == []


async def TestTokenToMany(wallet: AsyncWallet) -> None:
    token: AsyncToken = await wallet.solana.CreateToken(authority=wallet, decimals=0)
    await token.MintTo(target=wallet, amount=1_000, authority=wallet)
    payments: dict[Pubkey, int] = {NewAddress(): number + 1 for number in range(20)}
    (await wallet.SendTokenToMany(token.address, payments)).RaiseIfFailed()
    assert await token.Balances(list(payments)) == payments


async def TestTokensAreNotSentToTokenAccounts(wallet: AsyncWallet) -> None:
    token: AsyncToken = await wallet.solana.CreateToken(authority=wallet)
    await token.MintTo(target=wallet, amount=1_000, authority=wallet)

    for wrong in (token.AccountOf(wallet), token.address):
        with pytest.raises(ValueError, match="address of the wallet"):
            await wallet.SendToken(token.address, to=wrong, amount=1)


async def TestWrappedSol(validator: AsyncSapysol) -> None:
    owner: AsyncWallet = await RichWallet(validator)
    await owner.WrapSol(Sol(2))
    assert await owner.TokenBalance(Coins.SOL) == Sol(2)
    # The rent of the account for wrapped SOL is locked, but both kinds of SOL count.
    assert (await validator.Balances([owner]))[owner.address] > Sol(9.99)

    await owner.UnwrapSol()
    assert await owner.TokenBalance(Coins.SOL) == 0
    assert await owner.Balance() > Sol(9.99)


async def TestWhatIsNotThere(validator: AsyncSapysol) -> None:
    with pytest.raises(LookupError):
        await validator.Token(NewAddress())

    with pytest.raises(ValueError):
        await validator.Token(SYSTEM_PROGRAM_ID)

    assert await validator.Balance(NewAddress()) == 0
    assert await validator.Account(NewAddress()) is None
