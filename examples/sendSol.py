"""Send SOL, and handle everything that can go wrong."""

import argparse
import sys

from sapysol import (
    Receipt,
    RpcError,
    Sapysol,
    SendOptions,
    Sol,
    TransactionExpired,
    TransactionFailed,
    TransactionUnknown,
    Wallet,
)


def Main() -> None:
    """Read the arguments and do it."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keypair", help="file with the keypair of the wallet")
    parser.add_argument("to", help="address of the receiver")
    parser.add_argument("amount", help="in SOL")
    parser.add_argument("--priority-fee", type=int, default=0, help="in lamports")
    parser.add_argument("--network", default="devnet", help="mainnet, devnet, localnet, or the URL of an RPC server")
    arguments: argparse.Namespace = parser.parse_args()

    solana: Sapysol = Sapysol(arguments.network, options=SendOptions(priorityFee=arguments.priority_fee))
    wallet: Wallet = solana.Wallet(arguments.keypair)

    try:
        receipt: Receipt = wallet.SendSol(to=arguments.to, amount=Sol(arguments.amount))
        print("arrived:", receipt.link)
    except TransactionFailed as error:
        sys.exit(f"not possible: {error}")
    except TransactionUnknown as error:
        sys.exit(f"it may have arrived, look before you send again: {solana.network.LinkTo(error.signature)}")
    except (TransactionExpired, RpcError) as error:
        sys.exit(f"nothing was sent, try again: {error}")


if __name__ == "__main__":
    Main()
