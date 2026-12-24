"""Create a token and mint its whole supply to your wallet."""

import argparse

from sapysol import Sapysol, Token, Wallet


def Main() -> None:
    """Read the arguments and do it."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keypair", help="file with the keypair of the wallet")
    parser.add_argument("supply", help="number of tokens, such as 1000000")
    parser.add_argument("--decimals", type=int, default=6)
    parser.add_argument("--network", default="devnet", help="mainnet, devnet, localnet, or the URL of an RPC server")
    arguments: argparse.Namespace = parser.parse_args()

    solana: Sapysol = Sapysol(arguments.network)
    wallet: Wallet = solana.Wallet(arguments.keypair)
    token: Token = solana.CreateToken(authority=wallet, decimals=arguments.decimals)
    token.MintTo(target=wallet, amount=token.Units(arguments.supply), authority=wallet)
    print("mint:", token.address)
    print("supply:", token.Readable(token.Supply()))


if __name__ == "__main__":
    Main()
