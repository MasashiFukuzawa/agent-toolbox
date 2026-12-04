"""Open a pull request when a pinned third-party upstream moves, and merge the safe ones.

Run daily on one machine (schedule.py installs it). It works from `origin/main` of this
checkout and the owner's `gh` login, so the pull requests it opens run the normal CI.

- Each third-party plugin in the Claude Code marketplace is raised only when its
  `plugin.json` version goes up. A lower, missing, or unreadable version opens an issue
  instead. Plugin pull requests are always assigned to the owner to approve.
- The skills in skills.toml marked `auto_bump` are raised, all to the same commit of their
  repository, when any of their folders changes. When every one of them still exists and
  nothing that takes effect at startup changed, the job queues GitHub's auto-merge pinned to
  the head it pushed, which still waits for the required checks. Otherwise the pull request
  is assigned to the owner.
- At most one bump pull request per upstream is open at a time; the next run bumps to the
  latest revision after it is merged or closed. A closed bump is not reopened for the same
  revision. Every run first reviews the open bump pull requests, so a run that stopped
  halfway is finished by the next, and a pull request whose checks failed loses its
  auto-merge and goes to the owner. A branch of the same name with other content is left
  alone and reported in an issue.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import upstream  # noqa: E402
from upstream import git  # noqa: E402

CHECKOUT = upstream.CHECKOUT
MANIFEST_PATH = "recommended-skills/skills.toml"
MARKETPLACE_PATH = ".claude-plugin/marketplace.json"
LABEL = "upstream-bump"
BASE = "main"
FAILED = {"FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR"}


def gh(*args: str, check: bool = True) -> str:
    result = subprocess.run(["gh", *args], cwd=CHECKOUT, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


@dataclass
class Target:
    """One upstream the job follows: a marketplace plugin (`scope`) or a group of skills (`names`)."""

    key: str
    url: str
    current: str
    path: str
    text: str
    scope: str | None = None
    names: list[str] = field(default_factory=list)

    def rewrite(self, new: str) -> str:
        return self.text.replace(self.current, new)


@dataclass
class Plan:
    new: str
    branch: str
    body: Callable[[], list[str]]
    auto_merge: bool


def targets(marketplace: str, manifest: str) -> list[Target]:
    found = [
        Target(slug(name), source["url"], source["sha"], MARKETPLACE_PATH, marketplace, scope=source["path"])
        for name, source in upstream.external_entries(marketplace).items()
    ]
    groups: dict[str, list[dict]] = {}
    for skill in tomllib.loads(manifest).get("skill", []):
        if skill.get("auto_bump"):
            groups.setdefault(skill["repository"], []).append(skill)
    for repository, skills in groups.items():
        pins = {skill["pin"] for skill in skills}
        if len(pins) != 1:
            raise RuntimeError(f"{repository}: auto_bump skills must share one pin")
        found.append(Target(slug(repository), f"https://github.com/{repository}.git", pins.pop(), MANIFEST_PATH,
                            manifest, names=[skill["name"] for skill in skills]))
    return found


def notify(title: str, body: str) -> None:
    """Open an issue for the owner unless one with the same title is open."""
    existing = json.loads(gh("issue", "list", "--state", "open", "--search", f'"{title}" in:title', "--json", "title"))
    if not any(issue["title"] == title for issue in existing):
        gh("issue", "create", "--title", title, "--body", body, "--assignee", "@me")
        print(f"opened an issue: {title}")


def commit_log(repo: Path, old: str, new: str, scopes: list[str]) -> list[str]:
    log = git("log", "--oneline", "--no-decorate", "-n", "50", f"{old}..{new}", "--", *scopes, repo=repo)
    return ["", "**Upstream commits**", *[f"- {line}" for line in log.splitlines()]]


def plan_plugin(target: Target, repo: Path) -> Plan | None:
    new = upstream.default_head(repo)
    old_version = upstream.plugin_version(repo, target.current, target.scope)
    new_version = upstream.plugin_version(repo, new, target.scope)
    if new == target.current or (old_version is not None and new_version == old_version):
        return None
    if old_version is None or new_version is None or new_version < old_version:
        notify(
            f"Upstream {target.key} version did not go up at {new[:12]}",
            f"The pinned revision `{target.current}` has version {old_version} and `{new}` has {new_version}. "
            "The bump job raises the pin only when the version goes up.",
        )
        return None
    version = ".".join(map(str, new_version))

    def body() -> list[str]:
        report, scanned = upstream.plugin_report(repo, target.current, new, target.scope, llm=False)
        note = [] if scanned else ["", "A scan did not run on this machine; CI scans again."]
        return [f"Raise `{target.key}` to {version} (`{new}`).", "", *report, *note,
                *commit_log(repo, target.current, new, [target.scope])]

    return Plan(new, f"bump/{target.key}-{version}", body, auto_merge=False)


def plan_skills(target: Target, repo: Path) -> Plan | None:
    new = upstream.default_head(repo)
    old_dirs, new_dirs = upstream.skill_dirs(repo, target.current, ""), upstream.skill_dirs(repo, new, "")
    folders = sorted({dirs[name] for dirs in (old_dirs, new_dirs) for name in target.names if name in dirs})
    if new == target.current or not upstream.changed_paths(repo, target.current, new, folders):
        return None
    missing = [name for name in target.names if name not in new_dirs]
    effects = upstream.startup_effects(repo, target.current, new, folders, folders)

    def body() -> list[str]:
        return [f"Raise the `{target.key}` skills to `{new}`.", "", "**Skills missing upstream**",
                *([f"- {name}" for name in missing] or ["- none"]), "", "**Changes that take effect at startup**",
                *([f"- {effect}" for effect in effects] or ["- none"]),
                *commit_log(repo, target.current, new, folders)]

    return Plan(new, f"bump/{target.key}-{new[:12]}", body, auto_merge=not missing and not effects)


def push_branch(target: Target, plan: Plan) -> str | None:
    """The head of the bump branch, created if needed; None when it holds anything else."""
    expected = target.rewrite(plan.new)
    remote = git("ls-remote", "origin", f"refs/heads/{plan.branch}", repo=CHECKOUT).split()
    if remote:
        git("fetch", "--quiet", "origin", plan.branch, repo=CHECKOUT)
        changed = git("diff", "--name-only", f"origin/{BASE}...FETCH_HEAD", repo=CHECKOUT).split()
        if changed != [target.path] or upstream.show(CHECKOUT, "FETCH_HEAD", target.path) != expected:
            notify(f"Bump branch {plan.branch} has other content",
                   f"The bump job expected `{plan.branch}` to change only `{target.path}`, to `{plan.new}`, "
                   "and left the branch alone.")
            return None
        return remote[0]
    work = Path(tempfile.mkdtemp(prefix="agent-toolbox-bump-"))
    try:
        git("worktree", "add", "--quiet", "--detach", str(work), f"origin/{BASE}", repo=CHECKOUT)
        (work / target.path).write_text(expected)
        git("-c", "commit.gpgsign=false", "commit", "--quiet", "-am", f"Bump {target.key} to {plan.new[:12]}",
            repo=work)
        git("push", "--quiet", "origin", f"HEAD:refs/heads/{plan.branch}", repo=work)
        return git("rev-parse", "HEAD", repo=work).strip()
    finally:
        git("worktree", "remove", "--force", str(work), repo=CHECKOUT, check=False)
        shutil.rmtree(work, ignore_errors=True)


PR_FIELDS = "number,state,headRefName,headRefOid,autoMergeRequest,assignees,statusCheckRollup"


def hand_to_owner(number: int, reason: str) -> None:
    gh("pr", "merge", str(number), "--disable-auto", check=False)
    gh("pr", "edit", str(number), "--add-assignee", "@me")
    print(f"assigned #{number} to the owner: {reason}")


def review_open(bumps: list[dict]) -> None:
    for pr in bumps:
        states = {(check.get("conclusion") or check.get("state") or "").upper() for check in pr["statusCheckRollup"]}
        if states & FAILED and (pr["autoMergeRequest"] or not pr["assignees"]):
            hand_to_owner(pr["number"], "a check failed")


def bump(target: Target, plan: Plan, bumps: list[dict]) -> None:
    if any(pr["headRefName"].startswith(f"bump/{target.key}-") and pr["headRefName"] != plan.branch for pr in bumps):
        print(f"{target.key}: an earlier bump is still open")
        return
    found = json.loads(gh("pr", "list", "--head", plan.branch, "--state", "all", "--json", PR_FIELDS))
    pr = next((candidate for candidate in found if candidate["state"] == "OPEN"), None)
    if found and pr is None:
        print(f"{target.key}: the bump to {plan.new[:12]} was closed; not reopening it")
        return
    head = push_branch(target, plan)
    if head is None:
        return
    if pr is None:
        gh("label", "create", LABEL, "--description", "Opened by the upstream bump job", check=False)
        gh("pr", "create", "--base", BASE, "--head", plan.branch, "--title", f"Bump {target.key} to {plan.new[:12]}",
           "--body", "\n".join(plan.body()) + "\n", "--label", LABEL)
        pr = json.loads(gh("pr", "list", "--head", plan.branch, "--state", "open", "--json", PR_FIELDS))[0]
    if pr["autoMergeRequest"] or pr["assignees"]:
        return
    if not plan.auto_merge or pr["headRefOid"] != head:
        hand_to_owner(pr["number"], "needs the owner's approval")
        return
    gh("pr", "merge", str(pr["number"]), "--auto", "--squash", "--match-head-commit", head)
    print(f"queued auto-merge for #{pr['number']} at {head[:12]}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.parse_args(argv)
    git("fetch", "--quiet", "origin", BASE, repo=CHECKOUT)
    marketplace = upstream.show(CHECKOUT, f"origin/{BASE}", MARKETPLACE_PATH) or "{}"
    manifest = upstream.show(CHECKOUT, f"origin/{BASE}", MANIFEST_PATH) or ""
    bumps = json.loads(gh("pr", "list", "--label", LABEL, "--state", "open", "--json", PR_FIELDS))
    review_open(bumps)
    cache = Path.home() / upstream.CACHE_DIR
    failures = 0
    for target in targets(marketplace, manifest):
        try:
            repo = upstream.mirror(target.url, cache)
            plan = plan_plugin(target, repo) if target.scope else plan_skills(target, repo)
            if plan is None:
                print(f"{target.key}: nothing to bump")
            else:
                bump(target, plan, bumps)
        except RuntimeError as error:
            failures += 1
            print(f"{target.key}: {error}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
