"""Buy a token on its bonding curve of pump.fun."""

import argparse

from sapysol import Coins, Sapysol, Sol, Wallet
from sapysol.protocols import PumpCurve


def Main() -> None:
    """Read the arguments and do it."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keypair", help="file with the keypair of the wallet")
    parser.add_argument("mint", help="address of the token")
    parser.add_argument("amount", help="how much SOL to spend")
    parser.add_argument("--network", default="mainnet", help="mainnet, devnet, localnet, or the URL of an RPC server")
    arguments: argparse.Namespace = parser.parse_args()

    solana: Sapysol = Sapysol(arguments.network)
    wallet: Wallet = solana.Wallet(arguments.keypair)
    curve: PumpCurve = solana.pump.Curve(arguments.mint)

    if curve.isComplete:
        print("this token has left pump.fun: use wallet.Swap(...)")
        return

    amount: int = Sol(arguments.amount)
    print("units of the token:", curve.Quote(owner=wallet, pay=Coins.SOL, amount=amount))

    if input("buy? [y/N] ").lower() == "y":
        print(curve.Swap(wallet, pay=Coins.SOL, amount=amount, slippageBps=100).link)


if __name__ == "__main__":
    Main()
