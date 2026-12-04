"""Install or remove the daily recommended-skills jobs on this machine.

`--job bump` runs bump.py, which opens pull requests when a pinned upstream moves; install it on
one machine that is usually on, logged in to `gh` as the repository owner. `--job reflect` runs
install.py, which copies the pinned skills into each host; install it on every machine that runs
agents. Pull requests merged into `main` reach this checkout through the global-instructions
fast-forward job, and the next reflect run installs them. The jobs keep the PATH this command was
run with, so `git`, `gh`, and `uv` resolve as they do here.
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
SCRIPTS = {
    "bump": ("bump.py", "Open pull requests for moved third-party upstreams"),
    "reflect": ("install.py", "Install the pinned recommended skills"),
}


def job(name: str) -> scheduler.Job:
    script, description = SCRIPTS[name]
    return scheduler.Job(
        label=f"agent-toolbox.recommended-skills-{name}",
        description=description,
        command=[sys.executable, str(CHECKOUT / "recommended-skills" / script)],
        interval_seconds=DAY,
        environment={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--job", required=True, choices=sorted(SCRIPTS), help="which job to install or remove")
    parser.add_argument("--uninstall", action="store_true", help="remove the job instead")
    parser.add_argument(
        "--scheduler",
        choices=scheduler.CHOICES,
        default=scheduler.default_scheduler(),
        help="launchd on macOS, systemd when available, else none",
    )
    args = parser.parse_args(argv)
    if args.scheduler == "none":
        print(f"no scheduler: run `{' '.join(job(args.job).command)}` yourself", file=sys.stderr)
        return 1
    home = Path.home()
    if args.uninstall:
        scheduler.uninstall(home, job(args.job), args.scheduler)
    else:
        scheduler.install(home, job(args.job), args.scheduler)
    return 0


if __name__ == "__main__":
    sys.exit(main())
