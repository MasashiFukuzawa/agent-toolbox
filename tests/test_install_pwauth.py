"""install-pwauth.sh accepts every supported playwright-cli help layout and stops on a missing flag."""

import os
import subprocess
from pathlib import Path

SCRIPTS = Path(__file__).parents[1] / "plugins/toolbox/skills/browser-operations/scripts"
USAGE = "Usage: playwright-cli -s=<session> <command> [args] [options]"
OPEN_FLAGS = "--browser\n--headed\n--persistent\n--profile"


def run_installer(tmp_path: Path, *, global_help: str, open_help: str) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    cli = bin_dir / "playwright-cli"
    cli.write_text(
        "#!/bin/sh\n"
        f"if [ \"$1\" = open ]; then cat <<'HELP'\n{open_help}\nHELP\n"
        f"else cat <<'HELP'\n{global_help}\nHELP\nfi\n"
    )
    cli.chmod(0o755)
    return subprocess.run(
        ["bash", str(SCRIPTS / "install-pwauth.sh")],
        env={"HOME": str(tmp_path), "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        check=False,
    )


def installed_wrapper(home: Path) -> Path:
    return home / ".local/bin/pwauth"


def test_installs_when_only_the_global_help_shows_the_session_flag(tmp_path: Path) -> None:
    # playwright-cli 0.1.27: `open --help` lists only the options of `open`.
    result = run_installer(tmp_path, global_help=USAGE, open_help=f"playwright-cli open [url]\n{OPEN_FLAGS}")

    assert result.returncode == 0, result.stderr
    assert installed_wrapper(tmp_path).read_bytes() == (SCRIPTS / "pwauth").read_bytes()
    assert os.access(installed_wrapper(tmp_path), os.X_OK)


def test_stops_without_installing_when_the_session_flag_is_gone(tmp_path: Path) -> None:
    result = run_installer(
        tmp_path, global_help="Usage: playwright-cli <command>\n  sessionstorage-list", open_help=OPEN_FLAGS
    )

    assert result.returncode != 0
    assert "-s" in result.stderr
    assert not installed_wrapper(tmp_path).exists()


def test_stops_without_installing_when_an_open_flag_is_gone(tmp_path: Path) -> None:
    result = run_installer(tmp_path, global_help=USAGE, open_help="--browser\n--headed\n--persistent")

    assert result.returncode != 0
    assert "--profile" in result.stderr
    assert not installed_wrapper(tmp_path).exists()
