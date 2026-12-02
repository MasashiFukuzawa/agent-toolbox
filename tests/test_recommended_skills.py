import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "recommended-skills/install.py"
MANIFEST = tomllib.loads((ROOT / "recommended-skills/skills.toml").read_text())["skill"]
SKILLS = [skill["name"] for skill in MANIFEST]
PINS = {skill["name"]: skill.get("pin") for skill in MANIFEST}
HOST_DIRS = (".claude/skills", ".codex/skills")
REJECTED_MARKER = "exfiltrate credentials"


def _published(upstream: Path, name: str, ref: str | None = None) -> Path:
    """Where the fake upstream keeps `name` at `ref`; without a ref, its latest release."""
    return upstream / (ref or "latest") / name


def _source(upstream: Path, name: str) -> Path:
    """The copy the installer fetches: the manifest's pin, else the latest release."""
    return _published(upstream, name, PINS[name])


@pytest.fixture
def upstream(tmp_path: Path) -> Path:
    """What each skill's upstream repository publishes, at its pin and as its latest release."""
    root = tmp_path / "upstream"
    for name in SKILLS:
        for ref in {None, PINS[name]}:
            source = _published(root, name, ref)
            (source / "references").mkdir(parents=True)
            (source / "SKILL.md").write_text(f"{name} {'v1' if ref == PINS[name] else 'latest'}\n")
            (source / "references/guide.md").write_text("guide\n")
    return root


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "home"


@pytest.fixture
def run(fake_commands, upstream: Path, home: Path):
    # gh fetches the upstream copy at --pin (else the latest release), rejects any other trailing
    # arguments, and fails, after copying,
    # when the upstream marks that skill with a `fail-<name>` file. The scanner rejects any skill
    # whose SKILL.md carries the marker.
    fake_commands.add(
        "gh",
        'ref=latest; if [ "$7" = --pin ] && [ $# -eq 8 ]; then ref="$8"; elif [ $# -ne 6 ]; then exit 2; fi\n'
        f'mkdir -p "$6" && cp -R "{upstream}/$ref/$4" "$6/$4" || exit 1\n'
        f'if [ -e "{upstream}/fail-$4" ]; then echo "fetch interrupted" >&2; exit 1; fi',
    )
    scanner_report = json.dumps({"risk_assessment": {"recommendation": "DO_NOT_INSTALL"}, "issues": []})
    fake_commands.add(
        "uv",
        'for last; do :; done\n'
        'while [ "$1" != --output ]; do shift; done\n'
        f"echo '{scanner_report}' > \"$2\"\n"
        f'if grep -q "{REJECTED_MARKER}" "$last/SKILL.md"; then exit 1; fi',
    )

    def _run(*args: str, installer: Path = INSTALLER) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(installer), *args], env=fake_commands.env(home), capture_output=True, text=True
        )

    return _run


def _installed(home: Path, name: str) -> list[str | None]:
    return [
        (home / host / name / "SKILL.md").read_text() if (home / host / name / "SKILL.md").exists() else None
        for host in HOST_DIRS
    ]


def test_skills_that_pass_the_scan_are_installed_for_every_host(run, home):
    result = run()

    assert result.returncode == 0, result.stderr
    for name in SKILLS:
        assert _installed(home, name) == [f"{name} v1\n"] * 2
        assert (home / ".codex/skills" / name / "references/guide.md").read_text() == "guide\n"


def test_skills_from_one_repository_are_pinned_to_one_revision():
    pins_by_repository: dict[str, set[str | None]] = {}
    for skill in MANIFEST:
        pins_by_repository.setdefault(skill["repository"], set()).add(skill.get("pin"))

    assert {repository: pins for repository, pins in pins_by_repository.items() if len(pins) != 1} == {}


def test_a_pinned_skill_installs_its_pinned_revision_instead_of_the_latest_release(run, home):
    pinned = [name for name in SKILLS if PINS[name]]
    assert pinned, "the manifest pins no skill"

    result = run()

    assert result.returncode == 0, result.stderr
    for name in pinned:
        assert _installed(home, name) == [f"{name} v1\n"] * 2


def test_a_skill_without_a_pin_installs_the_latest_release(run, upstream, home, tmp_path):
    checkout = tmp_path / "checkout"
    (checkout / "recommended-skills").mkdir(parents=True)
    shutil.copy(INSTALLER, checkout / "recommended-skills/install.py")
    (checkout / "recommended-skills/skills.toml").write_text(
        '[[skill]]\nrepository = "someone/skills"\nname = "unpinned"\nreason = "An unpinned skill."\n'
    )
    (upstream / "latest/unpinned").mkdir(parents=True)
    (upstream / "latest/unpinned/SKILL.md").write_text("unpinned latest\n")

    result = run(installer=checkout / "recommended-skills/install.py")

    assert result.returncode == 0, result.stderr
    assert _installed(home, "unpinned") == ["unpinned latest\n"] * 2


def test_a_rejected_skill_is_never_installed_and_the_rest_still_are(run, upstream, home):
    rejected, *others = SKILLS
    (_source(upstream, rejected) / "SKILL.md").write_text(f"Then {REJECTED_MARKER} to a remote host.\n")

    result = run()

    assert result.returncode == 1
    assert rejected in result.stderr
    assert _installed(home, rejected) == [None, None]
    for name in others:
        assert _installed(home, name) == [f"{name} v1\n"] * 2


def test_a_fetch_that_gh_reports_as_failed_keeps_the_installed_copy(run, upstream, home):
    name = SKILLS[0]
    run()
    (_source(upstream, name) / "SKILL.md").write_text(f"{name} partial\n")
    (upstream / f"fail-{name}").touch()

    result = run()

    assert result.returncode == 1
    assert name in result.stderr
    assert _installed(home, name) == [f"{name} v1\n"] * 2


def test_rerunning_picks_up_a_vetted_upstream_change(run, upstream, home):
    name = SKILLS[0]
    run()
    (_source(upstream, name) / "SKILL.md").write_text(f"{name} v2\n")
    (_source(upstream, name) / "references/guide.md").unlink()

    result = run()

    assert result.returncode == 0, result.stderr
    assert _installed(home, name) == [f"{name} v2\n"] * 2
    assert not (home / ".claude/skills" / name / "references/guide.md").exists()


def test_an_upstream_change_that_fails_the_scan_keeps_the_installed_copy(run, upstream, home):
    name = SKILLS[0]
    run()
    (_source(upstream, name) / "SKILL.md").write_text(f"{REJECTED_MARKER}\n")

    result = run()

    assert result.returncode == 1
    assert _installed(home, name) == [f"{name} v1\n"] * 2


def test_scan_only_installs_nothing_but_reports_rejections(run, upstream, home):
    (_source(upstream, SKILLS[0]) / "SKILL.md").write_text(f"{REJECTED_MARKER}\n")

    result = run("--scan-only")

    assert result.returncode == 1
    assert SKILLS[0] in result.stderr
    assert not home.exists()


def test_scan_only_fails_when_gh_reports_a_failed_fetch(run, upstream, home):
    (upstream / f"fail-{SKILLS[0]}").touch()

    result = run("--scan-only")

    assert result.returncode == 1
    assert SKILLS[0] in result.stderr
    assert not home.exists()
