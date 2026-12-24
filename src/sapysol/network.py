"""``Network`` and ``Coins``: where to connect, and the tokens that are known there."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import ClassVar
from urllib.parse import quote, urlsplit

from solders.pubkey import Pubkey


@dataclass(frozen=True)
class Coins:
    """The mints of well-known tokens: ``Coins.USDC``.

    ``solana.coins`` has those of the network you are connected to. Give a
    network other mints with ``Coins(USDC=myMint)``, or more of them::

        @dataclass(frozen=True)
        class MyCoins(Coins):
            GOLD: Pubkey = Pubkey.from_string("...")
    """

    SOL: Pubkey = Pubkey.from_string("So11111111111111111111111111111111111111112")
    """Wrapped SOL. In swaps it stands for SOL itself."""

    USDC: Pubkey = Pubkey.from_string("EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v")
    USDT: Pubkey = Pubkey.from_string("Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB")
    PYUSD: Pubkey = Pubkey.from_string("2b1kV6DkPAnxd5ixfnxCpjxmKwqjjaYmCZfHsFu24GXo")
    JITOSOL: Pubkey = Pubkey.from_string("J1toso1uCk3RLmjorhTtrVwY9HJ7X8V9yYac6Y7kGCPn")
    MSOL: Pubkey = Pubkey.from_string("mSoLzYCxHdYgdzU16g5QSh3i5K3z3KZK7ytfqcJm7So")
    JUP: Pubkey = Pubkey.from_string("JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN")
    JLP: Pubkey = Pubkey.from_string("27G8MtK7VtTcCHkpASjSDdkWWYfoqT6ggEuKidVJidD4")
    RAY: Pubkey = Pubkey.from_string("4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R")
    PYTH: Pubkey = Pubkey.from_string("HZ1JovNiVvGrGNiiYvEozEVgZ58xaU3RKwX8eACQBCt3")
    PUMP: Pubkey = Pubkey.from_string("pumpCmXqMfrsAkQ5r49WcJnRayYRqmXz6ae8H7H9Dfn")
    BONK: Pubkey = Pubkey.from_string("DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263")
    WIF: Pubkey = Pubkey.from_string("EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm")


@dataclass(frozen=True)
class ChainTime:
    """The time on the chain."""

    slot: int
    epoch: int
    unixTime: int


@dataclass(frozen=True)
class Network:
    """A Solana network::

        Network.MAINNET, Network.DEVNET, Network.TESTNET, Network.LOCALNET
        Network.MAINNET.Override(url="https://my-rpc.example")
        Network.LOCALNET.Override(url="http://127.0.0.1:18899", coins=Coins(USDC=myMint))
    """

    MAINNET: ClassVar[Network]
    DEVNET: ClassVar[Network]
    TESTNET: ClassVar[Network]
    LOCALNET: ClassVar[Network]

    name: str
    url: str = field(repr=False)  # it often contains an API key
    """The address of the RPC server."""

    coins: Coins = field(default_factory=Coins, repr=False)
    """The mints of well-known tokens. Those that a network does not have keep their address on mainnet."""

    def Override(self, *, url: str | None = None, coins: Coins | None = None) -> Network:
        """The same network with another server, or with other coins."""
        return replace(self, url=self.url if url is None else url, coins=self.coins if coins is None else coins)

    @classmethod
    def Find(cls, text: str) -> Network:
        """A network by its name, or by the URL of an RPC server.

        A URL is taken for mainnet, unless its host is local or names another network."""
        known: dict[str, Network] = {
            network.name: network for network in (cls.MAINNET, cls.DEVNET, cls.TESTNET, cls.LOCALNET)}

        if text in known:
            return known[text]

        if "://" not in text:
            raise ValueError(f"unknown network {text!r}: use {', '.join(known)}, or the URL of an RPC server")

        host: str = urlsplit(text).hostname or ""

        if host in ("localhost", "127.0.0.1", "::1"):
            return cls.LOCALNET.Override(url=text)

        for network in (cls.DEVNET, cls.TESTNET):
            if network.name in host:
                return network.Override(url=text)

        return cls.MAINNET.Override(url=text)

    def LinkTo(self, signature: object) -> str:
        """A transaction in a block explorer."""
        if self.name == "mainnet":
            return f"https://solscan.io/tx/{signature}"

        if self.name == "localnet":
            # The explorer runs in the browser, so it can reach a server on this computer.
            server: str = quote(string=self.url, safe="")
            return f"https://explorer.solana.com/tx/{signature}?cluster=custom&customUrl={server}"

        return f"https://solscan.io/tx/{signature}?cluster={self.name}"


Network.MAINNET = Network(name="mainnet", url="https://api.mainnet-beta.solana.com")
Network.DEVNET = Network(
    name="devnet", url="https://api.devnet.solana.com",
    coins=Coins(USDC=Pubkey.from_string("4zMMC9srt5Ri5X14GAgXhaHii3GnPAEERYPJgZJDncDU")))
Network.TESTNET = Network(name="testnet", url="https://api.testnet.solana.com")
Network.LOCALNET = Network(name="localnet", url="http://127.0.0.1:8899")
