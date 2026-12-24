# Generated from tests/asyncTests/helpers.py by scripts/generateSync.py. Do not edit.
"""What several tests need."""

from __future__ import annotations

from sapysol import Sapysol, Wallet, Keypair, Sol


def RichWallet(solana: Sapysol, lamports: int = Sol(10)) -> Wallet:
    """A new wallet with SOL."""
    wallet: Wallet = solana.Wallet(Keypair())
    solana.Airdrop(address=wallet, lamports=lamports)
    return wallet
