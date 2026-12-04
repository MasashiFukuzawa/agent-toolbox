"""Compare two revisions of a third-party upstream and report what a bump would change.

Shared by the bump job (bump.py) and CI. The pieces are a local git cache of each upstream,
the plugin version at a revision, the changes that take effect when an agent starts (anything
other than Markdown inside a skill folder, a manifest's `version`, or a skill's
`description`), the changes a person should look at before approving a plugin bump, and a
SkillSpector report of the plugin skills whose content changed.

`report --base REV` compares every third-party entry in the Claude Code marketplace with the
same entry at REV, scans the skills that changed (both revisions, or only the new one for an
entry REV does not list), and prints a Markdown report, also appended to
$GITHUB_STEP_SUMMARY. The report never blocks on what the scan found; it exits non-zero only
when a scan did not run.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import install  # noqa: E402

CHECKOUT = install.CHECKOUT
MARKETPLACE = CHECKOUT / ".claude-plugin" / "marketplace.json"
CACHE_DIR = Path(".cache/agent-toolbox/upstream")
MANIFEST_DIRS = (".claude-plugin", ".codex-plugin", ".grok-plugin")
LOCKFILES = ("package.json", "bun.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock")


def git(*args: str, repo: Path | None = None, check: bool = True) -> str:
    command = ["git", *(["-C", str(repo)] if repo else []), *args]
    result = subprocess.run(command, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise RuntimeError(f"{' '.join(command)}: {result.stderr.strip()}")
    return result.stdout if result.returncode == 0 else ""


def mirror(url: str, cache: Path) -> Path:
    """A bare clone of `url` under `cache`, with every branch fetched up to date."""
    repo = cache / (url.rstrip("/").removesuffix(".git").split("://")[-1].replace("/", "_") + ".git")
    if not repo.exists():
        repo.parent.mkdir(parents=True, exist_ok=True)
        git("clone", "--quiet", "--bare", url, str(repo))
    git("fetch", "--quiet", "--prune", url, "+refs/heads/*:refs/heads/*", repo=repo)
    return repo


def default_head(repo: Path) -> str:
    return git("rev-parse", "HEAD", repo=repo).strip()


def show(repo: Path, rev: str, path: str) -> str | None:
    result = subprocess.run(["git", "-C", str(repo), "show", f"{rev}:{path}"], capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else None


def plugin_version(repo: Path, rev: str, scope: str) -> tuple[int, ...] | None:
    """The Claude Code manifest's version at `rev`, or None when it is missing or not numeric."""
    text = show(repo, rev, f"{scope}/.claude-plugin/plugin.json")
    try:
        return tuple(int(part) for part in json.loads(text or "")["version"].split("."))
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def changed_paths(repo: Path, old: str, new: str, scopes: list[str]) -> list[str]:
    output = git("diff", "--name-only", "--no-renames", old, new, "--", *scopes, repo=repo)
    return [line for line in output.splitlines() if line]


def skill_dirs(repo: Path, rev: str, root: str) -> dict[str, str]:
    """Skill name to its folder, for every SKILL.md under `root` at `rev`."""
    output = git("ls-tree", "-r", "--name-only", rev, "--", root or ".", repo=repo)
    found: dict[str, str] = {}
    for path in output.splitlines():
        if path.endswith("/SKILL.md"):
            folder = path.removesuffix("/SKILL.md")
            found.setdefault(folder.rsplit("/", 1)[-1], folder)
    return found


def frontmatter_without_description(text: str | None) -> list[str] | None:
    """The frontmatter's top-level entries other than `description`, or None without frontmatter."""
    if text is None or not text.startswith("---\n"):
        return None
    end = text.find("\n---", 4)
    if end < 0:
        return None
    entries: list[str] = []
    skipping = False
    for line in text[4:end].splitlines():
        if line and not line[0].isspace():
            skipping = line.startswith("description:")
            if not skipping:
                entries.append(line)
        elif not skipping:
            entries.append(line)
    return entries


def manifest_without_version(text: str | None) -> object:
    try:
        data = json.loads(text or "")
    except ValueError:
        return None
    if isinstance(data, dict):
        data.pop("version", None)
    return data


def is_manifest(path: str) -> bool:
    parts = path.split("/")
    return len(parts) >= 2 and parts[-1] == "plugin.json" and parts[-2] in MANIFEST_DIRS


def manifest_changes_more_than_version(repo: Path, old: str, new: str, path: str) -> bool:
    before, after = manifest_without_version(show(repo, old, path)), manifest_without_version(show(repo, new, path))
    return before is None or before != after


def startup_effects(repo: Path, old: str, new: str, scopes: list[str], folders: list[str]) -> list[str]:
    """Changed files under `scopes` that can change what an agent loads or runs; empty when none."""
    effects = []
    for path in changed_paths(repo, old, new, scopes):
        in_skill = any(path.startswith(f"{folder}/") for folder in folders)
        if is_manifest(path):
            if manifest_changes_more_than_version(repo, old, new, path):
                effects.append(f"{path} changes more than its version")
        elif in_skill and path.endswith("/SKILL.md"):
            before = frontmatter_without_description(show(repo, old, path))
            after = frontmatter_without_description(show(repo, new, path))
            if before is None or before != after:
                effects.append(f"{path} changes its frontmatter beyond the description")
        elif not (in_skill and path.endswith(".md")):
            effects.append(f"{path} changed")
    return effects


def referenced_paths(repo: Path, rev: str, scope: str) -> set[str]:
    """Files and folders the plugin's manifests point to (hooks, MCP servers, and the like)."""
    found = set()
    for folder in MANIFEST_DIRS:
        try:
            data = json.loads(show(repo, rev, f"{scope}/{folder}/plugin.json") or "")
        except ValueError:
            continue
        stack = [data]
        while stack:
            value = stack.pop()
            if isinstance(value, dict):
                stack += list(value.values())
            elif isinstance(value, list):
                stack += value
            elif isinstance(value, str) and value.startswith("./") and not value.startswith("./skills"):
                found.add(f"{scope}/{value.removeprefix('./').rstrip('/')}")
    return found


def attention_items(repo: Path, old: str | None, new: str, scope: str) -> list[str]:
    """What a person should read before approving a bump of the plugin at `scope`."""
    new_names = set(skill_dirs(repo, new, f"{scope}/skills"))
    if old is None:
        return [f"first listing: {len(new_names)} skills, hooks and manifests are all new"]
    items = []
    old_names = set(skill_dirs(repo, old, f"{scope}/skills"))
    if new_names - old_names:
        items.append("skills added: " + ", ".join(sorted(new_names - old_names)))
    if old_names - new_names:
        items.append("skills removed: " + ", ".join(sorted(old_names - new_names)))
    referenced = referenced_paths(repo, old, scope) | referenced_paths(repo, new, scope)
    for path in changed_paths(repo, old, new, [scope]):
        if path.startswith(f"{scope}/hooks/"):
            items.append(f"hook file changed: {path}")
        elif is_manifest(path):
            if manifest_changes_more_than_version(repo, old, new, path):
                items.append(f"manifest changes more than its version: {path}")
        elif any(path == ref or path.startswith(f"{ref}/") for ref in referenced):
            items.append(f"file a manifest points to changed: {path}")
        elif path.rsplit("/", 1)[-1] in LOCKFILES:
            items.append(f"dependency file changed: {path}")
    return items


def scan_at(repo: Path, rev: str, folder: str, workdir: Path, llm: bool) -> dict | None:
    """SkillSpector's report for `folder` exactly as it is at `rev`."""
    archive = subprocess.run(["git", "-C", str(repo), "archive", rev, folder], capture_output=True)
    if archive.returncode != 0:
        return None
    target = workdir / rev
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(target, filter="data")
    return install.run_scanner(target / folder, workdir / f"{rev}.json", llm)


def high_findings(result: dict) -> Counter:
    return Counter(
        (issue.get("id"), issue.get("pattern"), (issue.get("location") or {}).get("file"))
        for issue in result.get("issues", [])
        if issue.get("severity") in ("HIGH", "CRITICAL")
    )


def finished(result: dict) -> bool:
    status = (result.get("analysis_completeness") or {}).get("status")
    return bool(result.get("execution_successful")) and status in install.COMPLETE


def plugin_report(repo: Path, old: str | None, new: str, scope: str, llm: bool) -> tuple[list[str], bool]:
    """Markdown lines for the plugin at `scope` and whether every scan ran."""
    new_dirs = skill_dirs(repo, new, f"{scope}/skills")
    old_dirs = skill_dirs(repo, old, f"{scope}/skills") if old else {}
    if old:
        paths = changed_paths(repo, old, new, [f"{scope}/skills"])
        changed = sorted({name for name, folder in {**old_dirs, **new_dirs}.items()
                          if any(path.startswith(f"{folder}/") for path in paths)})
    else:
        changed = sorted(new_dirs)
    attention = attention_items(repo, old, new, scope)
    rows, ok = [], True
    mode = "rules and LLM" if llm else "rules"
    with tempfile.TemporaryDirectory() as workdir:
        for name in changed:
            results = {}
            for label, rev, dirs in (("old", old, old_dirs), ("new", new, new_dirs)):
                if rev and name in dirs:
                    for analysis in ([False, True] if llm else [False]):
                        scan_dir = Path(workdir) / f"{name}-{label}-{int(analysis)}"
                        scan_dir.mkdir()
                        result = scan_at(repo, rev, dirs[name], scan_dir, analysis)
                        if result is None or (analysis and not (result.get("metadata") or {}).get("llm_available")):
                            ok = False
                            rows.append(f"- `{name}`: the {label} scan did not run")
                            result = None
                        results[(label, analysis)] = result
            if any(value is None for value in results.values()):
                continue
            added: Counter = Counter()
            for analysis in ([False, True] if llm else [False]):
                before = results.get(("old", analysis))
                after = results.get(("new", analysis))
                if after is None:
                    continue
                added += high_findings(after) - (high_findings(before) if before else Counter())
                if not finished(after) and (before is None or finished(before)):
                    attention.append(f"`{name}` is no longer fully inspected ({'LLM' if analysis else 'rules'})")
            for (rule, pattern, file), count in sorted(added.items(), key=str):
                attention.append(f"`{name}`: new HIGH or above finding {rule} in {file}: {pattern} (x{count})")
            state = "removed" if name not in new_dirs else ("added" if name not in old_dirs else "changed")
            rows.append(f"- `{name}` ({state}): {sum(added.values())} new HIGH or above findings")
    lines = ["**Attention**", *([f"- {item}" for item in attention] or ["- none"]), "",
             f"**Changed skills scanned ({mode})**: {len(changed)}", *(rows or ["- none (0 targets)"])]
    return lines, ok


def external_entries(text: str | None) -> dict[str, dict]:
    try:
        plugins = json.loads(text or "").get("plugins", [])
    except (ValueError, AttributeError):
        return {}
    return {entry["name"]: entry["source"] for entry in plugins if isinstance(entry.get("source"), dict)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    report = sub.add_parser("report", help="report the third-party plugins whose pinned revision changed")
    report.add_argument("--base", required=True, help="revision of this repository to compare with")
    report.add_argument("--llm", action="store_true", help="also run SkillSpector's LLM analysis")
    args = parser.parse_args(argv)

    base = external_entries(show(CHECKOUT, args.base, ".claude-plugin/marketplace.json"))
    head = external_entries(MARKETPLACE.read_text())
    lines, ok = [f"## Third-party plugins compared with {args.base}"], True
    targets = {name: source for name, source in head.items() if base.get(name) != source}
    if not targets:
        lines.append("No third-party plugin changed (0 targets).")
    with tempfile.TemporaryDirectory() as cache:
        for name, source in sorted(targets.items()):
            old_source = base.get(name)
            location = (source["url"], source["path"])
            same_repo = old_source and (old_source.get("url"), old_source.get("path")) == location
            old = old_source["sha"] if same_repo else None
            try:
                repo = mirror(source["url"], Path(cache))
                body, scanned = plugin_report(repo, old, source["sha"], source["path"], args.llm)
            except RuntimeError as error:
                body, scanned = [f"could not compare: {error}"], False
            lines += ["", f"### {name}: {(old or 'not listed')[:12]} -> {source['sha'][:12]}", *body]
            ok = ok and scanned
    text = "\n".join(lines) + "\n"
    print(text)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a") as handle:
            handle.write(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
