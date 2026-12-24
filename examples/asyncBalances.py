"""SOL and USDC of many addresses, all requests at the same time."""

import argparse
import asyncio

from sapysol import AsyncSapysol, ToAddress, ToSol


async def Main() -> None:
    """Read the arguments and do it."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("addresses", nargs="+")
    parser.add_argument("--network", default="mainnet", help="mainnet, devnet, localnet, or the URL of an RPC server")
    arguments: argparse.Namespace = parser.parse_args()

    async with AsyncSapysol(arguments.network) as solana:
        lamports, dollars, usdc = await asyncio.gather(
            solana.Balances(arguments.addresses),
            solana.Balances(arguments.addresses, mint=solana.coins.USDC),
            solana.Token(solana.coins.USDC))

        for text in arguments.addresses:
            address = ToAddress(text)
            print(address, ToSol(lamports[address]), "SOL", usdc.Readable(dollars[address]), "USDC")


if __name__ == "__main__":
    asyncio.run(Main())
