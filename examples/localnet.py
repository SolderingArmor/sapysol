"""A tour of sapysol without real money. Start ``solana-test-validator`` in another terminal first."""

import argparse

from sapysol import ForEach, Keypair, Outcomes, Receipt, Sapysol, Sol, Token, ToSol, TransactionFailed, Wallet


def Main() -> None:
    """Make wallets and a token, and send both around."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", default="localnet", help="localnet, or the URL of a local server")
    arguments: argparse.Namespace = parser.parse_args()

    solana: Sapysol = Sapysol(arguments.network)
    bank: Wallet = solana.Wallet(Keypair())
    solana.Airdrop(address=bank, lamports=Sol(10))
    print("the bank has", ToSol(bank.Balance()), "SOL")

    friends: list[Wallet] = [solana.Wallet(Keypair()) for _ in range(5)]
    bank.SendSolToMany({friend.address: Sol(1) for friend in friends}).RaiseIfFailed()
    print("the friends have", [str(ToSol(lamports)) for lamports in solana.Balances(friends).values()], "SOL")

    token: Token = solana.CreateToken(authority=bank, decimals=6)
    token.MintTo(target=bank, amount=token.Units(1000), authority=bank)
    bank.SendTokenToMany(token, {friend.address: token.Units("12.5") for friend in friends}).RaiseIfFailed()
    print("the first friend has", token.Readable(friends[0].TokenBalance(token)), "tokens")

    try:
        friends[0].SendToken(token, to=bank, amount=token.Units(999))
    except TransactionFailed as error:
        print("too much, and it cost nothing:", str(error).splitlines()[0])

    outcomes: Outcomes[Wallet, Receipt] = ForEach(friends, lambda friend: friend.SendAllSol(to=bank))
    outcomes.RaiseIfFailed()
    print("the friends sent everything back, and the bank has", ToSol(bank.Balance()), "SOL")


if __name__ == "__main__":
    Main()
