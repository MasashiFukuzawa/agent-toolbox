"""Install or remove the daily job that re-runs install.py on this machine.

Install it on every machine that runs agents. Pins merged into `main` reach this checkout through
the global-instructions fast-forward job, and the next run installs them. The job keeps the PATH
this command was run with, so `git`, `gh`, and `uv` resolve as they do here.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

CHECKOUT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CHECKOUT))
from scripts import scheduler  # noqa: E402

DAY = 24 * 60 * 60


def job() -> scheduler.Job:
    return scheduler.Job(
        label="agent-toolbox.recommended-skills-reflect",
        description="Install the pinned recommended skills",
        command=[sys.executable, str(CHECKOUT / "recommended-skills" / "install.py")],
        interval_seconds=DAY,
        environment={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--uninstall", action="store_true", help="remove the job instead")
    parser.add_argument(
        "--scheduler",
        choices=scheduler.CHOICES,
        default=scheduler.default_scheduler(),
        help="launchd on macOS, systemd when available, else none",
    )
    args = parser.parse_args(argv)
    if args.scheduler == "none":
        print(f"no scheduler: run `{' '.join(job().command)}` yourself", file=sys.stderr)
        return 1
    home = Path.home()
    if args.uninstall:
        scheduler.uninstall(home, job(), args.scheduler)
    else:
        scheduler.install(home, job(), args.scheduler)
    return 0


if __name__ == "__main__":
    sys.exit(main())
