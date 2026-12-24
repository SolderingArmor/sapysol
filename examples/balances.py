"""What an address holds, with the names of the tokens."""

import argparse

from sapysol import Sapysol, Token, TokenMetadata, ToSol


def Main() -> None:
    """Read the arguments and do it."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("address")
    parser.add_argument("--network", default="mainnet", help="mainnet, devnet, localnet, or the URL of an RPC server")
    arguments: argparse.Namespace = parser.parse_args()

    solana: Sapysol = Sapysol(arguments.network, rateLimit=4)
    print(ToSol(solana.Balance(arguments.address)), "SOL")

    for account in solana.TokenAccounts(arguments.address):
        if account.amount > 0:
            token: Token = solana.Token(account.mint)
            metadata: TokenMetadata | None = token.Metadata()
            print(token.Readable(account.amount), metadata.symbol if metadata is not None else token.address)


if __name__ == "__main__":
    Main()
