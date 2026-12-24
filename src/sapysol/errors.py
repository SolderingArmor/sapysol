"""Everything that sapysol raises on purpose."""

from __future__ import annotations

from solders.signature import Signature


class SapysolError(Exception):
    """The base of all errors of sapysol."""


class RpcError(SapysolError):
    """The RPC server cannot be reached, or refused a request."""

    def __init__(self, message: str, code: int | None = None) -> None:
        self.code = code
        super().__init__(message)


class ApiError(SapysolError):
    """A web API, such as Jupiter's, refused a request."""


class TransactionFailed(SapysolError):
    """A program rejected the transaction. Nothing changed on the chain.

    ``signature`` is None if this showed up in the simulation, before sending.
    Otherwise the transaction is in a block, and its fee was paid.
    """

    def __init__(self, message: str, code: int | None = None, logs: list[str] | None = None,
                 signature: Signature | None = None) -> None:
        self.message = message
        self.code = code
        self.logs: list[str] = logs or []
        self.signature = signature
        text: str = message

        if code is not None:
            text += f" (error {code})"

        if self.logs:
            text += "\n\nProgram logs:\n" + "\n".join(f"  {line}" for line in self.logs)

        super().__init__(text)


class TransactionExpired(SapysolError):
    """The transaction did not make it into a block and never will.

    It is safe to create it again."""

    def __init__(self, signature: Signature) -> None:
        self.signature = signature
        super().__init__(f"transaction {signature} expired: it did not run, and it is safe to send a new one")


class TransactionUnknown(SapysolError):
    """Nobody knows yet if the transaction ran. Look it up before sending a new one."""

    def __init__(self, signature: Signature, reason: str) -> None:
        self.signature = signature
        super().__init__(f"the result of transaction {signature} is not known ({reason}); it may have run: "
                         "look it up before you send a new one")
