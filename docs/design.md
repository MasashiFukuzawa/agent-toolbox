# How the plugins are meant to work together

This note explains the idea behind the skills, so that you can tell what each one is for before reading it. The skills themselves are the source of truth for behavior.

## The idea

A person hands an agent a goal and leaves. The work should reach acceptance without the person coming back to check, and the only things that reach the person should be decisions outside what they delegated.

The workflow that carries a goal (orchestration, review by other models, per-role model selection, overnight runs) comes from [open-pstack](https://github.com/ericlitman/open-pstack), installed from this marketplace at a reviewed commit. The toolbox does not keep a second version of it: two workflows for the same job leave agents choosing between instructions, and every rule has to be kept in step twice. The toolbox retired its own goal workflow in 0.23.0 and removed the remaining merge-gate script and goal page example in 0.24.0. See the [changelog](../CHANGELOG.md) for migration guidance.

What the toolbox keeps is only the shared setup. `global-instructions/AGENTS.md`, linked into every host, holds the minimal cross-project principles that apply before any skill is chosen: language and candor, structuring design before implementation, when to proceed versus confirm (including irreversible actions and writes outside the project), and balancing principled design with YAGNI/KISS. Reports, diagrams, browser work, and GitHub operations are left to open-pstack, the pinned third-party skills, each host's built-in features, and `gh`. A skill of our own comes back only when it carries something none of those have, and it is placed where it runs most: project-specific procedures live in the project, such as a project's verification skill.

Settings stay the same across hosts. Where they must differ, the host that runs the work most often decides (for example, verification in Claude Code and implementation in Codex); revisit this when that changes.

## A write outside the project

Creating, changing, or deleting something in a place other people can see, other than the repository being worked on and its product's deployment targets, is a person's decision: another repository, a public venue, an external service, mail or chat, a shared document or setting. A session does it without asking only when the person asked for that operation directly, or the project's instructions name the destination and the operation. If the goal can be accepted without the write, the session neither asks nor recommends it. A complaint about being asked is not permission.

## Third-party content

Skills and plugins from other repositories reach every session, and a skill's text is instructions to the agent, so each is pinned to a full commit that a person or a reviewing model has read:

- `recommended-skills/skills.toml` lists third-party skills. `install.py` fetches all of them at their pins and installs nothing unless every one is fetched.
- The Claude Code marketplace lists open-pstack as an external entry pinned to a commit.
- Every pin moves only through a pull request whose reviewer reads the upstream diff since the old pin. No scanner gates it: the scanners tried flagged mostly legitimate text and still miss most malicious skills, so reading the diff is the check. `schedule.py` installs a daily job on each machine that re-runs `install.py`, so merged pins reach that machine.

## Where things live

| What | Where | Reach |
|---|---|---|
| Delegated scope | A section of the project instruction file | Everyone who uses the repository |
| Cross-project principles | `global-instructions/AGENTS.md`, linked into each host | Every session on a machine that ran the installer |
| Third-party pins | `recommended-skills/skills.toml`, `.claude-plugin/marketplace.json` | Every machine that installs from this repository |
| Machine-local jobs (instruction sync, skill install) | launchd or systemd user units | Only the machine that installed them |
| Install state | `~/.local/state/agent-toolbox/` | One machine |

## What is deliberately not built

- **A controller session of our own.** open-pstack's orchestration is used as it is; a missing capability is added only after a trial shows it is needed.
- **A daemon.** Scheduled jobs and the hosts' own features are enough.
- **Automatic merge for third-party pin raises.** A pinned skill or plugin can change instructions, hooks, and scripts that run in every session, so a person approves each raise. Every other pull request merges once CI passes.
