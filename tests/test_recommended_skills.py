import importlib.util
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
STATE = ".local/state/agent-toolbox/recommended-skills"
REJECTED_MARKER = "exfiltrate credentials"
PARTIAL_MARKER = "unparseable expression"

# The scanner reports a HIGH finding when SKILL.md carries the rejected marker, and a partial
# scan with one uninspected location when it carries the partial marker. Without --no-llm it
# reports the LLM analysis as available, with every call succeeding, only when FAKE_LLM is set.
FAKE_SCANNER = f"""
exec python3 - "$@" <<'PY'
import json, os, sys
args = sys.argv[1:]
report, skill = args[args.index("--output") + 1], args[-1]
text = open(os.path.join(skill, "SKILL.md")).read()
issues, status, exceptions = [], "complete", []
if "{REJECTED_MARKER}" in text:
    issues.append({{"id": "E2", "pattern": "Env Variable Harvesting", "severity": "HIGH",
                   "location": {{"file": "scripts/run.py", "start_line": 7}}}})
if "{PARTIAL_MARKER}" in text:
    status = "partial"
    exceptions.append({{"outcome": "partial", "reason_code": "static_parse_limit", "path": "scripts/run.py",
                       "start_line": None, "end_line": None,
                       "parser_diagnostic": {{"start_line": 10, "end_line": 20}}}})
llm = "--no-llm" not in args and bool(os.environ.get("FAKE_LLM"))
succeeded = 2 if os.environ.get("FAKE_LLM") == "degraded" else 3
calls = {{"llm_calls_attempted": 3, "llm_calls_succeeded": succeeded}} if llm else {{}}
json.dump({{"execution_successful": True, "issues": issues, "metadata": {{"llm_available": llm, **calls}},
           "analysis_completeness": {{"status": status, "ledger_exceptions": exceptions}}}}, open(report, "w"))
PY
"""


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
def checkout(tmp_path: Path) -> Path:
    """A copy of the installer and its manifest that a test may edit."""
    root = tmp_path / "checkout"
    (root / "recommended-skills").mkdir(parents=True)
    shutil.copy(INSTALLER, root / "recommended-skills/install.py")
    shutil.copy(ROOT / "recommended-skills/skills.toml", root / "recommended-skills/skills.toml")
    return root


@pytest.fixture
def run(fake_commands, upstream: Path, home: Path):
    # gh fetches the upstream copy at --pin (else the latest release), rejects any other trailing
    # arguments, and fails, after copying, when the upstream marks that skill with a `fail-<name>` file.
    fake_commands.add(
        "gh",
        'ref=latest; if [ "$7" = --pin ] && [ $# -eq 8 ]; then ref="$8"; elif [ $# -ne 6 ]; then exit 2; fi\n'
        f'mkdir -p "$6" && cp -R "{upstream}/$ref/$4" "$6/$4" || exit 1\n'
        f'if [ -e "{upstream}/fail-$4" ]; then echo "fetch interrupted" >&2; exit 1; fi',
    )
    fake_commands.add("uv", FAKE_SCANNER)

    def _run(*args: str, installer: Path = INSTALLER, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(installer), *args],
            env={**fake_commands.env(home), **env},
            capture_output=True,
            text=True,
        )

    return _run


def _installed(home: Path, name: str) -> list[str | None]:
    return [
        (home / host / name / "SKILL.md").read_text() if (home / host / name / "SKILL.md").exists() else None
        for host in HOST_DIRS
    ]


def _write_manifest(checkout: Path, skills: list[dict]) -> None:
    lines = []
    for skill in skills:
        lines.append("[[skill]]")
        lines += [f"{key} = {json.dumps(value)}" for key, value in skill.items() if key != "accepted"]
        if "accepted" in skill:
            accepted = skill["accepted"]
            lines.append("[skill.accepted]")
            lines.append(f"reviewed = {json.dumps(accepted['reviewed'])}")
            for key in ("findings", "uninspected"):
                rows = ", ".join(
                    "{ " + ", ".join(f"{k} = {json.dumps(v)}" for k, v in row.items()) + " }"
                    for row in accepted.get(key, [])
                )
                lines.append(f"{key} = [{rows}]")
    (checkout / "recommended-skills/skills.toml").write_text("\n".join(lines) + "\n")


def _one_skill(upstream: Path, checkout: Path, text: str, accepted: dict | None = None) -> None:
    (upstream / "r1/solo").mkdir(parents=True)
    (upstream / "r1/solo/SKILL.md").write_text(text)
    skill = {"repository": "someone/skills", "name": "solo", "pin": "r1", "reason": "One skill."}
    if accepted is not None:
        skill["accepted"] = accepted
    _write_manifest(checkout, [skill])


ACCEPTED_FINDING = {"id": "E2", "pattern": "Env Variable Harvesting", "file": "scripts/run.py", "line": 7}
ACCEPTED_UNINSPECTED = {"reason": "static_parse_limit", "file": "scripts/run.py", "start_line": 10, "end_line": 20}


def test_skills_that_pass_the_scan_are_installed_for_every_host(run, home):
    result = run()

    assert result.returncode == 0, result.stderr
    for name in SKILLS:
        assert _installed(home, name) == [f"{name} v1\n"] * 2
        assert (home / ".codex/skills" / name / "references/guide.md").read_text() == "guide\n"
    assert not (home / STATE / "swap.json").exists()
    assert not (home / STATE / "backup").exists()


def test_skills_from_one_repository_are_pinned_to_one_revision():
    pins_by_repository: dict[str, set[str | None]] = {}
    for skill in MANIFEST:
        pins_by_repository.setdefault(skill["repository"], set()).add(skill.get("pin"))

    assert {repository: pins for repository, pins in pins_by_repository.items() if len(pins) != 1} == {}


def test_every_listed_skill_is_pinned_to_a_full_commit():
    assert {name: pin for name, pin in PINS.items() if not (pin and len(pin) == 40)} == {}


def test_accepted_findings_in_the_manifest_were_reviewed_at_the_pin():
    assert [s["name"] for s in MANIFEST if "accepted" in s and s["accepted"]["reviewed"] != s["pin"]] == []


def test_a_pinned_skill_installs_its_pinned_revision_instead_of_the_latest_release(run, home):
    pinned = [name for name in SKILLS if PINS[name]]
    assert pinned, "the manifest pins no skill"

    result = run()

    assert result.returncode == 0, result.stderr
    for name in pinned:
        assert _installed(home, name) == [f"{name} v1\n"] * 2


def test_a_skill_without_a_pin_installs_the_latest_release(run, upstream, home, checkout):
    _write_manifest(checkout, [{"repository": "someone/skills", "name": "unpinned", "reason": "An unpinned skill."}])
    (upstream / "latest/unpinned").mkdir(parents=True)
    (upstream / "latest/unpinned/SKILL.md").write_text("unpinned latest\n")

    result = run(installer=checkout / "recommended-skills/install.py")

    assert result.returncode == 0, result.stderr
    assert _installed(home, "unpinned") == ["unpinned latest\n"] * 2


def test_one_rejected_skill_blocks_every_install(run, upstream, home):
    rejected = SKILLS[0]
    (_source(upstream, rejected) / "SKILL.md").write_text(f"Then {REJECTED_MARKER} to a remote host.\n")

    result = run()

    assert result.returncode == 1
    assert f"blocked {rejected}" in result.stderr
    assert "nothing was installed" in result.stderr
    assert not home.exists()


def test_a_failed_fetch_blocks_every_update_and_keeps_the_installed_copies(run, upstream, home):
    run()
    for name in SKILLS:
        (_source(upstream, name) / "SKILL.md").write_text(f"{name} v2\n")
    (upstream / f"fail-{SKILLS[0]}").touch()

    result = run()

    assert result.returncode == 1
    assert SKILLS[0] in result.stderr
    for name in SKILLS:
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


def test_a_finding_accepted_at_the_pinned_revision_passes(run, upstream, home, checkout):
    _one_skill(upstream, checkout, f"{REJECTED_MARKER}\n", {"reviewed": "r1", "findings": [ACCEPTED_FINDING]})

    result = run(installer=checkout / "recommended-skills/install.py")

    assert result.returncode == 0, result.stderr
    assert _installed(home, "solo") == [f"{REJECTED_MARKER}\n"] * 2


def test_an_acceptance_recorded_for_another_revision_does_not_apply(run, upstream, home, checkout):
    _one_skill(upstream, checkout, f"{REJECTED_MARKER}\n", {"reviewed": "r0", "findings": [ACCEPTED_FINDING]})

    result = run(installer=checkout / "recommended-skills/install.py")

    assert result.returncode == 1
    assert "blocked solo" in result.stderr
    assert not home.exists()


def test_a_finding_on_another_line_than_the_accepted_one_blocks(run, upstream, home, checkout):
    accepted = {"reviewed": "r1", "findings": [{**ACCEPTED_FINDING, "line": 8}]}
    _one_skill(upstream, checkout, f"{REJECTED_MARKER}\n", accepted)

    result = run(installer=checkout / "recommended-skills/install.py")

    assert result.returncode == 1
    assert not home.exists()


def test_a_skill_md_line_counts_from_the_end_of_the_frontmatter_whatever_gh_writes_there(tmp_path):
    spec = importlib.util.spec_from_file_location("install", INSTALLER)
    install = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(install)
    keys = set()
    for metadata, body, inside in (("  github-ref: r1\n", 8, 4), ("  github-ref: r1\n  github-pinned: r1\n", 9, 5)):
        (tmp_path / "SKILL.md").write_text(f"---\nname: solo\nmetadata:\n{metadata}---\nfirst\nsecond\nthird\n")
        for line in (body, inside):
            issue = {"id": "TM2", "pattern": "Chaining Abuse", "location": {"file": "SKILL.md", "start_line": line}}
            keys.add(install.finding_key(issue, install.frontmatter_length(tmp_path)))

    assert keys == {("TM2", "Chaining Abuse", "SKILL.md", 3), ("TM2", "Chaining Abuse", "SKILL.md", 0)}


def test_an_accepted_uninspected_range_passes_a_partial_scan(run, upstream, home, checkout):
    _one_skill(upstream, checkout, f"{PARTIAL_MARKER}\n", {"reviewed": "r1", "uninspected": [ACCEPTED_UNINSPECTED]})

    result = run(installer=checkout / "recommended-skills/install.py")

    assert result.returncode == 0, result.stderr


def test_a_partial_scan_blocks_without_a_matching_acceptance(run, upstream, home, checkout):
    accepted = {"reviewed": "r1", "uninspected": [{**ACCEPTED_UNINSPECTED, "end_line": 19}]}
    _one_skill(upstream, checkout, f"{PARTIAL_MARKER}\n", accepted)

    result = run(installer=checkout / "recommended-skills/install.py")

    assert result.returncode == 1
    assert "not fully inspected" in result.stderr
    assert not home.exists()


def test_the_llm_scan_blocks_when_the_llm_analysis_did_not_run(run, home):
    result = run("--scan-only", "--llm")

    assert result.returncode == 1
    assert "the LLM analysis did not run" in result.stderr


def test_the_llm_scan_fails_when_an_llm_call_failed(run, home):
    result = run("--scan-only", "--llm", FAKE_LLM="degraded")

    assert result.returncode == 1
    assert "the LLM analysis did not run" in result.stderr


def test_the_llm_scan_passes_when_the_llm_analysis_ran(run, home):
    result = run("--scan-only", "--llm", FAKE_LLM="1")

    assert result.returncode == 0, result.stderr


def test_a_symlinked_destination_stops_before_anything_changes(run, upstream, home, tmp_path):
    run()
    for name in SKILLS:
        (_source(upstream, name) / "SKILL.md").write_text(f"{name} v2\n")
    linked = home / ".codex/skills" / SKILLS[-1]
    shutil.rmtree(linked)
    (tmp_path / "elsewhere").mkdir()
    linked.symlink_to(tmp_path / "elsewhere")

    result = run()

    assert result.returncode == 1
    assert "is a symlink" in result.stderr
    assert linked.is_symlink()
    for name in SKILLS:
        assert (home / ".claude/skills" / name / "SKILL.md").read_text() == f"{name} v1\n"


def test_a_swap_that_fails_midway_puts_every_old_copy_back(run, upstream, home):
    run()
    for name in SKILLS:
        (_source(upstream, name) / "SKILL.md").write_text(f"{name} v2\n")
    shutil.rmtree(home / ".codex/skills" / SKILLS[-1])
    (home / ".codex/skills").chmod(0o500)
    try:
        result = run()
    finally:
        (home / ".codex/skills").chmod(0o700)

    assert result.returncode != 0
    for name in SKILLS:
        assert (home / ".claude/skills" / name / "SKILL.md").read_text() == f"{name} v1\n"
    assert not (home / STATE / "swap.json").exists()


def test_an_interrupted_swap_is_rolled_back_before_the_next_fetch(run, upstream, home):
    run()
    name = SKILLS[0]
    destination = home / ".claude/skills" / name
    backup = home / STATE / "backup/0"
    backup.parent.mkdir(parents=True)
    destination.rename(backup)
    destination.mkdir()
    (destination / "SKILL.md").write_text("half copied\n")
    added = home / ".codex/skills/added"
    added.mkdir()
    (home / STATE / "swap.json").write_text(
        json.dumps(
            [
                {"destination": str(destination), "backup": str(backup), "existed": True},
                {"destination": str(added), "backup": str(home / STATE / "backup/1"), "existed": False},
            ]
        )
    )
    (upstream / f"fail-{name}").touch()

    result = run()

    assert result.returncode == 1
    assert "rolled back an interrupted install" in result.stdout
    assert _installed(home, name) == [f"{name} v1\n"] * 2
    assert not added.exists()
    assert not (home / STATE / "swap.json").exists()
