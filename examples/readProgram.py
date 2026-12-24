"""Explore a program that publishes its IDL."""

import argparse

from sapysol import Program, Sapysol


def Main() -> None:
    """Read the arguments and do it."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", nargs="?", default="GovaE4iu227srtG2s3tZzB4RmWBzw8sTwrCLZz7kN7rY")
    parser.add_argument("--type", help="account type to read, such as Governor")
    parser.add_argument("--address", help="address of the account to read")
    parser.add_argument("--network", default="mainnet", help="mainnet, devnet, localnet, or the URL of an RPC server")
    arguments: argparse.Namespace = parser.parse_args()

    solana: Sapysol = Sapysol(arguments.network)
    program: Program = solana.Program(arguments.program)

    print("accounts:", ", ".join(program.accounts))
    print("instructions:")

    for instruction in program.instructions.values():
        print("   ", instruction.usage)

    if arguments.type is not None and arguments.address is not None:
        print(program.accounts[arguments.type].At(arguments.address))


if __name__ == "__main__":
    Main()
