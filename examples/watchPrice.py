"""Follow the price of a token in USDC."""

import argparse
import asyncio

from sapysol import ApiError, AsyncSapysol, AsyncToken, Coins
from sapysol.jupiter import SwapQuote


async def Main() -> None:
    """Read the arguments and do it."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mint", nargs="?", default=str(Coins.SOL))
    parser.add_argument("--times", type=int, default=10)
    parser.add_argument("--seconds", type=float, default=5)
    parser.add_argument("--network", default="mainnet", help="mainnet, devnet, localnet, or the URL of an RPC server")
    arguments: argparse.Namespace = parser.parse_args()

    async with AsyncSapysol(arguments.network) as solana:
        token: AsyncToken = await solana.Token(arguments.mint)
        usdc: AsyncToken = await solana.Token(Coins.USDC)

        for _ in range(arguments.times):
            try:
                quote: SwapQuote = await solana.jupiter.Quote(pay=token, receive=usdc, amount=token.Units(1))
                print(usdc.Readable(quote.amountOut))
            except ApiError as error:
                print(error)

            await asyncio.sleep(arguments.seconds)


if __name__ == "__main__":
    asyncio.run(Main())
