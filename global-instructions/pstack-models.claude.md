# pstack model configuration (Claude Code)
# defaults: 3

Provider-qualified per-role choices for Claude Code (parent: Claude Opus). Read the installed pstack provider-dispatch reference before dispatching a configured role. Every documented role remains present. `inherit-parent` and `auto` use the parent model natively and still count as one panel lane.

How to choose (keep `pstack-models.codex.md` and `pstack-models.cursor.mdc` on the same policy)
- Claude or Gemini takes the interface with people and horizontal judgment; GPT (Codex) takes vertical work when Claude Code is the parent. In Codex (`pstack-models.codex.md`), single-provider Codex roles mirror to Claude so the delegated model stays cross-provider.
- For judgment and review (`arena cross-judge pool`, `interrogate reviewers`), ask the two providers other than the parent coordinator: Antigravity (`agy`) and Codex on Claude Code.
- Default effort is `medium`. Reserve `high` (or above) for high-stakes roles such as `interrogate reviewers`. Settled, routine work can use `low`.
- Fable is not used. Opus 5.6 scores above Fable 5.2 on benchmarks and costs less, so opus takes every Claude role. Revisit when a new Fable ships.
- All Gemini roles use `neon`. Carbon is slow and expensive in multi-turn worktree runs, so leave it out of the default sheet and pick it ad hoc only when needed.
- Interrogate runs on the risky changes that a project requires it for (authorization, ACL, tenant boundaries, schema, secrets), so its lanes stay at `high` effort.
- Read each row's model as a family. Claude's `opus` and `sonnet` are aliases that always point at the latest version. For a Codex family (sol, astra), launch the newest version of that family in Codex's model list (`~/.codex/models_cache.json`) and report the substitution.
- Antigravity (`agy`) has no confined writer sandbox in open-pstack, so `agy writer sandbox: full-access` opts in to allow `agy` lanes in `arena runners` and `interrogate reviewers`.

feature, refactoring: codex:gpt-6.2-sol@medium
bug-fix: codex:gpt-6.2-sol@medium
perf-issue: codex:gpt-6.3-astra@medium
hillclimb: codex:gpt-6.2-sol@medium
judgment and prose: inherit-parent
arena runners: codex:gpt-6.3-astra@medium, claude:opus@medium, agy:gemini-4-neon@medium
arena cross-judge pool: agy:gemini-4-neon@medium, codex:gpt-6.2-sol@medium
swarm workers: codex:gpt-6.2-sol@medium
interrogate reviewers: agy:gemini-4-neon@high, codex:gpt-6.2-sol@high
codex writer sandbox: bounded
agy writer sandbox: full-access
