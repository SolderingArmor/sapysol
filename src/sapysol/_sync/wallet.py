# Generated from src/sapysol/_async/wallet.py by scripts/generateSync.py. Do not edit.
"""``Wallet``: a keypair that can pay, trade and sign."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TypeVar

from solders.account import Account
from solders.address_lookup_table_account import AddressLookupTableAccount
from solders.hash import Hash
from solders.instruction import Instruction
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.system_program import TransferParams, transfer

from ..errors import RpcError
from ..keys import AddressLike, KeypairLike, ToAddress, ToKeypair
from ..many import Outcome, Outcomes
from ..network import Coins
from ..tokens import (
    TOKEN_PROGRAMS,
    TokenAccount,
    UnwrapInstruction,
    WrapInstructions,
)
from ..transactions import BudgetInstructions, CompileMessage, Pack, Receipt, SendOptions
from ..units import CheckAmount
from .client import Sapysol
from .many import ForEach
from .token import Token

Payment = tuple[Pubkey, int]
"""A receiver, and an amount in smallest units."""

Address = TypeVar("Address", bound=AddressLike)  # lets type checkers accept dicts with any one form of address

_BATCH_WORKERS: int = 8
_TRANSFER_UNIT_LIMIT: int = 1000  # a transfer of SOL with a compute budget needs 450


class Wallet:
    """A wallet::

        wallet = solana.Wallet("path/to/keypair.json")
        wallet.SendSol(to="9WzD...", amount=Sol(0.5))

    Amounts are always whole numbers of the smallest unit: ``Sol(0.5)`` for
    SOL, ``solana.Token(mint).Units(0.5)`` for tokens."""

    def __init__(self, solana: Sapysol, keypair: KeypairLike) -> None:
        self.solana: Sapysol = solana
        self.keypair: Keypair = ToKeypair(keypair)

    @property
    def address(self) -> Pubkey:
        """The address of the wallet."""
        return self.keypair.pubkey()

    def __repr__(self) -> str:
        return f"<Wallet {self.address}>"

    # ---- reading ----

    def Balance(self) -> int:
        """The SOL of the wallet, in lamports."""
        return self.solana.Balance(self.address)

    def TokenBalance(self, mint: AddressLike) -> int:
        """The balance of a token, in its smallest units."""
        return self.solana.Token(mint).Balance(self.address)

    def TokenAccounts(self) -> list[TokenAccount]:
        """All token accounts of the wallet."""
        return self.solana.TokenAccounts(self.address)

    # ---- sending ----

    def Send(self, *instructions: Instruction, signers: Sequence[Keypair] = (),
             lookupTables: Sequence[AddressLookupTableAccount] = (),
             options: SendOptions | None = None) -> Receipt:
        """Send any instructions in one transaction that this wallet signs and pays for."""
        return self.solana.Send(*instructions, payer=self.keypair, signers=signers, lookupTables=lookupTables,
                                options=options)

    def SendSol(self, to: AddressLike, amount: int, options: SendOptions | None = None) -> Receipt:
        """Send lamports: ``wallet.SendSol(to=friend, amount=Sol(0.5))``."""
        return self.Send(self._SolTransfer(target=ToAddress(to), lamports=amount), options=options)

    def SendAllSol(self, to: AddressLike, options: SendOptions | None = None) -> Receipt:
        """Send all SOL, except the fee. The wallet is empty afterwards."""
        chosen: SendOptions = options or self.solana.options
        target: Pubkey = ToAddress(to)
        limit: int = chosen.unitLimit or _TRANSFER_UNIT_LIMIT
        budget: list[Instruction] = BudgetInstructions(unitLimit=limit, priorityFee=chosen.priorityFee)
        fee: int = self._Fee(*budget, self._SolTransfer(target=target, lamports=1))
        balance: int = self.Balance()

        if balance <= fee:
            raise ValueError(f"{self.address} has {balance} lamports, which does not even pay the fee of {fee}")

        return self.Send(*budget, self._SolTransfer(target=target, lamports=balance - fee), options=chosen)

    def _Fee(self, *instructions: Instruction) -> int:
        """The fee of a transaction with these instructions, in lamports."""
        latest: Hash = self.solana.Call(lambda client: client.get_latest_blockhash()).value.blockhash
        message = CompileMessage(instructions=instructions, payer=self.address, blockhash=latest)
        fee: int | None = self.solana.Call(lambda client: client.get_fee_for_message(message)).value

        if fee is None:
            raise RpcError("the server does not know the fee")

        return fee

    def SendToken(self, mint: AddressLike, to: AddressLike, amount: int,
                  options: SendOptions | None = None) -> Receipt:
        """Send a token to a wallet, and create its token account if needed::

            usdc = solana.Token(Coins.USDC)
            wallet.SendToken(usdc, to=friend, amount=usdc.Units(25))
        """
        token: Token = self.solana.Token(mint)
        target: Pubkey = ToAddress(to)
        self._CheckReceivers([target])
        return self.Send(*token.TransferInstructions(source=self.address, target=target, amount=amount),
                         options=options)

    def SendSolToMany(self, payments: Mapping[Address, int] | Sequence[tuple[AddressLike, int]],
                      options: SendOptions | None = None) -> Outcomes[list[Payment], Receipt]:
        """Pay many wallets, with as few transactions as possible::

            outcomes = wallet.SendSolToMany({alice: Sol(1), bob: Sol(2)})
            outcomes.RaiseIfFailed()

        The outcomes are per transaction: ``outcome.item`` lists its payments.
        Each transaction pays all of its receivers, or none."""
        listed: list[Payment] = _Payments(payments)
        groups: list[list[Instruction]] = [[self._SolTransfer(target=target, lamports=amount)]
                                           for target, amount in listed]
        return self._SendGroups(payments=listed, groups=groups, options=options)

    def SendTokenToMany(self, mint: AddressLike,
                        payments: Mapping[Address, int] | Sequence[tuple[AddressLike, int]],
                        options: SendOptions | None = None) -> Outcomes[list[Payment], Receipt]:
        """Like ``SendSolToMany``, with a token."""
        token: Token = self.solana.Token(mint)
        listed: list[Payment] = _Payments(payments)
        self._CheckReceivers([target for target, _ in listed])
        groups: list[list[Instruction]] = [
            token.TransferInstructions(source=self.address, target=target, amount=amount)
            for target, amount in listed]
        return self._SendGroups(payments=listed, groups=groups, options=options)

    def _SendGroups(self, payments: list[Payment], groups: list[list[Instruction]],
                    options: SendOptions | None) -> Outcomes[list[Payment], Receipt]:
        """Send one group of instructions per payment, many in each transaction."""
        packed: list[list[int]] = Pack(groups=groups, payer=self.address)
        found: Outcomes[list[int], Receipt] = ForEach(
            items=packed, workers=_BATCH_WORKERS,
            action=lambda positions: self.Send(*(instruction for position in positions
                                                 for instruction in groups[position]), options=options))
        outcomes: Outcomes[list[Payment], Receipt] = Outcomes()

        for outcome in found:
            paid: list[Payment] = [payments[position] for position in outcome.item]
            outcomes.append(Outcome(item=paid, result=outcome.result, error=outcome.error))

        return outcomes

    def _SolTransfer(self, target: Pubkey, lamports: int) -> Instruction:
        """Move SOL out of this wallet."""
        return transfer(TransferParams(from_pubkey=self.address, to_pubkey=target, lamports=CheckAmount(lamports)))

    def _CheckReceivers(self, receivers: Sequence[Pubkey]) -> None:
        """Refuse token accounts and mints: tokens sent "to" them would be out of reach for good."""
        accounts: list[Account | None] = self.solana.Accounts(receivers)

        for receiver, account in zip(receivers, accounts):
            if account is not None and account.owner in TOKEN_PROGRAMS:
                raise ValueError(f"{receiver} belongs to a token program: pass the address of the wallet instead")

    # ---- wrapped SOL ----

    def WrapSol(self, amount: int, options: SendOptions | None = None) -> Receipt:
        """Turn lamports into wrapped SOL."""
        return self.Send(*WrapInstructions(owner=self.address, lamports=amount), options=options)

    def UnwrapSol(self, options: SendOptions | None = None) -> Receipt:
        """Turn all wrapped SOL back into SOL."""
        return self.Send(UnwrapInstruction(self.address), options=options)

    # ---- trading ----

    def Swap(self, pay: AddressLike, receive: AddressLike, amount: int, *, slippageBps: int = 50,
             options: SendOptions | None = None) -> Receipt:
        """Swap tokens at the best price that Jupiter finds::

            wallet.Swap(pay=Coins.SOL, receive=Coins.USDC, amount=Sol(0.1))

        ``amount`` is what you pay. ``slippageBps`` is how much worse than
        quoted the price may get, in hundredths of a percent."""
        return self.solana.jupiter.Swap(wallet=self, pay=pay, receive=receive, amount=amount,
                                        slippageBps=slippageBps, options=options)


def ReadBalances(solana: Sapysol, owners: Sequence[AddressLike], mint: AddressLike) -> dict[Pubkey, int]:
    """See ``Sapysol.Balances``."""
    wallets: list[Pubkey] = [ToAddress(owner) for owner in owners]
    found: dict[Pubkey, int] = solana.Token(mint).Balances(wallets)

    if ToAddress(mint) != Coins.SOL:
        return found

    accounts: list[Account | None] = solana.Accounts(wallets)
    return {wallet: found[wallet] + (account.lamports if account is not None else 0)
            for wallet, account in zip(wallets, accounts)}


def SellFromAll(wallets: Sequence[Wallet], mint: AddressLike, receive: AddressLike, keep: int,
                slippageBps: int, workers: int, attempts: int,
                options: SendOptions | None) -> Outcomes[Wallet, Receipt | None]:
    """See ``Sapysol.SellAll``."""

    def Sell(wallet: Wallet) -> Receipt | None:
        """Sell from one wallet; the balance is new in every attempt."""
        amount: int = wallet.TokenBalance(mint) - keep

        if amount <= 0:
            return None

        return wallet.Swap(pay=mint, receive=receive, amount=amount, slippageBps=slippageBps,
                           options=options)

    return ForEach(items=wallets, action=Sell, workers=workers, attempts=attempts)


def _Payments(payments: Mapping[Address, int] | Sequence[tuple[AddressLike, int]]) -> list[Payment]:
    """Receivers and amounts, checked before the first transaction."""
    pairs = payments.items() if isinstance(payments, Mapping) else payments
    return [(ToAddress(target), CheckAmount(amount)) for target, amount in pairs]
