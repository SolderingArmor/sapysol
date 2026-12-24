"""Units, keys, and working in parallel."""

from __future__ import annotations

import json
import stat
from decimal import Decimal
from pathlib import Path

import pytest

from sapysol import (
    Coins,
    FromUnits,
    Keypair,
    KeypairFromPhrase,
    LoadKeypair,
    LoadKeypairs,
    Network,
    Pubkey,
    Sapysol,
    SaveKeypair,
    Sol,
    ToAddress,
    ToKeypair,
    ToSol,
    ToUnits,
)
from sapysol.units import CheckAmount

PHRASE: str = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about"


def TestUnitsAreExact() -> None:
    assert Sol(0.1) == 100_000_000
    assert Sol("1.000000001") == 1_000_000_001
    assert ToSol(1) == Decimal("0.000000001")
    assert ToUnits(amount=0.29, decimals=2) == 29  # int(0.29 * 100) is 28
    assert FromUnits(units=1_500_000, decimals=6) == Decimal("1.5")


@pytest.mark.parametrize("amount", ["0.0000000001", "abc", "nan", "inf"])
def TestUnitsRefuseWhatTheyCannotRepresent(amount: str) -> None:
    with pytest.raises(ValueError):
        Sol(amount)


def TestAmountsMustBeConverted() -> None:
    with pytest.raises(TypeError, match=r"Sol\(0.5\)"):
        CheckAmount(0.5)

    with pytest.raises(TypeError):
        CheckAmount(True)

    with pytest.raises(ValueError):
        CheckAmount(0)


def TestKeypairsInEveryForm(tmp_path: Path) -> None:
    keypair: Keypair = Keypair()
    file: Path = tmp_path / "id.json"
    SaveKeypair(keypair=keypair, path=file)

    assert stat.S_IMODE(file.stat().st_mode) == 0o600

    for form in (keypair, bytes(keypair), str(keypair), file, str(file), json.dumps(list(bytes(keypair)))):
        assert ToKeypair(form) == keypair


def TestSavingNeverReplacesAKeypair(tmp_path: Path) -> None:
    file: Path = tmp_path / "id.json"
    first: Keypair = Keypair()
    SaveKeypair(keypair=first, path=file)

    with pytest.raises(FileExistsError):
        SaveKeypair(keypair=Keypair(), path=file)

    assert LoadKeypair(file) == first


def TestFolderOfKeypairs(tmp_path: Path) -> None:
    keypairs: list[Keypair] = [Keypair() for _ in range(3)]

    for number, keypair in enumerate(keypairs):
        SaveKeypair(keypair=keypair, path=tmp_path / f"{number}.json")

    assert LoadKeypairs(tmp_path) == keypairs


def TestErrorsDoNotShowSecrets() -> None:
    secret: str = str(Keypair())[:-3]

    with pytest.raises(ValueError) as caught:
        ToKeypair(secret)

    assert secret not in str(caught.value)


def TestSeedPhrase() -> None:
    # The address that Phantom and `solana-keygen` show for this well-known phrase.
    assert str(KeypairFromPhrase(PHRASE).pubkey()) == "HAgk14JpMQLgt6rVgv7cBQFJWFto5Dqxi472uT3DKpqk"

    with pytest.raises(ValueError, match="typo"):
        KeypairFromPhrase(PHRASE.replace("about", "abandon"))

    with pytest.raises(ValueError, match="KeypairFromPhrase"):
        ToKeypair(PHRASE)


def TestAddresses() -> None:
    keypair: Keypair = Keypair()
    address: str = str(keypair.pubkey())
    assert ToAddress(address) == ToAddress(keypair) == ToAddress(bytes(keypair.pubkey())) == keypair.pubkey()

    with pytest.raises(ValueError, match="not an address"):
        ToAddress("abc")


@pytest.mark.parametrize(("text", "name", "url"), [
    ("mainnet", "mainnet", "https://api.mainnet-beta.solana.com"),
    ("devnet", "devnet", "https://api.devnet.solana.com"),
    ("localnet", "localnet", "http://127.0.0.1:8899"),
    ("http://localhost:1234", "localnet", "http://localhost:1234"),
    ("https://devnet.rpc.example/?key=1", "devnet", "https://devnet.rpc.example/?key=1"),
    ("https://rpc.example/devnet", "mainnet", "https://rpc.example/devnet"),
])
def TestNetworksByText(text: str, name: str, url: str) -> None:
    network: Network = Network.Find(text)
    assert (network.name, network.url) == (name, url)


def TestUnknownNetwork() -> None:
    with pytest.raises(ValueError, match="mainnet, devnet, testnet, localnet"):
        Network.Find("devnett")


def TestCoinsFollowTheNetwork() -> None:
    mint: Pubkey = Keypair().pubkey()
    local: Network = Network.LOCALNET.Override(url="http://127.0.0.1:1", coins=Coins(USDC=mint))
    solana: Sapysol = Sapysol(local)
    assert solana.coins.USDC == mint
    assert solana.coins.SOL == Coins.SOL
    assert Network.LOCALNET.coins.USDC == Coins.USDC  # the original did not change
    assert Network.DEVNET.coins.USDC != Coins.USDC


def TestLinks() -> None:
    assert Network.MAINNET.LinkTo("abc") == "https://solscan.io/tx/abc"
    assert Network.DEVNET.LinkTo("abc").endswith("?cluster=devnet")


def TestWalletsFromEverywhere(tmp_path: Path) -> None:
    solana: Sapysol = Sapysol(Network.LOCALNET)
    keypair: Keypair = Keypair()
    SaveKeypair(keypair=keypair, path=tmp_path / "a.json")
    assert solana.Wallet(tmp_path / "a.json").address == keypair.pubkey()
    assert [wallet.address for wallet in solana.Wallets(tmp_path)] == [keypair.pubkey()]
    assert solana.WalletFromPhrase(PHRASE).keypair == KeypairFromPhrase(PHRASE)
    assert ToKeypair(solana.Wallet(keypair)) == keypair


@pytest.mark.parametrize(("units", "text"), [
    (0, "0"), (1_500_000, "1.5"), (100_000_000, "100"), (1, "0.000001"), (2**64 - 1, "18446744073709.551615"),
])
def TestReadableAmountsHaveNoExtraZeros(units: int, text: str) -> None:
    assert str(FromUnits(units, decimals=6)) == text
