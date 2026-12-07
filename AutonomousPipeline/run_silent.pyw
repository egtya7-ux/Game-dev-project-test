"""Silent 24/7 launcher for AutonomousPipeline Supervisor (intended for pythonw.exe)."""

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
VENV_PYTHONW = PROJECT_ROOT / ".venv" / "Scripts" / "pythonw.exe"
SUPERVISOR = PROJECT_ROOT / "supervisor.py"
BOOT_LOG = PROJECT_ROOT / "logs" / "silent_boot.log"


def main() -> None:
    BOOT_LOG.parent.mkdir(parents=True, exist_ok=True)
    exe = str(VENV_PYTHONW if VENV_PYTHONW.exists() else sys.executable)
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

    proc = subprocess.Popen(
        [exe, str(SUPERVISOR), "--daemon"],
        cwd=str(PROJECT_ROOT),
        creationflags=creation_flags,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    with open(BOOT_LOG, "a", encoding="utf-8") as f:
        f.write(f"Launched supervisor --daemon (PID={proc.pid}) via {exe}\n")


if __name__ == "__main__":
    main()
