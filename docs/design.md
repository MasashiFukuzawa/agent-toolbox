# How the plugins are meant to work together

This note explains the idea behind the skills, so that you can tell what each one is for before reading it. The skills themselves are the source of truth for behavior.

## The idea

A person hands an agent a goal and leaves. The work should reach acceptance without the person coming back to check, and the only things that reach the person should be decisions outside what they delegated.

The workflow that carries a goal (orchestration, review by other models, per-role model selection, overnight runs) comes from [open-pstack](https://github.com/ericlitman/open-pstack), installed from this marketplace at a reviewed commit. The toolbox does not keep a second version of it: two workflows for the same job leave agents choosing between instructions, and every rule has to be kept in step twice. Until toolbox 0.23.0 the toolbox had its own (`autopilot` with a goal page, a review skill, a model catalog, and desktop notices); it was removed when open-pstack covered the same ground. `autopilot` stays, deprecated, only as the home of a merge-gate script that projects still call.

What the toolbox keeps is what open-pstack does not cover:

- **Writing to a person.** `human-briefing` is the single definition of how a request or report to a person is written; `html-artifact` and `ascii-diagram` own how it looks in a page or in chat.
- **Engineering know-how that works on its own.** `browser-operations`, `e2e-capability-verification`, `typescript-project-foundation`, and `cloudflare-data-pipeline`.
- **Cross-project principles.** `global-instructions/AGENTS.md`, linked into every host, holds the rules that apply before any skill is chosen: how to write, when to ask, how to weigh the cost of reversing a decision, and that a write outside the project is a person's decision.

## A write outside the project

Creating, changing, or deleting something in a place other people can see, other than the repository being worked on and its product's deployment targets, is a person's decision: another repository, a public venue, an external service, mail or chat, a shared document or setting. A session does it without asking only when the person asked for that operation directly, or the project's instructions name the destination and the operation. If the goal can be accepted without the write, the session neither asks nor recommends it. A complaint about being asked is not permission.

## Third-party content

Skills and plugins from other repositories reach every session, so each is pinned to a full commit and scanned before it is installed:

- `recommended-skills/skills.toml` lists third-party skills. `install.py` fetches all of them at their pins, scans each with SkillSpector, and installs nothing unless every one passes; findings a person read and judged harmless are recorded per skill for the reviewed commit only.
- The Claude Code marketplace lists open-pstack as an external entry pinned to a commit. CI scans only the skills in `skills.toml`, so whoever opens the pull request that moves this pin runs SkillSpector on the plugin skills that changed and triages the findings in that pull request; they do not block it, because the current release already has findings that a person has read.
- Every pin moves only through a reviewed pull request. `schedule.py` installs a daily job on each machine that re-runs `install.py`, so merged pins reach that machine.

## Where things live

| What | Where | Reach |
|---|---|---|
| Delegated scope | A section of the project instruction file | Everyone who uses the repository |
| Cross-project principles | `global-instructions/AGENTS.md`, linked into each host | Every session on a machine that ran the installer |
| Third-party pins | `recommended-skills/skills.toml`, `.claude-plugin/marketplace.json` | Every machine that installs from this repository |
| Machine-local jobs (instruction sync, skill install) | launchd or systemd user units | Only the machine that installed them |
| Upstream caches and install state | `~/.cache/agent-toolbox/`, `~/.local/state/agent-toolbox/` | One machine |

## What is deliberately not built

- **A controller session of our own.** open-pstack's orchestration is used as it is; a missing capability is added only after a trial shows it is needed.
- **A daemon.** Scheduled jobs and the hosts' own features are enough.
- **Automatic merge for plugin bumps.** A plugin can change hooks and scripts that run on every session start, so a person approves each one.
