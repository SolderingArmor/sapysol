"""Sell a token from every wallet in a folder, for SOL."""

import argparse

from sapysol import Pubkey, Sapysol, Token, Wallet


def Main() -> None:
    """Read the arguments and do it."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", help="folder with keypair files")
    parser.add_argument("mint", help="address of the token")
    parser.add_argument("--network", default="mainnet", help="mainnet, devnet, localnet, or the URL of an RPC server")
    arguments: argparse.Namespace = parser.parse_args()

    solana: Sapysol = Sapysol(arguments.network)
    wallets: list[Wallet] = solana.Wallets(arguments.folder)
    token: Token = solana.Token(arguments.mint)
    balances: dict[Pubkey, int] = solana.Balances(wallets, mint=token)
    print(f"{token.Readable(sum(balances.values()))} tokens in {len(wallets)} wallets")

    if input("sell them all? [y/N] ").lower() == "y":
        for outcome in solana.SellAll(wallets, mint=token):
            print(outcome.item.address, outcome.result if outcome.isOk else outcome.error)


if __name__ == "__main__":
    Main()
