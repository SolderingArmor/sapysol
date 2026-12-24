"""Solana for Python, with as little code as possible::

    from sapysol import Coins, Sapysol, Sol

    solana = Sapysol()
    wallet = solana.Wallet("path/to/keypair.json")
    wallet.SendSol(to="9WzD...", amount=Sol(0.5))
    wallet.Swap(pay=Coins.SOL, receive=Coins.USDC, amount=Sol(0.1))

``AsyncSapysol`` is the same with ``await``::

    async with AsyncSapysol() as solana:
        await solana.Wallet("path/to/keypair.json").SendSol(to="9WzD...", amount=Sol(0.5))

Every amount is a whole number of the smallest unit: ``Sol(0.5)`` for SOL,
``solana.Token(mint).Units(0.5)`` for tokens."""

from __future__ import annotations

from solders.instruction import AccountMeta, Instruction
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.signature import Signature

from ._async.client import AsyncSapysol
from ._async.jupiter import AsyncJupiter
from ._async.many import AsyncForEach
from ._async.program import AsyncProgram
from ._async.token import AsyncToken
from ._async.wallet import AsyncWallet
from ._sync.client import Sapysol
from ._sync.jupiter import Jupiter
from ._sync.many import ForEach
from ._sync.program import Program
from ._sync.token import Token
from ._sync.wallet import Wallet
from .errors import ApiError, RpcError, SapysolError, TransactionExpired, TransactionFailed, TransactionUnknown
from .keys import KeypairFromPhrase, LoadKeypair, LoadKeypairs, SaveKeypair, ToAddress, ToKeypair
from .many import Outcome, Outcomes
from .network import ChainTime, Coins, Network
from .tokens import TokenAccount, TokenMetadata, UnwrapInstruction, WrapInstructions
from .transactions import Receipt, SendOptions, Simulation
from .units import LAMPORTS_PER_SOL, FromUnits, Sol, ToSol, ToUnits

__version__: str = "1.0.0"

__all__ = [
    "AccountMeta", "ApiError", "AsyncForEach", "AsyncJupiter", "AsyncProgram", "AsyncSapysol", "AsyncToken",
    "AsyncWallet", "ChainTime", "Coins", "ForEach", "FromUnits", "Instruction", "Jupiter", "Keypair",
    "KeypairFromPhrase", "LAMPORTS_PER_SOL", "LoadKeypair", "LoadKeypairs", "Network", "Outcome", "Outcomes",
    "Program", "Pubkey", "Receipt", "RpcError", "Sapysol", "SapysolError", "SaveKeypair", "SendOptions", "Signature",
    "Simulation", "Sol", "ToAddress", "ToKeypair", "ToSol", "ToUnits", "Token", "TokenAccount", "TokenMetadata",
    "TransactionExpired", "TransactionFailed", "TransactionUnknown", "UnwrapInstruction", "Wallet",
    "WrapInstructions",
]
