"""The examples, on a local chain."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from sapysol import Keypair, Sapysol, SaveKeypair, Sol, Wallet

pytestmark = pytest.mark.validator

EXAMPLES: Path = Path(__file__).parent.parent / "examples"


def RunExample(name: str, *arguments: object, url: str) -> str:
    """What an example prints."""
    command: list[str] = [sys.executable, str(EXAMPLES / name), *map(str, arguments), "--network", url]
    finished: subprocess.CompletedProcess[str] = subprocess.run(
        command, capture_output=True, text=True, timeout=90, check=False)
    assert finished.returncode == 0, finished.stdout + finished.stderr
    return finished.stdout


def TestTour(validatorUrl: str) -> None:
    printed: str = RunExample("localnet.py", url=validatorUrl)
    assert "the first friend has 12.5 tokens" in printed
    assert "too much, and it cost nothing" in printed


def TestExamplesThatSend(validatorUrl: str, tmp_path: Path) -> None:
    solana: Sapysol = Sapysol(validatorUrl)
    folder: Path = tmp_path / "wallets"
    folder.mkdir()
    file: Path = folder / "wallet.json"
    wallet: Wallet = solana.Wallet(Keypair())
    friend: Wallet = solana.Wallet(Keypair())
    SaveKeypair(keypair=wallet.keypair, path=file)
    solana.Airdrop(address=wallet, lamports=Sol(5))

    assert "arrived" in RunExample("sendSol.py", file, friend.address, "0.5", url=validatorUrl)
    assert friend.Balance() == Sol(0.5)

    printed: str = RunExample("createToken.py", file, "1000", url=validatorUrl)
    mint: str = printed.splitlines()[0].removeprefix("mint: ")
    payments: Path = tmp_path / "payments.csv"
    payments.write_text(f"{friend.address},12.5\n")
    RunExample("airdropToken.py", file, mint, payments, url=validatorUrl)
    assert friend.TokenBalance(mint) == 12_500_000
    assert "12.5" in RunExample("balances.py", friend.address, url=validatorUrl)

    assert "sent" in RunExample("collectSol.py", folder, friend.address, url=validatorUrl)
    assert wallet.Balance() == 0
