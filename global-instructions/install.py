"""Link this checkout's global instructions into each agent host and keep the checkout current.

Run it from a checkout that you only update with ``git pull --ff-only``. Every host whose
configuration directory exists gets a symlink to ``global-instructions/AGENTS.md`` and
one to its pstack model sheet. A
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

SOURCES = CHECKOUT / "global-instructions"
JOB = "agent-toolbox.global-instructions-sync"
INTERVAL_SECONDS = 6 * 60 * 60

# Claude Code reads a project's AGENTS.md, but its user-level file is CLAUDE.md.
# Cursor does not load user-level ~/.cursor/AGENTS.md; user rules live under ~/.cursor/rules/*.mdc.
# Antigravity loads global rules from ~/.gemini/config/rules/*.md with `trigger: always_on`.
# Each host gets its own pstack model sheet so delegated roles mirror the host's parent model.
LINKS = (
    ("Claude Code", Path(".claude/CLAUDE.md"), SOURCES / "AGENTS.md"),
    ("Claude Code", Path(".claude/pstack-models.md"), SOURCES / "pstack-models.claude.md"),
    ("Codex", Path(".codex/AGENTS.md"), SOURCES / "AGENTS.md"),
    ("Codex", Path(".codex/pstack-models.md"), SOURCES / "pstack-models.codex.md"),
    ("Cursor", Path(".cursor/rules/global-instructions.mdc"), SOURCES / "AGENTS.md"),
    ("Cursor", Path(".cursor/rules/pstack-models.mdc"), SOURCES / "pstack-models.cursor.mdc"),
    ("Antigravity", Path(".gemini/config/rules/global-instructions.md"), SOURCES / "AGENTS.md"),
)

# Previous link paths removed when they still point at this checkout's source file.
LEGACY_LINKS = (
    ("Cursor", Path(".cursor/AGENTS.md"), SOURCES / "AGENTS.md"),
)


def _unlink_legacy(home: Path) -> None:
    for host, relative, source in LEGACY_LINKS:
        link = home / relative
        if link.is_symlink() and link.resolve() == source:
            link.unlink()
            print(f"removed legacy {host}: {link}")


def link_hosts(home: Path) -> int:
    conflicts = 0
    _unlink_legacy(home)
    for host, relative, source in LINKS:
        link = home / relative
        host_dir = home / relative.parts[0]
        if not host_dir.is_dir():
            print(f"skip {host}: {host_dir} does not exist")
        elif link.is_symlink() and link.resolve() == source:
            print(f"ok {host}: {link}")
        elif link.exists() and not link.is_symlink():
            print(f"conflict {host}: {link} is a real file; back it up and remove it, then re-run", file=sys.stderr)
            conflicts += 1
        else:
            if link.is_symlink():
                link.unlink()
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(source)
            print(f"linked {host}: {link} -> {source}")
    return conflicts


def unlink_hosts(home: Path) -> None:
    for host, relative, source in (*LINKS, *LEGACY_LINKS):
        link = home / relative
        if link.is_symlink() and link.resolve() == source:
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
