"""Safely stop a previous instance of this demo before binding its port."""
from __future__ import annotations

import os
import shutil
import shlex
import signal
import subprocess
import time
from pathlib import Path


def _listener_pids(port: int | None = None) -> set[int]:
    lsof = shutil.which("lsof")
    if not lsof:
        raise RuntimeError("Cannot safely inspect TCP listeners because lsof is unavailable.")
    args = [lsof, "-nP", "-t"]
    args.append("-iTCP" if port is None else f"-iTCP:{port}")
    args.extend(["-sTCP:LISTEN"])
    result = subprocess.run(args, capture_output=True, text=True, check=False)
    if result.returncode not in {0, 1}:
        raise RuntimeError("Could not inspect TCP listeners.")
    return {int(line) for line in result.stdout.splitlines() if line.strip().isdigit()}


def _is_demo_process(pid: int) -> bool:
    lsof = shutil.which("lsof")
    if not lsof:
        raise RuntimeError("Cannot safely identify the app process because lsof is unavailable.")
    result = subprocess.run(
        [lsof, "-a", "-p", str(pid), "-d", "cwd", "-Fn"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode not in {0, 1}:
        return False
    working_dirs = [Path(line[1:]).resolve() for line in result.stdout.splitlines() if line.startswith("n")]
    project_root = Path(__file__).resolve().parents[1]
    if project_root not in working_dirs:
        return False

    ps = shutil.which("ps")
    if not ps:
        raise RuntimeError("Cannot safely identify the app process because ps is unavailable.")
    command_result = subprocess.run(
        [ps, "-p", str(pid), "-o", "command="],
        capture_output=True,
        text=True,
        check=False,
    )
    if command_result.returncode != 0:
        return False
    tokens = shlex.split(command_result.stdout.strip())
    modules = {"Backend.server", "appointments.server"}
    if any(token == "-m" and index + 1 < len(tokens) and tokens[index + 1] in modules
           for index, token in enumerate(tokens)):
        return True
    entrypoints = {
        (project_root / "Backend" / "server.py").resolve(),
        (project_root / "Backend" / "appointments" / "server.py").resolve(),
    }
    for token in tokens:
        if Path(token).name != "server.py":
            continue
        candidate = Path(token)
        if not candidate.is_absolute():
            candidate = project_root / candidate
        if candidate.resolve() in entrypoints:
            return True
    return False


def stop_existing_demo(port: int, timeout_seconds: float = 5.0) -> list[int]:
    """Stop every listener identified as this demo, then ensure its configured port is free.

    Unrelated listeners are never terminated. If one owns the configured port,
    startup fails with a clear message after this demo's listeners are stopped.
    """
    if not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535.")

    demo_pids = {pid for pid in _listener_pids() if _is_demo_process(pid)}
    if not demo_pids:
        pids = _listener_pids(port)
        if pids:
            raise RuntimeError(
                f"Port {port} is used by another process (PID {min(pids)}); it was left running."
            )
        return []

    for pid in demo_pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass

    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        remaining_demo = _listener_pids() & demo_pids
        if not remaining_demo:
            port_pids = _listener_pids(port)
            if port_pids:
                raise RuntimeError(
                    f"Port {port} is still used by another process (PID {min(port_pids)}); it was left running."
                )
            return sorted(demo_pids)
        time.sleep(0.1)

    raise RuntimeError("A previous demo server did not release its TCP listener(s) in time.")

