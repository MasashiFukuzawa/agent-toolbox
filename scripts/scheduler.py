"""Register a periodic command with launchd on macOS or a systemd user timer on Linux.

The toolbox's machine-local jobs share this so they are installed, logged, and removed the
same way. Registration lives only on the machine that ran the installer.
"""

from __future__ import annotations

import os
import platform
import plistlib
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Job:
    label: str
    description: str
    command: list[str]
    interval_seconds: int
    environment: dict[str, str] = field(default_factory=dict)


def launchd_plist(home: Path, job: Job) -> Path:
    return home / "Library/LaunchAgents" / f"{job.label}.plist"


def install_launchd(home: Path, job: Job) -> None:
    plist = launchd_plist(home, job)
    plist.parent.mkdir(parents=True, exist_ok=True)
    log = home / "Library/Logs" / f"{job.label}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    spec = {
        "Label": job.label,
        "ProgramArguments": job.command,
        "StartInterval": job.interval_seconds,
        "RunAtLoad": True,
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
    }
    if job.environment:
        spec["EnvironmentVariables"] = job.environment
    plist.write_bytes(plistlib.dumps(spec))
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", f"{domain}/{job.label}"], capture_output=True)
    subprocess.run(["launchctl", "bootstrap", domain, str(plist)], check=True)
    print(f"scheduled {job.label} with launchd: {plist}")


def uninstall_launchd(home: Path, job: Job) -> None:
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{job.label}"], capture_output=True)
    launchd_plist(home, job).unlink(missing_ok=True)
    print(f"removed {job.label} from launchd")


def systemd_dir(home: Path) -> Path:
    return home / ".config/systemd/user"


def install_systemd(home: Path, job: Job) -> None:
    unit_dir = systemd_dir(home)
    unit_dir.mkdir(parents=True, exist_ok=True)
    command = " ".join(f'"{part}"' for part in job.command)
    environment = "".join(f'Environment="{key}={value}"\n' for key, value in job.environment.items())
    (unit_dir / f"{job.label}.service").write_text(
        f"[Unit]\nDescription={job.description}\n[Service]\nType=oneshot\n{environment}ExecStart={command}\n"
    )
    (unit_dir / f"{job.label}.timer").write_text(
        f"[Unit]\nDescription={job.description} periodically\n"
        f"[Timer]\nOnBootSec=5m\nOnUnitActiveSec={job.interval_seconds}s\nPersistent=true\n"
        "[Install]\nWantedBy=timers.target\n"
    )
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "--now", f"{job.label}.timer"], check=True)
    print(f"scheduled {job.label} with systemd: {unit_dir}")


def uninstall_systemd(home: Path, job: Job) -> None:
    subprocess.run(["systemctl", "--user", "disable", "--now", f"{job.label}.timer"], capture_output=True)
    subprocess.run(["systemctl", "--user", "stop", f"{job.label}.service"], capture_output=True)
    for suffix in ("service", "timer"):
        (systemd_dir(home) / f"{job.label}.{suffix}").unlink(missing_ok=True)
    subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)
    print(f"removed {job.label} from systemd")


SCHEDULERS = {
    "launchd": (install_launchd, uninstall_launchd),
    "systemd": (install_systemd, uninstall_systemd),
}
CHOICES = [*SCHEDULERS, "none"]


def default_scheduler() -> str:
    if platform.system() == "Darwin":
        return "launchd"
    if shutil.which("systemctl"):
        return "systemd"
    return "none"


def install(home: Path, job: Job, scheduler: str) -> None:
    SCHEDULERS[scheduler][0](home, job)


def uninstall(home: Path, job: Job, scheduler: str) -> None:
    SCHEDULERS[scheduler][1](home, job)
