"""Send a token to everyone in a CSV file with lines such as ``address,12.5``."""

import argparse
import csv
from pathlib import Path

from sapysol import Pubkey, Sapysol, ToAddress, Token, Wallet


def Main() -> None:
    """Read the arguments and do it."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keypair", help="file with the keypair of the wallet")
    parser.add_argument("mint", help="address of the token")
    parser.add_argument("file", type=Path, help="the CSV file")
    parser.add_argument("--network", default="devnet", help="mainnet, devnet, localnet, or the URL of an RPC server")
    arguments: argparse.Namespace = parser.parse_args()

    solana: Sapysol = Sapysol(arguments.network)
    wallet: Wallet = solana.Wallet(arguments.keypair)
    token: Token = solana.Token(arguments.mint)

    with arguments.file.open(newline="") as file:
        payments: list[tuple[Pubkey, int]] = [
            (ToAddress(address), token.Units(amount.strip())) for address, amount in csv.reader(file)]

    total: int = sum(amount for _, amount in payments)
    print(f"{token.Readable(total)} tokens to {len(payments)} addresses")

    for outcome in wallet.SendTokenToMany(token, payments):
        print(len(outcome.item), "payments:", outcome.result.link if outcome.result is not None else outcome.error)


if __name__ == "__main__":
    Main()
