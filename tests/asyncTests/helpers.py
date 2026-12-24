"""What several tests need."""

from __future__ import annotations

from sapysol import AsyncSapysol, AsyncWallet, Keypair, Sol


async def RichWallet(solana: AsyncSapysol, lamports: int = Sol(10)) -> AsyncWallet:
    """A new wallet with SOL."""
    wallet: AsyncWallet = solana.Wallet(Keypair())
    await solana.Airdrop(address=wallet, lamports=lamports)
    return wallet
