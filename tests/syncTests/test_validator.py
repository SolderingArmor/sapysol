# Generated from tests/asyncTests/test_validator.py by scripts/generateSync.py. Do not edit.
"""Real transactions on an empty chain."""

from __future__ import annotations

import pytest
from solana.constants import SYSTEM_PROGRAM_ID
from solders.hash import Hash
from solders.system_program import TransferParams, transfer
from spl.token.constants import TOKEN_2022_PROGRAM_ID, TOKEN_PROGRAM_ID

from sapysol import (
    Sapysol,
    Token,
    Wallet,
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
def validator(validatorUrl: str) -> Sapysol:
    """A connection to an empty chain."""
    return Sapysol(validatorUrl)


@pytest.fixture
def wallet(validator: Sapysol) -> Wallet:
    """A wallet with SOL."""
    return RichWallet(solana=validator, lamports=Sol(1000))


def NewAddress() -> Pubkey:
    """An address that nobody used."""
    return Keypair().pubkey()


def TestSendSol(wallet: Wallet) -> None:
    friend: Pubkey = NewAddress()
    before: int = wallet.Balance()
    receipt: Receipt = wallet.SendSol(to=friend, amount=Sol(0.5))
    assert wallet.solana.Balance(friend) == Sol(0.5)
    assert wallet.Balance() == before - Sol(0.5) - (receipt.fee or 0)


def TestPriorityFeeIsAdded(wallet: Wallet) -> None:
    receipt: Receipt = wallet.SendSol(to=NewAddress(), amount=Sol(1), options=SendOptions(priorityFee=10_000))
    assert receipt.fee == 15_000
    assert str(receipt.signature) in receipt.link
    assert "cluster=custom" in receipt.link


@pytest.mark.parametrize("priorityFee", [0, 12_345])
def TestSendAllSolLeavesNothing(validator: Sapysol, priorityFee: int) -> None:
    source: Wallet = RichWallet(solana=validator, lamports=Sol(1))
    target: Pubkey = NewAddress()
    source.SendAllSol(to=target, options=SendOptions(priorityFee=priorityFee))
    assert source.Balance() == 0
    assert validator.Balance(target) == Sol(1) - 5_000 - priorityFee


def TestFailureCostsNothing(wallet: Wallet) -> None:
    before: int = wallet.Balance()

    with pytest.raises(TransactionFailed):
        wallet.SendSol(to=NewAddress(), amount=before * 2)

    assert wallet.Balance() == before


def TestManyPayments(wallet: Wallet) -> None:
    payments: dict[Pubkey, int] = {NewAddress(): Sol(0.01) + number for number in range(45)}
    outcomes = wallet.SendSolToMany(payments)
    outcomes.RaiseIfFailed()
    assert len(outcomes) == 3
    assert wallet.solana.Balances(list(payments)) == payments


def TestSendATransactionThatIsSignedAlready(wallet: Wallet) -> None:
    friend: Pubkey = NewAddress()
    payment: Instruction = transfer(TransferParams(from_pubkey=wallet.address, to_pubkey=friend, lamports=Sol(1)))
    latest: Hash = wallet.solana.Call(lambda client: client.get_latest_blockhash()).value.blockhash
    message = CompileMessage(instructions=[*BudgetInstructions(unitLimit=1000, priorityFee=0), payment],
                             payer=wallet.address, blockhash=latest)
    wallet.solana.SendTransaction(bytes(Sign(message=message, keypairs=[wallet.keypair])))
    assert wallet.solana.Balance(friend) == Sol(1)


def TestSeveralServers(validator: Sapysol) -> None:
    broken: str = "http://127.0.0.1:1"
    solana: Sapysol = Sapysol(validator.network.url, broadcastUrls=[validator.network.url, broken])
    friend: Pubkey = NewAddress()
    RichWallet(solana=solana).SendSol(to=friend, amount=Sol(1))
    assert solana.Balance(friend) == Sol(1)


@pytest.mark.parametrize("program", [TOKEN_PROGRAM_ID, TOKEN_2022_PROGRAM_ID])
def TestLifeOfAToken(wallet: Wallet, program: Pubkey) -> None:
    solana: Sapysol = wallet.solana
    token: Token = solana.CreateToken(authority=wallet, decimals=6, program=program, freezeAuthority=wallet)
    assert (token.program, token.decimals, token.Supply()) == (program, 6, 0)
    assert token.MintAuthority() == token.FreezeAuthority() == wallet.address
    assert token.Balance(wallet) == 0

    token.MintTo(target=wallet, amount=token.Units(100), authority=wallet)
    friend: Wallet = RichWallet(solana)
    wallet.SendToken(token.address, to=friend, amount=token.Units("1.5"))
    assert friend.TokenBalance(token.address) == 1_500_000

    [account] = friend.TokenAccounts()
    assert (account.mint, account.owner, account.amount, account.isFrozen) == (
        token.address, friend.address, 1_500_000, False)

    token.Freeze(owner=friend, authority=wallet)
    assert (friend.TokenAccounts())[0].isFrozen

    with pytest.raises(TransactionFailed, match="(?i)frozen"):
        friend.SendToken(token.address, to=wallet, amount=1)

    token.Thaw(owner=friend, authority=wallet)
    token.Burn(amount=1_500_000, owner=friend)
    assert token.Supply() == token.Units("98.5")

    friend.Send(token.CloseInstruction(friend))
    assert friend.TokenAccounts() == []


def TestTokenToMany(wallet: Wallet) -> None:
    token: Token = wallet.solana.CreateToken(authority=wallet, decimals=0)
    token.MintTo(target=wallet, amount=1_000, authority=wallet)
    payments: dict[Pubkey, int] = {NewAddress(): number + 1 for number in range(20)}
    wallet.SendTokenToMany(token.address, payments).RaiseIfFailed()
    assert token.Balances(list(payments)) == payments


def TestTokensAreNotSentToTokenAccounts(wallet: Wallet) -> None:
    token: Token = wallet.solana.CreateToken(authority=wallet)
    token.MintTo(target=wallet, amount=1_000, authority=wallet)

    for wrong in (token.AccountOf(wallet), token.address):
        with pytest.raises(ValueError, match="address of the wallet"):
            wallet.SendToken(token.address, to=wrong, amount=1)


def TestWrappedSol(validator: Sapysol) -> None:
    owner: Wallet = RichWallet(validator)
    owner.WrapSol(Sol(2))
    assert owner.TokenBalance(Coins.SOL) == Sol(2)
    # The rent of the account for wrapped SOL is locked, but both kinds of SOL count.
    assert (validator.Balances([owner]))[owner.address] > Sol(9.99)

    owner.UnwrapSol()
    assert owner.TokenBalance(Coins.SOL) == 0
    assert owner.Balance() > Sol(9.99)


def TestWhatIsNotThere(validator: Sapysol) -> None:
    with pytest.raises(LookupError):
        validator.Token(NewAddress())

    with pytest.raises(ValueError):
        validator.Token(SYSTEM_PROGRAM_ID)

    assert validator.Balance(NewAddress()) == 0
    assert validator.Account(NewAddress()) is None
