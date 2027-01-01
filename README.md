# Agent Toolbox

Agent Toolbox keeps the shared setup for Claude Code, Codex, Cursor, and Antigravity: cross-project instructions, pinned third-party skills, and a marketplace entry that pins open-pstack. It ships no skills of its own; open-pstack, the pinned third-party skills, and each host's built-in features cover the workflows.

For the idea behind it, see [docs/design.md](docs/design.md). For what changed between versions and how to migrate, see [CHANGELOG.md](CHANGELOG.md).

## Install

### Claude Code

```text
/plugin marketplace add MasashiFukuzawa/agent-toolbox
/plugin install pstack@agent-toolbox
```

Use `/plugin` to update or uninstall a plugin. Claude Code discovers the marketplace from `.claude-plugin/marketplace.json`. `pstack` is open-pstack, a Claude Code and Codex port of the pstack workflows, pinned to a reviewed commit of its repository; the marketplace moves the pin only through a reviewed pull request.

### Codex

Install open-pstack at the commit pinned in `.claude-plugin/marketplace.json` and enable native subagents:

```bash
codex plugin marketplace add ericlitman/open-pstack --ref 7e15f0fd2abed79d0161813eafdce5b42f08a8b9
codex plugin add pstack@open-pstack
codex features enable multi_agent_v2
```

### Global instructions (optional)

`global-instructions/AGENTS.md` is a Japanese-language set of cross-project principles for Claude Code, Codex, Cursor, and Antigravity.

Clone this repository to a location you only update with `git pull --ff-only`, then run the installer from that clone:

```bash
python3 global-instructions/install.py
```

It links `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, `~/.cursor/rules/global-instructions.mdc`, and `~/.gemini/config/rules/global-instructions.md` to the clone's file for each host whose configuration directory exists (Claude Code reads a project's `AGENTS.md` but not a user-level one; Cursor loads user-level rules from `~/.cursor/rules/*.mdc` with `alwaysApply: true`; Antigravity loads global rules from `~/.gemini/config/rules/*.md` with `trigger: always_on`). It also links each host's pstack model sheet: `~/.claude/pstack-models.md` to `global-instructions/pstack-models.claude.md`, `~/.codex/pstack-models.md` to `global-instructions/pstack-models.codex.md`, and `~/.cursor/rules/pstack-models.mdc` to `global-instructions/pstack-models.cursor.mdc`, so every machine dispatches the same models. Edit the sheets here rather than re-running `/setup-pstack`, which rewrites the sheet and drops its prose. It schedules a job that fast-forwards the clone every six hours: launchd on macOS, a systemd user timer on Linux. It never replaces a real file; back that file up, remove it, and re-run. Pass `--scheduler none` to skip the job, and `--uninstall` to remove the links into this clone and the job. Do not run it from a working checkout where you switch branches, because a branch without the file silently removes the instructions from every session.

The file ends with the import line that open-pstack's `setup-pstack` writes on Claude Code with the default config home (`@~/.claude/pstack-models.md`), so running `setup-pstack` there rewrites that line in place instead of appending one to the shared file. With `CLAUDE_CONFIG_DIR` set, `setup-pstack` writes a different line; do not link that home's `CLAUDE.md` to this file. Codex and Cursor read the line as plain text, so the file tells Codex to read `~/.codex/pstack-models.md` instead.

### Recommended third-party skills (optional)

`recommended-skills/skills.toml` lists skills from other repositories that complement open-pstack. Install them at user scope for Antigravity, Claude Code, and Codex with [GitHub CLI](https://cli.github.com/):

```bash
python3 recommended-skills/install.py
```

The installer fetches every listed skill from its upstream repository at its `pin` and installs nothing if any fetch fails; otherwise every changed copy is swapped in together and put back if a step fails. Re-run the installer to pick up a raised `pin` instead of `gh skill update`, which ignores the pins. `--check` fetches every skill without installing. A skill's text is instructions to the agent, so a `pin` is raised only in a pull request whose reviewer reads the upstream diff since the old pin.

### Keeping the skills installed (optional)

A daily job re-runs the installer, so a `pin` raised in `main` reaches this machine without a manual run. Install it on every machine that runs agents; nothing in the repository records which machines run it.

```bash
python3 recommended-skills/schedule.py           # add --uninstall to remove it
```

Merged pins reach the checkout through the global-instructions fast-forward job, and the next run installs them. A pin, here or in the marketplace, moves only through a pull request whose reviewer reads the upstream diff. CI's `skill-scan` check fetches every listed skill at its pin.

## Security model

- Skills never include credentials, personal paths, organization-specific identifiers, or non-public operational details.
- Repository checks validate frontmatter, manifests, local links, skill evaluation files, and common secret patterns. CI also runs gitleaks.
- Validation excludes untracked content ignored by repository `.gitignore` rules and local tool state. Tracked shared files remain subject to validation; personal Git excludes do not change the checks. Public symlinks must be relative, point directly to a regular file, and stay within the repository and, for plugin content, within the same plugin. Directory symlinks and chains are rejected. In copies without Git metadata, validation applies `.gitignore` rules and local-state exclusions, but cannot recover which ignored files were originally tracked. Validate the Git checkout before distributing such a copy.

## Development

Python 3.15+ and [uv](https://docs.astral.sh/uv/) are required for repository tooling.

```bash
uv sync --dev
uv run ruff check .
uv run pytest
uv run python -m scripts.validate
```

Maintainer-only skills live in this repository instead of a plugin. Each is a file under `.agents/skills/<name>/` (read by Codex) with a `.claude/skills/<name>/SKILL.md` symlink to it (read by Claude Code), so both hosts load it when working in this repository. `plugin-release` releases these plugins to both marketplaces; it is no longer distributed as a Codex plugin, so uninstall `plugin-release@agent-toolbox` if you installed it.

See [CONTRIBUTING.md](CONTRIBUTING.md) for contribution rules and [SECURITY.md](SECURITY.md) for vulnerability reporting.

## License

Apache-2.0. See [LICENSE](LICENSE).
