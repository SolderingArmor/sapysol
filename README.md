# sapysol

Solana for Python, with as little code as possible: wallets, tokens, swaps, many wallets at once, and any program by
its IDL. With `async`, or without.

> [!WARNING]
> **Version 1.0 is a rewrite and breaks all code written for 0.x.** Every old name is gone (`SapysolWallet`,
> `SapysolTx`, `SapysolJupag`, `MakePubkey`, ...), and amounts are now whole numbers of the smallest unit.
> To keep old scripts running, pin the old version: `pip install "sapysol<1"`.
> To move to the new one, see [Coming from 0.x](#coming-from-0x).

```python
from sapysol import Coins, Sapysol, Sol

solana = Sapysol()
wallet = solana.Wallet("path/to/keypair.json")

receipt = wallet.SendSol(to="FRIEND_ADDRESS", amount=Sol(0.5))
print(receipt.link)

wallet.Swap(pay=Coins.SOL, receive=Coins.USDC, amount=Sol(0.1))
```

## What it is

sapysol is a wrapper. The libraries below it can do everything, but leave the rest to you: blockhashes, compute limits,
token accounts, signing, sending again, finding out whether it arrived. sapysol puts one layer of abstraction above
them, so that you write only what you want to happen.

It would not exist without these projects. **Thank you** to everyone who works on them:

- [solana-py](https://github.com/michaelhly/solana-py): the RPC client and the SPL Token instructions
- [solders](https://github.com/kevinheavey/solders): keys, transactions and signatures, fast and in Rust
- [AnchorPy](https://github.com/kevinheavey/anchorpy): showed how pleasant Anchor programs can be in Python
- [httpx2](https://pypi.org/project/httpx2/): all HTTP requests
- [python-mnemonic](https://github.com/trezor/python-mnemonic): seed phrases

They stay within reach: keys, instructions and transactions are the ones of solders, and `solana.Call(...)` gives you
the client of solana-py.

## Contents

[Install](#install) ·
[Networks](#networks) ·
[Coins](#coins) ·
[Amounts](#amounts) ·
[Wallets](#wallets) ·
[Tokens](#tokens) ·
[Swaps](#swaps) ·
[Many wallets](#many-wallets) ·
[Async](#async) ·
[Did it arrive?](#did-it-arrive) ·
[Any program](#any-program) ·
[Protocols](#protocols) ·
[Lower level](#lower-level) ·
[Examples](#examples) ·
[Coming from 0.x](#coming-from-0x) ·
[Roadmap](#roadmap)

## Install

```sh
pip install sapysol
```

Needs Python 3.11 or newer.

## Networks

```python
from sapysol import Coins, Network, Sapysol

mainnet = Sapysol()                                   # the public server, which is slow
devnet = Sapysol(Network.DEVNET)                      # or Sapysol("devnet")
testnet = Sapysol(Network.TESTNET)
localnet = Sapysol(Network.LOCALNET)                  # http://127.0.0.1:8899

myServer = Sapysol("https://my-rpc.example/?key=...")  # mainnet, unless the host says otherwise
myDevnet = Sapysol(Network.DEVNET.Override(url="https://my-rpc.example"))
```

A local network with its own port and coins:

```python
from sapysol import Coins, Network, Sapysol, ToAddress

myUsdc = ToAddress("MINT_ON_MY_NETWORK")
local = Sapysol(Network.LOCALNET.Override(url="http://127.0.0.1:18899", coins=Coins(USDC=myUsdc)))

local.coins.USDC      # your mint
local.Clock().slot    # the time of the chain
```

Everything that can be set:

```python
from sapysol import Sapysol, SendOptions

solana = Sapysol(
    "https://my-rpc.example",
    commitment="confirmed",                           # or "processed", "finalized"
    timeout=30,                                       # seconds for one request
    rateLimit=10,                                     # requests per second that your server allows
    headers={"Authorization": "Bearer ..."},
    broadcastUrls=["https://another-rpc.example"],    # send transactions to these as well
    options=SendOptions(priorityFee=50_000),          # for every transaction
    jupiterKey="...",                                 # faster swaps
)
```

## Coins

```python
from sapysol import Coins, Sapysol

Coins.SOL, Coins.USDC, Coins.USDT, Coins.PYUSD, Coins.JITOSOL, Coins.MSOL, Coins.JUP
Coins.JLP, Coins.RAY, Coins.PYTH, Coins.PUMP, Coins.BONK, Coins.WIF

Coins.USDC                        # on mainnet
Sapysol("devnet").coins.USDC      # on the network that you are connected to
```

For every other coin, use its address: `solana.Token("MINT")`.

## Amounts

Every amount is a whole number of the smallest unit, so nothing is lost to rounding. A float is refused with a hint.

```python
from sapysol import Coins, Sapysol, Sol, ToSol

solana = Sapysol()
usdc = solana.Token(Coins.USDC)

Sol(0.5)                   # 500_000_000 lamports
ToSol(500_000_000)         # Decimal("0.5")
usdc.Units("1.5")          # 1_500_000
usdc.Readable(1_500_000)   # Decimal("1.5")
```

## Wallets

Open one:

```python
from sapysol import Keypair, Sapysol, SaveKeypair

solana = Sapysol()

fromFile = solana.Wallet("path/to/keypair.json")
fromSecret = solana.Wallet("BASE58_SECRET_KEY")
fromPhrase = solana.WalletFromPhrase("twelve words ...")     # the first account, like in Phantom
allInFolder = solana.Wallets("folder/with/keypairs")

newWallet = solana.Wallet(Keypair())
SaveKeypair(keypair=newWallet.keypair, path="new.json")
print(newWallet.address)
```

Look inside:

```python
from sapysol import Coins, Sapysol, ToSol

solana = Sapysol()
wallet = solana.Wallet("path/to/keypair.json")

print(ToSol(wallet.Balance()), "SOL")
print(wallet.TokenBalance(Coins.USDC), "millionths of a USDC")

for account in wallet.TokenAccounts():
    print(account.mint, account.amount, account.isFrozen)

solana.Balance("ANY_ADDRESS")          # of others
solana.TokenAccounts("ANY_ADDRESS")
```

Send:

```python
from sapysol import Coins, Sapysol, Sol

solana = Sapysol()
wallet = solana.Wallet("path/to/keypair.json")
usdc = solana.Token(Coins.USDC)

wallet.SendSol(to="FRIEND_ADDRESS", amount=Sol(0.5))
wallet.SendToken(Coins.USDC, to="FRIEND_ADDRESS", amount=usdc.Units(25))   # creates the token account if needed
wallet.SendAllSol(to="FRIEND_ADDRESS")                                     # leaves exactly 0

wallet.WrapSol(Sol(1))
wallet.UnwrapSol()
```

An address can be text, a `Pubkey`, or anything that has one, such as another wallet: `to=otherWallet`.

Get test money:

```python
from sapysol import Keypair, Sapysol, Sol

solana = Sapysol("devnet")
wallet = solana.Wallet(Keypair())
solana.Airdrop(address=wallet, lamports=Sol(1))
```

## Tokens

Look one up:

```python
from sapysol import Coins, Sapysol

solana = Sapysol()
jup = solana.Token(Coins.JUP)

print(jup.decimals, jup.Readable(jup.Supply()))
print(jup.Metadata())                          # name, symbol, link
print(jup.MintAuthority(), jup.FreezeAuthority())
print(jup.Balance("OWNER_ADDRESS"))
print(jup.AccountOf("OWNER_ADDRESS"))          # its token account
```

Make your own:

```python
from sapysol import Sapysol

solana = Sapysol("devnet")
wallet = solana.Wallet("path/to/keypair.json")

token = solana.CreateToken(authority=wallet, decimals=6, freezeAuthority=wallet)
token.MintTo(target=wallet, amount=token.Units(1000), authority=wallet)
token.Burn(amount=token.Units(1), owner=wallet)
token.Freeze(owner="SOMEONE", authority=wallet)
token.Thaw(owner="SOMEONE", authority=wallet)
```

Tokens of Token-2022 work the same way. To create one:

```python
from spl.token.constants import TOKEN_2022_PROGRAM_ID

from sapysol import Sapysol

solana = Sapysol("devnet")
wallet = solana.Wallet("path/to/keypair.json")
token = solana.CreateToken(authority=wallet, decimals=6, program=TOKEN_2022_PROGRAM_ID)
```

## Swaps

`wallet.Swap` asks Jupiter for the best price over all exchanges:

```python
from sapysol import Coins, Sapysol, Sol

solana = Sapysol()
wallet = solana.Wallet("path/to/keypair.json")

wallet.Swap(pay=Coins.SOL, receive=Coins.USDC, amount=Sol(0.1), slippageBps=50)   # at most 0.5% worse than quoted
```

Only the price, without a wallet:

```python
from sapysol import Coins, Sapysol, Sol

solana = Sapysol()
quote = solana.jupiter.Quote(pay=Coins.SOL, receive=Coins.USDC, amount=Sol(1))
print(solana.Token(Coins.USDC).Readable(quote.amountOut), quote.priceImpactPercent)
```

A swap and something else in one transaction, so that both happen or neither:

```python
from sapysol import Coins, Sapysol, Sol

solana = Sapysol()
wallet = solana.Wallet("path/to/keypair.json")
usdc = solana.Token(Coins.USDC)

plan = solana.jupiter.Plan(owner=wallet, pay=Coins.SOL, receive=Coins.USDC, amount=Sol(0.1))
payFriend = usdc.TransferInstructions(source=wallet, target="FRIEND_ADDRESS", amount=plan.minimumOut)
wallet.Send(*plan.instructions, *payFriend, lookupTables=plan.lookupTables)
```

Without a key, Jupiter allows one request every two seconds, and sapysol waits accordingly. `Sapysol(jupiterKey="...")`
is faster. To trade in one particular pool, see [Protocols](#protocols).

## Many wallets

Balances of all, with one request per 100 wallets:

```python
from sapysol import Coins, Sapysol, ToSol

solana = Sapysol()
wallets = solana.Wallets("folder/with/keypairs")

for address, lamports in solana.Balances(wallets).items():
    print(address, ToSol(lamports))

usdcOfAll = solana.Balances(wallets, mint=Coins.USDC)
```

Pay many, with as many payments in one transaction as fit:

```python
from sapysol import Coins, Sapysol, Sol

solana = Sapysol()
bank = solana.Wallet("path/to/keypair.json")
wallets = solana.Wallets("folder/with/keypairs")

bank.SendSolToMany({wallet.address: Sol(0.01) for wallet in wallets}).RaiseIfFailed()
bank.SendTokenToMany(Coins.USDC, {"FIRST_ADDRESS": 1_000_000, "SECOND_ADDRESS": 2_500_000}).RaiseIfFailed()
```

Do anything with all of them, in parallel:

```python
from sapysol import Coins, ForEach, Sapysol

solana = Sapysol()
bank = solana.Wallet("path/to/keypair.json")
wallets = solana.Wallets("folder/with/keypairs")

outcomes = ForEach(wallets, lambda wallet: wallet.SendAllSol(to=bank), workers=10)

for outcome in outcomes.succeeded:
    print(outcome.item.address, outcome.result)

for outcome in outcomes.failed:
    print(outcome.item.address, outcome.error)

solana.SellAll(wallets, mint=Coins.BONK)                          # sell a token from every wallet
solana.SellAll(wallets, mint=Coins.BONK, receive=Coins.USDC, keep=1000)
```

One failure does not stop the others. `ForEach(..., attempts=3)` tries again, but never when a payment might already
have gone through.

## Async

`AsyncSapysol` has the same methods. Put `await` before everything that asks the network:

```python
import asyncio

from sapysol import AsyncSapysol, Coins, Sol


async def Main() -> None:
    async with AsyncSapysol() as solana:
        wallet = solana.Wallet("path/to/keypair.json")     # only reads a file: no await
        usdc = await solana.Token(Coins.USDC)

        await wallet.SendSol(to="FRIEND_ADDRESS", amount=Sol(0.5))
        await wallet.SendToken(Coins.USDC, to="FRIEND_ADDRESS", amount=usdc.Units(25))
        await wallet.Swap(pay=Coins.SOL, receive=Coins.USDC, amount=Sol(0.1))


asyncio.run(Main())
```

Several things at the same time:

```python
import asyncio

from sapysol import AsyncForEach, AsyncSapysol, Coins


async def Main() -> None:
    async with AsyncSapysol() as solana:
        slot, supply = await asyncio.gather(solana.Clock(), (await solana.Token(Coins.JUP)).Supply())
        print(slot, supply)

        bank = solana.Wallet("path/to/keypair.json")
        wallets = solana.Wallets("folder/with/keypairs")
        outcomes = await AsyncForEach(wallets, lambda wallet: wallet.SendAllSol(to=bank), workers=50)
        outcomes.RaiseIfFailed()


asyncio.run(Main())
```

Any program, and the protocols:

```python
import asyncio

from sapysol import AsyncSapysol, Coins, Sol


async def Main() -> None:
    async with AsyncSapysol() as solana:
        governor = await solana.Program("GovaE4iu227srtG2s3tZzB4RmWBzw8sTwrCLZz7kN7rY")
        state = await governor.Governor.At("EZjEbaSd1KrTUKHNGhyHj42PxnoK742aGaNNqb9Rcpgu")
        print(state.proposalCount)

        wallet = solana.Wallet("path/to/keypair.json")
        curve = await solana.pump.Curve("MINT")
        await curve.Swap(wallet, pay=Coins.SOL, amount=Sol(0.1))


asyncio.run(Main())
```

Use one `AsyncSapysol` per event loop. The version without `async` is generated from the async one, so both behave the
same, and `Sapysol` can be used from several threads.

## Did it arrive?

Every transaction is simulated first, so one that would fail costs nothing. Then it is sent again and again until it is
confirmed. You get a `Receipt`, or an exception that says what is known:

| Exception | Meaning | Send it again? |
| --- | --- | --- |
| `TransactionFailed` | It would fail or did fail. The message has the reason and the logs. | Fix the reason first |
| `TransactionExpired` | It was never executed, and never will be. | Yes |
| `TransactionUnknown` | No answer in time. It may still have been executed. | **Look up `error.signature` first** |
| `RpcError`, `ApiError` | The server did not answer, before anything was sent. | Yes |

All of them are a `SapysolError`.

```python
from sapysol import RpcError, Sapysol, Sol, TransactionExpired, TransactionFailed, TransactionUnknown

solana = Sapysol()
wallet = solana.Wallet("path/to/keypair.json")

try:
    receipt = wallet.SendSol(to="FRIEND_ADDRESS", amount=Sol(0.5))
    print(receipt.link, receipt.slot, receipt.fee, receipt.units)
except TransactionFailed as error:
    print("not possible:", error, error.code, error.logs)
except TransactionUnknown as error:
    print("look it up before you try again:", solana.network.LinkTo(error.signature))
except (TransactionExpired, RpcError) as error:
    print("nothing happened, it is safe to try again:", error)
```

To be faster than others, pay a priority fee. It is the total in lamports, and is never exceeded:

```python
from sapysol import Sapysol, SendOptions, Sol

solana = Sapysol(options=SendOptions(priorityFee=50_000))        # for all
wallet = solana.Wallet("path/to/keypair.json")
wallet.SendSol(to="FRIEND_ADDRESS", amount=Sol(0.5), options=SendOptions(priorityFee=200_000, timeout=60))   # for one
```

To see what sapysol is doing, turn on Python's logging: `logging.basicConfig(level=logging.INFO)`.

## Any program

Programs that publish their Anchor IDL work out of the box. Names are written like everywhere in sapysol: `new_vote` in
the IDL is `NewVote` here, and `proposal_count` is `proposalCount`.

Read accounts:

```python
from sapysol import Sapysol

solana = Sapysol()
governor = solana.Program("GovaE4iu227srtG2s3tZzB4RmWBzw8sTwrCLZz7kN7rY")

print(list(governor.accounts), list(governor.instructions))      # what there is

state = governor.Governor.At("EZjEbaSd1KrTUKHNGhyHj42PxnoK742aGaNNqb9Rcpgu")
print(state.proposalCount)

governor.Governor.Find("ADDRESS")               # None if it does not exist
governor.Governor.AtMany(["FIRST", "SECOND"])
governor.Governor.All()                         # every account of this type
```

Call instructions. Addresses that can be derived are derived:

```python
from sapysol import Sapysol

solana = Sapysol()
wallet = solana.Wallet("path/to/keypair.json")
counter = solana.Program("PROGRAM_ADDRESS", idl="path/to/idl.json")   # for programs without a published IDL

print(counter.Increment.usage)                                 # what to pass; [brackets] are found automatically
counter.Increment.Simulate(counter="ADDRESS", user=wallet, amount=1)   # only try it
receipt = counter.Increment(counter="ADDRESS", user=wallet, amount=1)  # send it
print(receipt.events)                                          # what the program reported

first = counter.Increment.Instruction(counter="ADDRESS", user=wallet, amount=1)
second = counter.Increment.Instruction(counter="ADDRESS", user=wallet, amount=2)
wallet.Send(first, second)                                     # several in one transaction
```

Wallets and keypairs that you pass sign, and the first wallet pays the fee. The program's own error texts appear in
`TransactionFailed`. Addresses can be derived by hand, too: `counter.Derive("counter", wallet.address)`.

## Protocols

These used to be separate `sapysol_*` packages. Now they are all part of `solana`:

| | What it does |
| --- | --- |
| `solana.raydium` | Quote and swap in one pool of Raydium AMM v4 |
| `solana.meteora` | Quote and swap in one Meteora DLMM pool |
| `solana.pump` | Buy and sell on the bonding curves of pump.fun |
| `solana.jupiterDao` | Vote with staked JUP |
| `solana.jupiterClaims` | Claim LFG launches and staking rewards |
| `solana.metaplex` | Metadata of tokens |
| `solana.solmail` | The program of SolMail: mail on Solana, already encrypted |

### Pools: Raydium, Meteora and pump.fun

All three are used in the same way. Quotes come from a simulation, so they include every fee:

```python
from sapysol import Coins, Sapysol, Sol

solana = Sapysol()
wallet = solana.Wallet("path/to/keypair.json")

curve = solana.pump.Curve("MINT")
pool = solana.raydium.Pool("POOL_ADDRESS")
poolOfMarket = solana.raydium.PoolOfMarket("MARKET_ADDRESS")
dlmm = solana.meteora.Pool("POOL_ADDRESS")

for exchange in (curve, pool, dlmm):
    print(exchange.Quote(wallet, pay=Coins.SOL, amount=Sol(0.1)))

curve.Swap(wallet, pay=Coins.SOL, amount=Sol(0.1), slippageBps=100)          # buy
curve.Swap(wallet, pay="MINT", amount=wallet.TokenBalance("MINT"))           # sell everything
pool.Swap(wallet, pay=Coins.SOL, amount=Sol(0.1), minimum=1_000_000)         # your own limit, without a quote

print(curve.isComplete)                                                      # True once it left pump.fun
```

Find the pools of a pair on Meteora:

```python
from sapysol import Coins, Sapysol

solana = Sapysol()

for pool in solana.meteora.Pools(Coins.JUP, Coins.USDC):
    print(pool.address, pool.Price())
```

### Jupiter DAO

```python
from sapysol import ForEach, Sapysol

solana = Sapysol()
wallets = solana.Wallets("folder/with/keypairs")

print(solana.jupiterDao.VoteOf(proposal="PROPOSAL", owner=wallets[0]))
solana.jupiterDao.Vote(wallets[0], proposal="PROPOSAL", side=2)
ForEach(wallets, lambda wallet: solana.jupiterDao.Vote(wallet, proposal="PROPOSAL", side=2))
```

### Jupiter claims

```python
from sapysol import Sapysol, ToAddress
from sapysol.protocols import Share

solana = Sapysol()
wallet = solana.Wallet("path/to/keypair.json")

for share in solana.jupiterClaims.StakingRewards(owner=wallet, timeline="apr-2025"):
    print(share.amount, solana.jupiterClaims.IsClaimed(share.distributor, owner=wallet))
    solana.jupiterClaims.Claim(wallet, share)      # None if it was claimed already

launch = Share(distributor=ToAddress("DISTRIBUTOR"), amount=1_000_000, proof=[])   # with your own proof
solana.jupiterClaims.Claim(wallet, launch)
```

Staking rewards are staked again. If the wallet has nothing staked yet, a stake is opened that is locked for as long as
possible, as on Jupiter's website.

### Metadata

```python
from sapysol import Coins, Sapysol

solana = Sapysol()

print(solana.Token(Coins.BONK).Metadata())         # name, symbol, link: from Metaplex or Token-2022
print(solana.metaplex.Metadata(Coins.BONK))        # everything that Metaplex stores
```

### SolMail

```python
from sapysol import Sapysol

solana = Sapysol()
mail = solana.solmail.program.SolMail.At("MAIL_ADDRESS")
print(mail)
print(solana.solmail.program.Sendmail.usage)
```

## Lower level

Your own instructions, a simulation, or a transaction from somewhere else:

```python
from pathlib import Path

from sapysol import AccountMeta, Instruction, Sapysol, ToAddress

solana = Sapysol()
wallet = solana.Wallet("path/to/keypair.json")

memo = Instruction(
    program_id=ToAddress("MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr"),
    accounts=[AccountMeta(pubkey=wallet.address, is_signer=True, is_writable=False)],
    data=b"hello")

print(solana.Simulate(memo, payer=wallet).logs)
wallet.Send(memo)

solana.SendTransaction(Path("signed.bin").read_bytes())       # signed already

account = solana.Account("ANY_ADDRESS")                       # None if it does not exist
accounts = solana.Accounts(["FIRST", "SECOND"])               # any number
rent = solana.MinimumBalance(size=165)
version = solana.Call(lambda client: client.get_version())    # everything else that solana-py can do
```

## Examples

Complete scripts, in [`examples/`](examples). Those that spend money take `--network devnet`, or the URL of a server.

| Script | What it does |
| --- | --- |
| [`localnet.py`](examples/localnet.py) | A tour on `solana-test-validator`, without real money: start here |
| [`balances.py`](examples/balances.py) | What an address holds, with names |
| [`asyncBalances.py`](examples/asyncBalances.py) | The same for many addresses at once, async |
| [`sendSol.py`](examples/sendSol.py) | Send SOL, and handle everything that can go wrong |
| [`createToken.py`](examples/createToken.py) | Create a token and mint the supply |
| [`airdropToken.py`](examples/airdropToken.py) | Send a token to a list of addresses in a CSV file |
| [`collectSol.py`](examples/collectSol.py) | Empty a folder of wallets into one, async |
| [`swap.py`](examples/swap.py) | Swap with Jupiter, after showing the price |
| [`sellAll.py`](examples/sellAll.py) | Sell a token from a folder of wallets |
| [`watchPrice.py`](examples/watchPrice.py) | Follow a price, async |
| [`pumpTrade.py`](examples/pumpTrade.py) | Buy on a curve of pump.fun |
| [`readProgram.py`](examples/readProgram.py) | Explore any program that publishes its IDL |
| [`voteDao.py`](examples/voteDao.py) | Vote in the Jupiter DAO with many wallets |

## Coming from 0.x

| 0.x | 1.0 |
| --- | --- |
| `Client(url)` from solana-py | `Sapysol(url)`; solana-py itself has dropped `Client` |
| `SapysolWallet(connection, keypair)` | `solana.Wallet(keypair)` |
| `wallet.SendSol(address, 0.5)` | `wallet.SendSol(to=address, amount=Sol(0.5))` |
| `wallet.SendLamports(address, n)` | `wallet.SendSol(to=address, amount=n)` |
| `wallet.SendLamportsAll(address)` | `wallet.SendAllSol(to=address)` |
| `wallet.SendSolBatch([...], 0.5)` | `wallet.SendSolToMany({address: Sol(0.5), ...})` |
| `wallet.GetBalanceSol()` | `ToSol(wallet.Balance())` |
| `result == SapysolTxStatus.SUCCESS` | A `Receipt`, or an exception |
| `SapysolTx(...).FromInstructionsVersioned(...)`, `.Sign()`, `.SendAndWait()` | `wallet.Send(*instructions)` |
| `SapysolTx(...).FromBase64(text)` | `solana.SendTransaction(signedBytes)` |
| `SendAndWaitBatchTx(...)` | `ForEach(...)` |
| `SapysolJupag.GetSwapQuote(...)`, `.GetSwapTxBase64(...)` | `solana.jupiter.Quote(...)`, `wallet.Swap(...)` |
| `SapysolToken`, `TokenCache.GetToken(...)` | `solana.Token(mint)` |
| `token.GetWalletBalance(address)` | `token.Readable(token.Balance(address))` |
| `GetAta(mint, owner)` | `solana.Token(mint).AccountOf(owner)` |
| `WrapSolInstructions`, `UnwrapSolInstruction` | `WrapInstructions`, `UnwrapInstruction` |
| `ComputePriceIx`, `ComputeBudgetIx` | `SendOptions(priorityFee=...)`; the limit is measured |
| `MakePubkey`, `MakeKeypair` | `ToAddress`, `ToKeypair` |
| `GetKeypairsFromPath(path)` | `LoadKeypairs(path)`, `solana.Wallets(path)` |
| `FetchAccount`, `FetchAccounts` | `solana.Account`, `solana.Accounts` |
| `SysvarClock.fetch(connection)` | `solana.Clock()` |
| `SapysolBatcher(...)` | `ForEach(...)` |
| `SapysolTokenSelloff(...)` | `solana.SellAll(...)` |
| `SapysolWalletsBalance(...)` | `solana.Balances(...)` |

| Old package | 1.0 |
| --- | --- |
| `sapysol_raydium_amm` | `solana.raydium` |
| `sapysol_meteora_dlmm` | `solana.meteora` |
| `sapysol_pumpfun` | `solana.pump` |
| `sapysol_jupiter_dao` | `solana.jupiterDao` |
| `sapysol_jupiter_launchpad` | `solana.jupiterClaims` |
| `sapysol_metaplex_metadata` | `solana.metaplex` |
| `sapysol_solmail` | `solana.solmail` |
| `sapysol_ore` | Not included |

The old packages do not work with sapysol 1.0. Files are no longer written to `~/.sapysol`.

## Roadmap

Planned for after 1.0:

- **Typed programs:** a generator that turns an IDL into a Python file, with a method for every instruction and a
  dataclass for every type of account, so that editors can complete them and mypy can check them. The bundled programs
  would come with theirs. `solana.Program(...)` stays as it is.

## Development

Only the async version is written by hand, in `src/sapysol/_async`, and so are its tests, in `tests/asyncTests`. After a
change, generate the other version:

```sh
uv sync
uv run scripts/generateSync.py
uv run ruff check
uv run mypy
uv run pytest -n 3                              # needs solana-test-validator for some tests
SAPYSOL_FORK=1 uv run pytest -n 3 -k test_fork  # protocols on a local copy of mainnet; needs surfpool
```

## Support

If sapysol saves you time, you can support it with SOL or any token on Solana:

`SAxxD7JGPQWqDihYDfD6mFp7JWz5xGrf9RXmE4BJWTS`

## License

[Apache-2.0](LICENSE). Versions before 1.0 were released under the MIT license.

## Disclaimer

### Intended Purpose and Use
The Content is provided solely for educational, informational, and general purposes. It is not intended for use in making any business, investment, or legal decisions. Although every effort has been made to keep the information up-to-date and accurate, no representations or warranties, express or implied, are made regarding the completeness, accuracy, reliability, suitability, or availability of the Content.

### Opinions and Views
The views and opinions expressed herein are those of Anton Platonov and do not necessarily reflect the official policy, position, or views of any other agency, organization, employer, or company. These views are subject to change, revision, and rethinking at any time.

### Third-Party Content and Intellectual Property
Some Content may include or link to third-party materials. The User agrees to respect all applicable intellectual property laws, including copyrights and trademarks, when engaging with this Content.

### Amendments
Anton Platonov reserves the right to update or change this disclaimer at any time without notice. Continued use of the Content following modifications to this disclaimer will constitute acceptance of the revised terms.
