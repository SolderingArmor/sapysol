"""Local chains for the tests."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from sapysol import RpcError, Sapysol

_SECONDS_TO_START: int = 60
_PORTS_PER_CHAIN: int = 100


@contextmanager
def _ReservedPorts() -> Iterator[int]:
    """The first of some neighbouring ports that no other test process gets meanwhile."""
    for block in range(20_000, 32_000, _PORTS_PER_CHAIN):
        with socket.socket() as reservation:
            try:
                # Whoever listens at the first port owns the block.
                reservation.bind(("127.0.0.1", block))
                reservation.listen()
                _CheckFree(range(block + 1, block + _PORTS_PER_CHAIN))
            except OSError:
                continue

            yield block + 1
            return

    raise RuntimeError("no free ports")


def _CheckFree(ports: range) -> None:
    """OSError if another program uses one of the ports."""
    for port in ports:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))


def _RunChain(command: list[str], port: int, folder: Path) -> Iterator[str]:
    """Start a chain, wait until it answers, and stop it in the end."""
    with (folder / "chain.log").open("wb") as log:
        process: subprocess.Popen[bytes] = subprocess.Popen(command, cwd=folder, stdout=log, stderr=log)

        try:
            yield _WaitUntilReady(port=port, process=process, folder=folder)
        finally:
            process.terminate()
            process.wait(timeout=30)


def _WaitUntilReady(port: int, process: subprocess.Popen[bytes], folder: Path) -> str:
    """The URL of a chain, as soon as it produces blocks."""
    deadline: float = time.monotonic() + _SECONDS_TO_START

    while time.monotonic() < deadline and process.poll() is None:
        with socket.socket() as probe:
            isOpen: bool = probe.connect_ex(("127.0.0.1", port)) == 0

        if isOpen:
            url: str = f"http://127.0.0.1:{port}"

            try:
                if Sapysol(url).Clock().slot > 0:
                    return url
            except RpcError:
                pass

        time.sleep(0.3)

    raise RuntimeError(f"the chain did not start: {(folder / 'chain.log').read_text()[-2000:]}")


@pytest.fixture(scope="session")
def validatorUrl(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """An empty chain, run by the real validator."""
    if shutil.which("solana-test-validator") is None:
        pytest.skip("needs solana-test-validator")

    folder: Path = tmp_path_factory.mktemp("validator")

    with _ReservedPorts() as port:
        command: list[str] = [
            "solana-test-validator", "--reset", "--quiet", "--ledger", str(folder / "ledger"), "--rpc-port", str(port),
            "--faucet-port", str(port + 2), "--gossip-port", str(port + 3),
            "--dynamic-port-range", f"{port + 4}-{port + 80}"]
        yield from _RunChain(command=command, port=port, folder=folder)


@pytest.fixture(scope="session")
def forkUrl(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """A local copy of mainnet, where nothing costs real money."""
    if os.environ.get("SAPYSOL_FORK") != "1":
        pytest.skip("needs the internet: run with SAPYSOL_FORK=1")

    if shutil.which("surfpool") is None:
        pytest.skip("needs surfpool")

    folder: Path = tmp_path_factory.mktemp("fork")

    with _ReservedPorts() as port:
        command: list[str] = ["surfpool", "start", "--port", str(port), "--ws-port", str(port + 1), "--no-tui",
                              "--no-studio", "--no-deploy", "--network", "mainnet"]
        yield from _RunChain(command=command, port=port, folder=folder)
