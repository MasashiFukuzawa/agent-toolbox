"""The daily install job is written for the scheduler and removed again."""

import plistlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_the_install_job_is_installed_and_removed_per_machine(fake_commands, tmp_path):
    home = tmp_path / "home"
    fake_commands.add("launchctl")
    command = [sys.executable, str(ROOT / "recommended-skills/schedule.py"), "--scheduler", "launchd"]
    subprocess.run(command, env=fake_commands.env(home), check=True, capture_output=True)
    plist = home / "Library/LaunchAgents/agent-toolbox.recommended-skills-reflect.plist"
    spec = plistlib.loads(plist.read_bytes())
    assert spec["ProgramArguments"][-1].endswith("recommended-skills/install.py")
    assert spec["StartInterval"] == 24 * 60 * 60
    assert str(fake_commands.bin) in spec["EnvironmentVariables"]["PATH"]
    subprocess.run([*command, "--uninstall"], env=fake_commands.env(home), check=True, capture_output=True)
    assert not plist.exists()
