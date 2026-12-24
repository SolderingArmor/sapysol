"""Vote in the Jupiter DAO with every wallet in a folder."""

import argparse

from sapysol import ForEach, Sapysol


def Main() -> None:
    """Read the arguments and do it."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", help="folder with keypair files")
    parser.add_argument("proposal", help="address of the proposal")
    parser.add_argument("side", type=int, help="number of the option")
    parser.add_argument("--network", default="mainnet", help="mainnet, devnet, localnet, or the URL of an RPC server")
    arguments: argparse.Namespace = parser.parse_args()

    solana: Sapysol = Sapysol(arguments.network)
    outcomes = ForEach(
        solana.Wallets(arguments.folder),
        lambda wallet: solana.jupiterDao.Vote(wallet, proposal=arguments.proposal, side=arguments.side))

    for outcome in outcomes:
        if not outcome.isOk:
            print(outcome.item.address, outcome.error)
        else:
            print(outcome.item.address, "voted" if outcome.result is not None else "had voted already")


if __name__ == "__main__":
    Main()
