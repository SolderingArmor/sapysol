"""Swap with Jupiter, after showing the price. Jupiter only knows mainnet."""

import argparse

from sapysol import Sapysol, Token, Wallet
from sapysol.jupiter import SwapQuote


def Main() -> None:
    """Read the arguments and do it."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keypair", help="file with the keypair of the wallet")
    parser.add_argument("pay", help="mint of the token to pay with")
    parser.add_argument("receive", help="mint of the token to receive")
    parser.add_argument("amount", help="how much to pay, such as 0.1")
    parser.add_argument("--slippage-bps", type=int, default=50, help="100 is one percent")
    parser.add_argument("--network", default="mainnet", help="mainnet, devnet, localnet, or the URL of an RPC server")
    arguments: argparse.Namespace = parser.parse_args()

    solana: Sapysol = Sapysol(arguments.network)
    wallet: Wallet = solana.Wallet(arguments.keypair)
    pay: Token = solana.Token(arguments.pay)
    receive: Token = solana.Token(arguments.receive)
    amount: int = pay.Units(arguments.amount)

    quote: SwapQuote = solana.jupiter.Quote(pay=pay, receive=receive, amount=amount)
    print(f"about {receive.Readable(quote.amountOut)}, price impact {quote.priceImpactPercent:.3f}%")

    if input("swap? [y/N] ").lower() == "y":
        print(wallet.Swap(pay=pay, receive=receive, amount=amount, slippageBps=arguments.slippage_bps).link)


if __name__ == "__main__":
    Main()
