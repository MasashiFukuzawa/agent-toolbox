"""Vet the third-party skills listed in skills.toml and install them at user scope only if all pass.

Every skill is fetched from its upstream repository with `gh skill install --dir` into a
temporary directory, at the tag or commit in its optional `pin` (else what `gh` resolves: the
latest tagged release, or the default branch), and scanned with the SkillSpector release pinned
in tooling/skillspector. A scan passes only if it ran to completion and found nothing at HIGH or
above, apart from what the skill's `accepted` table records for its pinned revision. If any skill
fails to fetch or scan, or any destination is a symlink, nothing is installed. Otherwise every
changed copy in each host's user skill directory is swapped in together: the old copies are moved
aside under a swap record first and put back if any step fails, and a run interrupted mid-swap is
rolled back by the next run before it fetches anything. Re-run it to pick up upstream changes
(for a pinned skill, after raising its `pin`); do not use `gh skill update`, which skips the scan.
`--scan-only` fetches and scans without installing; `--llm` adds the scan with SkillSpector's LLM
analysis, which needs a provider configured in the environment. Exits non-zero on any failure.
"""

from __future__ import annotations

import argparse
import filecmp
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

CHECKOUT = Path(__file__).resolve().parents[1]
MANIFEST = CHECKOUT / "recommended-skills" / "skills.toml"
SCANNER = CHECKOUT / "tooling" / "skillspector"
SKILL_DIRS = {
    "claude-code": Path(".claude/skills"),
    "codex": Path(".codex/skills"),
}
STATE_DIR = Path(".local/state/agent-toolbox/recommended-skills")
COMPLETE = ("complete", "complete_with_caveats")


def fetch(skill: dict, workdir: Path) -> Path | None:
    command = ["gh", "skill", "install", skill["repository"], skill["name"], "--dir", str(workdir)]
    if "pin" in skill:
        command += ["--pin", skill["pin"]]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"  {result.stderr.strip()}", file=sys.stderr)
        return None
    fetched = workdir / skill["name"]
    return fetched if (fetched / "SKILL.md").is_file() else None


def run_scanner(skill_dir: Path, report: Path, llm: bool) -> dict | None:
    command = ["uv", "run", "--quiet", "--project", str(SCANNER), "--locked", "skillspector", "scan"]
    command += ["--format", "json", "--output", str(report), *([] if llm else ["--no-llm"]), str(skill_dir)]
    subprocess.run(command, capture_output=True, text=True)
    try:
        return json.loads(report.read_text())
    except (OSError, ValueError):
        return None


def scan_ran(result: dict | None, llm: bool) -> bool:
    """Whether the scan itself ran, and with `llm` whether the LLM analysis made calls that all succeeded."""
    if result is None or not result.get("execution_successful"):
        return False
    metadata = result.get("metadata") or {}
    return not llm or (
        bool(metadata.get("llm_available"))
        and metadata.get("llm_calls_attempted", 0) > 0
        and metadata.get("llm_calls_succeeded") == metadata.get("llm_calls_attempted")
        and not metadata.get("llm_degraded")
    )


def accepted_for(skill: dict) -> dict:
    accepted = skill.get("accepted") or {}
    return accepted if accepted.get("reviewed") == skill.get("pin") else {}


def frontmatter_length(fetched: Path) -> int:
    """Lines up to the end of SKILL.md's frontmatter, which `gh skill install` rewrites differently by gh version."""
    lines = (fetched / "SKILL.md").read_text().splitlines()
    return lines.index("---", 1) + 1 if lines[:1] == ["---"] and "---" in lines[1:] else 0


def body_line(file: str | None, line: int | None, offset: int) -> int | None:
    """A SKILL.md line counted from the end of the frontmatter; every line inside the frontmatter is 0."""
    return max(line - offset, 0) if file == "SKILL.md" and line is not None else line


def finding_key(issue: dict, offset: int = 0) -> tuple:
    location = issue.get("location") or {}
    file = location.get("file")
    return (issue.get("id"), issue.get("pattern"), file, body_line(file, location.get("start_line"), offset))


def uninspected_key(exception: dict, offset: int = 0) -> tuple:
    diagnostic = exception.get("parser_diagnostic") or {}
    start = exception.get("start_line") if exception.get("start_line") is not None else diagnostic.get("start_line")
    end = exception.get("end_line") if exception.get("end_line") is not None else diagnostic.get("end_line")
    path = exception.get("path")
    return (exception.get("reason_code"), path, body_line(path, start, offset), body_line(path, end, offset))


def blockers(result: dict | None, skill: dict, llm: bool, offset: int = 0) -> list[str]:
    """Why a scan result does not pass; empty when it does."""
    if result is None:
        return ["SkillSpector did not produce a report"]
    if llm and result.get("execution_successful") and not scan_ran(result, True):
        return ["the LLM analysis did not run"]
    accepted = accepted_for(skill)
    known_findings = {(f["id"], f["pattern"], f["file"], f["line"]) for f in accepted.get("findings", [])}
    known_uninspected = {
        (u["reason"], u["file"], u["start_line"], u["end_line"]) for u in accepted.get("uninspected", [])
    }
    reasons = []
    completeness = result.get("analysis_completeness") or {}
    if not result.get("execution_successful") or completeness.get("status") not in (*COMPLETE, "partial"):
        reasons.append(f"the scan did not finish ({completeness.get('status')})")
    elif completeness.get("status") == "partial":
        exceptions = [e for e in completeness.get("ledger_exceptions", []) if e.get("outcome") != "complete"]
        unknown = [key for e in exceptions if (key := uninspected_key(e, offset)) not in known_uninspected]
        reasons += [f"not fully inspected: {key}" for key in unknown]
        if not exceptions:
            reasons.append("the scan is partial without naming what it skipped")
    reasons += [
        f"{issue.get('severity')} {finding_key(issue, offset)}"
        for issue in result.get("issues", [])
        if issue.get("severity") in ("HIGH", "CRITICAL") and finding_key(issue, offset) not in known_findings
    ]
    return reasons


def vet(skill: dict, fetched: Path, workdir: Path, llm: bool) -> list[str]:
    offset = frontmatter_length(fetched)
    reasons = blockers(run_scanner(fetched, workdir / "report.json", False), skill, False, offset)
    if llm:
        llm_result = run_scanner(fetched, workdir / "report-llm.json", True)
        reasons += [f"LLM: {r}" for r in blockers(llm_result, skill, True, offset)]
    return reasons


def same_tree(left: Path, right: Path) -> bool:
    comparison = filecmp.dircmp(left, right, ignore=[])
    if comparison.left_only or comparison.right_only or comparison.funny_files:
        return False
    _, mismatch, errors = filecmp.cmpfiles(left, right, comparison.common_files, shallow=False)
    return not mismatch and not errors and all(same_tree(left / d, right / d) for d in comparison.common_dirs)


def remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        shutil.rmtree(path)


def roll_back(state: Path) -> bool:
    """Undo a swap that did not finish, from its record; False when there was none."""
    record = state / "swap.json"
    if not record.exists():
        return False
    for entry in reversed(json.loads(record.read_text())):
        destination, backup = Path(entry["destination"]), Path(entry["backup"])
        if backup.exists():
            remove(destination)
            os.rename(backup, destination)
        elif not entry["existed"]:
            remove(destination)
    record.unlink()
    shutil.rmtree(state / "backup", ignore_errors=True)
    return True


def swap(placements: list[tuple[Path, Path]], state: Path) -> None:
    backups = state / "backup"
    shutil.rmtree(backups, ignore_errors=True)
    backups.mkdir(parents=True)
    entries = [
        {"destination": str(destination), "backup": str(backups / str(index)), "existed": destination.exists()}
        for index, (_, destination) in enumerate(placements)
    ]
    pending = state / "swap.json.tmp"
    pending.write_text(json.dumps(entries))
    os.replace(pending, state / "swap.json")
    try:
        for (source, destination), entry in zip(placements, entries, strict=True):
            if entry["existed"]:
                os.rename(destination, entry["backup"])
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source, destination)
    except BaseException:
        roll_back(state)
        raise
    (state / "swap.json").unlink()
    shutil.rmtree(backups, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--agent",
        action="append",
        choices=sorted(SKILL_DIRS),
        help="host to install for; repeat for several (default: all)",
    )
    parser.add_argument("--scan-only", action="store_true", help="fetch and scan every skill without installing")
    parser.add_argument("--llm", action="store_true", help="also run SkillSpector's LLM analysis on every skill")
    args = parser.parse_args(argv)
    for tool, url in (("gh", "https://cli.github.com/"), ("uv", "https://docs.astral.sh/uv/")):
        if shutil.which(tool) is None:
            print(f"{tool} is required: {url}", file=sys.stderr)
            return 1

    home = Path.home()
    state = home / STATE_DIR
    if not args.scan_only and roll_back(state):
        print(f"rolled back an interrupted install from {state / 'swap.json'}")

    skills = tomllib.loads(MANIFEST.read_text())["skill"]
    failures = []
    with tempfile.TemporaryDirectory() as workdir:
        vetted = {}
        for skill in skills:
            name = skill["name"]
            skill_workdir = Path(workdir) / name
            fetched = fetch(skill, skill_workdir / "skills")
            if fetched is None:
                print(f"failed {name}: could not fetch it from {skill['repository']}", file=sys.stderr)
                failures.append(name)
                continue
            reasons = vet(skill, fetched, skill_workdir, args.llm)
            if reasons:
                print(f"blocked {name}: " + "; ".join(reasons), file=sys.stderr)
                failures.append(name)
                continue
            print(f"passed {name}")
            vetted[name] = fetched
        if failures:
            print("failed: " + ", ".join(failures) + "; nothing was installed", file=sys.stderr)
            return 1
        if args.scan_only:
            return 0

        placements = []
        for agent in args.agent or sorted(SKILL_DIRS):
            for name, fetched in vetted.items():
                destination = home / SKILL_DIRS[agent] / name
                if destination.is_symlink():
                    failures.append(f"{agent}: {name}")
                    print(f"failed {agent}: {destination} is a symlink; remove it to let this script manage the skill",
                          file=sys.stderr)
                elif destination.is_dir() and same_tree(fetched, destination):
                    print(f"up to date {agent}: {name}")
                else:
                    placements.append((fetched, destination))
        if failures:
            print("failed: " + ", ".join(failures) + "; nothing was installed", file=sys.stderr)
            return 1
        state.mkdir(parents=True, exist_ok=True)
        swap(placements, state)
        for _, destination in placements:
            print(f"installed {destination}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
