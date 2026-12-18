"""Link this checkout's global instructions into each agent host and keep the checkout current.

Run it from a checkout that you only update with ``git pull --ff-only``. Every host whose
configuration directory exists gets a symlink to ``global-instructions/AGENTS.md``. A
scheduled job fast-forwards the checkout so the hosts pick up new instructions without a
manual pull. Real files are never replaced; ``--uninstall`` removes only links into this
checkout and the scheduled job.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

CHECKOUT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CHECKOUT))
from scripts import scheduler  # noqa: E402

INSTRUCTIONS = CHECKOUT / "global-instructions" / "AGENTS.md"
JOB = "agent-toolbox.global-instructions-sync"
INTERVAL_SECONDS = 6 * 60 * 60

# Claude Code reads a project's AGENTS.md, but its user-level file is CLAUDE.md.
HOST_FILES = {
    "Claude Code": Path(".claude/CLAUDE.md"),
    "Codex": Path(".codex/AGENTS.md"),
    "Cursor": Path(".cursor/AGENTS.md"),
}


def link_hosts(home: Path) -> int:
    conflicts = 0
    for host, relative in HOST_FILES.items():
        link = home / relative
        if not link.parent.is_dir():
            print(f"skip {host}: {link.parent} does not exist")
        elif link.is_symlink() and link.resolve() == INSTRUCTIONS:
            print(f"ok {host}: {link}")
        elif link.exists() and not link.is_symlink():
            print(f"conflict {host}: {link} is a real file; back it up and remove it, then re-run", file=sys.stderr)
            conflicts += 1
        else:
            if link.is_symlink():
                link.unlink()
            link.symlink_to(INSTRUCTIONS)
            print(f"linked {host}: {link} -> {INSTRUCTIONS}")
    return conflicts


def unlink_hosts(home: Path) -> None:
    for host, relative in HOST_FILES.items():
        link = home / relative
        if link.is_symlink() and link.resolve() == INSTRUCTIONS:
            link.unlink()
            print(f"unlinked {host}: {link}")


def sync_command() -> list[str]:
    git = shutil.which("git")
    if git is None:
        raise SystemExit("git is required")
    return [git, "-C", str(CHECKOUT), "pull", "--ff-only", "--quiet"]


def sync_job() -> scheduler.Job:
    return scheduler.Job(
        label=JOB,
        description="Fast-forward the agent-toolbox global instructions checkout",
        command=sync_command(),
        interval_seconds=INTERVAL_SECONDS,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--uninstall", action="store_true", help="remove links into this checkout and the job")
    parser.add_argument(
        "--scheduler",
        choices=scheduler.CHOICES,
        default=scheduler.default_scheduler(),
        help="how to run the periodic fast-forward (default: launchd on macOS, systemd when available, else none)",
    )
    args = parser.parse_args(argv)
    home = Path.home()

    if args.uninstall:
        unlink_hosts(home)
        if args.scheduler != "none":
            scheduler.uninstall(home, sync_job(), args.scheduler)
        return 0

    conflicts = link_hosts(home)
    if args.scheduler == "none":
        print(f"no scheduler: run `git -C {CHECKOUT} pull --ff-only` to update the instructions")
    else:
        scheduler.install(home, sync_job(), args.scheduler)
    return 1 if conflicts else 0


if __name__ == "__main__":
    sys.exit(main())
