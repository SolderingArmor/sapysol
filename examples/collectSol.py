"""Send all SOL of a folder of wallets to one address."""

import argparse
import asyncio

from sapysol import AsyncForEach, AsyncSapysol, AsyncWallet, Pubkey


async def Main() -> None:
    """Read the arguments and do it."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", help="folder with keypair files")
    parser.add_argument("to", help="address of the receiver")
    parser.add_argument("--network", default="devnet", help="mainnet, devnet, localnet, or the URL of an RPC server")
    arguments: argparse.Namespace = parser.parse_args()

    async with AsyncSapysol(arguments.network) as solana:
        wallets: list[AsyncWallet] = solana.Wallets(arguments.folder)
        balances: dict[Pubkey, int] = await solana.Balances(wallets)
        filled: list[AsyncWallet] = [wallet for wallet in wallets if balances[wallet.address] > 0]
        outcomes = await AsyncForEach(filled, lambda wallet: wallet.SendAllSol(to=arguments.to), workers=20)

        for outcome in outcomes:
            print(outcome.item.address, "sent" if outcome.isOk else outcome.error)


if __name__ == "__main__":
    asyncio.run(Main())
