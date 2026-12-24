"""Swaps through Jupiter, which looks for the best price on all exchanges.

https://developers.jup.ag/docs/swap"""

from __future__ import annotations

import threading
import time
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

import httpx2

from ..errors import ApiError
from ..keys import AddressLike, ToAddress
from ..transactions import Receipt, SendOptions
from ..units import CheckAmount

if TYPE_CHECKING:
    from .wallet import AsyncWallet

from ..jupiter import ReadAnswer, ReadPlan, SwapPlan, SwapQuote
from ._platform import CloseHttp, HttpClient, Sleep

API_URL: str = "https://api.jup.ag/swap/v2"

_KEYLESS_INTERVAL: float = 2.1  # half a request per second without a key
_KEY_INTERVAL: float = 1.05     # one per second with a free key
_ATTEMPTS: int = 5
_TOO_MANY_REQUESTS: int = 429


class AsyncJupiter:
    """Jupiter's swap API. It works without a key, but slowly: a free key from
    https://developers.jup.ag/portal doubles the speed.

    ``secondsBetweenRequests`` fits free keys; lower it with a paid plan."""

    def __init__(self, apiKey: str | None = None, *, url: str = API_URL,
                 secondsBetweenRequests: float | None = None) -> None:
        headers: dict[str, str] = {"x-api-key": apiKey} if apiKey else {}
        defaultInterval: float = _KEY_INTERVAL if apiKey else _KEYLESS_INTERVAL
        self._interval: float = defaultInterval if secondsBetweenRequests is None else secondsBetweenRequests
        self._http: HttpClient = HttpClient(base_url=url, headers=headers, timeout=30)
        self._lock: threading.Lock = threading.Lock()
        self._nextRequest: float = 0

    async def Quote(self, pay: AddressLike, receive: AddressLike, amount: int) -> SwapQuote:
        """The current price. No wallet is needed."""
        answer: dict[str, Any] = await self._Get(path="/order", params={
            "inputMint": str(ToAddress(pay)), "outputMint": str(ToAddress(receive)),
            "amount": str(CheckAmount(amount))})
        return SwapQuote(pay=ToAddress(pay), receive=ToAddress(receive), amount=amount,
                     amountOut=int(answer["outAmount"]), priceImpactPercent=float(answer.get("priceImpact") or 0))

    async def Plan(self, owner: AddressLike, pay: AddressLike, receive: AddressLike, amount: int,
                   slippageBps: int = 50) -> SwapPlan:
        """The instructions of a swap for the wallet ``owner``. Send them soon, prices change."""
        answer: dict[str, Any] = await self._Get(path="/build", params={
            "inputMint": str(ToAddress(pay)), "outputMint": str(ToAddress(receive)),
            "amount": str(CheckAmount(amount)), "taker": str(ToAddress(owner)), "slippageBps": str(slippageBps)})
        return ReadPlan(answer=answer, owner=ToAddress(owner))

    async def Swap(self, wallet: AsyncWallet, pay: AddressLike, receive: AddressLike, amount: int,
                   slippageBps: int = 50, options: SendOptions | None = None) -> Receipt:
        """Swap, and wait until it is confirmed. See ``Wallet.Swap``."""
        plan: SwapPlan = await self.Plan(owner=wallet, pay=pay, receive=receive, amount=amount, slippageBps=slippageBps)
        return await wallet.Send(*plan.instructions, lookupTables=plan.lookupTables, options=options)

    async def Close(self) -> None:
        """Close the connection. Not needed at the end of a script."""
        await CloseHttp(self._http)

    async def _Get(self, path: str, params: Mapping[str, str]) -> dict[str, Any]:
        """A request, at the speed that Jupiter allows."""
        for attempt in range(_ATTEMPTS):
            await self._WaitForTurn()

            try:
                response: httpx2.Response = await self._http.get(url=path, params=dict(params))
            except httpx2.HTTPError as error:
                raise ApiError(f"Jupiter cannot be reached: {error}") from error

            if response.status_code != _TOO_MANY_REQUESTS:
                return ReadAnswer(response)

            await Sleep(self._interval * (attempt + 1))

        raise ApiError("Jupiter has too many requests from you: use an API key, or fewer workers")

    async def _WaitForTurn(self) -> None:
        """Space out the requests of all threads."""
        with self._lock:
            now: float = time.monotonic()
            turn: float = max(now, self._nextRequest)
            self._nextRequest = turn + self._interval

        await Sleep(turn - now)
