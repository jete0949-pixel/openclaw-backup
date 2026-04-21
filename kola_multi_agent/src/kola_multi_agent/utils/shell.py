from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

_IS_WINDOWS = os.name == "nt"


@dataclass
class ShellResult:
    code: int
    stdout: str
    stderr: str


def run_command(command: list[str], cwd: Path | None = None, timeout: int = 120) -> ShellResult:
    # On Windows, .cmd wrappers (npx, npm) need shell=True
    needs_shell = _IS_WINDOWS and command and command[0] in ("npx", "npm")
    proc = subprocess.run(
        command,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        timeout=timeout,
        shell=needs_shell,
    )
    return ShellResult(code=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)
