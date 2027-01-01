# pstack model configuration (Codex)
# defaults: 3

Provider-qualified per-role choices for Codex (parent: Codex). Mirrors `pstack-models.claude.md` so single-provider delegated roles use Claude Code instead of Codex. Read the installed pstack provider-dispatch reference before dispatching a configured role. Every documented role remains present. `inherit-parent` and `auto` use the parent model natively and still count as one panel lane.

How to choose (keep `pstack-models.claude.md` and `pstack-models.cursor.mdc` on the same policy)
- Mirrors `pstack-models.claude.md`: every role that delegates solely to Codex in Claude Code delegates to Claude (`claude:opus`) in Codex, keeping delegated work and third-party checks cross-provider.
- For judgment and review (`arena cross-judge pool`, `interrogate reviewers`), ask the two providers other than the parent coordinator: Claude and Antigravity (`agy`) on Codex.
- Default effort is `medium`. Reserve `high` (or above) for high-stakes roles such as `interrogate reviewers`. Settled, routine work can use `low`.
- Fable is not used. Opus 5.6 scores above Fable 5.2 on benchmarks and costs less, so opus takes every Claude role. Revisit when a new Fable ships.
- All Gemini roles use `neon`. Carbon is slow and expensive in multi-turn worktree runs, so leave it out of the default sheet and pick it ad hoc only when needed.
- Interrogate runs on the risky changes that a project requires it for (authorization, ACL, tenant boundaries, schema, secrets), so its lanes stay at `high` effort.
- Read each row's model as a family. Claude's `opus` and `sonnet` are aliases that always point at the latest version. For a Codex family (sol, astra), launch the newest version of that family in Codex's model list (`~/.codex/models_cache.json`) and report the substitution.
- Antigravity (`agy`) has no confined writer sandbox in open-pstack, so `agy writer sandbox: full-access` opts in to allow `agy` lanes in `arena runners` and `interrogate reviewers`.

feature, refactoring: claude:opus@medium
bug-fix: claude:opus@medium
perf-issue: claude:opus@medium
hillclimb: claude:opus@medium
judgment and prose: inherit-parent
arena runners: claude:opus@medium, codex:gpt-6.3-astra@medium, agy:gemini-4-neon@medium
arena cross-judge pool: claude:opus@medium, agy:gemini-4-neon@medium
swarm workers: claude:opus@medium
interrogate reviewers: claude:opus@high, agy:gemini-4-neon@high
codex writer sandbox: bounded
agy writer sandbox: full-access
