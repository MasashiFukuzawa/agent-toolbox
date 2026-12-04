"""The bump job against local upstreams, a local origin, and a stand-in for `gh` that keeps state."""

import json
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
COMMITTER = ("-c", "user.name=t", "-c", "user.email=test", "-c", "commit.gpgsign=false")

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is required")

# Keeps pull requests, issues, and labels in a JSON file; a pull request's head is read from the origin.
FAKE_GH = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
state_path = os.environ["FAKE_GH_STATE"]
state = json.load(open(state_path))
args = sys.argv[1:]
open(os.environ["FAKE_GH_LOG"], "a").write(" ".join(args) + "\n")
def opt(name, default=None):
    return args[args.index(name) + 1] if name in args else default
def head(branch):
    out = subprocess.run(["git", "ls-remote", os.environ["FAKE_ORIGIN"], f"refs/heads/{branch}"],
                         capture_output=True, text=True).stdout.split()
    return out[0] if out else None
def save():
    json.dump(state, open(state_path, "w"))
def pr(number):
    return next(p for p in state["prs"] if p["number"] == int(number))
if args[0] in state.get("fail", []) or " ".join(args[:2]) in state.get("fail", []):
    sys.exit("refused")
if args[:2] == ["pr", "list"]:
    found = state["prs"]
    if opt("--label"):
        found = [p for p in found if opt("--label") in p["labels"]]
    if opt("--head"):
        found = [p for p in found if p["headRefName"] == opt("--head")]
    wanted = opt("--state", "open").upper()
    found = [p for p in found if wanted == "ALL" or (p["state"] == "OPEN") == (wanted == "OPEN")]
    for p in found:
        p["headRefOid"] = head(p["headRefName"]) or p["headRefOid"]
    print(json.dumps(found))
elif args[:2] == ["pr", "create"]:
    if any(p["headRefName"] == opt("--head") and p["state"] == "OPEN" for p in state["prs"]):
        sys.exit("a pull request for this branch already exists")
    state["prs"].append({"number": len(state["prs"]) + 1, "state": "OPEN", "headRefName": opt("--head"),
                         "headRefOid": head(opt("--head")), "autoMergeRequest": None, "assignees": [],
                         "statusCheckRollup": [], "labels": [opt("--label")], "title": opt("--title"),
                         "body": opt("--body")})
    save()
elif args[:2] == ["pr", "merge"]:
    p = pr(args[2])
    if "--disable-auto" in args:
        p["autoMergeRequest"] = None
    else:
        if head(p["headRefName"]) != opt("--match-head-commit"):
            sys.exit("head moved")
        p["autoMergeRequest"] = {"mergeMethod": "SQUASH", "sha": opt("--match-head-commit")}
    save()
elif args[:2] == ["pr", "edit"]:
    pr(args[2])["assignees"] = [{"login": "owner"}]
    save()
elif args[:2] == ["issue", "list"]:
    print(json.dumps([{"title": i["title"]} for i in state["issues"]]))
elif args[:2] == ["issue", "create"]:
    state["issues"].append({"title": opt("--title"), "body": opt("--body")})
    save()
elif args[:2] == ["label", "create"]:
    pass
else:
    sys.exit(f"unexpected: {args}")
'''

# SkillSpector stand-in: a complete scan with no findings, written where --output points.
FAKE_UV = (
    'while [ $# -gt 0 ]; do if [ "$1" = --output ]; then out="$2"; fi; shift; done\n'
    'printf \'{"execution_successful": true, "analysis_completeness": {"status": "complete"}, '
    '"issues": [], "metadata": {"llm_available": false}}\' > "$out"'
)


def _git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def _commit(repo: Path, files: dict[str, str], message: str = "change") -> str:
    for relative, text in files.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    _git("add", ".", cwd=repo)
    _git(*COMMITTER, "commit", "-qm", message, cwd=repo)
    return _git("rev-parse", "HEAD", cwd=repo)


def _manifest(version: str) -> str:
    return json.dumps({"name": "demo", "version": version, "description": "Demo"})


def _skill(name: str, description: str = "Does a thing.", extra: str = "") -> str:
    return f"---\nname: {name}\ndescription: >-\n  {description}\n{extra}---\n\n# {name}\n"


class World:
    def __init__(self, root: Path, fake_commands) -> None:
        self.root = root
        self.plugin = root / "plugin-upstream"
        self.skills = root / "skills-upstream"
        for repo in (self.plugin, self.skills):
            repo.mkdir()
            _git("init", "-q", "-b", "main", cwd=repo)
        self.plugin_start = _commit(self.plugin, {
            "plugins/demo/.claude-plugin/plugin.json": _manifest("1.0.0"),
            "plugins/demo/hooks/hooks.json": "{}",
            "plugins/demo/skills/alpha/SKILL.md": _skill("alpha"),
        })
        self.skills_start = _commit(self.skills, {
            "skills/a/one/SKILL.md": _skill("one"),
            "skills/b/two/SKILL.md": _skill("two"),
            "skills/b/other/SKILL.md": _skill("other"),
        })
        author = root / "author"
        (author / "recommended-skills").mkdir(parents=True)
        (author / ".claude-plugin").mkdir()
        for script in ("install.py", "upstream.py", "bump.py"):
            shutil.copy(ROOT / "recommended-skills" / script, author / "recommended-skills" / script)
        _git("init", "-q", "-b", "main", cwd=author)
        _commit(author, {
            "recommended-skills/skills.toml": "".join(
                f'[[skill]]\nrepository = "someone/skills"\nname = "{name}"\npin = "{self.skills_start}"\n'
                f'auto_bump = true\nreason = "Test."\n\n'
                for name in ("one", "two")
            ),
            ".claude-plugin/marketplace.json": json.dumps({"name": "toolbox", "plugins": [
                {"name": "demo", "source": {"source": "git-subdir", "url": str(self.plugin),
                                            "path": "plugins/demo", "sha": self.plugin_start}},
            ]}, indent=2) + "\n",
        })
        self.origin = root / "origin.git"
        _git("clone", "-q", "--bare", str(author), str(self.origin), cwd=root)
        self.checkout = self.clone("checkout")
        self.home = root / "home"
        self.home.mkdir()
        self.state = root / "gh-state.json"
        self.state.write_text(json.dumps({"prs": [], "issues": []}))
        self.gh_log = root / "gh.log"
        gh = fake_commands.bin / "gh"
        gh.write_text(FAKE_GH.replace("#!/usr/bin/env python3", f"#!{sys.executable}", 1))
        gh.chmod(0o755)
        fake_commands.add("uv", FAKE_UV)
        self.env = {
            **fake_commands.env(self.home),
            "FAKE_GH_STATE": str(self.state),
            "FAKE_GH_LOG": str(self.gh_log),
            "FAKE_ORIGIN": str(self.origin),
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"url.{self.skills}.insteadOf",
            "GIT_CONFIG_VALUE_0": "https://github.com/someone/skills.git",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "test",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "test",
        }

    def clone(self, name: str) -> Path:
        path = self.root / name
        _git("clone", "-q", str(self.origin), str(path), cwd=self.root)
        return path

    def run(self, checkout: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str((checkout or self.checkout) / "recommended-skills/bump.py")],
            env=self.env, capture_output=True, text=True,
        )

    def gh_state(self) -> dict:
        return json.loads(self.state.read_text())

    def edit_state(self, change) -> None:
        state = self.gh_state()
        change(state)
        self.state.write_text(json.dumps(state))

    def branch_file(self, branch: str, path: str) -> str:
        return _git("show", f"refs/heads/{branch}:{path}", cwd=self.origin)


@pytest.fixture
def world(tmp_path: Path, fake_commands) -> World:
    return World(tmp_path, fake_commands)


def _only_pr(world: World) -> dict:
    prs = world.gh_state()["prs"]
    assert len(prs) == 1, prs
    return prs[0]


def test_nothing_moved_opens_nothing(world):
    result = world.run()
    assert result.returncode == 0, result.stderr
    assert world.gh_state()["prs"] == [] and world.gh_state()["issues"] == []


def test_a_plugin_whose_version_went_up_gets_a_pull_request_for_the_owner(world):
    new = _commit(world.plugin, {"plugins/demo/.claude-plugin/plugin.json": _manifest("1.1.0"),
                                 "plugins/demo/hooks/hooks.json": '{"hooks": {}}'})
    result = world.run()
    assert result.returncode == 0, result.stderr
    pr = _only_pr(world)
    assert pr["headRefName"] == "bump/demo-1.1.0"
    assert pr["assignees"] and pr["autoMergeRequest"] is None
    assert "hook file changed: plugins/demo/hooks/hooks.json" in pr["body"]
    assert new in json.loads(world.branch_file("bump/demo-1.1.0", ".claude-plugin/marketplace.json"))["plugins"][0][
        "source"]["sha"]


def test_a_plugin_commit_without_a_new_version_is_not_bumped(world):
    _commit(world.plugin, {"plugins/demo/skills/alpha/SKILL.md": _skill("alpha", "Changed.")})
    assert world.run().returncode == 0
    assert world.gh_state()["prs"] == []


def test_a_lower_plugin_version_opens_an_issue_instead(world):
    _commit(world.plugin, {"plugins/demo/.claude-plugin/plugin.json": _manifest("0.9.0")})
    assert world.run().returncode == 0
    assert world.gh_state()["prs"] == []
    assert [issue["title"] for issue in world.gh_state()["issues"]][0].startswith("Upstream demo version did not go up")


def test_skills_with_only_markdown_changes_queue_auto_merge_at_the_pushed_head(world):
    new = _commit(world.skills, {"skills/a/one/SKILL.md": _skill("one", "A new description.") + "More body.\n",
                                 "skills/b/two/guide.md": "guide\n"})
    result = world.run()
    assert result.returncode == 0, result.stderr
    pr = _only_pr(world)
    branch = f"bump/someone-skills-{new[:12]}"
    head = _git("rev-parse", f"refs/heads/{branch}", cwd=world.origin)
    assert pr["autoMergeRequest"] == {"mergeMethod": "SQUASH", "sha": head}
    assert world.branch_file(branch, "recommended-skills/skills.toml").count(f'pin = "{new}"') == 2


@pytest.mark.parametrize("change", [
    {"skills/a/one/SKILL.md": _skill("one", extra="allowed-tools: Bash\n")},
    {"skills/b/two/run.sh": "echo hi\n"},
])
def test_skills_with_a_change_that_takes_effect_at_startup_go_to_the_owner(world, change):
    _commit(world.skills, change)
    assert world.run().returncode == 0
    pr = _only_pr(world)
    assert pr["assignees"] and pr["autoMergeRequest"] is None


def test_a_skill_that_disappears_upstream_goes_to_the_owner(world):
    (world.skills / "skills/b/two/SKILL.md").unlink()
    _commit(world.skills, {"skills/b/two/README.md": "moved\n"})
    assert world.run().returncode == 0
    assert _only_pr(world)["assignees"]


def test_a_change_outside_the_followed_skills_is_not_bumped(world):
    _commit(world.skills, {"skills/b/other/run.sh": "echo hi\n"})
    assert world.run().returncode == 0
    assert world.gh_state()["prs"] == []


def test_a_run_that_stopped_after_pushing_is_finished_by_the_next(world):
    _commit(world.skills, {"skills/a/one/notes.md": "notes\n"})
    world.edit_state(lambda state: state.update(fail=["pr create"]))
    assert world.run().returncode == 1
    assert world.gh_state()["prs"] == []
    world.edit_state(lambda state: state.update(fail=[]))
    assert world.run().returncode == 0
    assert _only_pr(world)["autoMergeRequest"] is not None


def test_a_second_machine_does_not_open_a_second_pull_request(world):
    _commit(world.skills, {"skills/a/one/notes.md": "notes\n"})
    assert world.run().returncode == 0
    other = world.clone("other-checkout")
    assert world.run(other).returncode == 0
    assert len(world.gh_state()["prs"]) == 1


def test_an_earlier_open_bump_blocks_the_next_until_it_is_resolved(world):
    _commit(world.plugin, {"plugins/demo/.claude-plugin/plugin.json": _manifest("1.1.0")})
    assert world.run().returncode == 0
    _commit(world.plugin, {"plugins/demo/.claude-plugin/plugin.json": _manifest("1.2.0")})
    result = world.run()
    assert "an earlier bump is still open" in result.stdout
    assert [pr["headRefName"] for pr in world.gh_state()["prs"]] == ["bump/demo-1.1.0"]


def test_a_closed_bump_is_not_reopened_for_the_same_revision(world):
    _commit(world.plugin, {"plugins/demo/.claude-plugin/plugin.json": _manifest("1.1.0")})
    assert world.run().returncode == 0
    world.edit_state(lambda state: state["prs"][0].update(state="CLOSED"))
    assert "not reopening" in world.run().stdout
    assert len(world.gh_state()["prs"]) == 1


def test_a_failed_check_cancels_auto_merge_and_assigns_the_owner(world):
    _commit(world.skills, {"skills/a/one/notes.md": "notes\n"})
    assert world.run().returncode == 0
    world.edit_state(lambda state: state["prs"][0].update(statusCheckRollup=[{"conclusion": "FAILURE"}]))
    assert world.run().returncode == 0
    pr = _only_pr(world)
    assert pr["autoMergeRequest"] is None and pr["assignees"]


def test_a_branch_of_the_same_name_with_other_content_is_left_alone(world):
    new = _commit(world.skills, {"skills/a/one/notes.md": "notes\n"})
    branch = f"bump/someone-skills-{new[:12]}"
    stray = world.clone("stray")
    _git("checkout", "-qb", branch, cwd=stray)
    _commit(stray, {"README.md": "unrelated\n"})
    _git("push", "-q", "origin", branch, cwd=stray)
    assert world.run().returncode == 0
    assert world.gh_state()["prs"] == []
    assert world.gh_state()["issues"][0]["title"] == f"Bump branch {branch} has other content"


def test_the_report_lists_what_a_marketplace_change_brings(world):
    _commit(world.plugin, {"plugins/demo/.claude-plugin/plugin.json": _manifest("1.1.0"),
                           "plugins/demo/skills/beta/SKILL.md": _skill("beta")})
    new = _git("rev-parse", "HEAD", cwd=world.plugin)
    marketplace = world.checkout / ".claude-plugin/marketplace.json"
    marketplace.write_text(marketplace.read_text().replace(world.plugin_start, new))
    result = subprocess.run(
        [sys.executable, str(world.checkout / "recommended-skills/upstream.py"), "report", "--base", "HEAD"],
        env=world.env, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "skills added: beta" in result.stdout
    assert "`beta` (added): 0 new HIGH or above findings" in result.stdout


def test_the_report_fails_when_a_scan_does_not_run(world, fake_commands):
    _commit(world.plugin, {"plugins/demo/skills/alpha/SKILL.md": _skill("alpha", "Changed.")})
    new = _git("rev-parse", "HEAD", cwd=world.plugin)
    marketplace = world.checkout / ".claude-plugin/marketplace.json"
    marketplace.write_text(marketplace.read_text().replace(world.plugin_start, new))
    fake_commands.add("uv", "exit 1")
    result = subprocess.run(
        [sys.executable, str(world.checkout / "recommended-skills/upstream.py"), "report", "--base", "HEAD"],
        env=world.env, capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "scan did not run" in result.stdout


@pytest.mark.parametrize("job", ["bump", "reflect"])
def test_each_job_is_installed_and_removed_per_machine(fake_commands, tmp_path, job):
    home = tmp_path / "home"
    fake_commands.add("launchctl")
    command = [sys.executable, str(ROOT / "recommended-skills/schedule.py"), "--job", job, "--scheduler", "launchd"]
    subprocess.run(command, env=fake_commands.env(home), check=True, capture_output=True)
    plist = home / f"Library/LaunchAgents/agent-toolbox.recommended-skills-{job}.plist"
    spec = plistlib.loads(plist.read_bytes())
    script = {"bump": "bump.py", "reflect": "install.py"}[job]
    assert spec["ProgramArguments"][-1].endswith(f"recommended-skills/{script}")
    assert spec["StartInterval"] == 24 * 60 * 60
    assert str(fake_commands.bin) in spec["EnvironmentVariables"]["PATH"]
    subprocess.run([*command, "--uninstall"], env=fake_commands.env(home), check=True, capture_output=True)
    assert not plist.exists()
