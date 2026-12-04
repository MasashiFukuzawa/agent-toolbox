# Agent Toolbox

Agent Toolbox is a public collection of reusable engineering skills for Claude Code and Codex. It ships independently installable plugins for each host and shares host-neutral skill instructions where possible; host-specific skills document their supported hosts.

For the idea behind the skills and how they fit together, see [docs/design.md](docs/design.md). For what changed between versions and how to migrate, see [CHANGELOG.md](CHANGELOG.md).

## Plugins

| Plugin | Skills | Purpose | Runtime dependency |
| --- | ---: | --- | --- |
| `toolbox` | 8 | Human-facing reporting, and design and implementation workflows that open-pstack does not cover | Per-skill; see each `SKILL.md` |
| `gog` | 2 | Read-only Google Calendar and Chat workflows | [`gog`](https://github.com/steipete/gogcli) |
| `github-operations` | 2 | Guarded GitHub Project provisioning and Issue creation | Python 3.11+, `gh` |

### Skill catalog

- `toolbox` (8, Claude Code and Codex):
  - Reporting to a human (3): `human-briefing`, `html-artifact`, and `ascii-diagram`.
  - Design and implementation (4): `browser-operations`, `e2e-capability-verification`, `typescript-project-foundation`, and `cloudflare-data-pipeline`.
  - Deprecated (1): `autopilot`, kept only while projects still call its `preflight` script; it will be removed in a later release.
- `gog` (2, Claude Code and Codex): `gog-calendar` and `gog-chat-readonly`.
- `github-operations` (2, Claude Code and Codex): `github-project-provisioning` and `github-issue-create`.

Workflows that [open-pstack](https://github.com/ericlitman/open-pstack) covers are not duplicated here. Install it from this marketplace (see [Install](#install)) for orchestration and overnight runs (`poteto-mode` and its autopilot playbooks), review by other models (`interrogate`, `arena`), per-role model selection (`setup-pstack`), test-first work (`tdd`), status summaries (`ketchup`), and rewording (`bro`). The toolbox skills that duplicated them, and the desktop-notice hooks, were removed in toolbox 0.23.0; see [CHANGELOG.md](CHANGELOG.md).

Human-facing HTML from `html-artifact` and `autopilot` (goal pages) is saved under `~/Documents/agent-artifacts/<project>/` (override with `AGENT_ARTIFACTS_DIR`), named `YYYY-MM-DD_<kind>_<slug>`, so Finder or Explorer can find output from either host in one place. `<project>` is the main repository name, also from a worktree. Sandboxed hosts need that location allowed for writing: Codex `sandbox_workspace_write.writable_roots`, Claude Code `permissions.additionalDirectories`.

### Human briefing

`human-briefing` is the single definition of how the skills write to a human, in chat or in a saved page. A request or report has four rows: background, problem, goal, and the ask (or what was done, when nothing is asked). A request carries one decision with one recommendation and its deciding reason, a figure placed before the options, and the checks an owner asks before replying: how large the change is, whether daily work changes, whether it can be undone, and why any waiting period exists. `html-artifact` and `autopilot` point to it instead of restating the format.

## Install

### Claude Code

```text
/plugin marketplace add MasashiFukuzawa/agent-toolbox
/plugin install toolbox@agent-toolbox
/plugin install gog@agent-toolbox
/plugin install github-operations@agent-toolbox
/plugin install pstack@agent-toolbox
```

Use `/plugin` to update or uninstall a plugin. Claude Code discovers the marketplace from `.claude-plugin/marketplace.json`. `pstack` is open-pstack, a Claude Code port of the pstack workflows, pinned to a reviewed commit of its repository; the marketplace moves the pin only through a reviewed pull request (see [Following upstream](#following-upstream-optional)).

### Codex

Add this Git repository as a plugin marketplace in Codex, then install `toolbox`, `gog`, or `github-operations` from the `agent-toolbox` marketplace. Codex reads `.agents/plugins/marketplace.json`; the exact UI or CLI command depends on the installed Codex release.

### Global instructions (optional)

`global-instructions/AGENTS.md` is a Japanese-language set of cross-project principles for Claude Code, Codex, and Cursor.

Clone this repository to a location you only update with `git pull --ff-only`, then run the installer from that clone:

```bash
python3 global-instructions/install.py
```

It links `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, and `~/.cursor/AGENTS.md` to the clone's file for each host whose configuration directory exists (Claude Code reads a project's `AGENTS.md` but not a user-level one), and schedules a job that fast-forwards the clone every six hours: launchd on macOS, a systemd user timer on Linux. It never replaces a real file; back that file up, remove it, and re-run. Pass `--scheduler none` to skip the job, and `--uninstall` to remove the links into this clone and the job. Do not run it from a working checkout where you switch branches, because a branch without the file silently removes the instructions from every session.

The file ends with the import line that open-pstack's `setup-pstack` writes on Claude Code with the default config home (`@~/.claude/pstack-models.md`), so running `setup-pstack` there rewrites that line in place instead of appending one to the shared file. With `CLAUDE_CONFIG_DIR` set, `setup-pstack` writes a different line; do not link that home's `CLAUDE.md` to this file. Codex and Cursor read the line as plain text.

### Recommended third-party skills (optional)

`recommended-skills/skills.toml` lists skills from other repositories that complement the toolbox plugin. Install them at user scope for Claude Code and Codex with [GitHub CLI](https://cli.github.com/) and [uv](https://docs.astral.sh/uv/):

```bash
python3 recommended-skills/install.py
```

The installer fetches every listed skill from its upstream repository at its `pin` and scans each with the [SkillSpector](https://github.com/NVIDIA/skillspector) release pinned in `tooling/skillspector`. A scan passes only if it finished and found nothing at HIGH or above, apart from what the skill's `accepted` table records for its pinned revision. If any skill fails to fetch or scan, nothing is installed; otherwise every changed copy is swapped in together and put back if a step fails. Re-run the installer to pick up a raised `pin` instead of `gh skill update`, which skips the scan. `--scan-only` scans without installing, and `--llm` adds SkillSpector's LLM analysis. A passing scan lowers the risk but does not prove a skill is safe, so still read a skill before relying on it.

### Following upstream (optional)

Two daily jobs keep the pins current. Install each per machine; nothing in the repository records which machines run them.

```bash
python3 recommended-skills/schedule.py --job bump      # on one machine that is usually on
python3 recommended-skills/schedule.py --job reflect   # on every machine that runs agents
```

`bump` runs `recommended-skills/bump.py` with your `gh` login, so its pull requests run the normal CI. It raises a marketplace plugin when the upstream `plugin.json` version goes up and assigns the pull request to you, with what changed at startup and a scan of the changed skills at the top. It raises the skills marked `auto_bump` when their folders change, and queues auto-merge when every skill still exists and only Markdown, or a skill's `description`, changed; otherwise it assigns the pull request to you. `reflect` runs `install.py`; merged pins reach the checkout through the global-instructions fast-forward job. Pass `--uninstall` to remove a job. CI's `skill-scan` scans every listed skill, reports the marketplace plugins whose pin changed (`recommended-skills/upstream.py report`), and runs the LLM analysis only when the list or the marketplace changed, with the provider key in the `SKILLSPECTOR_ANTHROPIC_API_KEY` repository secret.

## Security model

- Skills never include credentials, personal paths, organization-specific identifiers, or non-public operational details.
- Browser profiles and Google OAuth data remain outside the repository.
- `gog` skills permit read-only commands only and wrap untrusted Workspace content.
- Repository checks validate frontmatter, manifests, local links, skill evaluation files, and common secret patterns. CI also runs gitleaks.
- Validation excludes untracked content ignored by repository `.gitignore` rules and local tool state. Tracked shared files remain subject to validation; personal Git excludes do not change the checks. Public symlinks must be relative, point directly to a regular file, and stay within the repository and, for plugin content, within the same plugin. Directory symlinks and chains are rejected. In copies without Git metadata, validation applies `.gitignore` rules and local-state exclusions, but cannot recover which ignored files were originally tracked. Validate the Git checkout before distributing such a copy.

Review a skill's guardrails before using it with authenticated services or write-capable tools.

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
