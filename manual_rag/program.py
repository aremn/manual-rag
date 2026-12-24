"""Runs generated code in its own process, without API keys and with a time limit.

This is not a sandbox: the process still has the files and the network of the user.
"""

import json
import os
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from typing import Any

from .documents import DocumentStore

TIMEOUT_SECONDS = 60
MAX_ERROR_CHARS = 4000


class ProgramError(Exception):
    """The program failed. The message goes back to the model."""


def run_program(
    code: str, question: str, store: DocumentStore, *, timeout_seconds: float = TIMEOUT_SECONDS
) -> Any:
    """Return what `solve(question)` returned."""
    request = {"code": code, "question": question, "root": str(store.root)}
    # Windows cannot start Python without SYSTEMROOT.
    environment = {name: os.environ[name] for name in ("SYSTEMROOT",) if name in os.environ}
    with tempfile.TemporaryDirectory() as directory:
        try:
            process = subprocess.run(
                [sys.executable, "-m", __name__],
                input=json.dumps(request),
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                cwd=directory,
                env={**environment, "PYTHONUTF8": "1"},
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired:
            raise ProgramError(f"The program was stopped after {timeout_seconds:g} s") from None
    if process.returncode != 0:
        raise ProgramError(process.stderr[-MAX_ERROR_CHARS:])
    return json.loads(process.stdout)


def _main() -> None:
    request = json.load(sys.stdin)
    store = DocumentStore(request["root"])
    scope = {"search": store.search, "read": store.read}
    with redirect_stdout(sys.stderr):  # what the program prints is not its result
        exec(request["code"], scope)
        result = scope["solve"](request["question"])
    json.dump(result, sys.stdout)


if __name__ == "__main__":
    _main()
